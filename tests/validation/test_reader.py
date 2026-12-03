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
import re
from pathlib import Path
from typing import Any

import pytest

from qiskit_alice_bob_provider.validation.program import (
    Node,
    QirException,
    QirTranslationError,
    QisCall,
)
from qiskit_alice_bob_provider.validation.reader import read_program

# The QIR corpus is shared with the tests of the stages.
_DATA = Path(__file__).parent / 'data' / 'qir'
_GOLDEN_PROGRAMS = Path(__file__).parent / 'data' / 'programs'


def _node(node: Node) -> dict[str, Any]:
    if isinstance(node, QisCall):
        return {'call': node.function, 'args': node.args}
    return {
        'branch': node.result_id,
        'then': [_node(n) for n in node.then_body],
        'else': [_node(n) for n in node.else_body],
    }


def _read(qir: str) -> dict[str, Any]:
    try:
        program = read_program(qir)
    except QirException as e:
        return {'error': {'type': type(e).__name__, 'message': e.args[0]}}
    return {
        'num_qubits': program.num_qubits,
        'num_results': program.num_results,
        'body': [_node(n) for n in program.body],
        'result_flips': sorted(program.result_flips),
    }


@pytest.mark.parametrize(
    'path', sorted(_DATA.glob('*.ll')), ids=lambda path: path.stem
)
def test_read_program_gives_the_golden_program(path: Path) -> None:
    golden = (_GOLDEN_PROGRAMS / f'{path.stem}.json').read_text()
    assert json.dumps(_read(path.read_text()), indent=2) + '\n' == golden


_TYPED_POINTER = re.compile(
    r'(?:%[A-Za-z_][\w.]*|(?<![\w.%@])i\d+|\[[^\[\]]*\])\*+'
)
_STRING_CONSTANT = re.compile(r'c"[^"]*"')


def _golden_path(path: Path) -> Path:
    return _GOLDEN_PROGRAMS / f'{path.stem}.json'


def _has_opaque_golden(path: Path) -> bool:
    # The message of a load error quotes the source line, so it changes when
    # the pointers change. The other goldens stay the same.
    golden = _golden_path(path)
    if not golden.exists():
        return False
    error = json.loads(golden.read_text()).get('error')
    return error is None or error['type'] != 'LoadingFailed'


@pytest.mark.parametrize(
    'path',
    [path for path in sorted(_DATA.glob('*.ll')) if _has_opaque_golden(path)],
    ids=lambda path: path.stem,
)
def test_opaque_pointers_give_the_golden_program(path: Path) -> None:
    opaque = _TYPED_POINTER.sub('ptr', path.read_text())
    code = [
        _STRING_CONSTANT.sub('', line).split(';')[0]
        for line in opaque.splitlines()
    ]
    assert not [line for line in code if '*' in line], (
        'a typed pointer is left'
    )
    golden = _golden_path(path).read_text()
    assert json.dumps(_read(opaque), indent=2) + '\n' == golden


def test_loop_is_refused() -> None:
    qir = """
%Qubit = type opaque

define void @main() #0 {
entry:
  br label %loop
loop:
  call void @__quantum__qis__x__body(%Qubit* null)
  br label %loop
}

declare void @__quantum__qis__x__body(%Qubit*)

attributes #0 = { "entry_point" "required_num_qubits"="1" "required_num_results"="1" }
"""
    with pytest.raises(
        QirTranslationError,
        match='Loops are not supported: block "loop" goes back to block "loop"',
    ):
        read_program(qir)


def _one_call(call: str, declaration: str) -> str:
    return f"""
%Qubit = type opaque
%Result = type opaque

define void @main() #0 {{
entry:
  call void @__quantum__qis__{call}
  ret void
}}

declare void @__quantum__qis__{declaration}

attributes #0 = {{ "entry_point" "required_num_qubits"="2" "required_num_results"="1" }}
"""


_WRONG_ARITY = [
    (
        'z__body(%Qubit* null, %Qubit* inttoptr (i64 1 to %Qubit*))',
        'z__body(%Qubit*, %Qubit*)',
        'QIS function "z" takes 1 argument, not 2',
    ),
    (
        'mz__body(%Qubit* null)',
        'mz__body(%Qubit*)',
        'QIS function "mz" takes 2 arguments, not 1',
    ),
    (
        'flip__body()',
        'flip__body()',
        'QIS function "flip" takes 1 argument, not 0',
    ),
]
_WRONG_ARITY_IDS = ['too many', 'measurement with too few', 'flip with none']


@pytest.mark.parametrize(
    'call, declaration, error', _WRONG_ARITY, ids=_WRONG_ARITY_IDS
)
def test_wrong_number_of_arguments_is_refused(
    call: str, declaration: str, error: str
) -> None:
    with pytest.raises(QirTranslationError, match=error):
        read_program(_one_call(call, declaration))


@pytest.mark.parametrize(
    'value', ['abc', '1e3', '99999999999999999999999', '', '-1', '3.5', ' 4']
)
def test_a_malformed_count_gives_no_count(value: str) -> None:
    program = read_program(f"""
define void @main() #0 {{
entry:
  ret void
}}

attributes #0 = {{ "entry_point" "required_num_qubits"="{value}" "required_num_results"="{value}" }}
""")
    assert program.num_qubits is None
    assert program.num_results is None
