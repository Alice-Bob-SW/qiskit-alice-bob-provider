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

import re
from collections.abc import Sequence
from functools import cache
from typing import Optional, TypeGuard

import pyqir

from .parsing import find_entrypoint, load_qir, pointer_id
from .program import (
    Branch,
    CallArgument,
    Node,
    Program,
    QirTranslationError,
    QisCall,
)
from .qis import QIS_FUNCTION_PATTERN, RESULT, QisOperation, short_name

RT_CALL_PATTERN = r'__quantum__rt__([a-z0-9_]+)'
MAX_BRANCH_DEPTH = 64


def _parse_qis_function(name: str) -> Optional[str]:
    m = QIS_FUNCTION_PATTERN.search(name)
    if m is None:
        return None
    return m.group(0)


def _is_read_result(value: pyqir.Value) -> TypeGuard[pyqir.Call]:
    if not isinstance(value, pyqir.Call):
        return False
    function = _parse_qis_function(value.callee.name)
    return (
        function is not None
        and QisOperation.find(function) is QisOperation.READ_RESULT
    )


def _parse_rt_call_name(name: str) -> Optional[str]:
    m = re.search(RT_CALL_PATTERN, name)
    if m is None:
        return None
    return m.group(1)


def _parse_call_arguments(args: list[pyqir.Value]) -> list[CallArgument]:
    """Extract arguments and map qubit and result ids"""
    output: list[CallArgument] = []
    for arg in args:
        if isinstance(arg.type, pyqir.PointerType):
            id = pointer_id(arg)
            if id is None:
                raise QirTranslationError(
                    'Qubit or result id cannot be mapped'
                )
            output.append(id)
        elif isinstance(arg, pyqir.FloatConstant):
            output.append(arg.value)
        elif isinstance(arg, pyqir.IntConstant):
            output.append(arg.value)
        else:
            raise QirTranslationError(f'Unsupported QIR type "{type(arg)}"')
    return output


def _parse_external_call(call: pyqir.Call) -> Optional[QisCall]:
    """Inspect a QIR call. Return None if the call is ignored.

    * QIS calls are supported
    * Quantum runtime calls are ignored (the transpilation stage allows only
      the runtime calls that initialize the program and record its output)
    * All other calls are unsupported and raise an error"""
    func = call.callee.name
    if _parse_rt_call_name(func) is not None:
        return None  # Quantum runtime functions are ignored for now
    if (function := _parse_qis_function(func)) is None:
        raise QirTranslationError(f'Unknown type of QIR call: "{func}"')
    operation = QisOperation.find(function)
    if operation is QisOperation.READ_RESULT:
        return None  # Ignore read_result (this is handled in branching)
    if operation is not None and len(call.args) != len(operation.arguments):
        expected = len(operation.arguments)
        noun = 'argument' if expected == 1 else 'arguments'
        raise QirTranslationError(
            f'QIS function "{short_name(function)}" takes {expected} {noun}, '
            f'not {len(call.args)}'
        )
    return QisCall(function, tuple(_parse_call_arguments(call.args)))


def _parse_br_predicate(value: pyqir.Value) -> Optional[int]:
    """Examine a branching operator BR and extract the result id (bit id) used
    in the branching predicate"""
    if not _is_read_result(value):
        return None
    args = value.args
    if len(args) != 1 or not isinstance(args[0].type, pyqir.PointerType):
        return None
    return pointer_id(args[0])


def _block_calls(block: pyqir.BasicBlock) -> list[QisCall]:
    calls: list[QisCall] = []
    for instruction in block.instructions:
        if isinstance(instruction, pyqir.Call):
            call = _parse_external_call(instruction)
            if call is not None:
                calls.append(call)
        elif isinstance(instruction, pyqir.FCmp):
            raise QirTranslationError(
                f'Floating-point comparison "{instruction}" in block '
                f'"{block.name}" is not supported'
            )
        elif isinstance(instruction, pyqir.ICmp):
            raise QirTranslationError(
                f'Integer comparison "{instruction}" in block "{block.name}" '
                'is not supported'
            )
        # Ignore instruction if not recognized
    return calls


def _find_entry_block(func: pyqir.Function) -> pyqir.BasicBlock:
    """Find the entry basic block in a QIR function: the first block"""
    if len(func.basic_blocks) > 0:
        return func.basic_blocks[0]
    raise QirTranslationError(
        f'Could not determine the entry basic block in function {func.name}'
    )


_REFERENCE_BRANCH = """
define void @reference(i1 %condition) {
entry:
  br i1 %condition, label %if_true, label %if_false
if_true:
  ret void
if_false:
  ret void
}
"""


@cache
def _true_successor_index() -> int:
    """Return the position of the true target in the successors of a
    conditional branch. The order depends on pyqir, thus a parsed reference
    branch gives it."""
    module = pyqir.Module.from_ir(pyqir.Context(), _REFERENCE_BRANCH)
    branch = module.functions[0].basic_blocks[0].terminator
    assert branch is not None
    return [block.name for block in branch.successors].index('if_true')


def _successors(block: pyqir.BasicBlock) -> list[pyqir.BasicBlock]:
    """Return the successors of a block, the true successor first."""
    term = block.terminator
    if term is None or len(term.successors) == 0:
        return []
    if term.opcode != pyqir.Opcode.BR:
        raise QirTranslationError(
            f'Terminator instruction "{term}" in block "{block.name}" is not '
            'supported'
        )
    if len(term.successors) == 1:
        return term.successors
    true_index = _true_successor_index()
    return [term.successors[true_index], term.successors[1 - true_index]]


def _branch_result_id(block: pyqir.BasicBlock) -> int:
    """Return the result id that the conditional branch of a block reads."""
    instructions = block.instructions
    condition = instructions[-1].operands[0]
    # The circuit reads the result at the branch. A measurement after the
    # read_result call can change the result.
    if (
        not _is_read_result(condition)
        or len(instructions) < 2
        or instructions[-2] != condition
    ):
        raise QirTranslationError(
            f'Branching condition "{condition}" in block "{block.name}" is '
            'not supported: it must be a read_result call just before the '
            'branch'
        )
    result_id = _parse_br_predicate(condition)
    if result_id is None:
        raise QirTranslationError(
            f'Branching condition "{condition}" in block "{block.name}" is '
            'not supported: the result id is not a constant'
        )
    return result_id


def _post_order(entry: pyqir.BasicBlock) -> list[pyqir.BasicBlock]:
    """Return the blocks that the entry block reaches, each block after its
    successors. Raise an error if the blocks make a loop."""
    order: list[pyqir.BasicBlock] = []
    visited = {entry}
    on_path = {entry}
    stack = [(entry, iter(_successors(entry)))]
    while stack:
        block, successors = stack[-1]
        successor = next(successors, None)
        if successor is None:
            stack.pop()
            on_path.remove(block)
            order.append(block)
        elif successor in on_path:
            raise QirTranslationError(
                f'Loops are not supported: block "{block.name}" goes back to '
                f'block "{successor.name}"'
            )
        elif successor not in visited:
            visited.add(successor)
            on_path.add(successor)
            stack.append((successor, iter(_successors(successor))))
    return order


_Block = Optional[pyqir.BasicBlock]


def _common_post_dominator(
    a: _Block,
    b: _Block,
    parent: dict[_Block, _Block],
    depth: dict[_Block, int],
    passed: set[pyqir.BasicBlock],
) -> _Block:
    """Return the nearest common post-dominator of two blocks."""
    while a != b:
        if depth[a] < depth[b]:
            a, b = b, a
        assert a is not None
        # Each walk passes the blocks of one branch, up to its merge block.
        # A block that two walks pass is in two branches that are not nested.
        if a in passed:
            raise QirTranslationError(
                f'Control flow into block "{a.name}" is not supported: it '
                'is not an if/else structure'
            )
        passed.add(a)
        a = parent[a]
    return a


def _immediate_post_dominators(
    entry: pyqir.BasicBlock,
) -> dict[_Block, _Block]:
    """Map each block that the entry block reaches to its immediate
    post-dominator. None is the exit of the function."""
    parent: dict[_Block, _Block] = {}
    depth: dict[_Block, int] = {None: 0}
    passed: set[pyqir.BasicBlock] = set()
    for block in _post_order(entry):
        successors: list[_Block] = list(_successors(block)) or [None]
        merge = successors[0]
        for successor in successors[1:]:
            merge = _common_post_dominator(
                merge, successor, parent, depth, passed
            )
        parent[block] = merge
        depth[block] = depth[merge] + 1
    return parent


def _build_sequence(
    start: _Block,
    stop: _Block,
    ipdom: dict[_Block, _Block],
    branch_depth: int,
) -> tuple[Node, ...]:
    """Translate the blocks from start up to stop, stop excluded."""
    nodes: list[Node] = []
    block = start
    while block is not None and block != stop:
        nodes.extend(_block_calls(block))
        successors = _successors(block)
        merge = ipdom[block]
        if len(successors) == 2:
            if branch_depth == MAX_BRANCH_DEPTH:
                raise QirTranslationError(
                    f'Branches nested more than {MAX_BRANCH_DEPTH} levels '
                    f'deep are not supported: block "{block.name}" is at '
                    f'level {branch_depth + 1}'
                )
            branch = Branch(
                result_id=_branch_result_id(block),
                then_body=_build_sequence(
                    successors[0], merge, ipdom, branch_depth + 1
                ),
                else_body=_build_sequence(
                    successors[1], merge, ipdom, branch_depth + 1
                ),
            )
            if branch.then_body or branch.else_body:
                nodes.append(branch)
        block = merge
    return tuple(nodes)


def build_program(func: pyqir.Function) -> tuple[Node, ...]:
    """Return the QIS calls of a QIR function in execution order, with each
    conditional branch as a Branch node.

    Raise QirTranslationError for a loop, for control flow that is not an
    if/else structure, for branches nested more than MAX_BRANCH_DEPTH levels
    deep, and for a terminator or a branching condition that is not
    supported."""
    entry = _find_entry_block(func)
    return _build_sequence(entry, None, _immediate_post_dominators(entry), 0)


def _result_id(call: QisCall) -> int:
    assert call.operation is not None
    return int(call.args[call.operation.arguments.index(RESULT)])


def _resolve_flips(
    nodes: Sequence[Node], flipped: set[int]
) -> tuple[Node, ...]:
    """Return the nodes with no FLIP call, with the bodies of each branch on
    a flipped result swapped, and with no branch that has no operation.
    Update flipped to the results to flip after the nodes.

    A branch reads the result with its flips applied, but the execution
    applies the flips only at the end. Raise QirTranslationError if the
    results to flip depend on a branch."""
    output: list[Node] = []
    for node in nodes:
        if isinstance(node, QisCall):
            operation = node.operation
            if operation is QisOperation.FLIP:
                flipped ^= {_result_id(node)}
                continue
            if operation is not None and operation.cancels_flip:
                flipped.discard(_result_id(node))
            output.append(node)
            continue
        then_flipped, else_flipped = set(flipped), set(flipped)
        then_body = _resolve_flips(node.then_body, then_flipped)
        else_body = _resolve_flips(node.else_body, else_flipped)
        if then_flipped != else_flipped:
            raise QirTranslationError(
                f'Result flips in a branch on result {node.result_id} are '
                'not supported: the results to flip depend on the branch'
            )
        if node.result_id in flipped:
            then_body, else_body = else_body, then_body
        flipped.clear()
        flipped.update(then_flipped)
        if then_body or else_body:
            output.append(Branch(node.result_id, then_body, else_body))
    return tuple(output)


def read_program(qir: str) -> Program:
    """Read a QIR program from the text of its module.

    Raise LoadingFailed if the text is not a valid module, and
    QirTranslationError if the module has no entry point, if build_program
    refuses it, or if the results to flip depend on a branch."""
    module = load_qir(qir)
    entrypoint = find_entrypoint(module)
    if entrypoint is None:
        raise QirTranslationError('Input program has no entrypoint')
    flips: set[int] = set()
    body = _resolve_flips(build_program(entrypoint), flips)
    return Program(
        num_qubits=pyqir.required_num_qubits(entrypoint),
        num_results=pyqir.required_num_results(entrypoint),
        body=body,
        result_flips=frozenset(flips),
    )
