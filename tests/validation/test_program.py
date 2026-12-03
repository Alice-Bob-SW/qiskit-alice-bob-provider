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

from dataclasses import FrozenInstanceError
from pathlib import Path

import pytest

from qiskit_alice_bob_provider.validation.program import (
    Branch,
    Node,
    Program,
    QirTranslationError,
    QisCall,
    has_measurement,
)
from qiskit_alice_bob_provider.validation.qis import QisOperation
from qiskit_alice_bob_provider.validation.reader import read_program

# The QIR corpus is shared with the tests of the stages.
_DATA = Path(__file__).parent / 'data' / 'qir'


def test_result_flips() -> None:
    with open(f'{_DATA}/many_flips.ll') as f:
        input = f.read()
    assert read_program(input).result_flips == {0, 1}


def _calls(nodes: tuple[Node, ...]) -> list[QisCall]:
    calls: list[QisCall] = []
    for node in nodes:
        if isinstance(node, QisCall):
            calls.append(node)
        else:
            calls += _calls(node.then_body) + _calls(node.else_body)
    return calls


@pytest.mark.parametrize(
    'name', ['many_flips.ll', 'flip_before_branch.output.ll']
)
def test_the_body_has_no_flip_call(name: str) -> None:
    program = read_program((_DATA / name).read_text())
    assert program.result_flips
    assert all(
        call.operation is not QisOperation.FLIP
        for call in _calls(program.body)
    )


def test_a_program_cannot_change() -> None:
    program = read_program((_DATA / 'nested_if.output.ll').read_text())
    with pytest.raises(FrozenInstanceError):
        program.body = ()  # type: ignore[misc]
    calls = [node for node in program.body if isinstance(node, QisCall)]
    branches = [node for node in program.body if isinstance(node, Branch)]
    assert calls and branches
    assert all(isinstance(call.args, tuple) for call in calls)
    assert all(
        isinstance(branch.then_body, tuple)
        and isinstance(branch.else_body, tuple)
        for branch in branches
    )


def test_branches_without_flips() -> None:
    input = Path(f'{_DATA}/nested_if.output.ll').read_text()
    assert read_program(input).result_flips == frozenset()


def test_flip_before_branch() -> None:
    input = Path(f'{_DATA}/flip_before_branch.output.ll').read_text()
    assert read_program(input).result_flips == {0}


def _flip_program(body: str, num_results: int) -> str:
    return f"""
%Qubit = type opaque
%Result = type opaque

define void @main() #0 {{
entry:
{body}
}}

declare void @__quantum__qis__mz__body(%Qubit*, %Result*)
declare void @__quantum__qis__flip__body(%Result*)
declare i1 @__quantum__qis__read_result__body(%Result*)

attributes #0 = {{ "entry_point" "required_num_qubits"="1" "required_num_results"="{num_results}" }}
"""


def test_the_reader_takes_a_flip_above_the_result_count() -> None:
    body = """
  call void @__quantum__qis__mz__body(%Qubit* null, %Result* null)
  call void @__quantum__qis__flip__body(%Result* inttoptr (i64 2 to %Result*))
  ret void
"""
    assert read_program(_flip_program(body, num_results=1)).result_flips == {2}


def test_flip_in_one_branch_is_refused() -> None:
    body = """
  call void @__quantum__qis__mz__body(%Qubit* null, %Result* null)
  %0 = call i1 @__quantum__qis__read_result__body(%Result* null)
  br i1 %0, label %then, label %continue
then:
  call void @__quantum__qis__flip__body(%Result* null)
  br label %continue
continue:
  ret void
"""
    with pytest.raises(
        QirTranslationError,
        match='the results to flip depend on the branch',
    ):
        read_program(_flip_program(body, num_results=1))


def test_a_branch_with_only_flips_is_removed() -> None:
    body = """
  call void @__quantum__qis__mz__body(%Qubit* null, %Result* null)
  %0 = call i1 @__quantum__qis__read_result__body(%Result* null)
  br i1 %0, label %then, label %else
then:
  call void @__quantum__qis__flip__body(%Result* inttoptr (i64 1 to %Result*))
  br label %continue
else:
  call void @__quantum__qis__flip__body(%Result* inttoptr (i64 1 to %Result*))
  br label %continue
continue:
  ret void
"""
    program = read_program(_flip_program(body, num_results=2))
    assert program.body == (QisCall('__quantum__qis__mz__body', (0, 0)),)
    assert program.result_flips == {1}


def test_a_program_refuses_a_negative_flip() -> None:
    with pytest.raises(
        QirTranslationError,
        match=r'results \[-1\] to flip are not valid result ids',
    ):
        Program(
            num_qubits=1,
            num_results=1,
            body=(),
            result_flips=frozenset({-1, 0}),
        )


_MZ = QisCall('__quantum__qis__mz__body', (0, 0))
_X = QisCall('__quantum__qis__x__body', (0,))


@pytest.mark.parametrize(
    'body, measured',
    [
        ((_X, _MZ), True),
        ((QisCall('__quantum__qis__mx__body', (0, 0)),), True),
        ((QisCall('__quantum__qis__m__body', (0, 0)),), True),
        ((QisCall('__quantum__qis__measure__body', (0, 0)),), True),
        ((Branch(0, (), (_MZ,)),), True),
        ((_X, QisCall('__quantum__qis__read_result__body', (0,))), False),
        ((Branch(0, (_X,), ()),), False),
        ((), False),
    ],
    ids=[
        'mz',
        'mx',
        'm',
        'measure',
        'mz in a branch',
        'result read',
        'gate in a branch',
        'empty',
    ],
)
def test_a_measurement_takes_a_qubit_and_a_result(
    body: tuple[Node, ...], measured: bool
) -> None:
    assert has_measurement(body) is measured
