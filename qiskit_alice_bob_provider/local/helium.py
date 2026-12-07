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

from qiskit import QuantumCircuit, transpile
from qiskit.circuit import Instruction
from qiskit.circuit.library import Initialize
from qiskit.transpiler import PassManager
from qiskit.transpiler.passes import RemoveResetInZeroState
from qiskit_aer import AerSimulator
from qiskit_aer.jobs import AerJob

from ..errors import ProgramRefusedError
from ..remote.backend import AliceBobTargetBackend
from ..validation import TargetDescription, load_qir

_WITHOUT_FIRST_RESETS = PassManager([RemoveResetInZeroState()])


class AliceBobLocalHeliumBackend(AliceBobTargetBackend):
    """A local emulator of a target of the Alice & Bob API, with no noise.

    `transpile` gives the circuit that it gives for the remote target with
    the same description. `run` compiles the circuit to QIR, refuses it if
    the target does not accept that QIR, and simulates it with Qiskit Aer.
    """

    def __init__(self, name: str, description: TargetDescription):
        super().__init__(description.api_target(name))
        self._description = description

    def __repr__(self) -> str:
        return f'<AliceBobLocalHeliumBackend(name={self.name})>'

    def _preparation(self) -> Instruction:
        return Initialize('0')

    def run(self, run_input: QuantumCircuit, **kwargs) -> AerJob:
        """Simulate the circuit and return the job of Qiskit Aer.

        The keyword arguments are backend options for this run, as on a
        remote backend: `shots` and `memory`.

        Raise ProgramRefusedError, with no simulation, if the target does
        not accept the QIR program of the circuit."""
        circuit, qir, input_params = self._prepare_run(run_input, kwargs)
        problems = self._description.validate_program(load_qir(qir))
        if problems:
            raise ProgramRefusedError(problems)
        # Aer samples the shots from one simulation only if no reset comes
        # before the gates. A qubit of Aer starts in 0, so the first reset of
        # each qubit is removed.
        simulable = _WITHOUT_FIRST_RESETS.run(
            circuit.decompose(['initialize', 'state_preparation'], reps=2)
        )
        # With shot branching, Aer runs the shots together and splits them
        # only at a reset or a measurement in the middle of the circuit.
        simulator = AerSimulator(shot_branching_enable=True)
        return simulator.run(
            transpile(simulable, simulator, optimization_level=0),
            shots=input_params['nbShots'],
            memory=input_params['memory'],
        )
