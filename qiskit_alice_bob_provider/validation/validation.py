##############################################################################
# Copyright 2026 Alice & Bob
#
#    Licensed under the Apache License, Version 2.0 (the "License");
#    you may not use this file except in compliance with the License.
#    You may obtain a copy of the License at
#
#        http://www.apache.org/licenses/LICENSE-2.0
#
#    Unless required by applicable law or agreed to in writing, software
#    distributed under the License is distributed on an "AS IS" BASIS,
#    WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
#    See the License for the specific language governing permissions and
#    limitations under the License.
##############################################################################

"""Validation of the QIR for a target. The validation does not change the
QIR: it lists everything the target does not accept."""

from enum import Enum
from typing import NamedTuple, Optional

import pyqir

from . import parsing
from .program import QirTranslationError
from .qis import (
    I1,
    I64,
    QIS_PREFIX,
    QUBIT,
    RESULT,
    Lifecycle,
    QisOperation,
    parse_qis_signature,
)
from .reader import build_program


class QubitLifecycle(str, Enum):
    """When a qubit has a state that an operation can use."""

    # A qubit has no state at the start of the program, and an operation with
    # the lifecycle MEASURE or EMPTY removes it: a preparation must follow.
    STRICT = 'STRICT'
    # A qubit starts in |0> and keeps a state after every operation.
    FREE = 'FREE'


_LABEL = 'i8*'
_RUNTIME_SIGNATURES = {
    '__quantum__rt__initialize': (_LABEL,),
    '__quantum__rt__array_record_output': (I64, _LABEL),
    '__quantum__rt__result_record_output': (RESULT, _LABEL),
}
_INTEGER_WIDTHS = {I1: 1, I64: 64}
_NO_STATE_AFTER = {Lifecycle.MEASURE, Lifecycle.EMPTY}


class _Operation(NamedTuple):
    position: int
    name: str
    qubits: list[int]

    @property
    def lifecycle(self) -> Lifecycle:
        operation = QisOperation.find(self.name)
        return Lifecycle.KEEP if operation is None else operation.lifecycle

    def __str__(self) -> str:
        return f'{self.name} (call {self.position})'


def validate(
    program: parsing.QuantumProgram,
    allowed_qis: list[str],
    max_qubits: int,
    *,
    connectivity: Optional[frozenset[tuple[int, int]]],
    qubit_lifecycle: QubitLifecycle,
    qnd_z_measurement: bool = False,
) -> list[str]:
    """Return the problems found, without duplicates, in the order found.
    A target that allows read_result accepts branches that go forward. The
    branches are checked only if no other problem is found. With
    qnd_z_measurement, the Z measurement (mz) keeps the state of its qubit.

    An empty list means that the target accepts the program.

    Raise ValueError if qubit_lifecycle is not a QubitLifecycle or the value
    of one."""
    qubit_lifecycle = QubitLifecycle(qubit_lifecycle)
    entrypoints = [f for f in program.functions if pyqir.is_entry_point(f)]
    if not entrypoints:
        return [
            'The input QIR must contain a function labeled as entry point.'
        ]
    entrypoint = entrypoints[0]
    errors: list[str] = []
    if len(entrypoints) > 1:
        errors.append('The input QIR must contain only one entry point.')

    num_qubits = pyqir.required_num_qubits(entrypoint)
    num_results = pyqir.required_num_results(entrypoint)
    errors.extend(_count_errors(num_qubits, num_results, max_qubits))

    errors.extend(_inlining_errors(program))
    signatures = {
        signature.name: signature.arguments
        for signature in map(parse_qis_signature, allowed_qis)
    }
    terminators = _terminators(signatures)
    single_block = len(entrypoint.basic_blocks) == 1
    if not single_block and pyqir.Opcode.BR not in terminators:
        errors.append(
            'The entry point must be a single block with no branch. '
            'This target does not support conditional operations or loops.'
        )

    bounds = {QUBIT: num_qubits, RESULT: num_results}
    measured = False
    operations: list[_Operation] = []
    calls = 0
    for block in entrypoint.basic_blocks:
        for instruction in block.instructions:
            error = _instruction_error(
                instruction, signatures, bounds, terminators
            )
            if error is not None:
                errors.append(error)
            measured = measured or _is_measurement(instruction, signatures)
            if not isinstance(instruction, pyqir.Call):
                continue
            name = instruction.callee.name
            signature = signatures.get(name)
            if signature and len(instruction.args) == len(signature):
                qubits = _qubit_ids(instruction, signature, num_qubits)
                operations.append(_Operation(calls, name, qubits))
            calls += 1
    if not measured:
        errors.append('Input program must contain a measurement.')
    if not single_block and not errors:
        errors.extend(_control_flow_errors(entrypoint))
    # The order of the blocks is not the order of execution.
    if single_block and qubit_lifecycle is QubitLifecycle.STRICT:
        errors.extend(_lifecycle_errors(operations, qnd_z_measurement))
    errors.extend(_wiring_errors(operations, signatures, connectivity))
    return list(dict.fromkeys(errors))


def _inlining_errors(program: parsing.QuantumProgram) -> list[str]:
    return [
        f'The function {function.name or "<no name>"} must be inlined in the '
        'entry point.'
        for function in program.functions
        if function.basic_blocks and not pyqir.is_entry_point(function)
    ]


def _terminators(
    signatures: dict[str, tuple[str, ...]],
) -> frozenset[pyqir.Opcode]:
    """Return the block terminators that the target accepts: a branch needs
    the result that read_result gives."""
    if QisOperation.READ_RESULT.function in signatures:
        return frozenset({pyqir.Opcode.RET, pyqir.Opcode.BR})
    return frozenset({pyqir.Opcode.RET})


def _control_flow_errors(entrypoint: pyqir.Function) -> list[str]:
    """Return the problem that the reader finds in the branches, such as a
    loop. Run it only on a program with no other problem: the reader also
    refuses the calls that the other checks report."""
    try:
        build_program(entrypoint)
    except QirTranslationError as e:
        return [e.args[0]]
    return []


def _wiring_errors(
    operations: list[_Operation],
    signatures: dict[str, tuple[str, ...]],
    connectivity: Optional[frozenset[tuple[int, int]]],
) -> list[str]:
    """Return an error for each call on two known qubits whose pair, as
    [control, target], is not in the connectivity."""
    if connectivity is None:
        return []
    errors: list[str] = []
    for call in operations:
        if signatures[call.name].count(QUBIT) != 2 or len(call.qubits) != 2:
            continue
        control, target = call.qubits
        if (control, target) in connectivity:
            continue
        refused = (
            f'{call} uses the pair [{control}, {target}], which this target'
        )
        if (target, control) in connectivity:
            errors.append(
                f'{refused} does not wire in this direction. The native '
                f'direction is [{target}, {control}].'
            )
        else:
            errors.append(f'{refused} does not wire.')
    return errors


def _count_errors(
    num_qubits: Optional[int], num_results: Optional[int], max_qubits: int
) -> list[str]:
    errors: list[str] = []
    if num_qubits is None:
        errors.append('The entry point must declare required_num_qubits.')
    elif num_qubits > max_qubits:
        errors.append(
            f'Input program requires {num_qubits} qubits, '
            f'the maximum is {max_qubits}. The valid qubit indices are 0 to '
            f'{max_qubits - 1}.'
        )
    if num_results is None:
        errors.append('The entry point must declare required_num_results.')
    return errors


def _qubit_ids(
    call: pyqir.Call, signature: tuple[str, ...], num_qubits: Optional[int]
) -> list[int]:
    """Return the qubit arguments that are constant ids in range."""
    return [
        qubit_id
        for argument, kind in zip(call.args, signature, strict=True)
        if kind == QUBIT
        and (qubit_id := parsing.pointer_id(argument)) is not None
        and (num_qubits is None or qubit_id < num_qubits)
    ]


def _lifecycle_errors(
    operations: list[_Operation], qnd_z_measurement: bool
) -> list[str]:
    """Return an error for each operation on a qubit with no state."""
    with_state: set[int] = set()
    emptied_by: dict[int, _Operation] = {}
    errors: list[str] = []
    for operation in operations:
        lifecycle = operation.lifecycle
        if qnd_z_measurement and operation.name == QisOperation.MZ.function:
            lifecycle = Lifecycle.KEEP
        if lifecycle is Lifecycle.IDLE:
            continue
        for qubit in operation.qubits:
            if qubit in with_state or lifecycle is Lifecycle.PREPARE:
                with_state.add(qubit)
                continue
            emptied = emptied_by.get(qubit)
            if emptied is None:
                errors.append(
                    f'The qubit {qubit} has no state at the start of the '
                    'program: the first operation on it must be a '
                    f'preparation, not {operation}.'
                )
            else:
                errors.append(
                    f'The qubit {qubit} has no state after {emptied}: the '
                    'next operation on it must be a preparation, not '
                    f'{operation}.'
                )
            with_state.add(qubit)
        if lifecycle in _NO_STATE_AFTER:
            with_state.difference_update(operation.qubits)
            emptied_by.update((qubit, operation) for qubit in operation.qubits)
    for qubit, emptied in emptied_by.items():
        if qubit not in with_state and emptied.lifecycle is Lifecycle.EMPTY:
            errors.append(
                f'The qubit {qubit} has no state after {emptied}: a '
                'preparation must follow it.'
            )
    return errors


def _is_measurement(
    instruction: pyqir.Instruction, signatures: dict[str, tuple[str, ...]]
) -> bool:
    return isinstance(instruction, pyqir.Call) and {QUBIT, RESULT} <= set(
        signatures.get(instruction.callee.name, ())
    )


def _instruction_error(
    instruction: pyqir.Instruction,
    signatures: dict[str, tuple[str, ...]],
    bounds: dict[str, Optional[int]],
    terminators: frozenset[pyqir.Opcode],
) -> Optional[str]:
    if instruction.opcode in terminators:
        return None
    if not isinstance(instruction, pyqir.Call):
        opcode = str(instruction.opcode).split('.')[-1]
        return f'The instruction {opcode} is not supported on this target.'
    return _call_error(instruction, signatures, bounds)


def _call_error(
    call: pyqir.Call,
    signatures: dict[str, tuple[str, ...]],
    bounds: dict[str, Optional[int]],
) -> Optional[str]:
    name = call.callee.name
    if not name:
        return (
            'A call with no function name, such as an indirect call or '
            'inline assembly, is not supported on this target.'
        )
    if name in _RUNTIME_SIGNATURES:
        return _arguments_error(
            name, call.args, _RUNTIME_SIGNATURES[name], bounds
        )
    if name in signatures:
        return _arguments_error(
            name, call.args, signatures[name], bounds
        ) or _negative_delay_error(name, call.args)
    if name.startswith(QIS_PREFIX):
        return f'The operation {name} is not allowed on this target.'
    return f'The call to {name} is not supported on this target.'


def _arguments_error(
    name: str,
    arguments: list[pyqir.Value],
    expected: tuple[str, ...],
    bounds: dict[str, Optional[int]],
) -> Optional[str]:
    if len(arguments) != len(expected):
        noun = 'argument' if len(expected) == 1 else 'arguments'
        return (
            f'The operation {name} takes {len(expected)} {noun}, '
            f'not {len(arguments)}.'
        )
    for position, (argument, kind) in enumerate(zip(arguments, expected)):
        if kind in bounds:
            error = _pointer_error(argument, kind, bounds[kind])
        elif kind == _LABEL:
            error = _label_error(argument)
        elif kind in _INTEGER_WIDTHS:
            error = _integer_error(argument, _INTEGER_WIDTHS[kind])
        else:
            error = _double_error(argument)
        if error is not None:
            return f'The argument {position} of {name} {error}.'
    return None


def _negative_delay_error(
    name: str, arguments: list[pyqir.Value]
) -> Optional[str]:
    """pyqir gives the value of an integer constant as unsigned, so a
    negative i64 is 2**63 or more."""
    if name != QisOperation.DELAY.function:
        return None
    duration = arguments[0]
    if isinstance(duration, pyqir.IntConstant) and duration.value >= 2**63:
        return f'The argument 0 of {name} must not be negative.'
    return None


def _pointer_error(
    argument: pyqir.Value, kind: str, bound: Optional[int]
) -> Optional[str]:
    label = 'qubit' if kind == QUBIT else 'result'
    if not isinstance(argument.type, pyqir.PointerType):
        return f'must be a {label}'
    id = parsing.pointer_id(argument)
    if id is None:
        return f'must be a constant {label} id'
    if bound is not None and id >= bound:
        return (
            f'uses a {label} id that is not less than the {label} count of '
            f'the entry point ({bound})'
        )
    return None


def _label_error(argument: pyqir.Value) -> Optional[str]:
    if not isinstance(argument.type, pyqir.PointerType):
        return 'must be a pointer'
    return None


def _integer_error(argument: pyqir.Value, width: int) -> Optional[str]:
    if (
        not isinstance(argument, pyqir.IntConstant)
        or not isinstance(argument.type, pyqir.IntType)
        or argument.type.width != width
    ):
        return f'must be a constant i{width}'
    return None


def _double_error(argument: pyqir.Value) -> Optional[str]:
    if (
        not isinstance(argument, pyqir.FloatConstant)
        or not argument.type.is_double
    ):
        return 'must be a constant double'
    return None
