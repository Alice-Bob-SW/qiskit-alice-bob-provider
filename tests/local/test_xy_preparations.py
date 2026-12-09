from typing import Iterator, List, Tuple

import pytest
from qiskit import QuantumCircuit, transpile

from qiskit_alice_bob_provider.local.backend import ProcessorSimulator
from qiskit_alice_bob_provider.processor.description import (
    AppliedInstruction,
    InstructionProperties,
    ProcessorDescription,
)

_PREPARATIONS = {'+': 'p+', '-': 'p-', 'r': 'pr', 'l': 'pl'}
_MEASUREMENTS = {
    '+': 'measure_x',
    '-': 'measure_x',
    'r': 'measure_y',
    'l': 'measure_y',
}
_OUTCOMES = {'+': '0', '-': '1', 'r': '0', 'l': '1'}


class _QGateProcessor(ProcessorDescription):
    clock_cycle = 1

    def __init__(self, preparations: Tuple[str, ...]):
        self._preparations = preparations

    def all_instructions(self) -> Iterator[InstructionProperties]:
        for name in ('sx', 'p0', 'p1', 'mz', 'mx', 'my', *self._preparations):
            yield InstructionProperties(name=name, params=[], qubits=(0,))
        yield InstructionProperties(name='rz', params=['angle'], qubits=(0,))
        yield InstructionProperties(
            name='delay', params=['duration'], qubits=(0,)
        )

    def apply_instruction(
        self, name: str, qubits: Tuple[int, ...], params: List[float]
    ) -> AppliedInstruction:
        return AppliedInstruction(
            duration=1e3, quantum_errors=None, readout_errors=None
        )


def _transpiled(
    preparations: Tuple[str, ...], state: str, level: int
) -> Tuple[ProcessorSimulator, QuantumCircuit]:
    backend = ProcessorSimulator(_QGateProcessor(preparations))
    circ = QuantumCircuit(1, 1)
    circ.initialize(state, 0)
    getattr(circ, _MEASUREMENTS[state])(0, 0)
    return backend, transpile(circ, backend, optimization_level=level)


@pytest.mark.parametrize('level', [0, 1, 2, 3])
@pytest.mark.parametrize('state', ['+', '-', 'r', 'l'])
def test_transpile_keeps_a_preparation_that_the_processor_has(
    state: str, level: int
) -> None:
    backend, transpiled = _transpiled(('p+', 'p-', 'pr', 'pl'), state, level)
    assert transpiled.count_ops() == {
        'initialize': 1,
        _MEASUREMENTS[state]: 1,
    }
    assert transpiled.data[0].operation.params == [state]
    counts = backend.run(transpiled, shots=10).result().get_counts()
    assert set(counts) == {_OUTCOMES[state]}


@pytest.mark.parametrize('level', [0, 1, 2, 3])
@pytest.mark.parametrize('state', ['+', '-', 'r', 'l'])
def test_transpile_lowers_a_preparation_that_the_processor_lacks(
    state: str, level: int
) -> None:
    others = tuple(
        name for name in _PREPARATIONS.values() if name[1] not in state
    )
    backend, transpiled = _transpiled(others, state, level)
    assert transpiled.count_ops()['sx'] == 1
    assert transpiled.data[0].operation.params[0] in {'0', '1'}
    counts = backend.run(transpiled, shots=10).result().get_counts()
    assert set(counts) == {_OUTCOMES[state]}
