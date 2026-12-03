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
from typing import Optional

import pyqir

from .program import LoadingFailed

QuantumProgram = pyqir.Module

# Do not use the pyqir id functions. They read any constant pointer as an
# integer, and they can crash the process on other constants.
_POINTER_ID = re.compile(r'\S+ (?:null|inttoptr \(i64 (\d+) to \S+\))')


def pointer_id(value: pyqir.Value) -> Optional[int]:
    """Return the qubit or result id of a typed or opaque pointer constant,
    or None if the value is not `null` or `inttoptr (i64 <id> to ...)`."""
    match = _POINTER_ID.fullmatch(str(value))
    if match is None:
        return None
    return int(match.group(1) or 0)


def load_qir(qir: str) -> QuantumProgram:
    try:
        return pyqir.Module.from_ir(pyqir.Context(), qir)
    except ValueError as e:
        raise LoadingFailed(e.args[0]) from e


def find_entrypoint(program: QuantumProgram) -> Optional[pyqir.Function]:
    return next(
        filter(pyqir.is_entry_point, program.functions),  # type: ignore
        None,
    )


def has_entrypoint(program: QuantumProgram) -> bool:
    return find_entrypoint(program) is not None


def required_qubits(program: QuantumProgram) -> Optional[int]:
    entrypoint = find_entrypoint(program)
    if entrypoint is None:
        return None
    return pyqir.required_num_qubits(entrypoint)


def required_results(program: QuantumProgram) -> Optional[int]:
    entrypoint = find_entrypoint(program)
    if entrypoint is None:
        return None
    return pyqir.required_num_results(entrypoint)
