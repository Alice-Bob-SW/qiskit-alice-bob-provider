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

import pickle
import re
import warnings
from copy import deepcopy
from math import pi
from typing import Any, Callable, Dict, List, Optional, Tuple

import pytest
from helium_bank import GATES
from qiskit import QuantumCircuit, QuantumRegister, transpile
from qiskit.circuit import Parameter
from qiskit.circuit.library import Initialize, SXGate
from qiskit.quantum_info import Operator, Statevector
from qiskit.transpiler import PassManager
from qiskit.transpiler.exceptions import TranspilerError
from qiskit_aer import AerSimulator
from requests_mock.mocker import Mocker

from qiskit_alice_bob_provider.plugins.state_preparation import (
    LowerXYBasisPass,
)
from qiskit_alice_bob_provider.qir import circuit_to_qir
from qiskit_alice_bob_provider.remote.provider import AliceBobRemoteProvider
from qiskit_alice_bob_provider.remote.qir_to_qiskit import (
    ab_target_to_qiskit_target,
)
from qiskit_alice_bob_provider.validation import helium_description, load_qir


def _helium_backend(helium_target: Dict, requests_mock: Mocker):
    requests_mock.register_uri('GET', '/v1/targets/', json=[helium_target])
    return AliceBobRemoteProvider(api_key='foo').get_backend(
        helium_target['name']
    )


def _lower(helium_target: Dict, circuit: QuantumCircuit) -> QuantumCircuit:
    target = ab_target_to_qiskit_target(helium_target)
    return PassManager([LowerXYBasisPass(target)]).run(circuit)


def _evolve_after_preparation(circuit: QuantumCircuit) -> Statevector:
    first, *rest = circuit.data
    assert isinstance(first.operation, Initialize)
    state = Statevector.from_label(first.operation.params[0])
    for instruction in rest:
        state = state.evolve(instruction.operation)
    return state


def test_sx_has_the_matrix_of_qiskit_sx(helium_target: Dict) -> None:
    target = ab_target_to_qiskit_target(helium_target)
    assert Operator(target.operation_from_name('sx')) == Operator(SXGate())


def test_announcement_builds_without_warning(helium_target: Dict) -> None:
    with warnings.catch_warnings():
        warnings.simplefilter('error')
        ab_target_to_qiskit_target(helium_target)


@pytest.mark.parametrize(
    'pair, is_wired',
    [
        ((0, 1), True),
        ((2, 1), True),
        ((0, 17), True),
        ((1, 0), False),
        ((1, 2), False),
        ((0, 3), False),
    ],
)
def test_cx_follows_the_wiring(
    helium_target: Dict, pair: Tuple[int, int], is_wired: bool
) -> None:
    target = ab_target_to_qiskit_target(helium_target)
    assert target.instruction_supported('cx', pair) is is_wired


def test_cz_follows_the_wiring(helium_target: Dict) -> None:
    cz = {'signature': '__quantum__qis__cz__body:void (%Qubit*, %Qubit*)'}
    target = ab_target_to_qiskit_target(
        {**helium_target, 'instructions': [cz]}
    )
    assert target.instruction_supported('cz', (0, 1))
    assert not target.instruction_supported('cz', (1, 0))


def test_cx_without_connectivity_runs_on_every_pair(
    all_instructions_target: Dict,
) -> None:
    target = ab_target_to_qiskit_target(all_instructions_target)
    assert target.instruction_supported('cx', (1, 0))


def test_cx_with_a_null_connectivity_runs_on_every_pair(
    all_instructions_target: Dict,
) -> None:
    target = ab_target_to_qiskit_target(
        {**all_instructions_target, 'connectivity': None}
    )
    assert target.instruction_supported('cx', (1, 0))


@pytest.mark.parametrize('level', [0, 1, 2, 3])
def test_h_reaches_qir_as_sx(
    helium_target: Dict, requests_mock: Mocker, level: int
) -> None:
    requests_mock.register_uri('GET', '/v1/targets/', json=[helium_target])
    backend = AliceBobRemoteProvider(api_key='foo').get_backend(
        'EMU:18Q:HELIUM'
    )
    c = QuantumCircuit(1, 1)
    c.h(0)
    c.measure(0, 0)
    transpiled = transpile(
        c, backend, optimization_level=level, layout_method='trivial'
    )
    qir = circuit_to_qir(transpiled)
    assert '__quantum__qis__sx__body' in qir
    assert '__quantum__qis__h__body' not in qir
    assert '__quantum__qis__s__' not in qir


@pytest.mark.parametrize('basis', ['prepare_x', 'prepare_y'])
def test_announced_preparation_basis_is_native_but_not_an_instruction(
    all_instructions_target: Dict, basis: str
) -> None:
    target = ab_target_to_qiskit_target(all_instructions_target)
    assert basis in target.native_preparations
    assert basis not in target


@pytest.mark.parametrize('basis', ['prepare_x', 'prepare_y'])
def test_unannounced_preparation_basis_is_not_native(
    helium_target: Dict, basis: str
) -> None:
    target = ab_target_to_qiskit_target(helium_target)
    assert basis not in target.native_preparations


def test_native_preparations_survive_a_copy_of_the_target(
    all_instructions_target: Dict,
) -> None:
    target = ab_target_to_qiskit_target(all_instructions_target)
    copied = pickle.loads(pickle.dumps(deepcopy(target)))
    assert copied.native_preparations == {'prepare_x', 'prepare_y'}


@pytest.mark.parametrize('level', [0, 1, 2, 3])
def test_preparation_marker_never_reaches_the_circuit(
    all_instructions_target: Dict, requests_mock: Mocker, level: int
) -> None:
    requests_mock.register_uri(
        'GET', '/v1/targets/', json=[all_instructions_target]
    )
    backend = AliceBobRemoteProvider(api_key='foo').get_backend(
        all_instructions_target['name']
    )
    c = QuantumCircuit(2, 2)
    c.initialize('+', 0)
    c.initialize('r', 1)
    c.cx(0, 1)
    c.measure([0, 1], [0, 1])
    transpiled = transpile(c, backend, optimization_level=level)
    assert not {'prepare_x', 'prepare_y'} & set(transpiled.count_ops())


@pytest.mark.parametrize('state', ['+', '-', 'r', 'l'])
def test_xy_preparation_gives_the_requested_state(
    helium_target: Dict, state: str
) -> None:
    c = QuantumCircuit(1)
    c.initialize(state, 0)
    lowered = _lower(helium_target, c)
    assert lowered.data[0].operation.params[0] in {'0', '1'}
    assert _evolve_after_preparation(lowered).equiv(
        Statevector.from_label(state)
    )


@pytest.mark.parametrize(
    'basis, state, bit',
    [
        ('x', '+', '0'),
        ('x', '-', '1'),
        ('x_destructive', '+', '0'),
        ('x_destructive', '-', '1'),
        ('y', 'r', '0'),
        ('y', 'l', '1'),
    ],
)
def test_xy_measurement_reads_the_basis_eigenstate(
    helium_target: Dict, basis: str, state: str, bit: str
) -> None:
    c = QuantumCircuit(1, 1)
    getattr(c, f'measure_{basis}')(0, 0)
    *rotations, measure = _lower(helium_target, c).data
    assert measure.operation.name == 'measure'
    rotated = Statevector.from_label(state)
    for instruction in rotations:
        rotated = rotated.evolve(instruction.operation)
    assert rotated.probabilities_dict() == pytest.approx({bit: 1.0})


@pytest.mark.parametrize('level', [0, 1, 2, 3])
@pytest.mark.parametrize(
    'operation',
    ['+', '-', 'r', 'l', 'measure_x', 'measure_x_destructive', 'measure_y'],
)
def test_xy_basis_costs_one_q(
    helium_target: Dict, requests_mock: Mocker, operation: str, level: int
) -> None:
    c = QuantumCircuit(1, 1)
    if operation.startswith('measure'):
        getattr(c, operation)(0, 0)
    else:
        c.initialize(operation, 0)
        c.measure(0, 0)
    transpiled = transpile(
        c,
        _helium_backend(helium_target, requests_mock),
        optimization_level=level,
    )
    ops = transpiled.count_ops()
    assert ops.get('sx', 0) == 1
    assert set(ops) <= {'initialize', 'sx', 'rz', 'x', 'measure'}
    calls = re.findall(
        r'call \w+ @__quantum__qis__(\w+?)__body', circuit_to_qir(transpiled)
    )
    assert set(calls) <= {'sx', 'rz', 'x', 'cnot', 'prepare_z', 'mz'}


@pytest.mark.parametrize('basis, state', [('x', '+'), ('y', 'r')])
def test_announced_xy_basis_is_kept(
    helium_target: Dict, requests_mock: Mocker, basis: str, state: str
) -> None:
    helium_target['instructions'] += [
        {
            'signature': f'__quantum__qis__prepare_{basis}__body:void (i1, %Qubit*)'
        },
        {
            'signature': f'__quantum__qis__m{basis}__body:void (%Qubit*, %Result*)'
        },
    ]
    c = QuantumCircuit(1, 1)
    c.initialize(state, 0)
    getattr(c, f'measure_{basis}')(0, 0)
    lowered = _lower(helium_target, c)
    assert [i.operation.name for i in lowered.data] == [
        'initialize',
        f'measure_{basis}',
    ]
    transpiled = transpile(
        c, _helium_backend(helium_target, requests_mock), optimization_level=0
    )
    calls = re.findall(
        r'call \w+ @__quantum__qis__(\w+?)__body', circuit_to_qir(transpiled)
    )
    assert calls == [f'prepare_{basis}', f'm{basis}']


def _destructive_x_backend(helium_target: Dict, requests_mock: Mocker):
    helium_target['instructions'].append(
        {
            'signature': (
                '__quantum__qis__mx_destructive__body:void (%Qubit*, %Result*)'
            )
        }
    )
    return _helium_backend(helium_target, requests_mock)


@pytest.mark.parametrize('level', [0, 1, 2, 3])
@pytest.mark.parametrize('measure', ['measure_x', 'measure_x_destructive'])
def test_x_measurement_is_the_announced_destructive_one(
    helium_target: Dict, requests_mock: Mocker, measure: str, level: int
) -> None:
    c = QuantumCircuit(1, 1)
    getattr(c, measure)(0, 0)
    transpiled = transpile(
        c,
        _destructive_x_backend(helium_target, requests_mock),
        optimization_level=level,
    )
    assert [i.operation.name for i in transpiled.data] == [
        'initialize',
        'measure_x_destructive',
    ]
    calls = re.findall(
        r'call \w+ @__quantum__qis__(\w+?)__body', circuit_to_qir(transpiled)
    )
    assert calls == ['prepare_z', 'mx_destructive']


@pytest.mark.parametrize('level', [0, 1, 2, 3])
@pytest.mark.parametrize('measure', ['measure_x', 'measure_x_destructive'])
def test_gate_after_a_destructive_measurement_is_refused(
    helium_target: Dict, requests_mock: Mocker, measure: str, level: int
) -> None:
    c = QuantumCircuit(1, 2)
    getattr(c, measure)(0, 0)
    c.x(0)
    c.measure(0, 1)
    backend = _destructive_x_backend(helium_target, requests_mock)
    with pytest.raises(
        TranspilerError,
        match='The x on physical qubit 0 follows the destructive measurement',
    ):
        transpile(c, backend, optimization_level=level)


def test_refusal_names_the_qubit_of_the_destructive_measurement(
    helium_target: Dict, requests_mock: Mocker
) -> None:
    c = QuantumCircuit(6, 1)
    c.x(4)
    c.measure_x_destructive(5, 0)
    c.x(5)
    backend = _destructive_x_backend(helium_target, requests_mock)
    with pytest.raises(TranspilerError, match='on physical qubit 5 follows'):
        transpile(c, backend, optimization_level=0)


@pytest.mark.parametrize(
    'after, operation',
    [
        (lambda c: c.measure(0, 1), 'measure'),
        (lambda c: c.measure_x_destructive(0, 1), 'measure_x_destructive'),
        (lambda c: c.cx(0, 1), 'cx'),
        (lambda c: c.prepare_state('1', 0), 'state_preparation'),
    ],
    ids=['measure', 'measure_x_destructive', 'cx', 'prepare_state'],
)
def test_each_operation_after_a_destructive_measurement_is_refused(
    helium_target: Dict,
    requests_mock: Mocker,
    after: Callable[[QuantumCircuit], Any],
    operation: str,
) -> None:
    c = QuantumCircuit(2, 2)
    c.measure_x_destructive(0, 0)
    after(c)
    backend = _destructive_x_backend(helium_target, requests_mock)
    with pytest.raises(
        TranspilerError, match=f'The {operation} on physical qubit 0 follows'
    ):
        transpile(c, backend, optimization_level=0)


def test_preparation_or_delay_can_follow_a_destructive_measurement(
    helium_target: Dict, requests_mock: Mocker
) -> None:
    c = QuantumCircuit(2, 3)
    c.measure_x_destructive(0, 0)
    c.delay(8, 0, unit='ns')
    c.barrier(0)
    c.initialize('1', 0)
    c.x(0)
    c.measure(0, 1)
    c.x(1)
    c.measure(1, 2)
    transpiled = transpile(
        c,
        _destructive_x_backend(helium_target, requests_mock),
        optimization_level=0,
    )
    assert [i.name for i in _on_qubit(transpiled, 0)] == [
        'initialize',
        'measure_x_destructive',
        'delay',
        'barrier',
        'initialize',
        'x',
        'measure',
    ]


def test_reset_can_follow_a_destructive_measurement(
    helium_target: Dict, requests_mock: Mocker
) -> None:
    c = QuantumCircuit(1, 2)
    c.measure_x_destructive(0, 0)
    c.reset(0)
    c.x(0)
    c.measure(0, 1)
    transpiled = transpile(
        c,
        _destructive_x_backend(helium_target, requests_mock),
        optimization_level=0,
    )
    assert transpiled.count_ops()['measure_x_destructive'] == 1


def test_operation_inside_a_custom_instruction_is_refused(
    helium_target: Dict, requests_mock: Mocker
) -> None:
    block = QuantumCircuit(1, 1, name='block')
    block.measure_x_destructive(0, 0)
    block.x(0)
    c = QuantumCircuit(1, 1)
    c.append(block.to_instruction(), [0], [0])
    backend = _destructive_x_backend(helium_target, requests_mock)
    with pytest.raises(
        TranspilerError, match='follows the destructive measurement'
    ):
        transpile(c, backend, optimization_level=0)


def test_gate_after_measure_x_destructive_is_refused_without_the_native_one(
    helium_target: Dict, requests_mock: Mocker
) -> None:
    c = QuantumCircuit(1, 2)
    c.measure_x_destructive(0, 0)
    c.x(0)
    c.measure(0, 1)
    backend = _helium_backend(helium_target, requests_mock)
    with pytest.raises(
        TranspilerError,
        match='The x on physical qubit 0 follows the destructive measurement',
    ):
        transpile(c, backend, optimization_level=0)


def _aer_counts(circuit: QuantumCircuit) -> Dict[str, int]:
    backend = AerSimulator()
    job = backend.run(
        transpile(circuit, backend, optimization_level=0), shots=20
    )
    return job.result().get_counts()


def _routed_circuit(states: str, barrier: bool) -> QuantumCircuit:
    c = QuantumCircuit(3, 3)
    c.initialize(states)
    c.cx(0, 2)
    if barrier:
        c.barrier()
    for qubit in range(3):
        c.measure_x(qubit, qubit)
    return c


def test_routing_swap_after_a_measurement_and_a_delay_is_refused(
    helium_target: Dict, requests_mock: Mocker
) -> None:
    c = _routed_circuit('-+-', barrier=False)
    c.delay(8, 1, unit='ns')
    backend = _destructive_x_backend(helium_target, requests_mock)
    with pytest.raises(
        TranspilerError,
        match=(
            'The swap on physical qubit 1 follows the destructive '
            'measurement measure_x_destructive.*put a barrier on all the '
            'qubits before the measurements'
        ),
    ):
        transpile(c, backend, optimization_level=0, layout_method='trivial')


@pytest.mark.parametrize('level', [0, 1, 2, 3])
@pytest.mark.parametrize('states', ['-+-', '+--', '--+'])
def test_routing_keeps_the_final_x_measurements_with_no_barrier(
    helium_target: Dict, requests_mock: Mocker, states: str, level: int
) -> None:
    c = _routed_circuit(states, barrier=False)
    transpiled = transpile(
        c,
        _destructive_x_backend(helium_target, requests_mock),
        optimization_level=level,
        layout_method='trivial',
    )
    assert transpiled.count_ops()['measure_x_destructive'] == 3
    expected = _aer_counts(c)
    assert len(expected) == 1
    assert _aer_counts(transpiled) == expected


@pytest.mark.parametrize('level', [0, 1, 2, 3])
def test_star_circuit_with_final_x_measurements_passes_the_validation(
    helium_target: Dict, requests_mock: Mocker, level: int
) -> None:
    c = QuantumCircuit(4, 4)
    c.h(0)
    for target in range(1, 4):
        c.cx(0, target)
    for qubit in range(4):
        c.measure_x(qubit, qubit)
    backend = _destructive_x_backend(helium_target, requests_mock)
    for seed in range(10):
        transpiled = transpile(
            c, backend, optimization_level=level, seed_transpiler=seed
        )
        assert transpiled.count_ops()['measure_x_destructive'] == 4
        program = load_qir(circuit_to_qir(transpiled))
        assert helium_description().validate_program(program) == []


@pytest.mark.parametrize('level', [0, 1, 2, 3])
@pytest.mark.parametrize('states', ['-+-', '+--', '--+'])
def test_barrier_keeps_the_routing_before_the_final_x_measurements(
    helium_target: Dict, requests_mock: Mocker, states: str, level: int
) -> None:
    c = _routed_circuit(states, barrier=True)
    transpiled = transpile(
        c,
        _destructive_x_backend(helium_target, requests_mock),
        optimization_level=level,
        layout_method='trivial',
    )
    assert transpiled.count_ops()['measure_x_destructive'] == 3
    expected = _aer_counts(c)
    assert len(expected) == 1
    assert _aer_counts(transpiled) == expected


@pytest.mark.parametrize('level', [0, 1, 2, 3])
def test_swap_moves_the_qubit_with_no_state(
    helium_target: Dict, requests_mock: Mocker, level: int
) -> None:
    c = QuantumCircuit(2, 2)
    c.x(1)
    c.measure_x_destructive(0, 0)
    c.swap(0, 1)
    c.measure(0, 1)
    transpiled = transpile(
        c,
        _destructive_x_backend(helium_target, requests_mock),
        optimization_level=level,
    )
    assert {key[0] for key in _aer_counts(transpiled)} == {'1'}


@pytest.mark.parametrize('level', [0, 1, 2, 3])
def test_gate_after_a_swap_with_a_measured_qubit_is_refused(
    helium_target: Dict, requests_mock: Mocker, level: int
) -> None:
    c = QuantumCircuit(2, 2)
    c.measure_x_destructive(0, 0)
    c.swap(0, 1)
    c.x(1)
    c.measure(1, 1)
    backend = _destructive_x_backend(helium_target, requests_mock)
    with pytest.raises(
        TranspilerError,
        match=r'The x on physical qubit \d+ follows the destructive',
    ):
        transpile(c, backend, optimization_level=level)


def test_refusal_names_the_measured_qubit_of_a_two_qubit_gate(
    helium_target: Dict, requests_mock: Mocker
) -> None:
    c = QuantumCircuit(2, 1)
    c.measure_x_destructive(1, 0)
    c.cx(0, 1)
    backend = _destructive_x_backend(helium_target, requests_mock)
    with pytest.raises(
        TranspilerError, match='The cx on physical qubit 1 follows'
    ):
        transpile(c, backend, optimization_level=0)


def test_measure_x_destructive_runs_as_the_announced_measure_x(
    helium_target: Dict, requests_mock: Mocker
) -> None:
    helium_target['instructions'].append(
        {'signature': '__quantum__qis__mx__body:void (%Qubit*, %Result*)'}
    )
    c = QuantumCircuit(1, 1)
    c.measure_x_destructive(0, 0)
    transpiled = transpile(
        c, _helium_backend(helium_target, requests_mock), optimization_level=0
    )
    assert [i.operation.name for i in transpiled.data] == [
        'initialize',
        'measure_x',
    ]


def test_measure_x_is_kept_on_a_target_with_both_x_measurements(
    helium_target: Dict, requests_mock: Mocker
) -> None:
    helium_target['instructions'].append(
        {'signature': '__quantum__qis__mx__body:void (%Qubit*, %Result*)'}
    )
    c = QuantumCircuit(1, 1)
    c.measure_x(0, 0)
    transpiled = transpile(
        c,
        _destructive_x_backend(helium_target, requests_mock),
        optimization_level=0,
    )
    assert [i.operation.name for i in transpiled.data] == [
        'initialize',
        'measure_x',
    ]


def test_measure_x_is_destructive_on_a_target_without_q(
    h_t_target: Dict, requests_mock: Mocker
) -> None:
    h_t_target['instructions'] += [
        {'signature': '__quantum__qis__prepare_z__body:void (i1, %Qubit*)'},
        {
            'signature': (
                '__quantum__qis__mx_destructive__body:void (%Qubit*, %Result*)'
            )
        },
    ]
    c = QuantumCircuit(1, 1)
    c.measure_x(0, 0)
    transpiled = transpile(
        c, _helium_backend(h_t_target, requests_mock), optimization_level=0
    )
    assert [i.operation.name for i in transpiled.data] == [
        'initialize',
        'measure_x_destructive',
    ]


@pytest.mark.parametrize('level', [0, 1, 2, 3])
def test_preparation_marker_is_not_a_synthesis_gate(
    h_t_target: Dict, requests_mock: Mocker, level: int
) -> None:
    h_t_target['instructions'] += [
        {'signature': '__quantum__qis__prepare_z__body:void (i1, %Qubit*)'},
        {'signature': '__quantum__qis__prepare_x__body:void (i1, %Qubit*)'},
        {'signature': '__quantum__qis__mz__body:void (%Qubit*, %Result*)'},
    ]
    c = QuantumCircuit(1, 1)
    c.rx(0.7, 0)
    c.measure(0, 0)
    transpiled = transpile(
        c, _helium_backend(h_t_target, requests_mock), optimization_level=level
    )
    assert set(transpiled.count_ops()) <= {'initialize', 'h', 't', 'measure'}


def _reversal_warnings(
    helium_target: Dict,
    requests_mock: Mocker,
    circuit: QuantumCircuit,
    level: int,
) -> List[str]:
    backend = _helium_backend(helium_target, requests_mock)
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter('always')
        transpile(
            circuit,
            backend,
            optimization_level=level,
            layout_method='trivial',
        )
    return [
        str(w.message) for w in caught if 'Reversed the cx' in str(w.message)
    ]


@pytest.mark.parametrize('level', [0, 1, 2, 3])
def test_reversed_cx_warns_once_with_each_pair(
    helium_target: Dict, requests_mock: Mocker, level: int
) -> None:
    c = QuantumCircuit(4)
    c.cx(1, 0)
    c.cx(2, 1)
    c.cx(1, 0)
    c.cx(3, 2)
    assert _reversal_warnings(helium_target, requests_mock, c, level) == [
        'Reversed the cx on physical qubits (1, 0) x2, (3, 2) to match the '
        'wiring.'
    ]


def _q_warnings(caught: List[warnings.WarningMessage]) -> List[str]:
    return [str(w.message) for w in caught if 'Q gate' in str(w.message)]


@pytest.mark.parametrize(
    'level, message',
    [
        (
            0,
            'The transpiled circuit holds 2 Q gates (sx). A Q gate breaks '
            'the noise bias of a cat qubit.',
        ),
        (1, None),
        (2, None),
        (3, None),
    ],
)
def test_transpile_warns_with_the_final_count_of_q_gates(
    helium_target: Dict,
    requests_mock: Mocker,
    level: int,
    message: Optional[str],
) -> None:
    c = QuantumCircuit(1)
    c.sx(0)
    c.sx(0)
    backend = _helium_backend(helium_target, requests_mock)
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter('always')
        transpile(c, backend, optimization_level=level)
    assert _q_warnings(caught) == ([message] if message else [])


def test_transpile_warns_about_one_q_gate(
    helium_target: Dict, requests_mock: Mocker
) -> None:
    c = QuantumCircuit(1)
    c.h(0)
    backend = _helium_backend(helium_target, requests_mock)
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter('always')
        transpile(c, backend, optimization_level=0)
    assert _q_warnings(caught) == [
        'The transpiled circuit holds 1 Q gate (sx). A Q gate breaks the '
        'noise bias of a cat qubit.'
    ]


def test_transpile_warns_about_q_gates_at_each_transpilation(
    helium_target: Dict, requests_mock: Mocker
) -> None:
    c = QuantumCircuit(1)
    c.h(0)
    backend = _helium_backend(helium_target, requests_mock)
    with warnings.catch_warnings(record=True) as caught:
        transpile(c, backend, optimization_level=0)
        transpile(c, backend, optimization_level=0)
    assert len(_q_warnings(caught)) == 2


def test_a_filter_on_the_provider_module_silences_the_q_gate_warning(
    helium_target: Dict, requests_mock: Mocker
) -> None:
    c = QuantumCircuit(1)
    c.h(0)
    backend = _helium_backend(helium_target, requests_mock)
    with warnings.catch_warnings(record=True) as caught:
        warnings.filterwarnings('ignore', module='qiskit_alice_bob_provider')
        transpile(c, backend, optimization_level=0)
    assert _q_warnings(caught) == []


def test_transpile_warns_at_each_rounded_delay(
    helium_target: Dict, requests_mock: Mocker
) -> None:
    c = QuantumCircuit(1)
    c.initialize('0', 0)
    c.delay(7.5, 0, unit='ns')
    c.delay(7.5, 0, unit='ns')
    backend = _helium_backend(helium_target, requests_mock)
    with warnings.catch_warnings(record=True) as caught:
        transpile(c, backend, optimization_level=0)
    rounded = [w for w in caught if 'Rounded the delay' in str(w.message)]
    assert len(rounded) == 2


def test_run_warns_with_the_count_of_q_gates(
    helium_target: Dict, successful_job: Mocker
) -> None:
    successful_job.register_uri('GET', '/v1/targets/', json=[helium_target])
    backend = AliceBobRemoteProvider(api_key='foo').get_backend(
        helium_target['name']
    )
    c = QuantumCircuit(1, 1)
    c.initialize('0', 0)
    c.sx(0)
    c.sx(0)
    c.measure(0, 0)
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter('always')
        backend.run(c)
    assert _q_warnings(caught) == [
        'The circuit sent to EMU:18Q:HELIUM holds 2 Q gates (sx). A Q gate '
        'breaks the noise bias of a cat qubit.'
    ]


def test_run_counts_the_q_gates_inside_a_block(
    helium_target: Dict, successful_job: Mocker
) -> None:
    successful_job.register_uri('GET', '/v1/targets/', json=[helium_target])
    backend = AliceBobRemoteProvider(api_key='foo').get_backend(
        helium_target['name']
    )
    c = QuantumCircuit(1, 1)
    c.initialize('0', 0)
    c.measure(0, 0)
    with c.if_test((c.clbits[0], 1)):
        c.sx(0)
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter('always')
        backend.run(c)
    assert _q_warnings(caught) == [
        'The circuit sent to EMU:18Q:HELIUM holds 1 Q gate (sx). A Q gate '
        'breaks the noise bias of a cat qubit.'
    ]


def test_run_gives_no_q_warning_on_a_target_without_q(
    successful_job: Mocker,
) -> None:
    backend = AliceBobRemoteProvider(api_key='foo').get_backend('H')
    c = QuantumCircuit(1, 1)
    c.sx(0)
    c.measure(0, 0)
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter('always')
        backend.run(c)
    assert _q_warnings(caught) == []


@pytest.mark.parametrize('level', [0, 1, 2, 3])
def test_wired_cx_gives_no_reversal_warning(
    helium_target: Dict, requests_mock: Mocker, level: int
) -> None:
    c = QuantumCircuit(2)
    c.cx(0, 1)
    assert _reversal_warnings(helium_target, requests_mock, c, level) == []


def _ring_backend(helium_target: Dict, requests_mock: Mocker):
    """A Helium backend cut to a directed ring of 4 qubits, small enough to
    compute the unitary of a transpiled circuit."""
    ring = {
        **helium_target,
        'numQubits': 4,
        'connectivity': [
            [even, (even + step) % 4] for even in (0, 2) for step in (1, -1)
        ],
    }
    return _helium_backend(ring, requests_mock)


def _on_qubit(circuit: QuantumCircuit, qubit: int) -> List[Any]:
    """The instructions that act on one qubit, in circuit order."""
    return [
        instruction
        for instruction in circuit.data
        if qubit in {circuit.find_bit(q).index for q in instruction.qubits}
    ]


def _wire(circuit: QuantumCircuit, qubit: int) -> List[Tuple[Any, ...]]:
    """The gates on one qubit, in circuit order, without preparations and
    measurements."""
    return [
        (instruction.name, *instruction.operation.params)
        for instruction in _on_qubit(circuit, qubit)
        if instruction.name not in {'initialize', 'measure'}
    ]


def _cx_pairs(circuit: QuantumCircuit) -> List[Tuple[int, ...]]:
    return [
        tuple(circuit.find_bit(qubit).index for qubit in instruction.qubits)
        for instruction in circuit.data
        if instruction.operation.name == 'cx'
    ]


def _rz(angle: float) -> Tuple[Any, ...]:
    return ('rz', pytest.approx(angle))


_SX = ('sx',)
_X = ('x',)
_CX = ('cx',)
_H = [_rz(pi / 2), _SX, _rz(pi / 2)]


@pytest.mark.parametrize(
    'gate, form',
    [
        ('h', _H),
        ('s', [_rz(pi / 2)]),
        ('sdg', [_rz(-pi / 2)]),
        ('t', [_rz(pi / 4)]),
        ('tdg', [_rz(-pi / 4)]),
        ('z', [_rz(pi)]),
        ('y', [_rz(pi), _X]),
    ],
)
def test_single_qubit_gate_has_its_native_form_at_level_0(
    helium_target: Dict,
    requests_mock: Mocker,
    gate: str,
    form: List[Tuple[Any, ...]],
) -> None:
    c = QuantumCircuit(1)
    getattr(c, gate)(0)
    transpiled = transpile(
        c, _helium_backend(helium_target, requests_mock), optimization_level=0
    )
    assert _wire(transpiled, 0) == form


_ROTATION_ANGLES = [0, pi / 2, -pi / 2, pi, 0.3, 0.3 + 2 * pi, -3 * pi]


@pytest.mark.parametrize('theta', _ROTATION_ANGLES)
def test_x_rotation_has_one_form_at_level_0(
    helium_target: Dict, requests_mock: Mocker, theta: float
) -> None:
    c = QuantumCircuit(4)
    c.rx(theta, 0)
    transpiled = transpile(
        c, _ring_backend(helium_target, requests_mock), optimization_level=0
    )
    assert _wire(transpiled, 0) == [
        _rz(pi / 2),
        _SX,
        _rz(theta - pi),
        _SX,
        _rz(pi / 2),
    ]
    assert _unitary(transpiled) == Operator(c)


@pytest.mark.parametrize('theta', _ROTATION_ANGLES)
def test_y_rotation_has_one_form_at_level_0(
    helium_target: Dict, requests_mock: Mocker, theta: float
) -> None:
    c = QuantumCircuit(4)
    c.ry(theta, 0)
    transpiled = transpile(
        c, _ring_backend(helium_target, requests_mock), optimization_level=0
    )
    assert _wire(transpiled, 0) == [_SX, _rz(theta - pi), _SX, _rz(pi)]
    assert _unitary(transpiled) == Operator(c)


def test_sxdg_has_its_native_form_at_level_0(
    helium_target: Dict, requests_mock: Mocker
) -> None:
    c = QuantumCircuit(4)
    c.sxdg(0)
    transpiled = transpile(
        c, _ring_backend(helium_target, requests_mock), optimization_level=0
    )
    assert _wire(transpiled, 0) == [_rz(pi), _SX, _rz(pi)]
    assert _unitary(transpiled) == Operator(c)


@pytest.mark.parametrize('level', [1, 2, 3])
@pytest.mark.parametrize('rotation', ['rx', 'ry'])
@pytest.mark.parametrize(
    'theta, q_gates', [(0, 0), (pi / 2, 1), (-pi / 2, 1), (pi, 0)]
)
def test_quarter_turn_rotation_has_the_fewest_q_gates_above_level_0(
    helium_target: Dict,
    requests_mock: Mocker,
    rotation: str,
    theta: float,
    q_gates: int,
    level: int,
) -> None:
    c = QuantumCircuit(4)
    getattr(c, rotation)(theta, 0)
    transpiled = transpile(
        c,
        _ring_backend(helium_target, requests_mock),
        optimization_level=level,
    )
    assert transpiled.count_ops().get('sx', 0) == q_gates
    assert _unitary(transpiled) == Operator(c)


@pytest.mark.parametrize(
    'rotation, form',
    [
        ('rx', [_rz(pi / 2), _SX, _rz(0.3 - pi), _SX, _rz(pi / 2)]),
        ('ry', [_SX, _rz(0.3 - pi), _SX, _rz(pi)]),
    ],
)
def test_rotation_with_a_parameter_has_the_form_of_a_value(
    helium_target: Dict,
    requests_mock: Mocker,
    rotation: str,
    form: List[Tuple[Any, ...]],
) -> None:
    theta = Parameter('theta')
    c = QuantumCircuit(4)
    getattr(c, rotation)(theta, 0)
    transpiled = transpile(
        c, _ring_backend(helium_target, requests_mock), optimization_level=0
    )
    bound = transpiled.assign_parameters({theta: 0.3})
    assert _wire(bound, 0) == form
    assert _unitary(bound) == Operator(c.assign_parameters({theta: 0.3}))


def test_x_rotation_is_kept_on_a_target_that_has_it(
    helium_target: Dict, requests_mock: Mocker
) -> None:
    helium_target['instructions'].append(
        {'signature': '__quantum__qis__rx__body:void (double, %Qubit*)'}
    )
    c = QuantumCircuit(1)
    c.rx(0.3, 0)
    transpiled = transpile(
        c, _helium_backend(helium_target, requests_mock), optimization_level=0
    )
    assert _wire(transpiled, 0) == [('rx', pytest.approx(0.3))]


def test_y_rotation_is_kept_on_a_target_that_has_it(
    helium_target: Dict, requests_mock: Mocker
) -> None:
    helium_target['instructions'].append(
        {'signature': '__quantum__qis__ry__body:void (double, %Qubit*)'}
    )
    c = QuantumCircuit(1)
    c.ry(0.3, 0)
    transpiled = transpile(
        c, _helium_backend(helium_target, requests_mock), optimization_level=0
    )
    assert _wire(transpiled, 0) == [('ry', pytest.approx(0.3))]


@pytest.mark.parametrize(
    'gate, qubits, wire_0, wire_1',
    [
        ('cx', (1, 0), _H + [_CX] + _H, _H + [_CX] + _H),
        ('cz', (0, 1), [_CX], _H + [_CX] + _H),
        ('cz', (1, 0), [_CX], _H + [_CX] + _H),
        (
            'swap',
            (0, 1),
            [_CX] + _H + [_CX] + _H + [_CX],
            [_CX] + _H + [_CX] + _H + [_CX],
        ),
        (
            'swap',
            (1, 0),
            [_CX] + _H + [_CX] + _H + [_CX],
            [_CX] + _H + [_CX] + _H + [_CX],
        ),
    ],
)
def test_two_qubit_gate_has_its_native_form_at_level_0(
    helium_target: Dict,
    requests_mock: Mocker,
    gate: str,
    qubits: Tuple[int, int],
    wire_0: List[Tuple[Any, ...]],
    wire_1: List[Tuple[Any, ...]],
) -> None:
    c = QuantumCircuit(2)
    getattr(c, gate)(*qubits)
    with warnings.catch_warnings():
        warnings.simplefilter('ignore')
        transpiled = transpile(
            c,
            _helium_backend(helium_target, requests_mock),
            optimization_level=0,
        )
    assert _wire(transpiled, 0) == wire_0
    assert _wire(transpiled, 1) == wire_1
    assert set(_cx_pairs(transpiled)) == {(0, 1)}


@pytest.mark.parametrize('level', [0, 1])
@pytest.mark.parametrize('qubits', [(0, 1), (1, 0), (2, 1), (1, 2)])
def test_swap_reverses_one_cx(
    helium_target: Dict,
    requests_mock: Mocker,
    qubits: Tuple[int, int],
    level: int,
) -> None:
    c = QuantumCircuit(4)
    c.swap(*qubits)
    with warnings.catch_warnings():
        warnings.simplefilter('ignore')
        transpiled = transpile(
            c,
            _ring_backend(helium_target, requests_mock),
            optimization_level=level,
        )
    ops = transpiled.count_ops()
    assert (ops['cx'], ops['sx']) == (3, 4)
    assert _unitary(transpiled) == Operator(c)


@pytest.mark.parametrize('seed', [0, 1, 2])
def test_swap_from_the_routing_reverses_one_cx(
    helium_target: Dict, requests_mock: Mocker, seed: int
) -> None:
    c = QuantumCircuit(18)
    c.swap(0, 2)
    with warnings.catch_warnings():
        warnings.simplefilter('ignore')
        transpiled = transpile(
            c,
            _helium_backend(helium_target, requests_mock),
            optimization_level=0,
            seed_transpiler=seed,
        )
    ops = transpiled.count_ops()
    assert (ops['cx'], ops['sx']) == (6, 8)


@pytest.mark.parametrize('level', [0, 1, 2, 3])
def test_reset_becomes_a_preparation_of_zero(
    helium_target: Dict, requests_mock: Mocker, level: int
) -> None:
    c = QuantumCircuit(1, 1)
    c.x(0)
    c.reset(0)
    c.measure(0, 0)
    transpiled = transpile(
        c,
        _helium_backend(helium_target, requests_mock),
        optimization_level=level,
    )
    assert 'reset' not in transpiled.count_ops()
    preparations = [
        i.operation.params for i in transpiled.data if i.name == 'initialize'
    ]
    assert preparations[-1] == ['0']


@pytest.mark.parametrize('level', [0, 1, 2, 3])
@pytest.mark.parametrize('state', ['1', '+', [0.6, 0.8]])
def test_state_preparation_follows_a_preparation_of_zero(
    helium_target: Dict, requests_mock: Mocker, level: int, state: Any
) -> None:
    c = QuantumCircuit(1, 1)
    c.prepare_state(state, 0)
    c.measure(0, 0)
    with warnings.catch_warnings():
        warnings.simplefilter('ignore')
        transpiled = transpile(
            c,
            _helium_backend(helium_target, requests_mock),
            optimization_level=level,
        )
    first = _on_qubit(transpiled, 0)[0]
    assert (first.name, first.operation.params) == ('initialize', ['0'])
    program = load_qir(circuit_to_qir(transpiled))
    assert helium_description().validate_program(program) == []


def test_native_circuit_is_kept_at_level_0(
    helium_target: Dict, requests_mock: Mocker
) -> None:
    c = QuantumCircuit(2, 1)
    c.initialize('0', 0)
    c.initialize('1', 1)
    c.x(0)
    c.sx(0)
    c.rz(0.3, 1)
    c.cx(0, 1)
    c.delay(16, 0, unit='ns')
    c.measure(1, 0)
    transpiled = transpile(
        c, _helium_backend(helium_target, requests_mock), optimization_level=0
    )

    def operations(circuit: QuantumCircuit, qubit: int) -> List[Tuple]:
        return [
            (i.name, *(circuit.find_bit(q).index for q in i.qubits))
            for i in _on_qubit(circuit, qubit)
        ]

    for qubit in (0, 1):
        assert operations(transpiled, qubit) == operations(c, qubit)


def test_initialize_splits_one_qubit_at_a_time(
    helium_target: Dict, requests_mock: Mocker
) -> None:
    helium_target['instructions'].append(
        {'signature': '__quantum__qis__prepare_x__body:void (i1, %Qubit*)'}
    )
    c = QuantumCircuit(3)
    c.initialize('+-0', [0, 1, 2])
    transpiled = transpile(
        c, _helium_backend(helium_target, requests_mock), optimization_level=0
    )
    assert sorted(
        (transpiled.find_bit(i.qubits[0]).index, i.operation.params)
        for i in transpiled.data
        if i.name == 'initialize'
    ) == [(0, ['0']), (1, ['-']), (2, ['+'])]


def _unitary(circuit: QuantumCircuit) -> Operator:
    gates = circuit.copy_empty_like()
    for instruction in circuit.data:
        if instruction.operation.name != 'initialize':
            gates.append(instruction)
    return Operator.from_circuit(gates)


@pytest.mark.parametrize('level', [0, 1, 2, 3])
@pytest.mark.parametrize(
    'build', [build for _, build in GATES], ids=[name for name, _ in GATES]
)
def test_translation_keeps_the_unitary(
    helium_target: Dict,
    requests_mock: Mocker,
    build: Callable[[QuantumCircuit], Any],
    level: int,
) -> None:
    c = QuantumCircuit(4)
    build(c)
    with warnings.catch_warnings():
        warnings.simplefilter('ignore')
        transpiled = transpile(
            c,
            _ring_backend(helium_target, requests_mock),
            optimization_level=level,
        )
    assert _unitary(transpiled).equiv(Operator(c))


def test_rotation_inside_a_custom_gate_has_its_native_form(
    helium_target: Dict, requests_mock: Mocker
) -> None:
    custom = QuantumCircuit(1, name='custom')
    custom.rx(pi / 2, 0)
    c = QuantumCircuit(1)
    c.append(custom.to_gate(), [0])
    transpiled = transpile(
        c, _helium_backend(helium_target, requests_mock), optimization_level=0
    )
    assert _wire(transpiled, 0) == [
        _rz(pi / 2),
        _SX,
        _rz(-pi / 2),
        _SX,
        _rz(pi / 2),
    ]


def _physical_qubits(circuit: QuantumCircuit) -> List[int]:
    """The physical qubit of each qubit of the circuit before transpilation."""
    return circuit.layout.initial_index_layout(filter_ancillas=True)


def _reversed_cx_on_5_and_4(c: QuantumCircuit) -> None:
    c.h(5)
    c.cx(5, 4)


def _line_from_3_to_6(c: QuantumCircuit) -> None:
    c.cx(4, 3)
    c.cx(4, 5)
    c.cx(6, 5)


@pytest.mark.parametrize('level', [0, 1, 2, 3])
@pytest.mark.parametrize(
    'build',
    [
        lambda c: c.sx(5),
        lambda c: c.cx(4, 5),
        _reversed_cx_on_5_and_4,
        _line_from_3_to_6,
    ],
    ids=['sx(5)', 'cx(4,5)', 'h(5);cx(5,4)', 'line'],
)
def test_circuit_that_needs_no_swap_keeps_its_qubits(
    helium_target: Dict,
    requests_mock: Mocker,
    build: Callable[[QuantumCircuit], Any],
    level: int,
) -> None:
    c = QuantumCircuit(18)
    build(c)
    with warnings.catch_warnings():
        warnings.simplefilter('ignore')
        transpiled = transpile(
            c,
            _helium_backend(helium_target, requests_mock),
            optimization_level=level,
        )
    assert _physical_qubits(transpiled) == list(range(18))
    used = {c.find_bit(q).index for i in c.data for q in i.qubits}
    assert {
        transpiled.find_bit(q).index
        for i in transpiled.data
        if i.name != 'initialize'
        for q in i.qubits
    } == used


@pytest.mark.parametrize('level', [0, 1, 2, 3])
def test_identity_layout_keeps_the_unitary(
    helium_target: Dict, requests_mock: Mocker, level: int
) -> None:
    c = QuantumCircuit(4)
    c.h(3)
    c.cx(3, 2)
    c.t(2)
    with warnings.catch_warnings():
        warnings.simplefilter('ignore')
        transpiled = transpile(
            c,
            _ring_backend(helium_target, requests_mock),
            optimization_level=level,
        )
    assert _physical_qubits(transpiled) == [0, 1, 2, 3]
    assert _cx_pairs(transpiled) == [(2, 3)]
    assert _unitary(transpiled).equiv(Operator(c))


@pytest.mark.parametrize('level', [0, 1, 2, 3])
def test_measurement_stays_on_its_qubit_and_bit(
    helium_target: Dict, requests_mock: Mocker, level: int
) -> None:
    c = QuantumCircuit(18, 2)
    c.x(7)
    c.measure(7, 1)
    transpiled = transpile(
        c,
        _helium_backend(helium_target, requests_mock),
        optimization_level=level,
    )
    measures = [
        (
            transpiled.find_bit(i.qubits[0]).index,
            transpiled.find_bit(i.clbits[0]).index,
        )
        for i in transpiled.data
        if i.name == 'measure'
    ]
    assert measures == [(7, 1)]


@pytest.mark.parametrize('level', [1, 2, 3])
def test_circuit_that_needs_a_swap_can_move(
    helium_target: Dict, requests_mock: Mocker, level: int
) -> None:
    c = QuantumCircuit(18)
    c.cx(0, 2)
    transpiled = transpile(
        c,
        _helium_backend(helium_target, requests_mock),
        optimization_level=level,
    )
    assert transpiled.count_ops() == {'initialize': 2, 'cx': 1}
    assert transpiled.layout.initial_index_layout(
        filter_ancillas=True
    ) != list(range(18))


@pytest.mark.parametrize('level', [0, 1, 2, 3])
def test_initial_layout_of_the_user_is_kept(
    helium_target: Dict, requests_mock: Mocker, level: int
) -> None:
    c = QuantumCircuit(2)
    c.cx(0, 1)
    transpiled = transpile(
        c,
        _helium_backend(helium_target, requests_mock),
        optimization_level=level,
        initial_layout=[6, 7],
    )
    assert _physical_qubits(transpiled) == [6, 7]
    assert _cx_pairs(transpiled) == [(6, 7)]


@pytest.mark.parametrize('level', [0, 1, 2, 3])
def test_initialize_on_several_qubits_keeps_its_qubits(
    helium_target: Dict, requests_mock: Mocker, level: int
) -> None:
    c = QuantumCircuit(18, 1)
    c.initialize('01+', [5, 6, 7])
    c.measure(6, 0)
    transpiled = transpile(
        c,
        _helium_backend(helium_target, requests_mock),
        optimization_level=level,
    )
    assert _physical_qubits(transpiled) == list(range(18))


def _one_swap(c: QuantumCircuit) -> None:
    c.h(2)
    c.t(3)
    c.swap(2, 3)
    c.cx(3, 2)


def _two_swaps(c: QuantumCircuit) -> None:
    c.h(1)
    c.t(2)
    c.sx(3)
    c.swap(1, 2)
    c.swap(2, 3)
    c.cx(1, 2)


@pytest.mark.parametrize('level', [0, 1, 2, 3])
@pytest.mark.parametrize('build', [_one_swap, _two_swaps])
def test_swap_of_the_user_keeps_the_identity_layout(
    helium_target: Dict,
    requests_mock: Mocker,
    build: Callable[[QuantumCircuit], Any],
    level: int,
) -> None:
    c = QuantumCircuit(4)
    build(c)
    with warnings.catch_warnings():
        warnings.simplefilter('ignore')
        transpiled = transpile(
            c,
            _ring_backend(helium_target, requests_mock),
            optimization_level=level,
        )
    assert _physical_qubits(transpiled) == [0, 1, 2, 3]
    assert _unitary(transpiled).equiv(Operator(c))


@pytest.mark.parametrize('level', [2, 3])
def test_layout_keeps_the_registers_of_the_circuit(
    helium_target: Dict, requests_mock: Mocker, level: int
) -> None:
    c = QuantumCircuit(QuantumRegister(2, 'a'), QuantumRegister(1, 'b'))
    c.sx(2)
    transpiled = transpile(
        c,
        _helium_backend(helium_target, requests_mock),
        optimization_level=level,
    )
    registers = {
        (register.name, register.size)
        for register in transpiled.layout.initial_layout.get_registers()
    }
    assert registers == {('a', 2), ('b', 1), ('ancilla', 15)}


@pytest.mark.parametrize('level', [2, 3])
def test_identity_layout_adds_no_reversal_on_a_target_without_q(
    helium_target: Dict, requests_mock: Mocker, level: int
) -> None:
    helium_target['instructions'] = [
        instruction
        for instruction in helium_target['instructions']
        if '__sx__' not in instruction['signature']
        and '__rz__' not in instruction['signature']
    ]
    c = QuantumCircuit(2, 1)
    c.cx(1, 0)
    c.measure(0, 0)
    transpiled = transpile(
        c,
        _helium_backend(helium_target, requests_mock),
        optimization_level=level,
    )
    assert transpiled.count_ops()['cx'] == 1


@pytest.mark.parametrize('level', [2, 3])
def test_custom_gate_against_the_wiring_transpiles_without_q(
    helium_target: Dict, requests_mock: Mocker, level: int
) -> None:
    helium_target['instructions'] = [
        instruction
        for instruction in helium_target['instructions']
        if '__sx__' not in instruction['signature']
        and '__rz__' not in instruction['signature']
    ]
    reversed_cx = QuantumCircuit(2, name='reversed_cx')
    reversed_cx.cx(1, 0)
    c = QuantumCircuit(6, 2)
    c.cx(4, 3)
    c.append(reversed_cx.to_gate(), [2, 1])
    c.measure([1, 2], [0, 1])
    transpiled = transpile(
        c,
        _helium_backend(helium_target, requests_mock),
        optimization_level=level,
    )
    assert transpiled.count_ops()['cx'] == 2
