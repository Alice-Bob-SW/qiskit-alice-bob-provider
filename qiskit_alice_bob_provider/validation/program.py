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

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Optional, TypeVar, Union

from .qis import QisOperation, short_name


class QirException(Exception):
    pass


class LoadingFailed(QirException):
    pass


class QirTranslationError(QirException):
    pass


CallArgument = Union[int, float, str]


@dataclass(frozen=True)
class QisCall:
    function: str
    args: tuple[CallArgument, ...]

    @property
    def operation(self) -> Optional[QisOperation]:
        return QisOperation.find(self.function)


@dataclass(frozen=True)
class Branch:
    """Runs then_body if the result is one, else_body if it is zero."""

    result_id: int
    then_body: tuple['Node', ...]
    else_body: tuple['Node', ...]


Node = Union[QisCall, Branch]


@dataclass(frozen=True)
class Program:
    """A QIR program, read from its entry point.

    Raise QirTranslationError if a result to flip is negative."""

    # None if the entry point does not give the count.
    num_qubits: Optional[int]
    num_results: Optional[int]
    # The QIS calls and branches in execution order, with no READ_RESULT
    # and no FLIP call. A branch on a flipped result has its bodies swapped,
    # and each branch has at least one operation.
    body: tuple[Node, ...]
    # The results to flip in the measured bitstrings, after the execution.
    result_flips: frozenset[int]

    def __post_init__(self) -> None:
        negative = sorted(i for i in self.result_flips if i < 0)
        if negative:
            raise QirTranslationError(
                f'The results {negative} to flip are not valid result ids'
            )


Handler = TypeVar('Handler')


def find_handler(
    table: Mapping[QisOperation, Handler], call: QisCall
) -> Handler:
    """Return the entry of the call operation in a translation table.

    Raise QirTranslationError if the table has no entry for it."""
    operation = call.operation
    if operation is None or operation not in table:
        raise QirTranslationError(
            f'Unsupported QIS function "{short_name(call.function)}"'
        )
    return table[operation]


def count_operations(nodes: tuple[Node, ...]) -> int:
    """Return the number of QIS calls, with the calls in each branch body."""
    return sum(
        count_operations(node.then_body) + count_operations(node.else_body)
        if isinstance(node, Branch)
        else 1
        for node in nodes
    )


def has_measurement(nodes: tuple[Node, ...]) -> bool:
    """Return True if a QIS call, also in a branch body, measures a qubit."""
    for node in nodes:
        if isinstance(node, Branch):
            if has_measurement(node.then_body) or has_measurement(
                node.else_body
            ):
                return True
            continue
        operation = node.operation
        if operation is not None and operation.measures:
            return True
    return False
