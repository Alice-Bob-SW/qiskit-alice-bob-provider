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

import warnings
from typing import Any, Callable, Optional, Set

import pytest
from helium_bank import CIRCUITS, GATES
from qiskit import QuantumCircuit, transpile
from qiskit.transpiler import PassManager

from qiskit_alice_bob_provider import AliceBobLocalProvider
from qiskit_alice_bob_provider.plugins.state_preparation import (
    EnsurePreparationPass,
)
from qiskit_alice_bob_provider.qir import circuit_to_qir
from qiskit_alice_bob_provider.validation import helium_description, load_qir


def _one_gate(build: Callable[[QuantumCircuit], Any]) -> QuantumCircuit:
    c = QuantumCircuit(4, 4)
    build(c)
    c.measure(range(4), range(4))
    return c


_BANK = [
    pytest.param(lambda build=build: _one_gate(build), None, id=name)
    for name, build in GATES
] + [
    pytest.param(build, outcomes, id=name)
    for name, build, outcomes in CIRCUITS
]


@pytest.fixture(scope='module')
def backend():
    return AliceBobLocalProvider().get_backend('EMU:18Q:HELIUM_NOISELESS')


@pytest.mark.parametrize('level', [0, 1, 2, 3])
@pytest.mark.parametrize('build, outcomes', _BANK)
def test_the_validation_accepts_each_transpiled_circuit(
    backend,
    build: Callable[[], QuantumCircuit],
    outcomes: Optional[Set[str]],
    level: int,
) -> None:
    with warnings.catch_warnings():
        warnings.simplefilter('ignore')
        transpiled = transpile(build(), backend, optimization_level=level)
    sent = PassManager([EnsurePreparationPass()]).run(transpiled)
    program = load_qir(circuit_to_qir(sent))
    assert helium_description().validate_program(program) == []


@pytest.mark.parametrize('level', [0, 1, 2, 3])
@pytest.mark.parametrize(
    'build, outcomes', [case for case in _BANK if case.values[1] is not None]
)
def test_each_circuit_gives_its_outcomes(
    backend,
    build: Callable[[], QuantumCircuit],
    outcomes: Set[str],
    level: int,
) -> None:
    with warnings.catch_warnings():
        warnings.simplefilter('ignore')
        transpiled = transpile(build(), backend, optimization_level=level)
        counts = backend.run(transpiled, shots=200).result().get_counts()
    assert set(counts) <= outcomes
    assert sum(counts.values()) == 200
