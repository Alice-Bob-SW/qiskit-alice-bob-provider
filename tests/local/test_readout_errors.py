import warnings
from typing import Iterator, List, Tuple

import pytest
from qiskit import QuantumCircuit, transpile

from qiskit_alice_bob_provider import AliceBobLocalProvider
from qiskit_alice_bob_provider.local.backend import ProcessorSimulator
from qiskit_alice_bob_provider.local.readout_errors import (
    build_readout_error_passes,
)
from qiskit_alice_bob_provider.processor.description import (
    AppliedInstruction,
    InstructionProperties,
    ProcessorDescription,
)

from .processor_fixture import (
    AllToAllProcessorWithQubitInstruction,
    AllToAllReadoutErrorProcessor,
    ConflictingReadoutErrorsProcessor,
    QubitProcessorWithAllToAllInstruction,
    ReadoutErrorProcessor,
)


def test_one_readout_error() -> None:
    backend = ProcessorSimulator(processor=ReadoutErrorProcessor())

    circ = QuantumCircuit(2, 2)
    circ.initialize('++')
    circ.measure_x(0, 0)
    circ.measure_x(1, 1)
    counts = backend.run(circ, shots=1).result().get_counts()
    assert counts.keys() == {'01'}

    circ = QuantumCircuit(2, 2)
    circ.initialize('--')
    circ.measure_x(0, 0)
    circ.measure_x(1, 1)
    counts = backend.run(circ, shots=1).result().get_counts()
    assert counts.keys() == {'01'}


def test_all_to_all_one_readout_error() -> None:
    with pytest.warns(UserWarning):
        backend = ProcessorSimulator(processor=AllToAllReadoutErrorProcessor())

    circ = QuantumCircuit(2, 2)
    circ.initialize('++')
    circ.measure_x(0, 0)
    circ.measure_x(1, 1)
    counts = backend.run(circ, shots=1).result().get_counts()
    assert counts.keys() == {'11'}

    circ = QuantumCircuit(2, 2)
    circ.initialize('--')
    circ.measure_x(0, 0)
    circ.measure_x(1, 1)
    counts = backend.run(circ, shots=1).result().get_counts()
    assert counts.keys() == {'11'}


def test_mx_and_mz_of_one_qubit_have_their_own_readout_error() -> None:
    with warnings.catch_warnings():
        warnings.simplefilter('error')
        backend = ProcessorSimulator(
            processor=ConflictingReadoutErrorsProcessor()
        )

    circ = QuantumCircuit(1, 4)
    circ.initialize('+')
    circ.measure_x(0, 0)
    circ.initialize('-')
    circ.measure_x(0, 1)
    circ.initialize('0')
    circ.measure(0, 2)
    circ.initialize('1')
    circ.measure(0, 3)
    counts = backend.run(circ, shots=10).result().get_counts()
    assert counts.keys() == {'0011'}


def _measure_with_each_error(circ: QuantumCircuit, mx: int, mz: int) -> None:
    """With the readout errors, `mx` reads 1 and `mz` reads 0. Without them,
    `mx` reads 0 and `mz` reads 1."""
    circ.initialize('+', 0)
    circ.measure_x(0, mx)
    circ.initialize('1', 0)
    circ.measure(0, mz)


def _counts(circ: QuantumCircuit) -> set:
    backend = ProcessorSimulator(processor=ConflictingReadoutErrorsProcessor())
    return set(backend.run(circ, shots=10).result().get_counts())


def test_readout_error_inside_a_control_flow_block() -> None:
    circ = QuantumCircuit(1, 3)
    circ.initialize('+')
    circ.measure_x(0, 0)
    with circ.if_test((circ.clbits[0], 1)):
        _measure_with_each_error(circ, mx=1, mz=2)
    assert _counts(circ) == {'011'}


def test_readout_error_inside_an_else_block() -> None:
    circ = QuantumCircuit(1, 3)
    circ.initialize('+')
    circ.measure_x(0, 0)
    with circ.if_test((circ.clbits[0], 0)) as else_:
        circ.initialize('0', 0)
    with else_:
        _measure_with_each_error(circ, mx=1, mz=2)
    assert _counts(circ) == {'011'}


def test_readout_error_inside_a_nested_control_flow_block() -> None:
    circ = QuantumCircuit(1, 4)
    circ.initialize('+')
    circ.measure_x(0, 0)
    with circ.if_test((circ.clbits[0], 1)):
        circ.initialize('+', 0)
        circ.measure_x(0, 1)
        with circ.if_test((circ.clbits[1], 1)):
            _measure_with_each_error(circ, mx=2, mz=3)
    assert _counts(circ) == {'0111'}


def test_a_while_loop_reads_the_bit_with_its_readout_error() -> None:
    circ = QuantumCircuit(2, 2)
    circ.initialize('+', 0)
    circ.measure_x(0, 0)
    with circ.while_loop((circ.clbits[0], 1)):
        circ.initialize('+', 0)
        circ.measure_x(0, 1)
        # The qubit 1 has no readout error, so the loop always stops.
        circ.measure(1, 0)
    assert _counts(circ) == {'10'}


def test_a_switch_reads_the_bit_with_its_readout_error() -> None:
    circ = QuantumCircuit(1, 2)
    circ.initialize('+')
    circ.measure_x(0, 0)
    with circ.switch(circ.clbits[0]) as case:
        with case(1):
            circ.initialize('+', 0)
            circ.measure_x(0, 1)
    assert _counts(circ) == {'11'}


def test_a_register_condition_reads_the_bits_with_their_readout_error() -> (
    None
):
    circ = QuantumCircuit(1, 2)
    circ.initialize('+')
    circ.measure_x(0, 0)
    with circ.if_test((circ.cregs[0], 1)):
        circ.initialize('+', 0)
        circ.measure_x(0, 1)
    assert _counts(circ) == {'11'}


class _TwoQubitReadoutProcessor(ProcessorDescription):
    clock_cycle = 1

    def all_instructions(self) -> Iterator[InstructionProperties]:
        for qubit in range(2):
            for name in ('p0', 'p1'):
                yield InstructionProperties(
                    name=name, params=[], qubits=(qubit,)
                )
            yield InstructionProperties(
                name='mz',
                params=[],
                qubits=(qubit,),
                readout_errors=[0.3, 0.1],
            )

    def apply_instruction(
        self, name: str, qubits: Tuple[int, ...], params: List[float]
    ) -> AppliedInstruction:
        return AppliedInstruction(
            duration=1e3, quantum_errors=None, readout_errors=None
        )


@pytest.mark.parametrize(
    'method', ['stabilizer', 'statevector', 'density_matrix']
)
def test_a_readout_error_has_the_probabilities_of_the_model(
    method: str,
) -> None:
    backend = ProcessorSimulator(processor=_TwoQubitReadoutProcessor())
    shots = 4000
    circ = QuantumCircuit(2, 2)
    circ.initialize('0', 0)
    circ.initialize('1', 1)
    circ.measure(0, 0)
    circ.measure(1, 1)
    job = backend.run(
        circ, shots=shots, memory=True, method=method, seed_simulator=1
    )
    memory = job.result().get_memory()
    read_1_for_0 = sum(shot[1] == '1' for shot in memory) / shots
    read_0_for_1 = sum(shot[0] == '0' for shot in memory) / shots
    assert read_1_for_0 == pytest.approx(0.3, abs=0.03)
    assert read_0_for_1 == pytest.approx(0.1, abs=0.03)
    assert memory[:100] != memory[100:200]


@pytest.mark.parametrize(
    'proc',
    [
        AllToAllProcessorWithQubitInstruction(),
        QubitProcessorWithAllToAllInstruction(),
    ],
)
def test_bad_instruction_with_processor_type(
    proc: ProcessorDescription,
) -> None:
    with pytest.raises(ValueError):
        build_readout_error_passes(proc)


def test_measure_x_destructive_runs_with_the_readout_error_of_measure_x() -> (
    None
):
    backend = ProcessorSimulator(processor=ReadoutErrorProcessor())
    circ = QuantumCircuit(2, 2)
    circ.initialize('++')
    circ.measure_x_destructive(0, 0)
    circ.measure_x_destructive(1, 1)
    counts = backend.run(circ, shots=1).result().get_counts()
    assert counts.keys() == {'01'}


def test_measure_x_destructive_runs_inside_a_control_flow_block() -> None:
    backend = ProcessorSimulator(processor=ReadoutErrorProcessor())
    circ = QuantumCircuit(2, 2)
    circ.initialize('++')
    circ.measure_x(0, 0)
    with circ.if_test((circ.clbits[0], 1)):
        circ.measure_x_destructive(1, 1)
    counts = backend.run(circ, shots=1).result().get_counts()
    assert counts.keys() == {'01'}


@pytest.mark.parametrize(
    ['state', 'wrong', 'rate'], [('+', '1', 0.02), ('-', '0', 0.06)]
)
def test_lescanne_2020_has_a_readout_error_on_the_x_measurement(
    state: str, wrong: str, rate: float
) -> None:
    backend = AliceBobLocalProvider().get_backend('EMU:1Q:LESCANNE_2020')
    shots = 20000
    circ = QuantumCircuit(1, 1)
    circ.initialize(state, 0)
    circ.measure_x(0, 0)
    job = backend.run(transpile(circ, backend), shots=shots, seed_simulator=1)
    counts = job.result().get_counts()
    assert counts.get(wrong, 0) / shots == pytest.approx(rate, abs=0.006)
