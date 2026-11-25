import warnings
from typing import Dict

import pytest

from qiskit_alice_bob_provider.remote.qir_to_qiskit import (
    ab_target_to_qiskit_target,
)


def test_single_cat(single_cat_target: Dict) -> None:
    ab_target_to_qiskit_target(single_cat_target)


def test_all_instructions(all_instructions_target: Dict) -> None:
    target = ab_target_to_qiskit_target(all_instructions_target)
    assert 'measure_y' in target


def test_unknown_qis_instruction(all_instructions_target: Dict) -> None:
    all_instructions_target['instructions'].append(
        {'signature': '__quantum__qis__foo__body:void (%Qubit*)'}
    )
    with pytest.warns():
        ab_target_to_qiskit_target(all_instructions_target)


def test_non_qis_instruction(all_instructions_target: Dict) -> None:
    all_instructions_target['instructions'].append(
        {'signature': 'foo:void ()'}
    )
    with pytest.warns():
        ab_target_to_qiskit_target(all_instructions_target)


def test_signature_without_arguments(all_instructions_target: Dict) -> None:
    all_instructions_target['instructions'].append({'signature': 'foo:void'})
    with pytest.warns():
        ab_target_to_qiskit_target(all_instructions_target)


def test_delay_is_in_nanoseconds(single_cat_target: Dict) -> None:
    target = ab_target_to_qiskit_target(single_cat_target)
    assert target.operation_from_name('delay').unit == 'ns'


def test_destructive_x_measurement_is_a_known_signature(
    helium_target: Dict,
) -> None:
    helium_target['instructions'].append(
        {
            'signature': (
                '__quantum__qis__mx_destructive__body:void (%Qubit*, %Result*)'
            )
        }
    )
    with warnings.catch_warnings():
        warnings.simplefilter('error')
        target = ab_target_to_qiskit_target(helium_target)
    assert 'measure_x_destructive' in target.operation_names
