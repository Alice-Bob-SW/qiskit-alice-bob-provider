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
from dataclasses import dataclass, fields
from enum import Enum, auto, unique
from importlib.resources import files
from typing import Annotated, Any, Literal, Optional, get_args

from pydantic import (
    BaseModel,
    ConfigDict,
    StrictBool,
    StringConstraints,
    TypeAdapter,
    ValidationError,
)

ArgumentType = Literal['%Qubit*', '%Result*', 'i1', 'i64', 'double']
ARGUMENT_TYPES: tuple[str, ...] = get_args(ArgumentType)
QUBIT, RESULT, I1, I64, DOUBLE = ARGUMENT_TYPES

QIS_PREFIX = '__quantum__qis__'
QIS_FUNCTION_PATTERN = re.compile(rf'{QIS_PREFIX}([a-z0-9_]+)__(body|adj)')
_SIGNATURE_PATTERN = re.compile(
    rf'(?P<function>{QIS_FUNCTION_PATTERN.pattern}):\S+ '
    r'\((?P<arguments>[^()]*)\)'
)


class Lifecycle(str, Enum):
    """The effect of an operation on the state of its qubits. Each qubit has
    no state at the start of the program."""

    # The operation needs a state and keeps it.
    KEEP = 'KEEP'
    # The operation does not use the state.
    IDLE = 'IDLE'
    # The operation gives a new state.
    PREPARE = 'PREPARE'
    # The operation needs a state and leaves no state.
    MEASURE = 'MEASURE'
    # The operation needs a state and leaves no state. A preparation must
    # follow it, also at the end of the program.
    EMPTY = 'EMPTY'


@dataclass(frozen=True)
class QisDefinition:
    """A QIS operation: its QIR function, its argument types, its effect on
    the state of its qubits, and if it cancels an earlier flip of its
    result."""

    function: str
    arguments: tuple[str, ...]
    lifecycle: Lifecycle
    cancels_flip: bool


class QisRow(BaseModel):
    """A row of the QIS catalogue file. This model is the schema of the file,
    and it gives the default values."""

    model_config = ConfigDict(extra='forbid', frozen=True)

    function: Annotated[
        str,
        StringConstraints(
            strict=True, pattern=rf'^{QIS_FUNCTION_PATTERN.pattern}$'
        ),
    ]
    arguments: tuple[ArgumentType, ...]
    lifecycle: Lifecycle = Lifecycle.KEEP
    cancels_flip: StrictBool = False


_CATALOGUE = 'qis_operations.json'
_ROWS_ADAPTER = TypeAdapter(dict[str, QisRow])


def _no_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    keys = [key for key, _ in pairs]
    duplicates = sorted({key for key in keys if keys.count(key) > 1})
    if duplicates:
        raise ValueError(
            f'The QIS catalogue file repeats the keys {duplicates}'
        )
    return dict(pairs)


def _load_rows(text: str) -> dict[str, QisRow]:
    """Return the rows of the text of the catalogue file.

    Raise ValueError if the file does not match the schema, repeats a key,
    or gives one function to two operations."""
    data = json.loads(text, object_pairs_hook=_no_duplicate_keys)
    try:
        rows = _ROWS_ADAPTER.validate_python(data)
    except ValidationError as e:
        raise ValueError(f'The QIS catalogue file is not valid: {e}') from e
    functions = [row.function for row in rows.values()]
    shared = sorted({f for f in functions if functions.count(f) > 1})
    if shared:
        raise ValueError(
            f'The QIS catalogue file gives the functions {shared} to more '
            'than one operation'
        )
    return rows


def _read_catalogue() -> str:
    try:
        return files(__package__).joinpath(_CATALOGUE).read_text('utf-8')
    except FileNotFoundError as e:
        raise FileNotFoundError(
            f'The validation package has no {_CATALOGUE}: it must ship as '
            'package data'
        ) from e


_ROWS = _load_rows(_read_catalogue())


@unique
class QisOperation(QisDefinition, Enum):
    """The QIS operations that the runners know. Each runner supports a part
    of them.

    The values come from qis_operations.json, which other languages read
    too. A new operation needs a row in the file and a member here, with the
    same name."""

    @staticmethod
    def _generate_next_value_(
        name: str, _start: int, _count: int, _last_values: list[Any]
    ) -> tuple[Any, ...]:
        if name not in _ROWS:
            raise ValueError(f'The QIS catalogue file has no operation {name}')
        row = _ROWS[name]
        return tuple(
            getattr(row, field.name) for field in fields(QisDefinition)
        )

    BARRIER = auto()
    CCX = auto()
    CNOT = auto()
    CX = auto()
    CZ = auto()
    DELAY = auto()
    FLIP = auto()
    H = auto()
    M = auto()
    MEASURE = auto()
    MX = auto()
    MX_DESTRUCTIVE = auto()
    MY = auto()
    MZ = auto()
    PREPARE_X = auto()
    PREPARE_Y = auto()
    PREPARE_Z = auto()
    READ_RESULT = auto()
    RESET = auto()
    RESET_MEMORY = auto()
    RX = auto()
    RY = auto()
    RZ = auto()
    RZZ = auto()
    S = auto()
    S_ADJ = auto()
    SWAP = auto()
    SX = auto()
    T = auto()
    T_ADJ = auto()
    TOFFOLI = auto()
    X = auto()
    Y = auto()
    Z = auto()

    @classmethod
    def find(cls, function: str) -> Optional['QisOperation']:
        """Return the operation of a QIR function name, or None if the
        function is not a known QIS operation."""
        return _OPERATIONS_BY_FUNCTION.get(function)

    @property
    def measures(self) -> bool:
        """True if the operation measures a qubit: it takes a qubit and a
        result."""
        return QUBIT in self.arguments and RESULT in self.arguments


_EXTRA = sorted(set(_ROWS) - set(QisOperation.__members__))
if _EXTRA:
    raise ValueError(
        f'The QIS catalogue file has operations with no member: {_EXTRA}'
    )

_OPERATIONS_BY_FUNCTION = {
    operation.function: operation for operation in QisOperation
}


@dataclass(frozen=True)
class QisSignature:
    name: str
    arguments: tuple[str, ...]


def parse_qis_signature(signature: str) -> QisSignature:
    """Parse a QIS signature, for example
    `__quantum__qis__mz__body:void (%Qubit*, %Result*)`.

    Raise ValueError if the format or an argument type is not supported."""
    match = _SIGNATURE_PATTERN.fullmatch(signature)
    if match is None:
        raise ValueError(f'Invalid QIS signature "{signature}"')
    arguments = tuple(
        argument.strip()
        for argument in match['arguments'].split(',')
        if argument.strip()
    )
    unsupported = [a for a in arguments if a not in ARGUMENT_TYPES]
    if unsupported:
        raise ValueError(
            f'Unsupported argument types {unsupported} in QIS signature '
            f'"{signature}". Supported types: {list(ARGUMENT_TYPES)}'
        )
    return QisSignature(name=match['function'], arguments=arguments)


def short_name(function: str) -> str:
    """Return the short name of a QIS function, with a "dg" suffix for an
    adjoint function, for example "sdg" for __quantum__qis__s__adj."""
    match = QIS_FUNCTION_PATTERN.fullmatch(function)
    assert match is not None
    name, variant = match.groups()
    return f'{name}dg' if variant == 'adj' else name
