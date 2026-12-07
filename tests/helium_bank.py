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

"""The circuit bank of the Helium target: the circuits that a transpilation
for Helium must turn into QIR that the validation accepts."""

from math import pi
from typing import Any, Callable, List, Optional, Set, Tuple

from qiskit import QuantumCircuit

import qiskit_alice_bob_provider  # noqa: F401


def _custom_gate(c: QuantumCircuit) -> None:
    gate = QuantumCircuit(2, name='custom')
    gate.h(0)
    gate.cx(0, 1)
    c.append(gate.to_gate(), [0, 1])


# Each entry adds one gate to a circuit of 4 qubits.
GATES: List[Tuple[str, Callable[[QuantumCircuit], Any]]] = [
    ('h', lambda c: c.h(0)),
    ('s', lambda c: c.s(0)),
    ('sdg', lambda c: c.sdg(0)),
    ('t', lambda c: c.t(0)),
    ('tdg', lambda c: c.tdg(0)),
    ('x', lambda c: c.x(0)),
    ('y', lambda c: c.y(0)),
    ('z', lambda c: c.z(0)),
    ('sx', lambda c: c.sx(0)),
    ('sxdg', lambda c: c.sxdg(0)),
    ('rx(0.3)', lambda c: c.rx(0.3, 0)),
    ('rx(0)', lambda c: c.rx(0, 0)),
    ('rx(pi/2)', lambda c: c.rx(pi / 2, 0)),
    ('rx(-pi/2)', lambda c: c.rx(-pi / 2, 0)),
    ('rx(pi)', lambda c: c.rx(pi, 0)),
    ('ry(0.3)', lambda c: c.ry(0.3, 0)),
    ('ry(0)', lambda c: c.ry(0, 0)),
    ('ry(pi/2)', lambda c: c.ry(pi / 2, 0)),
    ('ry(-pi/2)', lambda c: c.ry(-pi / 2, 0)),
    ('ry(pi)', lambda c: c.ry(pi, 0)),
    ('rz(0.3)', lambda c: c.rz(0.3, 0)),
    ('cx(1,0)', lambda c: c.cx(1, 0)),
    ('cx(1,3)', lambda c: c.cx(1, 3)),
    ('cz(0,1)', lambda c: c.cz(0, 1)),
    ('cz(1,0)', lambda c: c.cz(1, 0)),
    ('swap(1,0)', lambda c: c.swap(1, 0)),
    ('cp(0.3)', lambda c: c.cp(0.3, 0, 1)),
    ('custom gate', _custom_gate),
    ('barrier', lambda c: c.barrier()),
]


def _prepared_and_measured(state: str, measure: str) -> QuantumCircuit:
    c = QuantumCircuit(1, 1)
    c.initialize(state, 0)
    getattr(c, measure)(0, 0)
    return c


def _prepared_together() -> QuantumCircuit:
    c = QuantumCircuit(3, 3)
    c.initialize('1-0', [0, 1, 2])
    c.measure(0, 0)
    c.measure_x(1, 1)
    c.measure(2, 2)
    return c


def _prepared_after_a_destructive_measurement() -> QuantumCircuit:
    c = QuantumCircuit(1, 2)
    c.initialize('+', 0)
    c.measure_x_destructive(0, 0)
    c.initialize('1', 0)
    c.measure(0, 1)
    return c


def _reset_in_the_middle() -> QuantumCircuit:
    c = QuantumCircuit(1, 2)
    c.x(0)
    c.measure(0, 0)
    c.reset(0)
    c.measure(0, 1)
    return c


def _gate_after_a_z_measurement() -> QuantumCircuit:
    c = QuantumCircuit(1, 2)
    c.measure(0, 0)
    c.x(0)
    c.measure(0, 1)
    return c


def _ghz(qubits: int) -> QuantumCircuit:
    c = QuantumCircuit(qubits, qubits)
    c.h(0)
    for qubit in range(qubits - 1):
        c.cx(qubit, qubit + 1)
    c.measure(range(qubits), range(qubits))
    return c


def _ramsey() -> QuantumCircuit:
    c = QuantumCircuit(1, 1)
    c.h(0)
    c.rz(0.3, 0)
    c.h(0)
    c.measure(0, 0)
    return c


def _idle(nanoseconds: int) -> QuantumCircuit:
    c = QuantumCircuit(1, 1)
    c.initialize('+', 0)
    c.delay(nanoseconds, 0, unit='ns')
    c.measure_x(0, 0)
    return c


def _repetition_code() -> QuantumCircuit:
    """Two rounds of a 3-qubit repetition code. The data qubits are 0, 2 and
    4, and the ancillas are 1 and 3."""
    c = QuantumCircuit(5, 7)
    for round_ in range(2):
        for ancilla in (1, 3):
            c.initialize('0', ancilla)
            c.cx(ancilla - 1, ancilla)
            c.cx(ancilla + 1, ancilla)
        c.measure([1, 3], [2 * round_, 2 * round_ + 1])
    c.measure([0, 2, 4], [4, 5, 6])
    return c


# Each entry gives a circuit that ends with a measurement, and its outcomes
# with no noise, or None if the outcome is not certain.
CIRCUITS: List[
    Tuple[str, Callable[[], QuantumCircuit], Optional[Set[str]]]
] = [
    ('prepare 0', lambda: _prepared_and_measured('0', 'measure'), {'0'}),
    ('prepare 1', lambda: _prepared_and_measured('1', 'measure'), {'1'}),
    ('prepare +', lambda: _prepared_and_measured('+', 'measure_x'), {'0'}),
    ('prepare -', lambda: _prepared_and_measured('-', 'measure_x'), {'1'}),
    ('prepare +i', lambda: _prepared_and_measured('r', 'measure_y'), {'0'}),
    ('prepare -i', lambda: _prepared_and_measured('l', 'measure_y'), {'1'}),
    (
        'destructive X measurement',
        lambda: _prepared_and_measured('+', 'measure_x_destructive'),
        {'0'},
    ),
    ('initialize on 3 qubits', _prepared_together, {'110'}),
    (
        'preparation after a destructive measurement',
        _prepared_after_a_destructive_measurement,
        {'10'},
    ),
    ('reset in the middle', _reset_in_the_middle, {'01'}),
    ('gate after a Z measurement', _gate_after_a_z_measurement, {'10'}),
    ('GHZ on 6 qubits', lambda: _ghz(6), {'0' * 6, '1' * 6}),
    ('GHZ on 18 qubits', lambda: _ghz(18), {'0' * 18, '1' * 18}),
    ('Ramsey', _ramsey, None),
    ('idle for 100 ns', lambda: _idle(100), {'0'}),
    ('idle for 0 ns', lambda: _idle(0), {'0'}),
    ('repetition code', _repetition_code, {'0' * 7}),
]
