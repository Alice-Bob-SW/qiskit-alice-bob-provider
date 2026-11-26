import pytest
from qiskit import QuantumCircuit, transpile
from qiskit.transpiler.exceptions import TranspilerError
from qiskit_aer import AerSimulator

from qiskit_alice_bob_provider import AliceBobLocalProvider
from qiskit_alice_bob_provider.custom_instructions import (
    MeasureX,
    MeasureXDestructive,
    MeasureY,
)

OPTIMIZATION_LEVELS = [0, 1, 2, 3]


def _physical_cats_backend():
    return AliceBobLocalProvider().get_backend('EMU:6Q:PHYSICAL_CATS')


def test_measure_x_method_appends_measure_x() -> None:
    circ = QuantumCircuit(2, 2)
    circ.measure_x(1, 0)
    (inst,) = circ.data
    assert isinstance(inst.operation, MeasureX)
    assert circ.find_bit(inst.qubits[0]).index == 1
    assert circ.find_bit(inst.clbits[0]).index == 0


def test_measure_x_lowers_to_basis_without_measure_x() -> None:
    circ = QuantumCircuit(1, 1)
    circ.append(MeasureX(), [0], [0])
    transpiled = transpile(
        circ,
        basis_gates=['h', 'measure', 'rz', 'sx', 'x', 'cx'],
        optimization_level=0,
    )
    assert [inst.operation.name for inst in transpiled.data] == [
        'h',
        'measure',
        'h',
    ]


@pytest.mark.parametrize('state,outcome', [('+', '0'), ('-', '1')])
def test_measure_x_measures_in_x_basis_on_aer(
    state: str, outcome: str
) -> None:
    circ = QuantumCircuit(1, 1)
    circ.initialize(state, 0)
    circ.measure_x(0, 0)
    backend = AerSimulator()
    result = backend.run(transpile(circ, backend), shots=100).result()
    assert result.get_counts() == {outcome: 100}


def test_measure_x_destructive_method_appends_the_instruction() -> None:
    circ = QuantumCircuit(2, 2)
    circ.measure_x_destructive(1, 0)
    (inst,) = circ.data
    assert isinstance(inst.operation, MeasureXDestructive)
    assert inst.operation.name == 'measure_x_destructive'
    assert circ.find_bit(inst.qubits[0]).index == 1
    assert circ.find_bit(inst.clbits[0]).index == 0


@pytest.mark.parametrize('state,outcome', [('+', '0'), ('-', '1')])
def test_measure_x_destructive_measures_in_x_basis_on_aer(
    state: str, outcome: str
) -> None:
    circ = QuantumCircuit(1, 1)
    circ.initialize(state, 0)
    circ.measure_x_destructive(0, 0)
    backend = AerSimulator()
    result = backend.run(transpile(circ, backend), shots=100).result()
    assert result.get_counts() == {outcome: 100}


def test_measure_y_method_appends_measure_y() -> None:
    circ = QuantumCircuit(2, 2)
    circ.measure_y(1, 0)
    (inst,) = circ.data
    assert isinstance(inst.operation, MeasureY)
    assert circ.find_bit(inst.qubits[0]).index == 1
    assert circ.find_bit(inst.clbits[0]).index == 0


@pytest.mark.parametrize('state,outcome', [('r', '0'), ('l', '1')])
def test_measure_y_measures_in_y_basis_on_aer(
    state: str, outcome: str
) -> None:
    circ = QuantumCircuit(1, 1)
    circ.initialize(state, 0)
    circ.measure_y(0, 0)
    backend = AerSimulator()
    result = backend.run(transpile(circ, backend), shots=100).result()
    assert result.get_counts() == {outcome: 100}


@pytest.mark.parametrize('optimization_level', OPTIMIZATION_LEVELS)
def test_measure_x_is_kept_when_target_supports_it(
    optimization_level: int,
) -> None:
    circ = QuantumCircuit(1, 1)
    circ.initialize('+', 0)
    circ.measure_x(0, 0)
    ops = transpile(
        circ, _physical_cats_backend(), optimization_level=optimization_level
    ).count_ops()
    assert ops['measure_x'] == 1
    assert 'h' not in ops
    assert 'measure' not in ops


@pytest.mark.parametrize('optimization_level', OPTIMIZATION_LEVELS)
def test_measure_x_destructive_runs_as_measure_x_on_a_target_without_it(
    optimization_level: int,
) -> None:
    circ = QuantumCircuit(1, 1)
    circ.initialize('+', 0)
    circ.measure_x_destructive(0, 0)
    ops = transpile(
        circ, _physical_cats_backend(), optimization_level=optimization_level
    ).count_ops()
    assert ops['measure_x'] == 1
    assert 'measure_x_destructive' not in ops


@pytest.mark.parametrize('optimization_level', OPTIMIZATION_LEVELS)
def test_gate_after_measure_x_destructive_is_refused_on_a_local_backend(
    optimization_level: int,
) -> None:
    circ = QuantumCircuit(1, 2)
    circ.measure_x_destructive(0, 0)
    circ.x(0)
    circ.measure(0, 1)
    with pytest.raises(
        TranspilerError, match='follows the destructive measurement'
    ):
        transpile(
            circ,
            _physical_cats_backend(),
            optimization_level=optimization_level,
        )


@pytest.mark.parametrize('optimization_level', OPTIMIZATION_LEVELS)
def test_reset_becomes_initialize_zero(optimization_level: int) -> None:
    circ = QuantumCircuit(1, 1)
    circ.x(0)
    circ.reset(0)
    circ.measure(0, 0)
    transpiled = transpile(
        circ, _physical_cats_backend(), optimization_level=optimization_level
    )
    ops = [
        inst.operation
        for inst in transpiled.data
        if inst.operation.name != 'delay'
    ]
    names = [op.name for op in ops]
    assert 'reset' not in names
    after_x = ops[names.index('x') + 1]
    assert after_x.name == 'initialize'
    assert list(after_x.params) == ['0']
