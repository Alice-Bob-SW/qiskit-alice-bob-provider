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

import pyqir
import pytest

from qiskit_alice_bob_provider.validation import parsing

# The QIR corpus is shared with the tests of the stages.
_DATA = Path(__file__).parent / 'data' / 'qir'


def test_load_fails() -> None:
    with open(f'{_DATA}/bad_syntax.input.ll') as f:
        input = f.read()
        with pytest.raises(parsing.LoadingFailed):
            parsing.load_qir(input)
    with open(f'{_DATA}/bad_qis.input.ll') as f:
        input = f.read()
        with pytest.raises(parsing.LoadingFailed):
            parsing.load_qir(input)


def test_entrypoint() -> None:
    with open(f'{_DATA}/single_x.input.ll') as f:
        input = f.read()
        program = parsing.load_qir(input)
        assert parsing.has_entrypoint(program)
    with open(f'{_DATA}/no_entrypoint.input.ll') as f:
        input = f.read()
        program = parsing.load_qir(input)
        assert not parsing.has_entrypoint(program)
    with open(f'{_DATA}/old_entrypoint.input.ll') as f:
        # pyqir changed the entrypoint label from 'EntryPoint' to 'entry_point'
        # from version 0.7.0 to 0.8.0.
        input = f.read()
        program = parsing.load_qir(input)
        assert parsing.has_entrypoint(program)


def test_required_qubits() -> None:
    with open(f'{_DATA}/single_x.input.ll') as f:
        input = f.read()
        program = parsing.load_qir(input)
        assert parsing.required_qubits(program) == 1
    with open(f'{_DATA}/h_reset_cx_mx.output.ll') as f:
        input = f.read()
        program = parsing.load_qir(input)
        assert parsing.required_qubits(program) == 3
    with open(f'{_DATA}/no_entrypoint.input.ll') as f:
        input = f.read()
        program = parsing.load_qir(input)
        assert parsing.required_qubits(program) is None
    with open(f'{_DATA}/no_required_registers.input.ll') as f:
        input = f.read()
        program = parsing.load_qir(input)
        assert parsing.required_qubits(program) is None


def test_required_results() -> None:
    with open(f'{_DATA}/single_x.input.ll') as f:
        input = f.read()
        program = parsing.load_qir(input)
        assert parsing.required_results(program) == 0
    with open(f'{_DATA}/h_reset_cx_mx.output.ll') as f:
        input = f.read()
        program = parsing.load_qir(input)
        assert parsing.required_results(program) == 3
    with open(f'{_DATA}/no_entrypoint.input.ll') as f:
        input = f.read()
        program = parsing.load_qir(input)
        assert parsing.required_results(program) is None
    with open(f'{_DATA}/no_required_registers.input.ll') as f:
        input = f.read()
        program = parsing.load_qir(input)
        assert parsing.required_results(program) is None
    with open(f'{_DATA}/qat_attributes.output.ll') as f:
        input = f.read()
        program = parsing.load_qir(input)
        assert parsing.required_results(program) == 4


def test_mx_supported() -> None:
    with open(f'{_DATA}/single_mx.input.ll') as f:
        input = f.read()
        parsing.load_qir(input)


@pytest.mark.parametrize(
    'argument, expected',
    [
        ('%Qubit* null', 0),
        ('%Qubit* inttoptr (i64 3 to %Qubit*)', 3),
        ('%Qubit* inttoptr (i64 0 to %Qubit*)', 0),
        ('%Qubit* undef', None),
        ('%Qubit* poison', None),
        ('%Qubit* bitcast (i8* @g to %Qubit*)', None),
        ('%Qubit* inttoptr (i32 1 to %Qubit*)', None),
        ('%Qubit* inttoptr (i64 ptrtoint (i8* @g to i64) to %Qubit*)', None),
        ('ptr null', 0),
        ('ptr inttoptr (i64 3 to ptr)', 3),
        ('ptr @g', None),
    ],
)
def test_pointer_id(argument: str, expected: int | None) -> None:
    program = parsing.load_qir(
        f"""
%Qubit = type opaque
@g = global i8 0
declare void @f(%Qubit*)
define void @main() {{
entry:
  call void @f({argument})
  ret void
}}
"""
    )
    main = next(f for f in program.functions if f.name == 'main')
    call = main.basic_blocks[0].instructions[0]
    assert isinstance(call, pyqir.Call)
    assert parsing.pointer_id(call.args[0]) == expected
