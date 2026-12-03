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
import math
import warnings
from collections import Counter
from copy import deepcopy
from typing import Any, Callable, List, Optional, Tuple

import numpy as np
from qiskit.circuit import Instruction, Measure, Qubit, Reset
from qiskit.circuit.equivalence_library import SessionEquivalenceLibrary
from qiskit.circuit.library import Initialize, RZGate, SGate, SXGate, XGate
from qiskit.dagcircuit import DAGCircuit, DAGInNode, DAGOpNode
from qiskit.passmanager import ConditionalController
from qiskit.transpiler import (
    AnalysisPass,
    CouplingMap,
    Layout,
    PassManager,
    PassManagerConfig,
    Target,
    TransformationPass,
    TranspilerError,
)
from qiskit.transpiler.basepasses import BasePass
from qiskit.transpiler.passes import (
    BasisTranslator,
    CheckGateDirection,
    CheckMap,
    GateDirection,
    HighLevelSynthesis,
    TrivialLayout,
    UnitarySynthesis,
    UnrollCustomDefinitions,
)
from qiskit.transpiler.preset_passmanagers.common import (
    generate_embed_passmanager,
)
from qiskit.transpiler.preset_passmanagers.plugin import PassManagerStagePlugin

from ..custom_instructions import MeasureXDestructive


def _reset_prep() -> Instruction:
    return Reset()


def _get_unitary_synthesis(config: PassManagerConfig):
    return UnitarySynthesis(
        config.basis_gates,
        approximation_degree=config.approximation_degree,
        coupling_map=config.coupling_map,
        plugin_config=config.unitary_synthesis_plugin_config,
        method=config.unitary_synthesis_method,
        target=config.target,
    )


def _get_high_level_synthesis(config: PassManagerConfig):
    return HighLevelSynthesis(
        hls_config=config.hls_config,
        coupling_map=config.coupling_map,
        target=config.target,
        use_qubit_indices=True,
        equivalence_library=SessionEquivalenceLibrary,
        basis_gates=config.basis_gates,
    )


class EnsurePreparationPass(TransformationPass):
    """
    A transpilation pass that ensures there is a state preparation at the
    beginning of the circuit.

    If there isn't, a Reset is added (i.e. prepare the zero state in the
    Z basis).

    The reason for this pass is that Qiskit runs the `RemoveResetInZeroState`
    pass as part of the default transpilation passes, in most cases (precisely
    for optimization_level >=1, the default being 1).

    The community seems to agree that this behavior is a bad decision and
    should be removed. https://github.com/Qiskit/qiskit-terra/issues/6943
    The rationale for this behavior was that IBM backends always reset the
    qubits to zero between shots. This behavior cannot be assumed to be true
    for all backends, including Alice & Bob's.
    Once this issue is resolved, this transpilation pass should be removed from
    the Alice & Bob provider.

    This transpilation pass cannot be added to the transpilation stage plugin
    of the Alice & Bob provider, because the `RemoveResetInZeroState` runs
    in the optimization stage, which happens after the transpilation stage.

    For this reason, this pass is run manually right before the compilation
    from Qiskit to QIR.
    """

    def __init__(
        self, prep_instruction: Callable[[], Instruction] = _reset_prep
    ):
        super().__init__()
        self._prep = prep_instruction

    def run(self, dag: DAGCircuit) -> DAGCircuit:
        preparations = {'reset', 'initialize', 'state_preparation'}
        for node in dag.topological_nodes():
            if not isinstance(node, DAGInNode):
                continue
            if not isinstance(node.wire, Qubit):
                continue
            for successor in dag.successors(node):
                if not isinstance(successor, DAGOpNode):
                    continue
                if successor.name in preparations:
                    continue
                new_dag = DAGCircuit()
                new_dag.add_qubits(successor.qargs)
                new_dag.add_clbits(successor.cargs)
                new_dag.apply_operation_back(self._prep(), qargs=(node.wire,))
                new_dag.apply_operation_back(
                    successor.op,
                    qargs=successor.qargs,
                    cargs=successor.cargs,
                )
                dag.substitute_node_with_dag(successor, new_dag)
        return dag


class IdentityLayoutPass(TransformationPass):
    """Puts each qubit of the circuit on the physical qubit with the same
    index, if the circuit that the pass receives then fits the coupling map.

    The layout and the routing of Qiskit run before the translation stage,
    and they can choose another layout. This pass replaces that layout, and
    moves the final permutation of the qubits with it. A circuit with SWAP
    gates from the routing is moved too if it still fits.

    On a target with no Q gate, it also keeps the layout of Qiskit if a
    two-qubit gate then goes against the coupling map: such a target can have
    no gate to reverse it.
    """

    def __init__(self, coupling_map: CouplingMap, target: Target):
        super().__init__()
        self._check_map = CheckMap(coupling_map)
        self._check_direction = CheckGateDirection(coupling_map, target=target)
        self._has_q = 'sx' in target

    def run(self, dag: DAGCircuit) -> DAGCircuit:
        layout = self.property_set['layout']
        indices = self.property_set['original_qubit_indices']
        if layout is None or indices is None:
            return dag
        physical = layout.get_virtual_bits()
        target = {physical[bit]: index for bit, index in indices.items()}
        if all(old == new for old, new in target.items()):
            return dag
        moved = dag.copy_empty_like()
        for node in dag.topological_op_nodes():
            qargs = [
                dag.qubits[target[dag.find_bit(qubit).index]]
                for qubit in node.qargs
            ]
            moved.apply_operation_back(node.op, qargs=qargs, cargs=node.cargs)
        self._check_map.run(moved)
        if not self._check_map.property_set['is_swap_mapped']:
            return dag
        if not self._has_q:
            self._check_direction.run(moved)
            if not self._check_direction.property_set['is_direction_mapped']:
                return dag
        identity = Layout({target[old]: bit for bit, old in physical.items()})
        for register in layout.get_registers():
            identity.add_register(register)
        self.property_set['layout'] = identity
        final_layout = self.property_set['final_layout']
        if final_layout is not None:
            self.property_set['final_layout'] = Layout(
                {
                    target[end]: dag.qubits[target[dag.find_bit(bit).index]]
                    for bit, end in final_layout.get_virtual_bits().items()
                }
            )
        return moved


class IntToLabelInitializePass(TransformationPass):
    """
    A transpilation pass that transforms initializations using integers into
    initializations using labels.

    Example:
    ```
    circ = QuantumCircuit(2)
    circ.initialize(2)
    transpiled = pm.run(circ)
    print(circ)
    #      ┌────────────────┐
    # q_0: ┤0               ├
    #     │  Initialize(2) │
    # q_1: ┤1               ├
    #     └────────────────┘
    print(transpiled)
    #     ┌──────────────────┐
    # q_0: ┤0                 ├
    #     │  Initialize(1,0) │
    # q_1: ┤1                 ├
    #     └──────────────────┘
    ```
    """

    def run(self, dag: DAGCircuit) -> DAGCircuit:
        for node in dag.topological_op_nodes():
            if node.name != 'initialize':
                continue
            assert isinstance(node.op, Initialize)
            params = node.op.params
            if len(params) > 1:
                if isinstance(params[0], str):
                    continue
                raise TranspilerError(
                    'State vectors are not supported as input of initialize'
                    f' (params are {params}). Please use string labels like'
                    ' Initialize("+")'
                )
            assert len(params) == 1
            if not isinstance(params[0], (int, float, complex)):
                continue
            integer_state = int(np.real(params[0]))
            label_state = f'{integer_state:0{int(node.op.num_qubits)}b}'
            dag.substitute_node(
                node,
                Initialize(label_state),
            )
        return dag


class BreakDownInitializePass(TransformationPass):
    """
    A transpilation pass that transforms label, multi-qubit initializations
    into label, single-qubit initializations.

    Example:
    ```
    circ = QuantumCircuit(2)
    circ.initialize('10')
    transpiled = pm.run(circ)
    print(circ)
    #     ┌──────────────────┐
    # q_0: ┤0                 ├
    #     │  Initialize(1,0) │
    # q_1: ┤1                 ├
    #     └──────────────────┘
    print(transpiled)
    #     ┌───────────────┐
    # q_0: ┤ Initialize(0) ├
    #     ├───────────────┤
    # q_1: ┤ Initialize(1) ├
    #     └───────────────┘
    ```
    """

    def run(self, dag: DAGCircuit) -> DAGCircuit:
        for node in dag.topological_op_nodes():
            if node.name != 'initialize':
                continue
            assert isinstance(node.op, Initialize)
            params = node.op.params
            assert len(params) > 0
            if not isinstance(params[0], str):
                raise TranspilerError(
                    'At this stage in the transpilation process, only label'
                    f' initializations should exist (params are {params})'
                )
            new_dag = DAGCircuit()
            new_dag.add_qubits(node.qargs)
            new_dag.add_clbits(node.cargs)
            for index, state in enumerate(params[::-1]):
                new_dag.apply_operation_back(
                    Initialize(state), qargs=(node.qargs[index],)
                )
            dag.substitute_node_with_dag(node, new_dag)
        return dag


def _xy_lowering(
    node: DAGOpNode,
) -> Optional[Tuple[Tuple[str, ...], List[Instruction], float]]:
    """The native operations that each keep `node` as it is, then the form
    of `node` with Z operations and Q gates, and the global phase of that
    form."""
    if node.name == 'measure_x':
        return ('measure_x',), [SGate(), SXGate(), Measure()], 0.0
    if node.name == 'measure_x_destructive':
        natives = ('measure_x_destructive', 'measure_x')
        return natives, [SGate(), SXGate(), Measure()], 0.0
    if node.name == 'measure_y':
        return ('measure_y',), [SXGate(), Measure()], 0.0
    if node.name == 'initialize':
        state = node.op.params[0]
        if state == '+':
            return ('prepare_x',), [Initialize('0'), SXGate(), SGate()], 0.0
        if state == '-':
            return ('prepare_x',), [Initialize('1'), SXGate(), SGate()], 0.0
        if state == 'r':
            return ('prepare_y',), [Initialize('1'), SXGate()], 0.0
        if state == 'l':
            return ('prepare_y',), [Initialize('0'), SXGate()], 0.0
        return None
    if node.name == 'sxdg':
        return ('sxdg', 'rx'), _rx_form(-np.pi / 2)[0], np.pi / 2
    if node.name not in {'rx', 'ry'}:
        return None
    theta, turn_phase = _reduced(node.op.params[0])
    form, phase = (_rx_form if node.name == 'rx' else _ry_form)(theta)
    return (node.name, 'rx'), form, phase + turn_phase


def _reduced(theta: Any) -> Tuple[Any, float]:
    """`theta` brought into ]-π, π], and the global phase of the shift: a
    rotation by `theta + 2π` is the rotation by `theta` times -1."""
    if not isinstance(theta, (int, float)):
        return theta, 0.0
    reduced = math.remainder(theta, 2 * np.pi)
    if _is_angle(reduced, -np.pi):
        reduced = np.pi
    turns = round((theta - reduced) / (2 * np.pi))
    return reduced, turns * np.pi


def _rx_form(theta: Any) -> Tuple[List[Instruction], float]:
    if _is_angle(theta, 0):
        return [], 0.0
    if _is_angle(theta, np.pi / 2):
        return [SXGate()], -np.pi / 4
    if _is_angle(theta, -np.pi / 2):
        return [RZGate(np.pi), SXGate(), RZGate(np.pi)], 3 * np.pi / 4
    if _is_angle(theta, np.pi):
        return [XGate()], -np.pi / 2
    form = [
        RZGate(np.pi / 2),
        SXGate(),
        RZGate(theta - np.pi),
        SXGate(),
        RZGate(np.pi / 2),
    ]
    return form, -np.pi / 2


def _ry_form(theta: Any) -> Tuple[List[Instruction], float]:
    if _is_angle(theta, 0):
        return [], 0.0
    if _is_angle(theta, np.pi / 2):
        return [RZGate(-np.pi / 2), SXGate(), RZGate(np.pi / 2)], -np.pi / 4
    if _is_angle(theta, -np.pi / 2):
        return [RZGate(np.pi / 2), SXGate(), RZGate(-np.pi / 2)], -np.pi / 4
    if _is_angle(theta, np.pi):
        return [XGate(), RZGate(np.pi)], -np.pi / 2
    form = [SXGate(), RZGate(theta - np.pi), SXGate(), RZGate(np.pi)]
    return form, -np.pi / 2


# The tolerance of Qiskit to compare the parameters of two gates.
_ANGLE_TOLERANCE = 1e-10


def _is_angle(theta: Any, angle: float) -> bool:
    return (
        isinstance(theta, (int, float))
        and abs(theta - angle) <= _ANGLE_TOLERANCE
    )


class LowerXYBasisPass(TransformationPass):
    """Rewrites X and Y preparations, measurements and rotations into Z ones
    and Q gates (`sx`), for a target that has Q but not the operation.

    A lowered measurement leaves the qubit in the Z basis, unlike Qiskit's
    `measure_x` and `measure_y`, because a measurement on Helium destroys
    the qubit.

    `rx(0)` and `ry(0)` are removed. `rx(π/2)` is one Q gate, `rx(-π/2)`
    and `sxdg` are one Q gate between two `rz(π)`, and `rx(π)` is an `x`.
    `ry(±π/2)` is one Q gate between two `rz`, and `ry(π)` is an `x` and an
    `rz(π)`. An angle counts modulo 2π, and any other angle takes two Q
    gates. A target that has the rotation or `rx` keeps it.
    """

    def __init__(self, target: Target):
        super().__init__()
        self._target = target

    def run(self, dag: DAGCircuit) -> DAGCircuit:
        if 'sx' not in self._target:
            return dag
        for node in dag.op_nodes():
            lowering = _xy_lowering(node)
            if lowering is None or any(
                name in self._target for name in lowering[0]
            ):
                continue
            _, form, phase = lowering
            new_dag = DAGCircuit()
            new_dag.add_qubits(node.qargs)
            new_dag.add_clbits(node.cargs)
            new_dag.global_phase = phase
            for operation in form:
                new_dag.apply_operation_back(
                    operation,
                    qargs=node.qargs,
                    cargs=node.cargs if operation.num_clbits else (),
                )
            dag.substitute_node_with_dag(node, new_dag)
        return dag


class DestructiveMeasureXPass(TransformationPass):
    """Turns `measure_x` into `measure_x_destructive` on a target that has
    `measure_x_destructive` and not `measure_x`."""

    def __init__(self, target: Target):
        super().__init__()
        self._target = target

    def run(self, dag: DAGCircuit) -> DAGCircuit:
        if (
            'measure_x_destructive' not in self._target
            or 'measure_x' in self._target
        ):
            return dag
        for node in dag.named_nodes('measure_x'):
            dag.substitute_node(node, MeasureXDestructive())
        return dag


class RefuseAfterDestructiveMeasurementPass(AnalysisPass):
    """Raises TranspilerError if an operation follows a destructive
    measurement on a qubit.

    A destructive measurement has a name that ends with `_destructive`. It
    leaves the qubit with no state, so only a preparation or a delay can
    follow it.
    """

    def run(self, dag: DAGCircuit) -> None:
        preparations = {'reset', 'initialize'}
        measured: dict[Qubit, str] = {}
        for node in dag.topological_op_nodes():
            for qubit in node.qargs:
                if qubit not in measured:
                    continue
                if node.name in preparations:
                    del measured[qubit]
                elif node.name not in {'delay', 'barrier'}:
                    message = (
                        f'The {node.name} on physical qubit '
                        f'{dag.find_bit(qubit).index} follows the '
                        f'destructive measurement {measured[qubit]}. After '
                        'a destructive measurement, a qubit has no state: '
                        'only a preparation or a delay can follow.'
                    )
                    if node.name == 'swap':
                        message += (
                            ' If the routing added this swap, put a barrier '
                            'on all the qubits before the measurements.'
                        )
                    raise TranspilerError(message)
            if node.name.endswith('_destructive'):
                for qubit in node.qargs:
                    measured[qubit] = node.name


class SwapDirectionPass(TransformationPass):
    """Orders the qubits of each SWAP along a direction of the coupling map.

    The translation writes `swap(a, b)` as `cx(a, b)`, `cx(b, a)`,
    `cx(a, b)`. With `a` as the control of the wired CNOT, the translation
    reverses one CNOT of the SWAP and not two.
    """

    def __init__(self, coupling_map: Optional[CouplingMap]):
        super().__init__()
        self._edges = set(coupling_map.get_edges()) if coupling_map else set()

    def run(self, dag: DAGCircuit) -> DAGCircuit:
        for node in dag.named_nodes('swap'):
            first, second = (dag.find_bit(q).index for q in node.qargs)
            if (first, second) in self._edges:
                continue
            if (second, first) not in self._edges:
                continue
            new_dag = DAGCircuit()
            new_dag.add_qubits(node.qargs)
            new_dag.apply_operation_back(node.op, qargs=node.qargs[::-1])
            dag.substitute_node_with_dag(node, new_dag)
        return dag


class ReverseCnotPass(TransformationPass):
    """Reverses the CNOTs that are not in a direction of the coupling map,
    then translates the circuit to the target basis again.

    Raises TranspilerError if the target basis cannot express the reversal.
    """

    def __init__(
        self,
        coupling_map: CouplingMap,
        target: Target,
        translate: list[BasePass],
    ):
        super().__init__()
        self._edges = set(coupling_map.get_edges())
        self._gate_direction = GateDirection(coupling_map, target=target)
        self._translate = translate

    def run(self, dag: DAGCircuit) -> DAGCircuit:
        pair_counts: Counter = Counter()
        for node in dag.op_nodes():
            pair = tuple(dag.find_bit(qubit).index for qubit in node.qargs)
            if node.name == 'cx' and pair not in self._edges:
                pair_counts[pair] += 1
        reversed_pairs = [
            f'{pair} x{n}' if n > 1 else str(pair)
            for pair, n in pair_counts.items()
        ]
        dag = self._gate_direction.run(dag)
        try:
            for translation in self._translate:
                dag = translation.run(dag)
        except TranspilerError as exc:
            cnots = (
                f'the cx on qubits {", ".join(reversed_pairs)}'
                if reversed_pairs
                else 'a cx in a control-flow block'
            )
            raise TranspilerError(
                f'The target cannot reverse {cnots} to a direction of the '
                'coupling map. The target basis has no gates to do the '
                'reversal.'
            ) from exc
        if reversed_pairs:
            warnings.warn(
                'Reversed the cx on physical qubits '
                f'{", ".join(reversed_pairs)} to match the wiring.'
            )
        return dag


class StatePreparationPlugin(PassManagerStagePlugin):
    """A translation plugin built on top of the base translator plugin with
    the extra operations:
    - Put each qubit of the circuit on the physical qubit with the same index
      if the circuit then needs no SWAP and the user gave no initial layout.
    - Ensure all qubits are initialized with a known state among 0, 1, +, -.
    - Format and break down the initialize gates.
    - Use the destructive X measurement of a target that has no other one.
    - Rewrite X and Y preparations, measurements and rotations into Z ones
      and Q gates on a target with Q that does not announce them.
    - Ensure we unroll custom gate definitions before applying synthesis.
    - Order the qubits of each SWAP along a direction of a directed coupling
      map.
    - Reverse the CNOTs that are not in a direction of a directed coupling
      map.
    - Apply a layout embedding from the target's coupling map if the circuit
      has no layout.
    - Refuse an operation that follows a destructive measurement.
    """

    def pass_manager(
        self,
        pass_manager_config: PassManagerConfig,
        optimization_level=None,
    ) -> PassManager:
        custom_pm = PassManager()
        if (
            pass_manager_config.coupling_map is not None
            and pass_manager_config.initial_layout is None
        ):
            custom_pm.append(
                IdentityLayoutPass(
                    pass_manager_config.coupling_map,
                    pass_manager_config.target,
                )
            )
        custom_pm.append(EnsurePreparationPass(lambda: Initialize('0')))
        custom_pm.append(IntToLabelInitializePass())
        custom_pm.append(BreakDownInitializePass())
        custom_pm.append(DestructiveMeasureXPass(pass_manager_config.target))
        custom_pm.append(RefuseAfterDestructiveMeasurementPass())
        custom_pm.append(LowerXYBasisPass(pass_manager_config.target))

        # Can probably be removed (replaced by HighLevelSynthesis?)
        custom_pm.append(
            UnrollCustomDefinitions(
                equivalence_library=SessionEquivalenceLibrary,
                basis_gates=pass_manager_config.basis_gates,
                target=pass_manager_config.target,
            )
        )
        # Lowers the operations that the unrolled custom gates hold.
        custom_pm.append(LowerXYBasisPass(pass_manager_config.target))

        # Replace passes from qiskit generate_translation_passmanager() with
        # passes that work for us.
        # By default, qiskit runs UnitarySynthesis, HighLevelSynthesis and
        # BasisTranslator, then corrects the gate directions.
        # The passes below also handle a Clifford + T basis.

        if 'rz' in pass_manager_config.target:
            # In this case, no need to modify the BasisTranslator pass and to
            # force the SK synthesis after.
            need_synthesis = False
            basis_translator_target = pass_manager_config.target
        else:
            # In this case, our basis target consists of Clifford + T gate,
            # i.e. {cx, h, s, t}. It does not contain unitary rotations
            # (e.g. rz).
            #
            # This is a universal set of gates, but it requires synthesis
            # (e.g. with SK algorithm), for transpilation to succeed. This
            # synthesis (that transforms rotations into discrete gates of our
            # basis target) is done during the UnitarySynthesis pass.
            #
            # Unfortunately, qiskit BasisTranslator pass does not handle
            # synthesis. It tries to match existing gates in the circuit to
            # gates in the target basis, but only for exact equivalence (doing
            # a graph search).
            #
            # Therefore, as a workaround, when the target basis does not
            # support unitary rotations natively, we
            #   - add the 'rz' to the BasisTranslator target basis set, to
            #     trick the algorithm into thinking that rotations are
            #     supported by the target.
            #   - add a 2nd UnitarySynthesis pass after that, to get
            #     rid of any 'rz' pass generated in the pass above.
            #
            # Example :
            # > Input circuit ('cs')
            # q_0: ──■──
            #      ┌─┴─┐
            # q_1: ┤ S ├
            #      └───┘
            #
            # > output of BasisTranslator, with 'rz' in target :
            #      ┌─────────┐
            # q_0: ┤ Rz(π/4) ├──■────────────────■─────────────
            #      └─────────┘┌─┴─┐┌──────────┐┌─┴─┐┌─────────┐
            # q_1: ───────────┤ X ├┤ Rz(-π/4) ├┤ X ├┤ Rz(π/4) ├
            #                 └───┘└──────────┘└───┘└─────────┘
            #
            # > output of BasisTranslator, without 'rz' in target :
            # TranspilerError: "Unable to translate the operations..."
            #
            # > output of the 2nd UnitarySynthesis :
            #      ┌───┐
            # q_0: ┤ T ├──■───────────■───────
            #      └───┘┌─┴─┐┌─────┐┌─┴─┐┌───┐
            # q_1: ─────┤ X ├┤ Tdg ├┤ X ├┤ T ├
            #           └───┘└─────┘└───┘└───┘
            need_synthesis = True

            # Ideally, we would use the `target_basis` argument of
            # BasisTranslator to specify we want to add the "rz" gate.
            # Unfortunately, in the .run method, this argument is ignored in
            # favor of the target.target_basis when the target is defined.
            # Therefore, we create a copy of the current target and modify
            # its set of supported instructions just for this pass.
            basis_translator_target = deepcopy(pass_manager_config.target)
            basis_translator_target.add_instruction(RZGate(0))

        custom_pm.append(_get_unitary_synthesis(pass_manager_config))
        custom_pm.append(_get_high_level_synthesis(pass_manager_config))
        translate = [
            BasisTranslator(
                SessionEquivalenceLibrary,
                pass_manager_config.basis_gates,
                basis_translator_target,
            ),
        ]
        if need_synthesis:
            translate.append(_get_unitary_synthesis(pass_manager_config))
        custom_pm.append(SwapDirectionPass(pass_manager_config.coupling_map))
        custom_pm.append(translate)

        coupling_map = pass_manager_config.coupling_map
        if coupling_map is not None and not coupling_map.is_symmetric:
            custom_pm.append(
                CheckGateDirection(
                    coupling_map, target=pass_manager_config.target
                )
            )
            custom_pm.append(
                ConditionalController(
                    ReverseCnotPass(
                        coupling_map, pass_manager_config.target, translate
                    ),
                    condition=lambda props: not props['is_direction_mapped'],
                )
            )

        embed = PassManager([TrivialLayout(pass_manager_config.target)])
        embed += generate_embed_passmanager(pass_manager_config.coupling_map)
        custom_pm.append(
            ConditionalController(
                embed.to_flow_controller(),
                condition=lambda props: props['layout'] is None,
            )
        )
        custom_pm.append(RefuseAfterDestructiveMeasurementPass())
        return custom_pm
