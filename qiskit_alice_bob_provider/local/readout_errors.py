##############################################################################
# Copyright 2023 Alice & Bob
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

import warnings
from typing import Dict, List, Optional, Set, Tuple

from qiskit.circuit import (
    ClassicalRegister,
    Clbit,
    ControlFlowOp,
    IfElseOp,
    Instruction,
    QuantumCircuit,
    Qubit,
    SwitchCaseOp,
    WhileLoopOp,
)
from qiskit.circuit.classical import expr
from qiskit.converters import circuit_to_dag, dag_to_circuit
from qiskit.dagcircuit import DAGCircuit
from qiskit.transpiler import TransformationPass

from ..processor.description import ProcessorDescription
from .proc_to_qiskit import processor_to_qiskit_instruction

# The key is the Qiskit name of a measurement and its qubits. The qubits are
# None if the measurement applies to all qubits. The value is the assignment
# probability matrix of the measurement.
_ReadoutErrors = Dict[Tuple[str, Optional[Tuple[int, ...]]], List[List[float]]]


def build_readout_error_passes(
    proc: ProcessorDescription,
) -> List[TransformationPass]:
    """Transpilation passes that insert the readout errors of a processor:
    the errors happening during a measurement of the qubit state.

    All other errors ("quantum errors") are inserted by other passes.
    See module `quantum_errors.py`.

    A readout error is the probability that the qubit is in state 0 and that
    the measurement device returns 1, or 1 -> 0, + ->- , - -> +, etc.

    Each measurement instruction has its own readout error. A qubit that can
    be measured in the z and x basis can have two readout errors.
    """

    if getattr(proc, 'noiseless', False):
        # By definition, a noiseless cat doesn't produce any noise,
        # therefore, we return no pass.
        return []

    errors: _ReadoutErrors = {}
    for instr in proc.all_instructions():
        if instr.readout_errors is None:
            continue
        if proc.all_to_all_connectivity and instr.qubits is not None:
            raise ValueError(
                'Instructions attached to specific qubits are not supported '
                'in an all-to-all processor. '
                f'Faulty instruction: {instr}'
            )
        if not proc.all_to_all_connectivity and instr.qubits is None:
            raise ValueError(
                'All-to-all instructions (i.e., not attached to specific '
                'qubits) are not supported in a physical processor. '
                f'Faulty instruction: {instr}'
            )
        key = (processor_to_qiskit_instruction(instr).name, instr.qubits)
        if key in errors:
            warnings.warn(
                UserWarning(
                    f'Instruction {instr.name} on qubit(s) {instr.qubits} '
                    'already has a readout error, cannot add another one. '
                    'The second readout error will be ignored.'
                )
            )
            continue
        p_1_given_0, p_0_given_1 = instr.readout_errors
        errors[key] = [
            [1 - p_1_given_0, p_1_given_0],
            [p_0_given_1, 1 - p_0_given_1],
        ]

    if not errors:
        return []
    return [_ReadoutErrorPass(errors)]


def _reading_the_errors(operation: ControlFlowOp) -> ControlFlowOp:
    """The same operation, with its condition written as an expression.

    Aer evaluates a condition given as a (bits, value) pair on a copy of the
    classical bits that a 'roerror' instruction does not change. It evaluates
    an expression on the bits that the instruction changes."""
    if isinstance(operation, IfElseOp) and isinstance(
        operation.condition, tuple
    ):
        return IfElseOp(
            expr.lift_legacy_condition(operation.condition),
            *operation.blocks,
            label=operation.label,
        )
    if isinstance(operation, WhileLoopOp) and isinstance(
        operation.condition, tuple
    ):
        return WhileLoopOp(
            expr.lift_legacy_condition(operation.condition),
            *operation.blocks,
            label=operation.label,
        )
    if isinstance(operation, SwitchCaseOp) and isinstance(
        operation.target, (Clbit, ClassicalRegister)
    ):
        return SwitchCaseOp(
            expr.lift(operation.target),
            operation.cases_specifier(),
            label=operation.label,
        )
    return operation


class _ReadoutErrorPass(TransformationPass):
    """A transpilation pass that inserts a readout error after each
    measurement that has one, also inside control-flow blocks.

    The readout error is an Aer 'roerror' instruction. Aer reads the qubits
    of this instruction as the indices of the classical bits to change. So
    the instruction acts on the qubit that has the index of the classical bit
    of the measurement. If the circuit has no qubit with this index, the pass
    adds idle qubits. The instruction also holds the classical bit, so that
    it stays after the measurement."""

    def __init__(self, errors: _ReadoutErrors):
        super().__init__()
        self._errors = errors

    def run(self, dag: DAGCircuit) -> DAGCircuit:
        circuit = dag_to_circuit(dag)
        qubits = list(range(circuit.num_qubits))
        clbits = list(range(circuit.num_clbits))
        qubits += sorted(self._targets(circuit, qubits, clbits) - set(qubits))
        return circuit_to_dag(self._with_errors(circuit, qubits, clbits))

    def _error(
        self, name: str, qubits: List[int]
    ) -> Optional[List[List[float]]]:
        return self._errors.get(
            (name, tuple(qubits)), self._errors.get((name, None))
        )

    def _targets(
        self, circuit: QuantumCircuit, qubits: List[int], clbits: List[int]
    ) -> Set[int]:
        """The indices, in the outermost circuit, of the classical bits that
        get a readout error. `qubits` and `clbits` give the index in the
        outermost circuit of each bit of `circuit`."""
        targets: Set[int] = set()
        for instruction in circuit.data:
            inner_qubits = [
                qubits[circuit.find_bit(q).index] for q in instruction.qubits
            ]
            inner_clbits = [
                clbits[circuit.find_bit(c).index] for c in instruction.clbits
            ]
            operation = instruction.operation
            if isinstance(operation, ControlFlowOp):
                for block in operation.blocks:
                    targets |= self._targets(block, inner_qubits, inner_clbits)
            elif self._error(operation.name, inner_qubits) is not None:
                targets |= set(inner_clbits)
        return targets

    def _with_errors(
        self, circuit: QuantumCircuit, qubits: List[int], clbits: List[int]
    ) -> QuantumCircuit:
        """A copy of `circuit` with the readout errors. `qubits` gives the
        index in the outermost circuit of each qubit of the copy. The copy
        gets one new qubit for each index after those of `circuit`."""
        new = circuit.copy_empty_like()
        new.add_bits([Qubit() for _ in qubits[circuit.num_qubits :]])
        for instruction in circuit.data:
            operation = instruction.operation
            qargs = list(instruction.qubits)
            inner_qubits = [qubits[new.find_bit(q).index] for q in qargs]
            inner_clbits = [
                clbits[new.find_bit(c).index] for c in instruction.clbits
            ]
            if isinstance(operation, ControlFlowOp):
                missing = sorted(
                    set().union(
                        *(
                            self._targets(block, inner_qubits, inner_clbits)
                            for block in operation.blocks
                        )
                    )
                    - set(inner_qubits)
                )
                qargs += [new.qubits[qubits.index(index)] for index in missing]
                operation = _reading_the_errors(
                    operation.replace_blocks(
                        [
                            self._with_errors(
                                block, inner_qubits + missing, inner_clbits
                            )
                            for block in operation.blocks
                        ]
                    )
                )
            new.append(operation, qargs, instruction.clbits, copy=False)
            error = self._error(operation.name, inner_qubits)
            if error is None:
                continue
            for clbit, index in zip(instruction.clbits, inner_clbits):
                new.append(
                    Instruction('roerror', 1, 1, error),
                    [new.qubits[qubits.index(index)]],
                    [clbit],
                )
        return new
