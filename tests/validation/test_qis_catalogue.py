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

import json
import os
import shutil
import subprocess
import sys
from dataclasses import fields
from importlib.resources import files
from pathlib import Path
from typing import Any, Callable

import pytest

from qiskit_alice_bob_provider import validation
from qiskit_alice_bob_provider.validation.qis import (
    QisDefinition,
    QisOperation,
    QisRow,
)

_CATALOGUE = (
    files('qiskit_alice_bob_provider.validation')
    .joinpath('qis_operations.json')
    .read_text()
)
_ROWS = json.loads(_CATALOGUE)


# The operations, written by hand: a change of the catalogue file must
# change this table too.
_EXPECTED = {
    'BARRIER': ('__quantum__qis__barrier__body', (), 'KEEP', False),
    'CCX': (
        '__quantum__qis__ccx__body',
        ('%Qubit*', '%Qubit*', '%Qubit*'),
        'KEEP',
        False,
    ),
    'CNOT': (
        '__quantum__qis__cnot__body',
        ('%Qubit*', '%Qubit*'),
        'KEEP',
        False,
    ),
    'CX': ('__quantum__qis__cx__body', ('%Qubit*', '%Qubit*'), 'KEEP', False),
    'CZ': ('__quantum__qis__cz__body', ('%Qubit*', '%Qubit*'), 'KEEP', False),
    'DELAY': (
        '__quantum__qis__delay__body',
        ('i64', '%Qubit*'),
        'IDLE',
        False,
    ),
    'FLIP': ('__quantum__qis__flip__body', ('%Result*',), 'KEEP', False),
    'H': ('__quantum__qis__h__body', ('%Qubit*',), 'KEEP', False),
    'M': ('__quantum__qis__m__body', ('%Qubit*', '%Result*'), 'KEEP', False),
    'MEASURE': (
        '__quantum__qis__measure__body',
        ('%Qubit*', '%Result*'),
        'KEEP',
        False,
    ),
    'MX': (
        '__quantum__qis__mx__body',
        ('%Qubit*', '%Result*'),
        'MEASURE',
        True,
    ),
    'MX_DESTRUCTIVE': (
        '__quantum__qis__mx_destructive__body',
        ('%Qubit*', '%Result*'),
        'MEASURE',
        True,
    ),
    'MY': (
        '__quantum__qis__my__body',
        ('%Qubit*', '%Result*'),
        'KEEP',
        True,
    ),
    'MZ': (
        '__quantum__qis__mz__body',
        ('%Qubit*', '%Result*'),
        'MEASURE',
        True,
    ),
    'PREPARE_X': (
        '__quantum__qis__prepare_x__body',
        ('i1', '%Qubit*'),
        'PREPARE',
        False,
    ),
    'PREPARE_Y': (
        '__quantum__qis__prepare_y__body',
        ('i1', '%Qubit*'),
        'PREPARE',
        False,
    ),
    'PREPARE_Z': (
        '__quantum__qis__prepare_z__body',
        ('i1', '%Qubit*'),
        'PREPARE',
        False,
    ),
    'READ_RESULT': (
        '__quantum__qis__read_result__body',
        ('%Result*',),
        'KEEP',
        False,
    ),
    'RESET': ('__quantum__qis__reset__body', ('%Qubit*',), 'PREPARE', False),
    'RESET_MEMORY': (
        '__quantum__qis__reset_memory__body',
        ('%Qubit*',),
        'EMPTY',
        False,
    ),
    'RX': ('__quantum__qis__rx__body', ('double', '%Qubit*'), 'KEEP', False),
    'RY': ('__quantum__qis__ry__body', ('double', '%Qubit*'), 'KEEP', False),
    'RZ': ('__quantum__qis__rz__body', ('double', '%Qubit*'), 'KEEP', False),
    'RZZ': (
        '__quantum__qis__rzz__body',
        ('double', '%Qubit*', '%Qubit*'),
        'KEEP',
        False,
    ),
    'S': ('__quantum__qis__s__body', ('%Qubit*',), 'KEEP', False),
    'S_ADJ': ('__quantum__qis__s__adj', ('%Qubit*',), 'KEEP', False),
    'SWAP': (
        '__quantum__qis__swap__body',
        ('%Qubit*', '%Qubit*'),
        'KEEP',
        False,
    ),
    'SX': ('__quantum__qis__sx__body', ('%Qubit*',), 'KEEP', False),
    'T': ('__quantum__qis__t__body', ('%Qubit*',), 'KEEP', False),
    'T_ADJ': ('__quantum__qis__t__adj', ('%Qubit*',), 'KEEP', False),
    'TOFFOLI': (
        '__quantum__qis__toffoli__body',
        ('%Qubit*', '%Qubit*', '%Qubit*'),
        'KEEP',
        False,
    ),
    'X': ('__quantum__qis__x__body', ('%Qubit*',), 'KEEP', False),
    'Y': ('__quantum__qis__y__body', ('%Qubit*',), 'KEEP', False),
    'Z': ('__quantum__qis__z__body', ('%Qubit*',), 'KEEP', False),
}


def test_the_operations_are_the_expected_ones() -> None:
    assert list(QisOperation.__members__) == list(_EXPECTED)


@pytest.mark.parametrize('operation', list(QisOperation), ids=str)
def test_each_operation_has_its_expected_values(
    operation: QisOperation,
) -> None:
    function, arguments, lifecycle, cancels_flip = _EXPECTED[operation.name]
    assert operation.function == function
    assert operation.arguments == arguments
    assert operation.lifecycle.name == lifecycle
    assert operation.cancels_flip is cancels_flip


def test_a_definition_has_the_fields_of_a_row() -> None:
    assert [field.name for field in fields(QisDefinition)] == list(
        QisRow.model_fields
    )


def _import_with_catalogue(tmp_path: Path, text: str | None) -> str:
    """Import the qis module from a copy of the validation package with
    another catalogue file, or with none. Return the standard error."""
    package = tmp_path / 'validation'
    shutil.copytree(
        Path(validation.__file__).parent,
        package,
        ignore=shutil.ignore_patterns('__pycache__'),
    )
    catalogue = package / 'qis_operations.json'
    if text is None:
        catalogue.unlink()
    else:
        catalogue.write_text(text)
    result = subprocess.run(
        [
            sys.executable,
            '-c',
            'import validation.qis as qis; print(qis.__file__)',
        ],
        capture_output=True,
        text=True,
        env={**os.environ, 'PYTHONPATH': str(tmp_path)},
        check=False,
    )
    if result.returncode == 0:
        assert result.stdout.strip() == str(package / 'qis.py')
    return result.stderr


def test_the_copy_of_the_package_imports(tmp_path: Path) -> None:
    assert _import_with_catalogue(tmp_path, _CATALOGUE) == ''


def _with_row(name: str, row: Any) -> str:
    return json.dumps({**_ROWS, name: row})


def _without_row(name: str) -> str:
    return json.dumps({k: v for k, v in _ROWS.items() if k != name})


def _x_row(**fields: Any) -> dict[str, Any]:
    return {**_ROWS['X'], **fields}


@pytest.mark.parametrize(
    'catalogue, errors',
    [
        (
            lambda: _with_row('NEW_GATE', _ROWS['X'] | {'function': 'f'}),
            ['NEW_GATE.function', 'String should match pattern'],
        ),
        (
            lambda: _with_row(
                'NEW_GATE',
                {'function': '__quantum__qis__new__body', 'arguments': []},
            ),
            ["operations with no member: ['NEW_GATE']"],
        ),
        (lambda: _without_row('RZ'), ['has no operation RZ']),
        (
            lambda: _CATALOGUE.replace('{\n', '{\n  "RZ": {},\n', 1),
            ["repeats the keys ['RZ']"],
        ),
        (
            lambda: _with_row('CX', _ROWS['CNOT']),
            ["gives the functions ['__quantum__qis__cnot__body'] to more"],
        ),
        (lambda: _with_row('X', None), ['\nX\n', 'valid dictionary']),
        (
            lambda: _with_row('X', {'arguments': []}),
            ['X.function', 'Field required'],
        ),
        (
            lambda: _with_row('X', _x_row(notes='a row')),
            ['X.notes', 'Extra inputs are not permitted'],
        ),
        (
            lambda: _with_row('X', _x_row(function=5)),
            ['X.function', 'Input should be a valid string'],
        ),
        (
            lambda: _with_row('X', _x_row(arguments='%Qubit*')),
            ['X.arguments', 'Input should be a valid tuple'],
        ),
        (
            lambda: _with_row('X', _x_row(arguments=5)),
            ['X.arguments', 'Input should be a valid tuple'],
        ),
        (
            lambda: _with_row('X', _x_row(arguments=['ptr'])),
            ['X.arguments.0', "Input should be '%Qubit*'"],
        ),
        (
            lambda: _with_row('X', _x_row(lifecycle=['KEEP'])),
            ['X.lifecycle', "Input should be 'KEEP'"],
        ),
        (
            lambda: _with_row('X', _x_row(lifecycle='GONE')),
            ['X.lifecycle', "Input should be 'KEEP'"],
        ),
        (
            lambda: _with_row('X', _x_row(cancels_flip='yes')),
            ['X.cancels_flip', 'Input should be a valid boolean'],
        ),
        (lambda: '[]', ['catalogue file is not valid', 'valid dictionary']),
        (lambda: None, ['has no qis_operations.json']),
    ],
    ids=[
        'not a QIS function',
        'row with no member',
        'member with no row',
        'repeated key',
        'function of two operations',
        'row not an object',
        'missing key',
        'unknown key',
        'function not a string',
        'arguments a string',
        'arguments a number',
        'unsupported argument',
        'lifecycle a list',
        'unknown lifecycle',
        'cancels_flip not a boolean',
        'file not an object',
        'no file',
    ],
)
def test_a_bad_catalogue_stops_the_import(
    tmp_path: Path, catalogue: Callable[[], str | None], errors: list[str]
) -> None:
    output = _import_with_catalogue(tmp_path, catalogue())
    assert all(error in output for error in errors), output
