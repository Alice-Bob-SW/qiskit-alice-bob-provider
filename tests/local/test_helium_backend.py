import warnings
from typing import Any, Callable, Dict, List

import pytest
from qiskit import QuantumCircuit, transpile
from qiskit.transpiler.exceptions import TranspilerError
from qiskit_aer import AerSimulator
from requests_mock.mocker import Mocker

from qiskit_alice_bob_provider import (
    AliceBobLocalProvider,
    AliceBobRemoteProvider,
)
from qiskit_alice_bob_provider.errors import ProgramRefusedError
from qiskit_alice_bob_provider.validation import helium_description

_NAME = 'EMU:18Q:HELIUM_NOISELESS'


@pytest.fixture
def backend():
    return AliceBobLocalProvider().get_backend(_NAME)


def _run(backend, circuit: QuantumCircuit, **options: Any) -> Dict[str, int]:
    with warnings.catch_warnings():
        warnings.simplefilter('ignore')
        return backend.run(circuit, **options).result().get_counts()


def _transpiled(backend, circuit: QuantumCircuit, level: int = 1, **options):
    with warnings.catch_warnings():
        warnings.simplefilter('ignore')
        return transpile(
            circuit,
            backend,
            optimization_level=level,
            seed_transpiler=7,
            **options,
        )


def test_the_provider_lists_the_backend_with_no_network(
    requests_mock: Mocker,
) -> None:
    names = [backend.name for backend in AliceBobLocalProvider().backends()]
    assert _NAME in names
    assert requests_mock.call_count == 0


def test_the_target_is_the_helium_description(backend) -> None:
    assert backend.num_qubits == 18
    assert {'sx', 'rz', 'x', 'cx', 'measure', 'initialize', 'delay'} <= set(
        backend.target.operation_names
    )
    assert 'h' not in backend.target.operation_names
    assert set(backend.coupling_map.get_edges()) == {
        (even, (even + step) % 18)
        for even in range(0, 18, 2)
        for step in (1, -1)
    }


def _bell(c: QuantumCircuit) -> None:
    c.h(0)
    c.cx(0, 1)


def _distant_cx(c: QuantumCircuit) -> None:
    c.h(0)
    c.cx(0, 3)


@pytest.mark.parametrize('level', [0, 1, 2, 3])
@pytest.mark.parametrize(
    'build',
    [
        _bell,
        lambda c: c.cx(1, 0),
        lambda c: c.rx(0.3, 0),
        lambda c: c.swap(1, 2),
        _distant_cx,
    ],
    ids=['bell', 'cx(1,0)', 'rx(0.3)', 'swap(1,2)', 'cx(0,3)'],
)
def test_transpilation_is_the_one_of_the_remote_target(
    backend,
    requests_mock: Mocker,
    build: Callable[[QuantumCircuit], Any],
    level: int,
) -> None:
    requests_mock.register_uri(
        'GET',
        '/v1/targets/',
        json=[helium_description().api_target('REMOTE_HELIUM')],
    )
    remote = AliceBobRemoteProvider(api_key='foo').get_backend('REMOTE_HELIUM')
    c = QuantumCircuit(4, 4)
    build(c)
    c.measure(range(4), range(4))
    # With a free layout, Qiskit does not give the same qubits to two equal
    # calls.
    layout = [0, 1, 2, 3]
    assert _transpiled(
        backend, c, level, initial_layout=layout
    ) == _transpiled(remote, c, level, initial_layout=layout)


def test_a_bell_circuit_gives_its_two_outcomes(backend) -> None:
    c = QuantumCircuit(2, 2)
    _bell(c)
    c.measure([0, 1], [0, 1])
    counts = _run(backend, _transpiled(backend, c), shots=1000)
    assert sum(counts.values()) == 1000
    assert set(counts) == {'00', '11'}


@pytest.mark.parametrize(
    'state, measure, outcome',
    [
        ('0', 'measure', '0'),
        ('1', 'measure', '1'),
        ('+', 'measure_x', '0'),
        ('-', 'measure_x', '1'),
        ('r', 'measure_y', '0'),
        ('l', 'measure_y', '1'),
    ],
)
def test_a_preparation_read_in_its_basis_gives_one_outcome(
    backend, state: str, measure: str, outcome: str
) -> None:
    c = QuantumCircuit(1, 1)
    c.initialize(state, 0)
    getattr(c, measure)(0, 0)
    assert _run(backend, _transpiled(backend, c), shots=200) == {outcome: 200}


def test_a_gate_can_follow_a_z_measurement(backend) -> None:
    c = QuantumCircuit(1, 2)
    c.x(0)
    c.measure(0, 0)
    c.delay(100, 0, unit='ns')
    c.x(0)
    c.measure(0, 1)
    assert _run(backend, _transpiled(backend, c), shots=200) == {'01': 200}


def test_a_clifford_circuit_runs_with_the_stabilizer_method(backend) -> None:
    c = QuantumCircuit(18, 18)
    c.initialize('+', 0)
    c.initialize('r', 1)
    c.h(2)
    for qubit in range(2, 17):
        c.cx(qubit, qubit + 1)
    c.measure_x(0, 0)
    c.measure_y(1, 1)
    c.measure(range(2, 18), range(2, 18))
    with warnings.catch_warnings():
        warnings.simplefilter('ignore')
        result = backend.run(_transpiled(backend, c), shots=100).result()
    assert result.results[0].metadata['method'] == 'stabilizer'
    assert set(result.get_counts()) == {'0' * 18, '1' * 16 + '00'}


def test_shots_are_sampled_from_one_simulation(backend) -> None:
    c = QuantumCircuit(3, 3)
    c.initialize('+', 0)
    c.initialize('1', 1)
    c.rx(0.3, 2)
    c.cx(0, 1)
    c.measure(range(3), range(3))
    with warnings.catch_warnings():
        warnings.simplefilter('ignore')
        result = backend.run(_transpiled(backend, c), shots=4000).result()
    assert result.results[0].metadata['measure_sampling'] is True
    counts = result.get_counts()
    assert sum(counts.values()) == 4000
    assert {key[1:] for key in counts} == {'10', '01'}


def test_a_preparation_in_the_middle_resets_the_qubit(backend) -> None:
    c = QuantumCircuit(1, 2)
    c.x(0)
    c.measure(0, 0)
    c.initialize('0', 0)
    c.measure(0, 1)
    assert _run(backend, _transpiled(backend, c), shots=200) == {'01': 200}


def test_memory_gives_the_result_of_each_shot(backend) -> None:
    c = QuantumCircuit(1, 1)
    c.x(0)
    c.measure(0, 0)
    with warnings.catch_warnings():
        warnings.simplefilter('ignore')
        result = backend.run(
            _transpiled(backend, c), shots=50, memory=True
        ).result()
    assert result.get_memory() == ['1'] * 50


@pytest.mark.parametrize('shots', [0, 100001])
def test_a_shot_count_out_of_the_range_is_refused(backend, shots: int) -> None:
    c = QuantumCircuit(1, 1)
    c.measure(0, 0)
    with pytest.raises(ValueError):
        backend.run(_transpiled(backend, c), shots=shots)


def test_get_backend_sets_the_default_options() -> None:
    backend = AliceBobLocalProvider().get_backend(_NAME, shots=50)
    c = QuantumCircuit(1, 1)
    c.measure(0, 0)
    assert _run(backend, _transpiled(backend, c)) == {'0': 50}


@pytest.mark.parametrize('verbose', [True, False])
def test_get_backend_accepts_the_verbose_argument(verbose: bool) -> None:
    backend = AliceBobLocalProvider().get_backend(_NAME, verbose=verbose)
    assert backend.name == _NAME


def test_get_backend_refuses_a_processor_argument() -> None:
    with pytest.raises(ValueError, match='average_nb_photons'):
        AliceBobLocalProvider().get_backend(_NAME, average_nb_photons=4)


def test_a_conditional_operation_is_refused_at_transpilation(backend) -> None:
    c = QuantumCircuit(1, 1)
    c.measure(0, 0)
    with c.if_test((c.clbits[0], 1)):
        c.x(0)
    with pytest.raises(TranspilerError, match='if_else'):
        _transpiled(backend, c)


def test_a_list_of_circuits_is_refused(backend) -> None:
    c = QuantumCircuit(1, 1)
    c.measure(0, 0)
    with pytest.raises(NotImplementedError):
        backend.run([c, c])


def _refusal(backend, circuit: QuantumCircuit, monkeypatch) -> List[str]:
    def no_simulation(*_args, **_kwargs):
        raise AssertionError('The emulator simulated a refused circuit')

    monkeypatch.setattr(AerSimulator, 'run', no_simulation)
    with warnings.catch_warnings():
        warnings.simplefilter('ignore')
        with pytest.raises(ProgramRefusedError) as refusal:
            backend.run(circuit)
    assert str(refusal.value) == '\n'.join(refusal.value.problems)
    return refusal.value.problems


def test_a_gate_that_is_not_native_is_refused(backend, monkeypatch) -> None:
    c = QuantumCircuit(1, 1)
    c.initialize('0', 0)
    c.h(0)
    c.measure(0, 0)
    assert _refusal(backend, c, monkeypatch) == [
        'The operation __quantum__qis__h__body is not allowed on this target.'
    ]


def test_a_circuit_that_is_not_transpiled_gets_no_preparation(
    backend, monkeypatch
) -> None:
    c = QuantumCircuit(1, 1)
    c.h(0)
    c.measure(0, 0)
    assert _refusal(backend, c, monkeypatch) == [
        'The operation __quantum__qis__h__body is not allowed on this target.',
        'The qubit 0 has no state at the start of the program: the first '
        'operation on it must be a preparation, not __quantum__qis__mz__body '
        '(call 2).',
    ]


def test_a_native_circuit_runs_with_no_transpilation(backend) -> None:
    c = QuantumCircuit(1, 1)
    c.delay(100, 0, unit='ns')
    c.initialize('1', 0)
    c.measure(0, 0)
    assert _run(backend, c, shots=50) == {'1': 50}


def test_a_cnot_against_the_wiring_is_refused(backend, monkeypatch) -> None:
    c = QuantumCircuit(2, 1)
    c.initialize('0', 0)
    c.initialize('0', 1)
    c.cx(1, 0)
    c.measure(0, 0)
    assert _refusal(backend, c, monkeypatch) == [
        '__quantum__qis__cnot__body (call 3) uses the pair [1, 0], which '
        'this target does not wire in this direction. The native direction '
        'is [0, 1].'
    ]


def test_each_problem_is_given_once_in_the_order_found(
    backend, monkeypatch
) -> None:
    c = QuantumCircuit(3)
    for qubit in range(3):
        c.initialize('0', qubit)
    c.h(0)
    c.h(0)
    c.cx(0, 2)
    assert _refusal(backend, c, monkeypatch) == [
        'The operation __quantum__qis__h__body is not allowed on this target.',
        'Input program must contain a measurement.',
        '__quantum__qis__cnot__body (call 6) uses the pair [0, 2], which '
        'this target does not wire.',
    ]


def test_a_circuit_with_too_many_qubits_is_refused(
    backend, monkeypatch
) -> None:
    c = QuantumCircuit(19, 1)
    c.initialize('0', 18)
    c.measure(18, 0)
    assert (
        'Input program requires 19 qubits, the maximum is 18. The valid '
        'qubit indices are 0 to 17.'
    ) in _refusal(backend, c, monkeypatch)


def test_an_accepted_circuit_gives_no_validation_warning(backend) -> None:
    c = QuantumCircuit(1, 1)
    c.initialize('1', 0)
    c.measure(0, 0)
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter('always')
        counts = backend.run(c, shots=10).result().get_counts()
    assert counts == {'1': 10}
    assert caught == []
