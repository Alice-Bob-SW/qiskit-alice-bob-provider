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

import math
import sys
from functools import lru_cache
from typing import FrozenSet, Iterator, List, Optional, Set, Tuple

from qiskit import QuantumCircuit
from qiskit.circuit import ControlFlowOp, Instruction, Operation, Qubit
from qiskit_aer import AerSimulator
from qiskit_aer.noise import QuantumError
from qiskit_aer.noise.errors.base_quantum_error import (
    QuantumChannelInstruction,
)

_QUANTUM_ERRORS = {'quantum_channel', 'kraus'}
_BYTES_IN_A_MB = 2**20
_BYTES_IN_A_MATRIX_ELEMENT = 16
_MEMORY_MARGIN = 2
# The stabilizer method simulates each shot alone. One shot on n qubits takes
# about the time that the density matrix method needs for 8 x n elements of
# the matrix. This value is a measurement.
_MATRIX_ELEMENTS_PER_QUBIT_OF_A_STABILIZER_SHOT = 8


def simulation_method(
    circuit: QuantumCircuit, shots: int, max_memory_mb: int
) -> str:
    """Return the simulation method of Aer for a circuit that is ready for
    Aer.

    Only the instructions that Aer simulates count. Aer removes each
    instruction that changes no measurement, but it keeps each quantum
    channel.

    A circuit gets the density matrix method if these conditions are true:

    - The circuit has a quantum error.
    - Aer can sample the measurements from one density matrix.
    - The run has more shots than 2^n, where n is the number of qubits that
      Aer simulates. Below, the statevector method is faster.
    - The density matrix needs half of max_memory_mb or less.
    - The density matrix method has the instructions of the circuit.
    - For a Clifford circuit: the run has more shots than 4^n / (8 n).
      Below, the stabilizer method is faster.

    If not, a Clifford circuit gets the stabilizer method, and another
    circuit gets the statevector method.

    A circuit with control flow gets the stabilizer method if each of its
    instructions is Clifford. If not, the result is 'automatic'.

    The result is also 'automatic' if the circuit has a parameter or a save
    or set instruction of Aer, or if the statevector method does not have an
    instruction of the circuit.

    The automatic choice of Aer does not look at the memory."""
    if any(
        _has_a_parameter(operation)
        or operation.name.startswith(('save_', 'set_'))
        for operation in _operations(circuit)
    ):
        return 'automatic'
    if any(
        isinstance(instruction.operation, ControlFlowOp)
        for instruction in circuit.data
    ):
        if _is_clifford(list(_operations(circuit))):
            return 'stabilizer'
        return 'automatic'
    operations, sampled_qubits = _simulated(circuit)
    names = {operation.name for operation in operations}
    is_clifford = _is_clifford(operations)
    method = 'stabilizer' if is_clifford else 'statevector'
    if (
        names & _QUANTUM_ERRORS
        and sampled_qubits is not None
        and shots > 2**sampled_qubits
        and _MEMORY_MARGIN * _BYTES_IN_A_MATRIX_ELEMENT * 4**sampled_qubits
        <= max_memory_mb * _BYTES_IN_A_MB
        and names <= _instructions_of('density_matrix')
        and (
            not is_clifford
            or shots
            * _MATRIX_ELEMENTS_PER_QUBIT_OF_A_STABILIZER_SHOT
            * sampled_qubits
            > 4**sampled_qubits
        )
    ):
        method = 'density_matrix'
    return method if names <= _instructions_of(method) else 'automatic'


def _operations(circuit: QuantumCircuit) -> Iterator[Operation]:
    for instruction in circuit.data:
        yield from _with_its_content(instruction.operation)


def _with_its_content(operation: Operation) -> Iterator[Operation]:
    """Yield an operation, then the operations of its blocks or of its
    quantum error. Yield nothing for a barrier: Aer ignores it.

    Only a QuantumError has operations. The other quantum errors of Aer are
    Pauli errors."""
    if operation.name == 'barrier':
        return
    yield operation
    if isinstance(operation, ControlFlowOp):
        for block in operation.blocks:
            yield from _operations(block)
    elif isinstance(operation, QuantumChannelInstruction) and isinstance(
        operation._quantum_error, QuantumError
    ):
        for term in operation._quantum_error.circuits:
            yield from _operations(term)


@lru_cache(maxsize=None)
def _instructions_of(method: str) -> FrozenSet[str]:
    return frozenset(AerSimulator(method=method).target.operation_names)


def _is_clifford(operations: List[Operation]) -> bool:
    return all(
        operation.name in _instructions_of('stabilizer')
        for operation in operations
    ) and all(
        _is_a_quarter_turn(float(operation.params[0]))
        for operation in operations
        if operation.name == 'rz'
    )


def _has_a_parameter(operation: Operation) -> bool:
    return isinstance(operation, Instruction) and operation.is_parameterized()


def _is_a_quarter_turn(angle: float) -> bool:
    # The stabilizer method of Aer refuses an rz that is not at a multiple of
    # a quarter turn. This is the test of Aer, with its tolerance.
    turns = angle * 2.0 / math.pi
    if not math.isfinite(turns):
        return False
    difference = abs(turns - round(turns))
    return difference <= sys.float_info.epsilon * max(
        1.0, abs(turns), abs(round(turns))
    )


def _simulated(
    circuit: QuantumCircuit,
) -> Tuple[List[Operation], Optional[int]]:
    """Return the operations that Aer simulates, for a circuit with no
    control flow. Also return the number of qubits that Aer simulates, if
    Aer can sample the shots from one simulation. If not, this number is
    None.

    Aer removes each instruction that changes no measurement, but it keeps
    each quantum channel in its noise model. It can then sample the shots if
    no qubit has an instruction after its measurement."""
    operations: List[Operation] = []
    # The qubits where an instruction changes a later measurement.
    cone: Set[Qubit] = set()
    can_sample = True
    for instruction in reversed(circuit.data):
        operation = instruction.operation
        if operation.name == 'barrier':
            continue
        changes_a_measurement = bool(cone.intersection(instruction.qubits))
        if operation.name == 'measure':
            can_sample = can_sample and not changes_a_measurement
        elif not changes_a_measurement:
            if operation.name == 'quantum_channel':
                operations.extend(_with_its_content(operation))
            continue
        cone.update(instruction.qubits)
        operations.extend(_with_its_content(operation))
    return operations, len(cone) if can_sample else None
