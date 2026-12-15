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

from typing import Any, Optional

import pytest

from qiskit_alice_bob_provider.validation import (
    QubitLifecycle,
    parsing,
    validate,
)

_ALLOWED_QIS = [
    '__quantum__qis__prepare_z__body:void (i1, %Qubit*)',
    '__quantum__qis__rz__body:void (double, %Qubit*)',
    '__quantum__qis__cnot__body:void (%Qubit*, %Qubit*)',
    '__quantum__qis__mz__body:void (%Qubit*, %Result*)',
    '__quantum__qis__delay__body:void (i64, %Qubit*)',
]

_DECLARATIONS = """
declare void @__quantum__rt__initialize(i8*)
declare void @__quantum__qis__prepare_z__body(i1, %Qubit*)
declare void @__quantum__qis__rz__body(double, %Qubit*)
declare void @__quantum__qis__cnot__body(%Qubit*, %Qubit*)
declare void @__quantum__qis__cz__body(%Qubit*, %Qubit*)
declare void @__quantum__qis__ccx__body(%Qubit*, %Qubit*, %Qubit*)
declare void @__quantum__qis__mz__body(%Qubit*, %Result*)
declare void @__quantum__qis__delay__body(i64, %Qubit*)
declare void @__quantum__qis__h__body(%Qubit*)
declare void @__quantum__qis__reset_memory__body(%Qubit*)
declare void @__quantum__qis__reset__body(%Qubit*)
declare void @__quantum__qis__prepare_x__body(i1, %Qubit*)
declare void @__quantum__qis__mx__body(%Qubit*, %Result*)
declare %Qubit* @__quantum__rt__qubit_allocate()
declare i1 @__quantum__qis__read_result__body(%Result*)
declare void @__quantum__rt__array_record_output(i64, i8*)
declare void @__quantum__rt__result_record_output(%Result*, i8*)
"""

_VALID_BODY = """
  call void @__quantum__rt__initialize(i8* null)
  call void @__quantum__qis__prepare_z__body(i1 false, %Qubit* null)
  call void @__quantum__qis__prepare_z__body(i1 true, %Qubit* inttoptr (i64 1 to %Qubit*))
  call void @__quantum__qis__rz__body(double 3.0e-01, %Qubit* inttoptr (i64 1 to %Qubit*))
  call void @__quantum__qis__cnot__body(%Qubit* null, %Qubit* inttoptr (i64 1 to %Qubit*))
  call void @__quantum__qis__delay__body(i64 2000, %Qubit* null)
  call void @__quantum__qis__mz__body(%Qubit* null, %Result* null)
  call void @__quantum__qis__mz__body(%Qubit* inttoptr (i64 1 to %Qubit*), %Result* inttoptr (i64 1 to %Result*))
  call void @__quantum__rt__array_record_output(i64 2, i8* null)
  call void @__quantum__rt__result_record_output(%Result* null, i8* null)
  call void @__quantum__rt__result_record_output(%Result* inttoptr (i64 1 to %Result*), i8* null)
  ret void
"""

_Q1 = '%Qubit* inttoptr (i64 1 to %Qubit*)'
_R1 = '%Result* inttoptr (i64 1 to %Result*)'
_PREPARE = 'call void @__quantum__qis__prepare_z__body(i1 false, %Qubit* null)'
_PREPARE_Q1 = f'call void @__quantum__qis__prepare_z__body(i1 false, {_Q1})'
_MEASURE = 'call void @__quantum__qis__mz__body(%Qubit* null, %Result* null)'
_MEASURE_Q1 = f'call void @__quantum__qis__mz__body({_Q1}, {_R1})'


def _qir(
    body: str,
    attributes: str = '"required_num_qubits"="2" "required_num_results"="2"',
    functions: str = '',
    declarations: str = _DECLARATIONS,
) -> str:
    return f"""
%Qubit = type opaque
%Result = type opaque
@g = global i8 0

define void @main() #0 {{
entry:
{body}
}}
{functions}
{declarations}
attributes #0 = {{ "entry_point" {attributes} }}
"""


def _errors(
    qir: str,
    allowed_qis: list[str] = _ALLOWED_QIS,
    *,
    connectivity: Optional[frozenset[tuple[int, int]]] = None,
    qubit_lifecycle: QubitLifecycle = QubitLifecycle.STRICT,
    qnd_z_measurement: bool = False,
) -> list[str]:
    return validate(
        parsing.load_qir(qir),
        allowed_qis,
        max_qubits=18,
        connectivity=connectivity,
        qubit_lifecycle=qubit_lifecycle,
        qnd_z_measurement=qnd_z_measurement,
    )


def test_accepts_a_circuit_of_allowed_operations() -> None:
    assert _errors(_qir(_VALID_BODY)) == []


def test_accepts_the_same_circuit_with_opaque_pointers() -> None:
    opaque = str(parsing.load_qir(_qir(_VALID_BODY)))
    assert '%Qubit*' not in opaque
    assert _errors(opaque) == []


@pytest.mark.parametrize(
    'arguments, error',
    [
        (
            'ptr inttoptr (i64 2 to ptr), ptr null',
            'The argument 0 of __quantum__qis__mz__body uses a qubit id that '
            'is not less than the qubit count of the entry point (2).',
        ),
        (
            'ptr null, ptr inttoptr (i64 2 to ptr)',
            'The argument 1 of __quantum__qis__mz__body uses a result id that '
            'is not less than the result count of the entry point (2).',
        ),
    ],
    ids=['qubit position', 'result position'],
)
def test_an_opaque_pointer_takes_its_kind_from_the_allowed_signature(
    arguments: str, error: str
) -> None:
    body = f"""
  {_PREPARE}
  call void @__quantum__qis__mz__body({arguments})
  {_PREPARE_Q1}
  {_MEASURE_Q1}
  ret void
"""
    opaque = str(parsing.load_qir(_qir(body)))
    assert '%Result*' not in opaque
    assert _errors(opaque) == [error]


def test_accepts_an_allowed_adjoint_operation() -> None:
    body = f"""
  {_PREPARE}
  call void @__quantum__qis__s__adj(%Qubit* null)
  {_MEASURE}
  ret void
"""
    qir = _qir(
        body,
        declarations=_DECLARATIONS
        + 'declare void @__quantum__qis__s__adj(%Qubit*)\n',
    )
    allowed_qis = [*_ALLOWED_QIS, '__quantum__qis__s__adj:void (%Qubit*)']
    assert _errors(qir, allowed_qis) == []


def test_accepts_an_allowed_operation_with_no_argument() -> None:
    body = f"""
  {_PREPARE}
  call void @__quantum__qis__barrier__body()
  {_MEASURE}
  ret void
"""
    qir = _qir(
        body,
        declarations=_DECLARATIONS
        + 'declare void @__quantum__qis__barrier__body()\n',
    )
    allowed_qis = [*_ALLOWED_QIS, '__quantum__qis__barrier__body:void ()']
    assert _errors(qir, allowed_qis) == []


def test_names_an_operation_that_is_not_allowed() -> None:
    body = f"""
  call void @__quantum__qis__h__body(%Qubit* null)
  call void @__quantum__qis__h__body(%Qubit* inttoptr (i64 1 to %Qubit*))
  {_PREPARE}
  {_MEASURE}
  ret void
"""
    assert _errors(_qir(body)) == [
        'The operation __quantum__qis__h__body is not allowed on this target.'
    ]


def test_reports_every_problem_at_once() -> None:
    body = """
  call void @__quantum__qis__h__body(%Qubit* null)
  ret void
"""
    attributes = '"required_num_qubits"="20" "required_num_results"="0"'
    assert _errors(_qir(body, attributes)) == [
        'Input program requires 20 qubits, the maximum is 18. The valid '
        'qubit indices are 0 to 17.',
        'The operation __quantum__qis__h__body is not allowed on this target.',
        'Input program must contain a measurement.',
    ]


@pytest.mark.parametrize(
    'call, error',
    [
        (
            'call void @__quantum__qis__mz__body(%Qubit* null, %Result* '
            'inttoptr (i64 2 to %Result*))',
            'The argument 1 of __quantum__qis__mz__body uses a result id that '
            'is not less than the result count of the entry point (2).',
        ),
        (
            'call void @__quantum__qis__cnot__body(%Qubit* null, %Qubit* '
            'inttoptr (i64 5 to %Qubit*))',
            'The argument 1 of __quantum__qis__cnot__body uses a qubit id that '
            'is not less than the qubit count of the entry point (2).',
        ),
        (
            'call void @__quantum__qis__rz__body(double 1.0, %Qubit* %q)',
            'The argument 1 of __quantum__qis__rz__body must be a constant '
            'qubit id.',
        ),
    ],
    ids=['result out of range', 'qubit out of range', 'dynamic qubit'],
)
def test_refuses_a_qubit_or_result_that_is_not_static(
    call: str, error: str
) -> None:
    body = f"""
  %q = call %Qubit* @__quantum__rt__qubit_allocate()
  {_PREPARE}
  {call}
  {_PREPARE_Q1}
  {_MEASURE_Q1}
  ret void
"""
    assert _errors(_qir(body)) == [
        'The call to __quantum__rt__qubit_allocate is not supported on this '
        'target.',
        error,
    ]


def test_reports_an_out_of_range_operation_once() -> None:
    calls = '\n'.join(
        'call void @__quantum__qis__prepare_z__body(i1 false, %Qubit* null)\n'
        'call void @__quantum__qis__mz__body(%Qubit* null, %Result* '
        f'inttoptr (i64 {result} to %Result*))'
        for result in range(2, 50)
    )
    assert _errors(_qir(f'{calls}\n  ret void')) == [
        'The argument 1 of __quantum__qis__mz__body uses a result id that is '
        'not less than the result count of the entry point (2).'
    ]


def test_refuses_a_program_without_measurement() -> None:
    body = f"""
  {_PREPARE}
  call void @__quantum__qis__rz__body(double 1.0, %Qubit* null)
  ret void
"""
    assert _errors(_qir(body)) == ['Input program must contain a measurement.']


def test_a_result_read_is_not_a_measurement() -> None:
    body = f"""
  {_PREPARE}
  %0 = call i1 @__quantum__qis__read_result__body(%Result* null)
  ret void
"""
    allowed_qis = [
        *_ALLOWED_QIS,
        '__quantum__qis__read_result__body:i1 (%Result*)',
    ]
    assert _errors(_qir(body), allowed_qis) == [
        'Input program must contain a measurement.'
    ]


@pytest.mark.parametrize(
    'call, error',
    [
        (
            'call void @__quantum__rt__result_record_output(%Result* '
            'inttoptr (i64 99 to %Result*), i8* null)',
            'The argument 0 of __quantum__rt__result_record_output uses a '
            'result id that is not less than the result count of the entry '
            'point (2).',
        ),
        (
            'call void @__quantum__rt__array_record_output(i64 ptrtoint '
            '(i8* @g to i64), i8* null)',
            'The argument 0 of __quantum__rt__array_record_output must be a '
            'constant i64.',
        ),
    ],
    ids=['result out of range', 'size not constant'],
)
def test_refuses_a_wrong_output_record(call: str, error: str) -> None:
    body = f"""
  {_PREPARE}
  {_MEASURE}
  {call}
  ret void
"""
    assert _errors(_qir(body)) == [error]


_LIFECYCLE_QIS = [
    *_ALLOWED_QIS,
    '__quantum__qis__reset_memory__body:void (%Qubit*)',
    '__quantum__qis__reset__body:void (%Qubit*)',
    '__quantum__qis__prepare_x__body:void (i1, %Qubit*)',
    '__quantum__qis__mx__body:void (%Qubit*, %Result*)',
]
_RESET = 'call void @__quantum__qis__reset_memory__body(%Qubit* null)'
_RESET_TO_ZERO = 'call void @__quantum__qis__reset__body(%Qubit* null)'
_PREPARE_X = (
    'call void @__quantum__qis__prepare_x__body(i1 false, %Qubit* null)'
)
_MX = 'call void @__quantum__qis__mx__body(%Qubit* null, %Result* null)'
_RZ = 'call void @__quantum__qis__rz__body(double 1.0, %Qubit* null)'
_DELAY = 'call void @__quantum__qis__delay__body(i64 1000, %Qubit* null)'


def _lifecycle_errors(
    *calls: str, qnd_z_measurement: bool = False
) -> list[str]:
    body = '\n'.join(f'  {call}' for call in [*calls, 'ret void'])
    return _errors(
        _qir(body), _LIFECYCLE_QIS, qnd_z_measurement=qnd_z_measurement
    )


def _qis(name: str, call: int) -> str:
    return f'__quantum__qis__{name}__body (call {call})'


def _at_start(qubit: int, found: str, call: int) -> str:
    return (
        f'The qubit {qubit} has no state at the start of the program: the '
        f'first operation on it must be a preparation, not {_qis(found, call)}.'
    )


def _after(
    qubit: int, emptied: str, emptied_call: int, found: str, found_call: int
) -> str:
    return (
        f'The qubit {qubit} has no state after {_qis(emptied, emptied_call)}: '
        'the next operation on it must be a preparation, not '
        f'{_qis(found, found_call)}.'
    )


def _not_prepared_at_end(qubit: int, emptied: str, call: int) -> str:
    return (
        f'The qubit {qubit} has no state after {_qis(emptied, call)}: a '
        'preparation must follow it.'
    )


@pytest.mark.parametrize(
    'calls',
    [
        [_PREPARE_X, _RESET, _DELAY, _PREPARE_X, _MX],
        [_PREPARE_X, _MX, _DELAY, _PREPARE_X, _MX],
        [_PREPARE_X, _RZ, _MX],
        [_PREPARE_X, _MX, _RESET_TO_ZERO, _RZ, _MX],
        [_RESET_TO_ZERO, _MX],
        [_DELAY, _PREPARE_X, _MX],
    ],
    ids=[
        'reset then preparation',
        'measurement then preparation',
        'measurement at the end',
        'reset to zero after a measurement',
        'reset to zero first',
        'delay before the first preparation',
    ],
)
def test_accepts_a_preparation_before_each_operation(
    calls: list[str],
) -> None:
    assert _lifecycle_errors(*calls) == []


@pytest.mark.parametrize(
    'calls, error',
    [
        ([_RZ, _MX], _at_start(0, 'rz', 0)),
        ([_MX], _at_start(0, 'mx', 0)),
        ([_RESET, _PREPARE_X, _MX], _at_start(0, 'reset_memory', 0)),
        (
            [_PREPARE_X, _RESET, _RZ, _MX],
            _after(0, 'reset_memory', 1, 'rz', 2),
        ),
        (
            [_PREPARE_X, _RESET, _DELAY, _RZ, _MX],
            _after(0, 'reset_memory', 1, 'rz', 3),
        ),
        ([_PREPARE_X, _MX, _RZ, _MX], _after(0, 'mx', 1, 'rz', 2)),
        ([_PREPARE_X, _MEASURE, _RZ, _MX], _after(0, 'mz', 1, 'rz', 2)),
        (
            [
                _PREPARE_X,
                _PREPARE_Q1,
                _MX,
                f'call void @__quantum__qis__cnot__body({_Q1}, %Qubit* null)',
                _MX,
            ],
            _after(0, 'mx', 2, 'cnot', 3),
        ),
        (
            [
                _PREPARE_X,
                _PREPARE_Q1,
                _MX,
                f'call void @__quantum__qis__cnot__body(%Qubit* null, {_Q1})',
                _MX,
            ],
            _after(0, 'mx', 2, 'cnot', 3),
        ),
        (
            [
                _PREPARE_X,
                _RESET,
                'call void @__quantum__qis__cnot__body(%Qubit* null, %Qubit* '
                'null)',
                _MX,
            ],
            _after(0, 'reset_memory', 1, 'cnot', 2),
        ),
        (
            [_PREPARE_X, _RESET, _RESET, _PREPARE_X, _MX],
            _after(0, 'reset_memory', 1, 'reset_memory', 2),
        ),
        ([_PREPARE_X, _RESET, _MX], _after(0, 'reset_memory', 1, 'mx', 2)),
        ([_PREPARE_X, _MX, _MEASURE], _after(0, 'mx', 1, 'mz', 2)),
    ],
    ids=[
        'gate first',
        'measurement first',
        'reset first',
        'gate after reset',
        'gate after reset and delay',
        'gate after mx',
        'gate after mz',
        'cnot target',
        'cnot control',
        'same qubit twice in one call',
        'reset after reset',
        'measurement after reset',
        'measurement after measurement',
    ],
)
def test_refuses_an_operation_on_a_qubit_with_no_state(
    calls: list[str], error: str
) -> None:
    assert _lifecycle_errors(*calls) == [error]


def test_a_z_measurement_removes_the_state_by_default() -> None:
    assert _lifecycle_errors(_PREPARE, _MEASURE, _RZ, _MEASURE) == [
        _after(0, 'mz', 1, 'rz', 2)
    ]


def test_a_qnd_z_measurement_keeps_the_state() -> None:
    errors = _lifecycle_errors(
        _PREPARE, _MEASURE, _RZ, _MEASURE, qnd_z_measurement=True
    )

    assert errors == []


def test_a_qnd_z_measurement_does_not_change_the_x_measurement() -> None:
    errors = _lifecycle_errors(
        _PREPARE_X, _MX, _RZ, _MEASURE, qnd_z_measurement=True
    )

    assert errors == [_after(0, 'mx', 1, 'rz', 2)]


def test_refuses_a_reset_at_the_end() -> None:
    assert _lifecycle_errors(
        _PREPARE_X, _PREPARE_Q1, _MEASURE_Q1, _RZ, _RESET
    ) == [_not_prepared_at_end(0, 'reset_memory', 4)]


def test_reports_every_lifecycle_problem_at_once() -> None:
    reset_q1 = f'call void @__quantum__qis__reset_memory__body({_Q1})'
    assert _lifecycle_errors(_RZ, _MX, _RZ, reset_q1) == [
        _at_start(0, 'rz', 0),
        _after(0, 'mx', 1, 'rz', 2),
        _at_start(1, 'reset_memory', 3),
        _not_prepared_at_end(1, 'reset_memory', 3),
    ]


def test_reports_the_same_lifecycle_problem_each_time() -> None:
    calls = [_PREPARE_X, _MX, _RZ, _PREPARE_X, _MX, _RZ, _MX]
    assert _lifecycle_errors(*calls) == [
        _after(0, 'mx', 1, 'rz', 2),
        _after(0, 'mx', 4, 'rz', 5),
    ]


def test_checks_the_lifecycle_of_a_call_with_an_invalid_argument() -> None:
    measure_out_of_range = (
        'call void @__quantum__qis__mz__body(%Qubit* null, %Result* '
        'inttoptr (i64 9 to %Result*))'
    )
    assert _lifecycle_errors(_PREPARE_X, measure_out_of_range, _RZ, _MX) == [
        'The argument 1 of __quantum__qis__mz__body uses a result id that is '
        'not less than the result count of the entry point (2).',
        _after(0, 'mz', 1, 'rz', 2),
    ]


def test_counts_every_call_in_the_position() -> None:
    calls = ['call void @__quantum__rt__initialize(i8* null)', _RZ, _MX]
    assert _lifecycle_errors(*calls) == [_at_start(0, 'rz', 1)]


def test_does_not_check_the_lifecycle_of_more_than_one_block() -> None:
    body = f"""
  {_RZ}
  {_MEASURE}
  br label %next

next:
  ret void
"""
    assert _errors(_qir(body), _LIFECYCLE_QIS) == [
        'The entry point must be a single block with no branch. This target '
        'does not support conditional operations or loops.',
        'The instruction BR is not supported on this target.',
    ]


@pytest.mark.parametrize(
    'pointer',
    [
        'undef',
        'poison',
        'bitcast (i8* @g to {type})',
        'inttoptr (i32 1 to {type})',
        'inttoptr (i64 ptrtoint (i8* @g to i64) to {type})',
    ],
)
@pytest.mark.parametrize(
    'qubit, result, label',
    [
        (
            '{pointer}',
            'null',
            'argument 0 of __quantum__qis__mz__body must '
            'be a constant qubit id',
        ),
        (
            'null',
            '{pointer}',
            'argument 1 of __quantum__qis__mz__body must '
            'be a constant result id',
        ),
    ],
    ids=['qubit', 'result'],
)
def test_refuses_a_pointer_constant_with_no_id(
    pointer: str, qubit: str, result: str, label: str
) -> None:
    qubit_text = qubit.format(pointer=pointer).format(type='%Qubit*')
    result_text = result.format(pointer=pointer).format(type='%Result*')
    body = f"""
  {_PREPARE}
  call void @__quantum__qis__mz__body(%Qubit* {qubit_text}, %Result* {result_text})
  ret void
"""
    assert _errors(_qir(body)) == [f'The {label}.']


def test_refuses_arguments_that_are_not_constants() -> None:
    body = f"""
  %b = icmp eq i64 1, 2
  call void @__quantum__qis__prepare_z__body(i1 %b, %Qubit* null)
  %d = fadd double 1.0, 2.0
  call void @__quantum__qis__rz__body(double %d, %Qubit* null)
  {_MEASURE}
  ret void
"""
    assert _errors(_qir(body)) == [
        'The instruction ICMP is not supported on this target.',
        'The argument 0 of __quantum__qis__prepare_z__body must be a constant '
        'i1.',
        'The instruction FADD is not supported on this target.',
        'The argument 0 of __quantum__qis__rz__body must be a constant '
        'double.',
    ]


def test_refuses_a_float_where_a_double_is_expected() -> None:
    body = f"""
  {_PREPARE}
  call void @__quantum__qis__rz__body(float 1.0, %Qubit* null)
  {_MEASURE}
  ret void
"""
    declarations = _DECLARATIONS.replace(
        '@__quantum__qis__rz__body(double, %Qubit*)',
        '@__quantum__qis__rz__body(float, %Qubit*)',
    )
    assert _errors(_qir(body, declarations=declarations)) == [
        'The argument 0 of __quantum__qis__rz__body must be a constant double.'
    ]


def test_refuses_a_delay_that_is_not_whole_nanoseconds() -> None:
    body = f"""
  call void @__quantum__qis__delay__body(double 1.5, %Qubit* null)
  {_PREPARE}
  {_MEASURE}
  ret void
"""
    declarations = _DECLARATIONS.replace(
        '@__quantum__qis__delay__body(i64, %Qubit*)',
        '@__quantum__qis__delay__body(double, %Qubit*)',
    )
    assert _errors(_qir(body, declarations=declarations)) == [
        'The argument 0 of __quantum__qis__delay__body must be a constant i64.'
    ]


@pytest.mark.parametrize('duration', ['-1', '-9223372036854775808'])
def test_refuses_a_negative_delay(duration: str) -> None:
    body = f"""
  call void @__quantum__qis__delay__body(i64 {duration}, %Qubit* null)
  {_PREPARE}
  {_MEASURE}
  ret void
"""
    assert _errors(_qir(body)) == [
        'The argument 0 of __quantum__qis__delay__body must not be negative.'
    ]


def test_refuses_a_wrong_argument_count() -> None:
    body = f"""
  call void @__quantum__qis__delay__body(%Qubit* null)
  {_PREPARE}
  {_MEASURE}
  ret void
"""
    declarations = _DECLARATIONS.replace(
        '@__quantum__qis__delay__body(i64, %Qubit*)',
        '@__quantum__qis__delay__body(%Qubit*)',
    )
    assert _errors(_qir(body, declarations=declarations)) == [
        'The operation __quantum__qis__delay__body takes 2 arguments, not 1.'
    ]


def test_refuses_a_branch() -> None:
    body = f"""
  {_MEASURE}
  %0 = call i1 @__quantum__qis__read_result__body(%Result* null)
  br i1 %0, label %then, label %continue

then:
  call void @__quantum__qis__delay__body(i64 1000, %Qubit* null)
  br label %continue

continue:
  ret void
"""
    assert _errors(_qir(body)) == [
        'The entry point must be a single block with no branch. This target '
        'does not support conditional operations or loops.',
        'The operation __quantum__qis__read_result__body is not allowed on '
        'this target.',
        'The instruction BR is not supported on this target.',
    ]


_READ_RESULT = '__quantum__qis__read_result__body:i1 (%Result*)'
_BRANCHING_QIS = [*_ALLOWED_QIS, _READ_RESULT]
_RZ_Q1 = f'call void @__quantum__qis__rz__body(double 1.0, {_Q1})'
_CONSTANT_CONDITION = (
    'Branching condition "i1 true" in block "entry" is not supported: it '
    'must be a read_result call just before the branch'
)


def test_a_free_qubit_needs_no_preparation() -> None:
    body = f"""
  {_RZ}
  {_MEASURE}
  ret void
"""
    assert _errors(_qir(body), qubit_lifecycle=QubitLifecycle.FREE) == []


def test_a_free_qubit_stays_usable_after_a_measurement() -> None:
    body = f"""
  {_PREPARE}
  {_MEASURE}
  {_RZ}
  {_MEASURE}
  ret void
"""
    assert _errors(_qir(body), qubit_lifecycle=QubitLifecycle.FREE) == []


def test_the_value_of_a_lifecycle_selects_it() -> None:
    body = f"""
  {_RZ}
  {_MEASURE}
  ret void
"""
    value: Any = 'STRICT'
    assert _errors(_qir(body), qubit_lifecycle=value) == [
        _at_start(0, 'rz', 0)
    ]


def test_an_unknown_lifecycle_is_refused() -> None:
    value: Any = 'LAX'
    with pytest.raises(ValueError, match='LAX'):
        _errors(_qir('  ret void\n'), qubit_lifecycle=value)


def test_a_target_that_allows_read_result_accepts_a_branch() -> None:
    body = f"""
  {_PREPARE}
  {_PREPARE_Q1}
  {_MEASURE}
  %0 = call i1 @__quantum__qis__read_result__body(%Result* null)
  br i1 %0, label %then, label %else

then:
  {_RZ_Q1}
  br label %continue

else:
  br label %continue

continue:
  {_MEASURE_Q1}
  ret void
"""
    assert _errors(_qir(body), _BRANCHING_QIS) == []


def test_a_target_that_allows_read_result_refuses_a_loop() -> None:
    body = f"""
  {_PREPARE}
  br label %loop

loop:
  {_MEASURE}
  %0 = call i1 @__quantum__qis__read_result__body(%Result* null)
  br i1 %0, label %loop, label %done

done:
  ret void
"""
    assert _errors(_qir(body), _BRANCHING_QIS) == [
        'Loops are not supported: block "loop" goes back to block "loop"'
    ]


def test_a_target_that_allows_read_result_refuses_a_constant_condition() -> (
    None
):
    body = f"""
  {_PREPARE}
  {_MEASURE}
  br i1 true, label %then, label %continue

then:
  {_RZ}
  br label %continue

continue:
  ret void
"""
    assert _errors(_qir(body), _BRANCHING_QIS) == [_CONSTANT_CONDITION]


def test_a_branch_next_to_another_problem_gives_only_that_problem() -> None:
    body = f"""
  {_PREPARE}
  {_MEASURE}
  call void @external()
  %0 = call i1 @__quantum__qis__read_result__body(%Result* null)
  br i1 %0, label %then, label %continue

then:
  {_RZ}
  br label %continue

continue:
  ret void
"""
    declarations = f'{_DECLARATIONS}\ndeclare void @external()'
    assert _errors(_qir(body, declarations=declarations), _BRANCHING_QIS) == [
        'The call to external is not supported on this target.'
    ]


def test_refuses_a_function_that_is_not_inlined() -> None:
    body = """
  call void @layer()
  ret void
"""
    layer = f"""
define void @layer() {{
entry:
  {_MEASURE}
  ret void
}}
"""
    assert _errors(_qir(body, functions=layer)) == [
        'The function layer must be inlined in the entry point.',
        'The call to layer is not supported on this target.',
        'Input program must contain a measurement.',
    ]


def test_refuses_a_second_entry_point() -> None:
    body = f"""
  {_PREPARE}
  {_MEASURE}
  ret void
"""
    second = f"""
define void @second() #0 {{
entry:
  {_MEASURE}
  ret void
}}
"""
    assert _errors(_qir(body, functions=second)) == [
        'The input QIR must contain only one entry point.'
    ]


@pytest.mark.parametrize(
    'attributes, error',
    [
        (
            '"required_num_results"="1"',
            'The entry point must declare required_num_qubits.',
        ),
        (
            '"required_num_qubits"="1"',
            'The entry point must declare required_num_results.',
        ),
    ],
)
def test_refuses_a_missing_count(attributes: str, error: str) -> None:
    body = f"""
  {_PREPARE}
  {_MEASURE}
  ret void
"""
    assert _errors(_qir(body, attributes=attributes)) == [error]


def test_refuses_a_program_without_entry_point() -> None:
    qir = _qir(_VALID_BODY).replace('"entry_point" ', '')
    assert _errors(qir) == [
        'The input QIR must contain a function labeled as entry point.'
    ]


_WIRING = frozenset({(0, 1)})


def _pointer(kind: str, index: int) -> str:
    if index == 0:
        return f'%{kind}* null'
    return f'%{kind}* inttoptr (i64 {index} to %{kind}*)'


def _wiring_qir(
    *cnots: tuple[int, int], num_qubits: int = 2, before: tuple[str, ...] = ()
) -> str:
    qubits = range(num_qubits)
    body = [
        '  call void @__quantum__qis__prepare_z__body'
        f'(i1 false, {_pointer("Qubit", qubit)})'
        for qubit in qubits
    ]
    body += [f'  {call}' for call in before]
    body += [
        '  call void @__quantum__qis__cnot__body'
        f'({_pointer("Qubit", control)}, {_pointer("Qubit", target)})'
        for control, target in cnots
    ]
    body += [
        '  call void @__quantum__qis__mz__body'
        f'({_pointer("Qubit", qubit)}, {_pointer("Result", qubit)})'
        for qubit in qubits
    ]
    counts = (
        f'"required_num_qubits"="{num_qubits}" '
        f'"required_num_results"="{num_qubits}"'
    )
    return _qir('\n'.join([*body, '  ret void']), attributes=counts)


def _errors_with_wiring(
    *cnots: tuple[int, int], num_qubits: int = 2
) -> list[str]:
    return _errors(
        _wiring_qir(*cnots, num_qubits=num_qubits), connectivity=_WIRING
    )


def _reversed(
    call: int, control: int, target: int, operation: str = 'cnot'
) -> str:
    return (
        f'{_qis(operation, call)} uses the pair [{control}, {target}], which '
        'this target does not wire in this direction. The native direction '
        f'is [{target}, {control}].'
    )


def test_a_native_pair_passes() -> None:
    assert _errors_with_wiring((0, 1)) == []


def test_a_reversed_pair_gives_the_native_direction() -> None:
    assert _errors_with_wiring((1, 0)) == [_reversed(2, 1, 0)]


def _not_wired(call: int, control: int, target: int) -> str:
    return (
        f'{_qis("cnot", call)} uses the pair [{control}, {target}], which '
        'this target does not wire.'
    )


def test_a_pair_that_is_not_wired_is_named() -> None:
    assert _errors_with_wiring((0, 2), num_qubits=3) == [_not_wired(3, 0, 2)]


def test_a_cnot_on_one_qubit_is_not_wired() -> None:
    assert _errors_with_wiring((1, 1)) == [_not_wired(2, 1, 1)]


def test_every_problem_is_listed_with_the_wiring() -> None:
    cnots = [(1, 0), (0, 2), (1, 0), (2, 3), (3, 3)]
    h = 'call void @__quantum__qis__h__body(%Qubit* null)'

    qir = _wiring_qir(*cnots, num_qubits=4, before=(h, _MEASURE))

    assert _errors(qir, connectivity=_WIRING) == [
        'The operation __quantum__qis__h__body is not allowed on this target.',
        _after(0, 'mz', 5, 'cnot', 6),
        _reversed(6, 1, 0),
        _not_wired(7, 0, 2),
        _reversed(8, 1, 0),
        _not_wired(9, 2, 3),
        _not_wired(10, 3, 3),
    ]


def test_a_qubit_out_of_range_gives_the_range_error_only() -> None:
    assert _errors_with_wiring((0, 2), num_qubits=2) == [
        'The argument 1 of __quantum__qis__cnot__body uses a qubit id that '
        'is not less than the qubit count of the entry point (2).'
    ]


def test_the_wiring_reads_opaque_pointers() -> None:
    opaque = str(parsing.load_qir(_wiring_qir((1, 0))))
    assert '%Qubit*' not in opaque
    assert _errors(opaque, connectivity=_WIRING) == [_reversed(2, 1, 0)]


def test_the_wiring_checks_each_operation_on_two_qubits_only() -> None:
    allowed_qis = [
        *_ALLOWED_QIS,
        '__quantum__qis__cz__body:void (%Qubit*, %Qubit*)',
        '__quantum__qis__ccx__body:void (%Qubit*, %Qubit*, %Qubit*)',
    ]
    q5 = _pointer('Qubit', 5)
    body = '\n'.join(
        f'  {call}'
        for call in [
            _PREPARE,
            _PREPARE_Q1,
            f'call void @__quantum__qis__cz__body({_Q1}, %Qubit* null)',
            f'call void @__quantum__qis__ccx__body({_Q1}, %Qubit* null, {q5})',
            _MEASURE,
            'ret void',
        ]
    )

    assert _errors(_qir(body), allowed_qis, connectivity=_WIRING) == [
        'The argument 2 of __quantum__qis__ccx__body uses a qubit id that '
        'is not less than the qubit count of the entry point (2).',
        _reversed(2, 1, 0, operation='cz'),
    ]


def test_a_target_with_no_connectivity_accepts_any_pair() -> None:
    qir = _wiring_qir((1, 0), (0, 2), (1, 1), num_qubits=3)

    assert _errors(qir) == []
