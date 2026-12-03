from typing import List, Optional, Tuple

import pytest
from qiskit import QuantumCircuit
from qiskit.circuit import ClassicalRegister, QuantumRegister
from qiskit.circuit.library import Initialize
from qiskit.transpiler import (
    CouplingMap,
    Layout,
    PassManager,
    PassManagerConfig,
    Target,
    TranspilerError,
)
from qiskit.transpiler.passes import (
    ApplyLayout,
    EnlargeWithAncilla,
    FullAncillaAllocation,
    SetLayout,
)

from qiskit_alice_bob_provider.local import AliceBobLocalProvider
from qiskit_alice_bob_provider.plugins.state_preparation import (
    BreakDownInitializePass,
    EnsurePreparationPass,
    IdentityLayoutPass,
    IntToLabelInitializePass,
    StatePreparationPlugin,
    SwapDirectionPass,
)


def _assert_mapping_physical_qreg(circuit: QuantumCircuit) -> None:
    """
    Assert if the PassManager correctly mapped the virtual qubits to
    one registry of physical qubits.
    With regards to Qiskit's implementation, a circuit is considered physical
    if it contains one registry named 'q'.
    """
    assert len(circuit.qregs) == 1
    assert circuit.qregs[0].name == 'q'


def _assert_one_initialize(circuit: QuantumCircuit, expected: str) -> None:
    initializes = circuit.get_instructions('initialize')
    assert len(initializes) == 1
    assert isinstance(initializes[0].operation, Initialize)
    params = initializes[0].operation.params
    assert params == list(expected)


def _assert_many_initializes(
    circuit: QuantumCircuit, expected: List[str]
) -> None:
    initializes = circuit.get_instructions('initialize')
    assert len(initializes) == len(expected)
    for initialize in initializes:
        assert len(initialize.qubits) == 1
        qubit = circuit.find_bit(initialize.qubits[0]).index
        assert isinstance(initialize.operation, Initialize)
        assert initialize.operation.params[0] == expected[qubit]


def _assert_gate_in_circuit(
    circuit: QuantumCircuit, expected_gate: str
) -> None:
    gates = circuit.get_instructions(expected_gate)
    assert len(gates) > 0


def test_int_to_label() -> None:
    pm = PassManager([IntToLabelInitializePass()])

    # int(2) should map to '10'
    circ = QuantumCircuit(2)
    circ.initialize(2)
    transpiled = pm.run(circ)
    _assert_one_initialize(transpiled, '10')

    # a string label should pass unchanged
    circ = QuantumCircuit(2)
    circ.initialize('+0')
    transpiled = pm.run(circ)
    _assert_one_initialize(transpiled, '+0')

    # a state vector should fail
    circ = QuantumCircuit(2)
    circ.initialize([1, 0, 0, 0])
    with pytest.raises(TranspilerError):
        pm.run(circ)


def test_break_down() -> None:
    pm = PassManager([BreakDownInitializePass()])

    # Initialize('10') is broken down into '0' on qubit 0, '1' on qubit 1
    circ = QuantumCircuit(2)
    circ.initialize('10')
    transpiled = pm.run(circ)
    _assert_many_initializes(transpiled, ['0', '1'])

    # Initialize('+') is broken down into '1' on qubit 0
    circ = QuantumCircuit(2)
    circ.initialize('+', 0)
    transpiled = pm.run(circ)
    _assert_many_initializes(transpiled, ['+'])

    # fails on int
    circ = QuantumCircuit(2)
    circ.initialize(2)
    with pytest.raises(TranspilerError):
        pm.run(circ)


def test_missing_prep() -> None:
    pm = PassManager([EnsurePreparationPass()])

    c = QuantumCircuit(3, 1)
    c.x(0)
    c.reset(1)
    c.y(1)
    c.initialize('+', 2)
    c.cx(1, 2)
    c.measure(2, 0)
    new_c = pm.run(c)
    expected = c.count_ops()
    expected['reset'] += 1
    assert dict(new_c.count_ops()) == dict(expected)


def test_enforce_physical_quantum_registry() -> None:
    pm = StatePreparationPlugin().pass_manager(
        PassManagerConfig.from_backend(
            AliceBobLocalProvider().build_logical_backend(n_qubits=4)
        )
    )

    # Circuit with one quantum register of default name 'q'.
    circ = QuantumCircuit(1, 1)
    circ.initialize(1)
    transpiled = pm.run(circ)
    _assert_mapping_physical_qreg(transpiled)

    # Circuit with one quantum register of another name should
    # be renamed to 'q'.
    circ = QuantumCircuit(
        QuantumRegister(size=2, name='foo'),
        ClassicalRegister(size=1, name='bar'),
    )
    circ.initialize(1)
    transpiled = pm.run(circ)
    _assert_mapping_physical_qreg(transpiled)

    # Circuit with more than one quantum register should be merged into
    # a single one named 'q'.
    circ = QuantumCircuit(
        QuantumRegister(size=2, name='foo'),
        QuantumRegister(size=2, name='bar'),
        ClassicalRegister(size=1, name='foobar'),
    )
    circ.initialize(1)
    transpiled = pm.run(circ)
    _assert_mapping_physical_qreg(transpiled)


def test_unroll_custom_definitions() -> None:
    pm = StatePreparationPlugin().pass_manager(
        PassManagerConfig.from_backend(
            AliceBobLocalProvider().build_logical_backend(n_qubits=4)
        )
    )

    qasm_str = """
    OPENQASM 2.0;
    include "qelib1.inc";
    gate custom q0,q1 { h q0; cx q0,q1; h q1;}
    qreg qf_0[1];
    qreg qf_1[1];
    custom qf_0[0], qf_1[0];
    """
    circ = QuantumCircuit.from_qasm_str(qasm_str)
    assert len(circ) == 1
    _assert_gate_in_circuit(circ, 'custom')

    transpiled = pm.run(circ)
    _assert_gate_in_circuit(transpiled, 'h')
    _assert_gate_in_circuit(transpiled, 'cx')


@pytest.mark.parametrize(
    'edges, qubits, expected',
    [
        ([(0, 1)], (1, 0), (0, 1)),
        ([(0, 1)], (0, 1), (0, 1)),
        ([(0, 1), (1, 0)], (1, 0), (1, 0)),
        ([(0, 2), (2, 1)], (1, 0), (1, 0)),
        (None, (1, 0), (1, 0)),
    ],
    ids=['against', 'along', 'both directions', 'not wired', 'no map'],
)
def test_swap_direction(
    edges: Optional[List[Tuple[int, int]]],
    qubits: Tuple[int, int],
    expected: Tuple[int, int],
) -> None:
    coupling_map = CouplingMap(edges) if edges else None
    circ = QuantumCircuit(3)
    circ.h(2)
    circ.swap(*qubits)
    transpiled = PassManager([SwapDirectionPass(coupling_map)]).run(circ)
    swaps = [
        tuple(transpiled.find_bit(qubit).index for qubit in instruction.qubits)
        for instruction in transpiled.data
        if instruction.name == 'swap'
    ]
    assert swaps == [expected]
    assert transpiled.count_ops() == {'h': 1, 'swap': 1}


@pytest.mark.parametrize(
    'edges, basis, gate, layout, expected',
    [
        (
            [(0, 1), (1, 0), (1, 2), (2, 1)],
            ['sx', 'cx'],
            (0, 1),
            [2, 1],
            (0, 1),
        ),
        (
            [(0, 1), (1, 0), (1, 2), (2, 1)],
            ['sx', 'cx'],
            (0, 2),
            [0, 2, 1],
            (0, 1),
        ),
        ([(0, 1)], ['sx', 'cx'], (1, 0), [1, 0], (1, 0)),
        ([(0, 1)], ['x', 'cx'], (1, 0), [1, 0], (0, 1)),
    ],
    ids=[
        'fits',
        'needs a swap',
        'against the wiring with Q',
        'against the wiring with no Q',
    ],
)
def test_identity_layout(
    edges: List[Tuple[int, int]],
    basis: List[str],
    gate: Tuple[int, int],
    layout: List[int],
    expected: Tuple[int, int],
) -> None:
    coupling_map = CouplingMap(edges)
    target = Target.from_configuration(basis, coupling_map=coupling_map)
    circ = QuantumCircuit(len(layout))
    circ.cx(*gate)
    pm = PassManager(
        [
            SetLayout(Layout.from_intlist(layout, *circ.qregs)),
            FullAncillaAllocation(coupling_map),
            EnlargeWithAncilla(),
            ApplyLayout(),
            IdentityLayoutPass(coupling_map, target),
        ]
    )
    transpiled = pm.run(circ)
    assert [
        tuple(transpiled.find_bit(qubit).index for qubit in instruction.qubits)
        for instruction in transpiled.data
    ] == [expected]
    kept = expected != gate
    assert [pm.property_set['layout'][qubit] for qubit in circ.qubits] == (
        layout if kept else list(range(len(layout)))
    )
