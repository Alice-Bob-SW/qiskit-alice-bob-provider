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
from functools import lru_cache
from importlib.resources import files
from typing import Any, Dict, List, Optional, Tuple

from pydantic import BaseModel, ConfigDict
from pydantic.alias_generators import to_camel

from .parsing import QuantumProgram
from .validation import QubitLifecycle, validate


class TargetDescription(BaseModel):
    """What a target accepts: its QIS signatures, its qubit count, its
    native [control, target] pairs (None if each pair is allowed), its rule
    for the state of a qubit, and its run parameters."""

    model_config = ConfigDict(extra='forbid', frozen=True)

    num_qubits: int
    allowed_qis: Tuple[str, ...]
    qubit_lifecycle: QubitLifecycle = QubitLifecycle.STRICT
    qnd_z_measurement: bool = False
    connectivity: Optional[Tuple[Tuple[int, int], ...]] = None
    input_params: Dict[str, Dict[str, Any]]

    def validate_program(self, program: QuantumProgram) -> List[str]:
        """Return the problems of the program for this target, in the order
        found. An empty list means that the target accepts the program."""
        return validate(
            program,
            list(self.allowed_qis),
            self.num_qubits,
            connectivity=None
            if self.connectivity is None
            else frozenset(self.connectivity),
            qubit_lifecycle=self.qubit_lifecycle,
            qnd_z_measurement=self.qnd_z_measurement,
        )

    def api_target(self, name: str) -> Dict[str, Any]:
        """Return the target as the Alice & Bob API announces a target."""
        target: Dict[str, Any] = {
            'name': name,
            'numQubits': self.num_qubits,
            'instructions': [
                {'signature': signature} for signature in self.allowed_qis
            ],
            'inputParams': {
                to_camel(key): dict(value)
                for key, value in self.input_params.items()
            },
        }
        if self.connectivity is not None:
            target['connectivity'] = [list(pair) for pair in self.connectivity]
        return target


@lru_cache(maxsize=None)
def helium_description() -> TargetDescription:
    """Return the description of the Helium target: 18 qubits on a directed
    ring."""
    text = files(__package__).joinpath('targets/helium.json').read_text()
    return TargetDescription(**json.loads(text))
