import math
from typing import Callable, List

import pytest
from qiskit import QuantumCircuit, transpile
from qiskit.circuit import Instruction, Parameter
from qiskit.quantum_info import DensityMatrix, Kraus, Pauli, SuperOp
from qiskit_aer import AerSimulator
from qiskit_aer.library import (
    SaveDensityMatrix,
    SaveExpectationValue,
    SetDensityMatrix,
)
from qiskit_aer.noise import (
    NoiseModel,
    PauliError,
    amplitude_damping_error,
    pauli_error,
)

from qiskit_alice_bob_provider import AliceBobLocalProvider
from qiskit_alice_bob_provider.local import backend as backend_module
from qiskit_alice_bob_provider.local.backend import ProcessorSimulator
from qiskit_alice_bob_provider.local.simulation_method import (
    simulation_method,
)
from qiskit_alice_bob_provider.processor.physical_cat import (
    PhysicalCatProcessor,
)

_GIB_IN_MB = 1024


def _bit_flip(circuit: QuantumCircuit, qubit: int) -> None:
    circuit.append(
        pauli_error([('X', 0.1), ('I', 0.9)]).to_instruction(), [qubit]
    )


def _noisy_rotation(num_qubits: int, angle: float) -> QuantumCircuit:
    """A circuit as Aer gets it: one rz on a chain of CNOTs, one error, and
    the measurements at the end."""
    circuit = QuantumCircuit(num_qubits, num_qubits)
    circuit.h(0)
    circuit.rz(angle, 0)
    _bit_flip(circuit, 0)
    for qubit in range(num_qubits - 1):
        circuit.cx(qubit, qubit + 1)
    circuit.measure(range(num_qubits), range(num_qubits))
    return circuit


def _one_gate(gate: str) -> QuantumCircuit:
    circuit = QuantumCircuit(2, 2)
    getattr(circuit, gate)(0)
    circuit.cx(0, 1)
    circuit.measure([0, 1], [0, 1])
    return circuit


def _gate_in_a_branch(angle: float) -> QuantumCircuit:
    circuit = QuantumCircuit(2, 2)
    circuit.h(0)
    circuit.measure(0, 0)
    with circuit.if_test((circuit.clbits[0], 1)):
        circuit.rz(angle, 1)
    circuit.measure(1, 1)
    return circuit


def _barrier_and_a_branch() -> QuantumCircuit:
    circuit = _gate_in_a_branch(math.pi)
    circuit.barrier()
    return circuit


def _noisy_gate_in_a_branch() -> QuantumCircuit:
    circuit = _gate_in_a_branch(0.3)
    _bit_flip(circuit, 1)
    return circuit


def _branch_and_a_rotation_that_changes_no_measurement() -> QuantumCircuit:
    circuit = QuantumCircuit(3, 2)
    circuit.initialize('+', 0)
    circuit.initialize('+', 1)
    circuit.cx(0, 1)
    circuit.measure(0, 0)
    with circuit.if_test((circuit.clbits[0], 1)):
        circuit.x(1)
    circuit.measure(1, 1)
    circuit.rz(0.3, 2)
    return circuit


def _qubit_that_changes_a_measurement() -> QuantumCircuit:
    """Qubit 1 has no measurement, but its CNOT changes the measurement of
    qubit 0."""
    circuit = QuantumCircuit(2, 1)
    circuit.h(1)
    circuit.rz(0.3, 1)
    _bit_flip(circuit, 1)
    circuit.cx(1, 0)
    circuit.measure(0, 0)
    return circuit


def _gate_after_a_measurement() -> QuantumCircuit:
    circuit = QuantumCircuit(2, 2)
    circuit.rz(0.3, 0)
    _bit_flip(circuit, 0)
    circuit.measure(0, 0)
    circuit.cx(0, 1)
    circuit.measure(1, 1)
    return circuit


def _measurements_at_two_times() -> QuantumCircuit:
    """Qubit 0 has a gate after its measurement, but no measurement after
    this gate."""
    circuit = QuantumCircuit(2, 2)
    circuit.measure(0, 0)
    circuit.x(0)
    circuit.h(1)
    circuit.rz(0.3, 1)
    _bit_flip(circuit, 1)
    circuit.measure(1, 1)
    return circuit


def _wide_register_with_two_measured_qubits() -> QuantumCircuit:
    """The gates of the 12 other qubits change no measurement."""
    circuit = QuantumCircuit(14, 2)
    circuit.h(range(14))
    circuit.rz(0.3, 0)
    _bit_flip(circuit, 0)
    circuit.cx(0, 1)
    circuit.cx(2, 3)
    circuit.measure([0, 1], [0, 1])
    return circuit


def _barrier_before_the_measurements() -> QuantumCircuit:
    circuit = QuantumCircuit(13)
    circuit.h(0)
    _bit_flip(circuit, 0)
    for qubit in range(12):
        circuit.cx(qubit, qubit + 1)
    circuit.measure_all()
    return circuit


def _barrier_on_a_wide_register() -> QuantumCircuit:
    """The barrier is on the 12 qubits whose gates change no measurement."""
    circuit = QuantumCircuit(14, 2)
    circuit.h(range(14))
    circuit.rz(0.3, 0)
    _bit_flip(circuit, 0)
    circuit.cx(0, 1)
    circuit.barrier()
    circuit.measure([0, 1], [0, 1])
    return circuit


def _save_of_a_density_matrix() -> QuantumCircuit:
    circuit = QuantumCircuit(2)
    circuit.rz(0.3, 0)
    _bit_flip(circuit, 0)
    circuit.append(SaveDensityMatrix(2), [0, 1])
    return circuit


def _set_of_a_density_matrix() -> QuantumCircuit:
    circuit = QuantumCircuit(2, 2)
    circuit.append(SetDensityMatrix(DensityMatrix.from_label('00')), [0, 1])
    circuit.rz(0.3, 0)
    _bit_flip(circuit, 0)
    circuit.measure([0, 1], [0, 1])
    return circuit


def _save_in_a_branch() -> QuantumCircuit:
    circuit = QuantumCircuit(1, 1)
    circuit.h(0)
    circuit.measure(0, 0)
    with circuit.if_test((circuit.clbits[0], 1)):
        circuit.append(SaveExpectationValue(Pauli('Z')), [0])
    return circuit


def _rotation_by_the_parameter_of_a_loop() -> QuantumCircuit:
    circuit = QuantumCircuit(1, 1)
    angle = Parameter('angle')
    with circuit.for_loop(range(3), angle):
        circuit.rz(angle, 0)
    circuit.measure(0, 0)
    return circuit


def _gate_on_a_qubit_with_no_measurement() -> QuantumCircuit:
    """The CNOT adds qubit 1 to the qubits that Aer simulates."""
    circuit = QuantumCircuit(2, 1)
    circuit.h(0)
    circuit.rz(0.3, 0)
    _bit_flip(circuit, 0)
    circuit.cx(0, 1)
    circuit.measure(0, 0)
    return circuit


def _superoperator() -> QuantumCircuit:
    """Only the density matrix method has the superoperator."""
    circuit = QuantumCircuit(1, 1)
    superoperator = SuperOp(amplitude_damping_error(0.2)).data
    circuit.append(Instruction('superop', 1, 0, [superoperator]), [0])
    circuit.measure(0, 0)
    return circuit


def _noisy_ccz() -> QuantumCircuit:
    """The density matrix method does not have the CCZ gate."""
    circuit = QuantumCircuit(3, 3)
    circuit.h(0)
    circuit.ccz(0, 1, 2)
    _bit_flip(circuit, 0)
    circuit.measure(range(3), range(3))
    return circuit


def _clifford_gates_with(error, qubit: int = 0) -> QuantumCircuit:
    """Qubit 2 changes no measurement."""
    circuit = QuantumCircuit(3, 2)
    circuit.h(0)
    circuit.append(error, [qubit])
    circuit.cx(0, 1)
    circuit.measure([0, 1], [0, 1])
    return circuit


def _parameterized_rotation() -> QuantumCircuit:
    circuit = QuantumCircuit(2, 2)
    circuit.rz(Parameter('angle'), 0)
    circuit.cx(0, 1)
    circuit.measure([0, 1], [0, 1])
    return circuit


def _rotation_that_changes_no_measurement() -> QuantumCircuit:
    circuit = QuantumCircuit(3, 2)
    circuit.h(0)
    _bit_flip(circuit, 0)
    circuit.cx(0, 1)
    circuit.rz(0.3, 2)
    circuit.measure([0, 1], [0, 1])
    return circuit


def _error_that_changes_no_measurement() -> QuantumCircuit:
    circuit = QuantumCircuit(3, 2)
    circuit.h(0)
    circuit.rz(0.3, 0)
    circuit.cx(0, 1)
    _bit_flip(circuit, 2)
    circuit.measure([0, 1], [0, 1])
    return circuit


@pytest.mark.parametrize(
    'circuit, shots, max_memory_mb, expected',
    [
        pytest.param(
            _noisy_rotation(13, math.pi / 2),
            100_000,
            8 * _GIB_IN_MB,
            'stabilizer',
            id='a quarter turn is Clifford',
        ),
        pytest.param(
            _noisy_rotation(13, -7 * math.pi / 2),
            100_000,
            8 * _GIB_IN_MB,
            'stabilizer',
            id='a multiple of a quarter turn is Clifford',
        ),
        pytest.param(
            _noisy_rotation(13, math.nextafter(math.pi, 0)),
            100_000,
            8 * _GIB_IN_MB,
            'stabilizer',
            id='the float next to a quarter turn is Clifford',
        ),
        pytest.param(
            _noisy_rotation(13, math.nextafter(-40 * math.pi, 0)),
            100_000,
            8 * _GIB_IN_MB,
            'stabilizer',
            id='the float next to a large multiple of a quarter turn',
        ),
        pytest.param(
            _noisy_rotation(12, math.inf),
            100_000,
            8 * _GIB_IN_MB,
            'density_matrix',
            id='an angle that is not finite is not Clifford',
        ),
        pytest.param(
            _noisy_rotation(12, math.pi / 2 + 1e-15),
            100_000,
            8 * _GIB_IN_MB,
            'density_matrix',
            id='an angle near a quarter turn is not Clifford',
        ),
        pytest.param(
            _one_gate('s'), 1024, _GIB_IN_MB, 'stabilizer', id='s is Clifford'
        ),
        pytest.param(
            _one_gate('t'),
            1024,
            _GIB_IN_MB,
            'statevector',
            id='t is not Clifford',
        ),
        pytest.param(
            _barrier_before_the_measurements(),
            100_000,
            8 * _GIB_IN_MB,
            'stabilizer',
            id='a barrier in a Clifford circuit',
        ),
        pytest.param(
            _clifford_gates_with(
                amplitude_damping_error(0.2).to_instruction()
            ),
            4,
            _GIB_IN_MB,
            'statevector',
            id='a quantum error that is not Clifford',
        ),
        pytest.param(
            _clifford_gates_with(
                Kraus(amplitude_damping_error(0.2)).to_instruction()
            ),
            1024,
            _GIB_IN_MB,
            'density_matrix',
            id='a Kraus error',
        ),
        pytest.param(
            _clifford_gates_with(
                PauliError(['X', 'I'], [0.1, 0.9]).to_instruction()
            ),
            4,
            _GIB_IN_MB,
            'stabilizer',
            id='a Pauli error with no circuits',
        ),
    ],
)
def test_a_circuit_is_clifford_if_the_stabilizer_method_of_aer_has_it(
    circuit: QuantumCircuit, shots: int, max_memory_mb: int, expected: str
) -> None:
    assert simulation_method(circuit, shots, max_memory_mb) == expected


@pytest.mark.parametrize(
    'circuit, shots, max_memory_mb, expected',
    [
        pytest.param(
            _noisy_rotation(10, math.pi / 2),
            4**10 // (8 * 10) + 1,
            _GIB_IN_MB,
            'density_matrix',
            id='a Clifford circuit with more shots than 4^n / (8 n)',
        ),
        pytest.param(
            _noisy_rotation(10, math.pi / 2),
            4**10 // (8 * 10),
            _GIB_IN_MB,
            'stabilizer',
            id='a Clifford circuit with less shots than 4^n / (8 n)',
        ),
        pytest.param(
            _noisy_rotation(8, math.pi / 2),
            4**8 // (8 * 8),
            _GIB_IN_MB,
            'stabilizer',
            id='a Clifford circuit with 4^n / (8 n) shots',
        ),
    ],
)
def test_a_clifford_circuit_has_a_higher_shot_limit_for_the_density_matrix(
    circuit: QuantumCircuit, shots: int, max_memory_mb: int, expected: str
) -> None:
    assert simulation_method(circuit, shots, max_memory_mb) == expected


@pytest.mark.parametrize(
    'circuit, shots, max_memory_mb, expected',
    [
        pytest.param(
            _noisy_rotation(12, 0.3),
            2**12 + 1,
            8 * _GIB_IN_MB,
            'density_matrix',
            id='more shots than 2^n',
        ),
        pytest.param(
            _noisy_rotation(12, 0.3),
            2**12,
            8 * _GIB_IN_MB,
            'statevector',
            id='as many shots as 2^n',
        ),
    ],
)
def test_the_density_matrix_method_needs_more_shots_than_2_power_n(
    circuit: QuantumCircuit, shots: int, max_memory_mb: int, expected: str
) -> None:
    assert simulation_method(circuit, shots, max_memory_mb) == expected


@pytest.mark.parametrize(
    'circuit, shots, max_memory_mb, expected',
    [
        pytest.param(
            _noisy_rotation(13, 0.3),
            100_000,
            2 * _GIB_IN_MB,
            'density_matrix',
            id='the density matrix takes half of the memory',
        ),
        pytest.param(
            _noisy_rotation(13, 0.3),
            100_000,
            2 * _GIB_IN_MB - 1,
            'statevector',
            id='the density matrix takes more than half of the memory',
        ),
        pytest.param(
            _noisy_rotation(10, math.pi / 2),
            100_000,
            32,
            'density_matrix',
            id='a Clifford circuit whose density matrix takes half of the memory',
        ),
        pytest.param(
            _noisy_rotation(10, math.pi / 2),
            100_000,
            31,
            'stabilizer',
            id='a Clifford circuit whose density matrix does not fit',
        ),
    ],
)
def test_the_density_matrix_method_needs_half_of_the_memory_or_less(
    circuit: QuantumCircuit, shots: int, max_memory_mb: int, expected: str
) -> None:
    assert simulation_method(circuit, shots, max_memory_mb) == expected


@pytest.mark.parametrize(
    'circuit, shots, max_memory_mb, expected',
    [
        pytest.param(
            _one_gate('t'),
            100_000,
            _GIB_IN_MB,
            'statevector',
            id='no quantum error',
        ),
        pytest.param(
            _one_gate('s'),
            100_000,
            _GIB_IN_MB,
            'stabilizer',
            id='a Clifford circuit with no quantum error',
        ),
    ],
)
def test_the_density_matrix_method_needs_a_quantum_error(
    circuit: QuantumCircuit, shots: int, max_memory_mb: int, expected: str
) -> None:
    assert simulation_method(circuit, shots, max_memory_mb) == expected


@pytest.mark.parametrize(
    'circuit, shots, max_memory_mb, expected',
    [
        pytest.param(
            _gate_after_a_measurement(),
            100_000,
            _GIB_IN_MB,
            'statevector',
            id='a gate between two measurements',
        ),
        pytest.param(
            _measurements_at_two_times(),
            100_000,
            _GIB_IN_MB,
            'density_matrix',
            id='a gate after the last measurement of its qubit',
        ),
    ],
)
def test_the_density_matrix_method_needs_measurements_that_aer_can_sample(
    circuit: QuantumCircuit, shots: int, max_memory_mb: int, expected: str
) -> None:
    assert simulation_method(circuit, shots, max_memory_mb) == expected


@pytest.mark.parametrize(
    'circuit, shots, max_memory_mb, expected',
    [
        pytest.param(
            _wide_register_with_two_measured_qubits(),
            5,
            1,
            'density_matrix',
            id='only the qubits that change a measurement count',
        ),
        pytest.param(
            _qubit_that_changes_a_measurement(),
            4,
            _GIB_IN_MB,
            'statevector',
            id='a qubit with no measurement that changes a measurement counts',
        ),
        pytest.param(
            _gate_on_a_qubit_with_no_measurement(),
            4,
            _GIB_IN_MB,
            'statevector',
            id='the two qubits of a gate that changes a measurement count',
        ),
        pytest.param(
            _barrier_on_a_wide_register(),
            5,
            1,
            'density_matrix',
            id='the qubits of a barrier do not count',
        ),
        pytest.param(
            _rotation_that_changes_no_measurement(),
            4,
            _GIB_IN_MB,
            'stabilizer',
            id='a gate that changes no measurement does not count',
        ),
        pytest.param(
            _error_that_changes_no_measurement(),
            100_000,
            _GIB_IN_MB,
            'density_matrix',
            id='a quantum error that changes no measurement counts',
        ),
        pytest.param(
            _clifford_gates_with(
                amplitude_damping_error(0.2).to_instruction(), qubit=2
            ),
            4,
            _GIB_IN_MB,
            'statevector',
            id='a quantum error that is not Clifford and changes no measurement',
        ),
        pytest.param(
            _clifford_gates_with(
                Kraus(amplitude_damping_error(0.2)).to_instruction(), qubit=2
            ),
            1024,
            _GIB_IN_MB,
            'stabilizer',
            id='a Kraus error that changes no measurement does not count',
        ),
    ],
)
def test_only_the_instructions_that_aer_simulates_count(
    circuit: QuantumCircuit, shots: int, max_memory_mb: int, expected: str
) -> None:
    assert simulation_method(circuit, shots, max_memory_mb) == expected


@pytest.mark.parametrize(
    'circuit, shots, max_memory_mb, expected',
    [
        pytest.param(
            _gate_in_a_branch(math.pi),
            1024,
            _GIB_IN_MB,
            'stabilizer',
            id='a Clifford gate in a branch',
        ),
        pytest.param(
            _gate_in_a_branch(0.3),
            1024,
            _GIB_IN_MB,
            'automatic',
            id='a gate that is not Clifford in a branch',
        ),
        pytest.param(
            _branch_and_a_rotation_that_changes_no_measurement(),
            1024,
            _GIB_IN_MB,
            'automatic',
            id='a branch and a rotation that changes no measurement',
        ),
        pytest.param(
            _noisy_gate_in_a_branch(),
            100_000,
            _GIB_IN_MB,
            'automatic',
            id='a noisy gate that is not Clifford in a branch',
        ),
        pytest.param(
            _barrier_and_a_branch(),
            1024,
            _GIB_IN_MB,
            'stabilizer',
            id='a barrier in a Clifford circuit with a branch',
        ),
    ],
)
def test_control_flow_gives_the_stabilizer_method_or_the_choice_of_aer(
    circuit: QuantumCircuit, shots: int, max_memory_mb: int, expected: str
) -> None:
    assert simulation_method(circuit, shots, max_memory_mb) == expected


@pytest.mark.parametrize(
    'circuit, shots, max_memory_mb, expected',
    [
        pytest.param(
            _noisy_ccz(),
            100_000,
            _GIB_IN_MB,
            'statevector',
            id='a gate that the density matrix method does not have',
        ),
        pytest.param(
            _superoperator(),
            1024,
            _GIB_IN_MB,
            'automatic',
            id='an instruction that the method does not have',
        ),
    ],
)
def test_a_method_that_lacks_an_instruction_of_the_circuit_is_not_chosen(
    circuit: QuantumCircuit, shots: int, max_memory_mb: int, expected: str
) -> None:
    assert simulation_method(circuit, shots, max_memory_mb) == expected


@pytest.mark.parametrize(
    'circuit, shots, max_memory_mb, expected',
    [
        pytest.param(
            _save_of_a_density_matrix(),
            100_000,
            _GIB_IN_MB,
            'automatic',
            id='a save instruction',
        ),
        pytest.param(
            _save_in_a_branch(),
            1024,
            _GIB_IN_MB,
            'automatic',
            id='a save instruction in a branch',
        ),
        pytest.param(
            _set_of_a_density_matrix(),
            100_000,
            _GIB_IN_MB,
            'automatic',
            id='a set instruction',
        ),
        pytest.param(
            _rotation_by_the_parameter_of_a_loop(),
            1024,
            _GIB_IN_MB,
            'automatic',
            id='the parameter of a loop',
        ),
        pytest.param(
            _parameterized_rotation(),
            1024,
            _GIB_IN_MB,
            'automatic',
            id='a parameter',
        ),
    ],
)
def test_aer_chooses_for_a_parameter_or_a_save_or_set_instruction(
    circuit: QuantumCircuit, shots: int, max_memory_mb: int, expected: str
) -> None:
    assert simulation_method(circuit, shots, max_memory_mb) == expected


def _methods(job) -> List[str]:
    return [one.metadata['method'] for one in job.result().results]


def _ghz(num_qubits: int) -> QuantumCircuit:
    circuit = QuantumCircuit(num_qubits, num_qubits)
    for qubit in range(num_qubits):
        circuit.initialize('+', qubit)
    for qubit in range(num_qubits - 1):
        circuit.cx(qubit, qubit + 1)
    circuit.measure(range(num_qubits), range(num_qubits))
    return circuit


def _ghz_with_a_rotation(num_qubits: int) -> QuantumCircuit:
    circuit = QuantumCircuit(num_qubits, num_qubits)
    for qubit in range(num_qubits):
        circuit.initialize('+', qubit)
    circuit.rz(0.3, num_qubits - 1)
    for qubit in range(num_qubits - 1):
        circuit.cx(qubit, qubit + 1)
    circuit.measure(range(num_qubits), range(num_qubits))
    return circuit


def _physical_cats(n_qubits: int = 5) -> ProcessorSimulator:
    """A backend with its own simulator, so that an option of a test does
    not reach the other tests."""
    return ProcessorSimulator(
        PhysicalCatProcessor(n_qubits=n_qubits),
        execution_backend=AerSimulator(),
    )


def test_run_simulates_a_noisy_clifford_circuit_with_the_stabilizer_method() -> (
    None
):
    """The run has more shots than 2^7, but less than 4^7 / (8 x 7)."""
    backend = _physical_cats(n_qubits=7)
    job = backend.run(transpile(_ghz(7), backend), shots=292)
    assert _methods(job) == ['stabilizer']


def test_run_samples_the_density_matrix_of_a_noisy_clifford_circuit() -> None:
    """The run has more shots than 4^7 / (8 x 7)."""
    backend = _physical_cats(n_qubits=7)
    job = backend.run(transpile(_ghz(7), backend), shots=293)
    (one,) = job.result().results
    assert one.metadata['method'] == 'density_matrix'
    assert one.metadata['measure_sampling'] is True


def test_run_simulates_a_clifford_circuit_that_has_a_barrier_with_the_stabilizer_method() -> (
    None
):
    backend = _physical_cats(n_qubits=7)
    circuit = _ghz(7)
    circuit.remove_final_measurements()
    circuit.measure_all()
    job = backend.run(transpile(circuit, backend), shots=256)
    assert _methods(job) == ['stabilizer']


def test_run_samples_a_density_matrix_that_fits_in_the_memory() -> None:
    backend = _physical_cats()
    job = backend.run(transpile(_ghz_with_a_rotation(3), backend), shots=64)
    (one,) = job.result().results
    assert one.metadata['method'] == 'density_matrix'
    assert one.metadata['measure_sampling'] is True


@pytest.mark.parametrize(
    'set_the_limit',
    [
        pytest.param(
            lambda backend: {'max_memory_mb': 1}, id='an option of the run'
        ),
        pytest.param(
            lambda backend: backend.set_options(max_memory_mb=1) or {},
            id='an option of the backend',
        ),
    ],
)
def test_run_keeps_a_circuit_in_the_memory_limit(
    set_the_limit: Callable[[ProcessorSimulator], dict],
) -> None:
    """The density matrix of 9 qubits needs 4 MiB. The state vector needs
    8 KiB. The run has more shots than 2^9."""
    backend = _physical_cats(n_qubits=9)
    transpiled = transpile(_ghz_with_a_rotation(9), backend)
    job = backend.run(transpiled, shots=1024, **set_the_limit(backend))
    (one,) = job.result().results
    assert one.status == 'DONE'
    assert one.metadata['method'] == 'statevector'


@pytest.mark.parametrize(
    'qubits, expected', [(9, 'density_matrix'), (10, 'statevector')]
)
def test_run_takes_the_memory_of_the_system_as_the_default_limit(
    monkeypatch: pytest.MonkeyPatch, qubits: int, expected: str
) -> None:
    """The system has 8 MiB. The density matrix of 9 qubits needs 4 MiB,
    that of 10 qubits needs 16 MiB. The run has more shots than 2^10."""
    monkeypatch.setattr(backend_module, 'SYSTEM_MEMORY_GB', 1 / 128)
    backend = _physical_cats(n_qubits=qubits)
    transpiled = transpile(_ghz_with_a_rotation(qubits), backend)
    assert _methods(backend.run(transpiled, shots=1100)) == [expected]


@pytest.mark.parametrize(
    'set_the_shots',
    [
        pytest.param(lambda backend: {'shots': 8}, id='an option of the run'),
        pytest.param(
            lambda backend: backend.set_options(shots=8) or {},
            id='an option of the backend',
        ),
    ],
)
def test_run_compares_its_shots_with_the_number_of_states(
    set_the_shots: Callable[[ProcessorSimulator], dict],
) -> None:
    """The run does not have more shots than 2^3."""
    backend = _physical_cats()
    transpiled = transpile(_ghz_with_a_rotation(3), backend)
    job = backend.run(transpiled, **set_the_shots(backend))
    assert _methods(job) == ['statevector']


def test_run_takes_the_shots_of_the_backend_if_the_run_has_none() -> None:
    """The backend has 1024 shots, more than 2^3."""
    backend = _physical_cats()
    transpiled = transpile(_ghz_with_a_rotation(3), backend)
    assert _methods(backend.run(transpiled, shots=None)) == ['density_matrix']


def _amplitude_damping() -> NoiseModel:
    noise_model = NoiseModel()
    noise_model.add_all_qubit_quantum_error(
        amplitude_damping_error(0.2), ['h']
    )
    return noise_model


@pytest.mark.parametrize(
    'set_the_noise_model',
    [
        pytest.param(
            lambda backend: {'noise_model': _amplitude_damping()},
            id='an option of the run',
        ),
        pytest.param(
            lambda backend: (
                backend.set_options(noise_model=_amplitude_damping()) or {}
            ),
            id='an option of the backend',
        ),
    ],
)
def test_run_lets_aer_choose_with_a_noise_model(
    set_the_noise_model: Callable[[ProcessorSimulator], dict],
) -> None:
    """The stabilizer method does not have the error of the noise model.
    The rule gives this method to the circuit: the run has less shots than
    4^7 / (8 x 7)."""
    backend = _physical_cats(n_qubits=7)
    job = backend.run(
        transpile(_ghz(7), backend), shots=256, **set_the_noise_model(backend)
    )
    (one,) = job.result().results
    assert one.status == 'DONE'
    assert one.metadata['method'] == 'density_matrix'


@pytest.mark.parametrize(
    'keep_all_the_qubits',
    [
        pytest.param(
            lambda backend: {'enable_truncation': False},
            id='an option of the run',
        ),
        pytest.param(
            lambda backend: {'enable_truncation': 0},
            id='an option of the run that is 0',
        ),
        pytest.param(
            lambda backend: backend.set_options(enable_truncation=False) or {},
            id='an option of the backend',
        ),
    ],
)
def test_run_lets_aer_choose_if_aer_keeps_all_the_qubits(
    keep_all_the_qubits: Callable[[ProcessorSimulator], dict],
) -> None:
    """The rule counts 2 qubits. Aer simulates the 9 qubits, and their
    density matrix needs 4 MiB."""
    backend = _physical_cats(n_qubits=9)
    circuit = QuantumCircuit(9, 2)
    circuit.initialize('+', 0)
    circuit.initialize('+', 1)
    circuit.rz(0.3, 1)
    circuit.cx(0, 1)
    circuit.measure([0, 1], [0, 1])
    job = backend.run(
        transpile(circuit, backend),
        shots=64,
        max_memory_mb=1,
        **keep_all_the_qubits(backend),
    )
    (one,) = job.result().results
    assert one.status == 'DONE'
    assert one.metadata['method'] == 'statevector'


@pytest.mark.parametrize(
    'set_the_method',
    [
        pytest.param(
            lambda backend: {'method': 'statevector'},
            id='an option of the run',
        ),
        pytest.param(
            lambda backend: backend.set_options(method='statevector') or {},
            id='an option of the backend',
        ),
    ],
)
def test_run_keeps_the_method_of_the_user(
    set_the_method: Callable[[ProcessorSimulator], dict],
) -> None:
    backend = _physical_cats()
    job = backend.run(
        transpile(_ghz(3), backend), shots=64, **set_the_method(backend)
    )
    assert _methods(job) == ['statevector']


def test_run_gives_one_method_to_circuits_that_take_the_same_one() -> None:
    """Without the rule, Aer takes the density matrix method for the first
    circuit: the run has more shots than 2^7."""
    backend = _physical_cats(n_qubits=8)
    circuits = transpile([_ghz(7), _ghz(8)], backend)
    assert _methods(backend.run(circuits, shots=256)) == [
        'stabilizer',
        'stabilizer',
    ]


def test_run_lets_aer_remove_a_rotation_from_a_circuit_with_a_branch() -> None:
    """The rotation changes no measurement. Aer removes it, then takes the
    stabilizer method."""
    backend = _physical_cats()
    circuit = transpile(
        _branch_and_a_rotation_that_changes_no_measurement(), backend
    )
    assert 'rz' in circuit.count_ops()
    assert _methods(backend.run(circuit, shots=64)) == ['stabilizer']


def test_run_lets_aer_choose_for_circuits_that_take_two_methods() -> None:
    """The rule gives the density matrix method to the first circuit and the
    statevector method to the second one: the run has less shots than 2^7."""
    backend = _physical_cats(n_qubits=7)
    circuits = transpile([_ghz(3), _ghz_with_a_rotation(7)], backend)
    assert _methods(backend.run(circuits, shots=64)) == [
        'density_matrix',
        'statevector',
    ]


_LOCAL_BACKENDS = [
    'EMU:6Q:PHYSICAL_CATS',
    'EMU:40Q:PHYSICAL_CATS',
    'EMU:40Q:LOGICAL_TARGET',
    'EMU:40Q:LOGICAL_NOISELESS',
    'EMU:15Q:LOGICAL_EARLY',
]


@pytest.mark.parametrize('name', _LOCAL_BACKENDS)
@pytest.mark.parametrize(
    'circuit, shots, noisy_method, noiseless_method',
    [
        pytest.param(_ghz(3), 8, 'stabilizer', 'stabilizer', id='Clifford'),
        pytest.param(
            _ghz(3),
            64,
            'density_matrix',
            'stabilizer',
            id='Clifford, more shots than 2^3',
        ),
        pytest.param(
            _ghz_with_a_rotation(3),
            64,
            'density_matrix',
            'statevector',
            id='not Clifford, more shots than 2^3',
        ),
    ],
)
def test_aer_accepts_the_method_on_each_local_backend(
    name: str,
    circuit: QuantumCircuit,
    shots: int,
    noisy_method: str,
    noiseless_method: str,
) -> None:
    """A backend with no noise has no quantum error, so it does not take
    the density matrix method."""
    backend = AliceBobLocalProvider().get_backend(name)
    job = backend.run(transpile(circuit, backend), shots=shots)
    (one,) = job.result().results
    assert one.status == 'DONE'
    noiseless = name == 'EMU:40Q:LOGICAL_NOISELESS'
    assert one.metadata['method'] == (
        noiseless_method if noiseless else noisy_method
    )
