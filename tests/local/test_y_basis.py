from typing import Dict, Iterator, List, Optional, Tuple

import pytest
from qiskit import QuantumCircuit, transpile

from qiskit_alice_bob_provider.local.backend import ProcessorSimulator
from qiskit_alice_bob_provider.processor.description import (
    AppliedInstruction,
    InstructionProperties,
    ProcessorDescription,
)
from qiskit_alice_bob_provider.processor.utils import pauli_errors_to_chi


class _YBasisProcessor(ProcessorDescription):
    clock_cycle = 1

    def __init__(
        self,
        errors: Optional[Dict[str, Dict[str, float]]] = None,
        readout_errors: Optional[Dict[str, List[float]]] = None,
    ):
        self._errors = errors or {}
        self._readout_errors = readout_errors or {}

    def all_instructions(self) -> Iterator[InstructionProperties]:
        for name in ('p0', 'pr', 'pl', 'mz', 'my'):
            yield InstructionProperties(
                name=name,
                params=[],
                qubits=(0,),
                readout_errors=self._readout_errors.get(name),
            )

    def apply_instruction(
        self, name: str, qubits: Tuple[int, ...], params: List[float]
    ) -> AppliedInstruction:
        errors = self._errors.get(name)
        return AppliedInstruction(
            duration=1e3,
            quantum_errors=pauli_errors_to_chi(errors) if errors else None,
            readout_errors=None,
        )


def _y_outcomes(processor: ProcessorDescription, state: str) -> set:
    backend = ProcessorSimulator(processor)
    circ = QuantumCircuit(1, 1)
    circ.initialize(state, 0)
    circ.measure_y(0, 0)
    transpiled = transpile(circ, backend)
    assert transpiled.count_ops() == {'initialize': 1, 'measure_y': 1}
    job = backend.run(transpiled, shots=10, method='stabilizer')
    return set(job.result().get_counts())


@pytest.mark.parametrize(['state', 'outcome'], [('r', '0'), ('l', '1')])
def test_a_y_measurement_reads_a_y_preparation(
    state: str, outcome: str
) -> None:
    assert _y_outcomes(_YBasisProcessor(), state) == {outcome}


def test_the_error_of_a_y_measurement_acts_before_the_measurement() -> None:
    processor = _YBasisProcessor(errors={'my': {'X': 1.0}})
    assert _y_outcomes(processor, 'r') == {'1'}


@pytest.mark.parametrize(
    ['noisy', 'state', 'outcome'],
    [('pr', 'r', '1'), ('pr', 'l', '1'), ('pl', 'r', '0'), ('pl', 'l', '0')],
)
def test_each_y_preparation_has_its_own_error(
    noisy: str, state: str, outcome: str
) -> None:
    processor = _YBasisProcessor(errors={noisy: {'Z': 1.0}})
    assert _y_outcomes(processor, state) == {outcome}


def test_a_y_measurement_has_its_own_readout_error() -> None:
    backend = ProcessorSimulator(
        _YBasisProcessor(readout_errors={'my': [1.0, 0.0]})
    )
    circ = QuantumCircuit(1, 2)
    circ.initialize('r', 0)
    circ.measure_y(0, 0)
    circ.initialize('0', 0)
    circ.measure(0, 1)
    counts = backend.run(circ, shots=10).result().get_counts()
    assert set(counts) == {'01'}
