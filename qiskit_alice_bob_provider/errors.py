##############################################################################
# Copyright 2023 Alice & Bob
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


from typing import List


class AliceBobException(Exception):
    """An exception returned by the Alice & Bob Qiskit provider"""


class ProgramRefusedError(AliceBobException):
    """The target does not accept the QIR program of a circuit. `problems`
    holds each problem that the validation found, in the order found."""

    def __init__(self, problems: List[str]):
        super().__init__('\n'.join(problems))
        self.problems = problems


class AliceBobTranspilationException(AliceBobException):
    """An exception related to the custom transpilation passes performed by the
    Alice & Bob Qiskit provider"""
