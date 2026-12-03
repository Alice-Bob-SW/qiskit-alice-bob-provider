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

from pathlib import Path

import pytest
from pydantic import ValidationError

from qiskit_alice_bob_provider.validation import (
    QubitLifecycle,
    TargetDescription,
    helium_description,
    load_qir,
    validate,
)

_DATA = Path(__file__).parent / 'data' / 'qir'
_NATIVE = [
    'sx',
    'rz',
    'x',
    'cnot',
    'mx_destructive',
    'my',
    'mz',
    'prepare_x',
    'prepare_y',
    'prepare_z',
    'delay',
]


def test_helium_has_its_operations_and_its_ring() -> None:
    helium = helium_description()
    assert helium.num_qubits == 18
    assert [
        signature.split('__')[3] for signature in helium.allowed_qis
    ] == _NATIVE
    assert helium.qubit_lifecycle is QubitLifecycle.STRICT
    assert helium.qnd_z_measurement is True
    assert helium.connectivity is not None
    assert set(helium.connectivity) == {
        (even, (even + step) % 18)
        for even in range(0, 18, 2)
        for step in (1, -1)
    }
    assert len(helium.connectivity) == 18


def test_helium_allows_1_to_100000_shots() -> None:
    shots = helium_description().input_params['nb_shots']
    assert shots['default'] == 1000
    assert shots['constraints'] == [{'min': 1, 'max': 100000}]
    assert helium_description().input_params['memory']['default'] is False


def test_description_refuses_an_unknown_field() -> None:
    fields = helium_description().model_dump()
    fields['simulation'] = {'aer_noise': 'none'}
    with pytest.raises(ValidationError, match='simulation'):
        TargetDescription(**fields)


def test_description_cannot_change() -> None:
    with pytest.raises(ValidationError):
        helium_description().num_qubits = 2


def test_api_target_has_the_shape_of_the_api() -> None:
    target = helium_description().api_target('EMU:18Q:HELIUM_NOISELESS')
    assert set(target) == {
        'name',
        'numQubits',
        'instructions',
        'connectivity',
        'inputParams',
    }
    assert target['name'] == 'EMU:18Q:HELIUM_NOISELESS'
    assert target['numQubits'] == 18
    assert target['instructions'][0] == {
        'signature': '__quantum__qis__sx__body:void (%Qubit*)'
    }
    assert [0, 17] in target['connectivity']
    assert target['inputParams']['nbShots'] == {
        'required': True,
        'default': 1000,
        'type': 'int',
        'constraints': [{'min': 1, 'max': 100000}],
    }


@pytest.mark.parametrize(
    'program',
    ['delay.input.ll', 'single_h.input.ll', 'three_qubits.input.ll'],
)
def test_validate_program_uses_the_fields_of_the_description(
    program: str,
) -> None:
    helium = helium_description()
    text = (_DATA / program).read_text()
    assert helium.connectivity is not None
    assert helium.validate_program(load_qir(text)) == validate(
        load_qir(text),
        list(helium.allowed_qis),
        helium.num_qubits,
        connectivity=frozenset(helium.connectivity),
        qubit_lifecycle=helium.qubit_lifecycle,
        qnd_z_measurement=helium.qnd_z_measurement,
    )


def test_a_description_with_no_wiring_accepts_each_pair() -> None:
    fields = helium_description().model_dump()
    fields['connectivity'] = None
    wired = helium_description()
    free = TargetDescription(**fields)
    text = _qir_with_a_cnot(1, 0)
    assert any(
        'does not wire in this direction' in problem
        for problem in wired.validate_program(load_qir(text))
    )
    assert free.validate_program(load_qir(text)) == []


def _qir_with_a_cnot(control: int, target: int) -> str:
    def qubit(index: int) -> str:
        return f'ptr inttoptr (i64 {index} to ptr)' if index else 'ptr null'

    return f"""
define void @main() #0 {{
entry:
  call void @__quantum__qis__prepare_z__body(i1 false, {qubit(0)})
  call void @__quantum__qis__prepare_z__body(i1 false, {qubit(1)})
  call void @__quantum__qis__cnot__body({qubit(control)}, {qubit(target)})
  call void @__quantum__qis__mz__body({qubit(0)}, ptr null)
  ret void
}}

declare void @__quantum__qis__prepare_z__body(i1, ptr)
declare void @__quantum__qis__cnot__body(ptr, ptr)
declare void @__quantum__qis__mz__body(ptr, ptr)

attributes #0 = {{ "entry_point" "required_num_qubits"="2" "required_num_results"="1" }}
"""
