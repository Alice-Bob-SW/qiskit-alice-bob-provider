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


from pathlib import Path
from textwrap import dedent

import numpy as np
import pytest
from qiskit import (
    ClassicalRegister,
    QiskitError,
    QuantumCircuit,
    QuantumRegister,
    transpile,
)
from qiskit.circuit import Clbit, Parameter
from qiskit.providers import Options
from qiskit.result import Result
from qiskit.transpiler.exceptions import TranspilerError
from requests_mock.mocker import Mocker

from qiskit_alice_bob_provider.qir import circuit_to_qir
from qiskit_alice_bob_provider.remote.api.client import AliceBobApiException
from qiskit_alice_bob_provider.remote.backend import (
    AliceBobRemoteBackend,
    _ab_input_params_from_options,
)
from qiskit_alice_bob_provider.remote.provider import AliceBobRemoteProvider


def test_get_backend(mocked_targets) -> None:
    provider = AliceBobRemoteProvider(api_key='foo')
    backend = provider.get_backend('EMU:1Q:LESCANNE_2020')
    assert isinstance(backend, AliceBobRemoteBackend)
    assert backend.options['average_nb_photons'] == 4.0  # Default value.


def test_get_backend_with_options(mocked_targets) -> None:
    provider = AliceBobRemoteProvider(api_key='foo')
    backend = provider.get_backend(
        'EMU:1Q:LESCANNE_2020', average_nb_photons=6.0
    )
    assert isinstance(backend, AliceBobRemoteBackend)
    assert backend.options['average_nb_photons'] == 6.0


def test_get_multiple_backends_with_options(mocked_targets) -> None:
    """
    Test that getting multiple backends with different options does not affect
    the default backend options.
    """
    provider = AliceBobRemoteProvider(api_key='foo')
    default_backend = provider.get_backend('EMU:1Q:LESCANNE_2020')
    _ = provider.get_backend(
        'EMU:1Q:LESCANNE_2020', average_nb_photons=6, shots=10
    )
    backend = provider.get_backend('EMU:1Q:LESCANNE_2020')

    # Ensure that the backend objects are different instances
    assert default_backend is not backend
    # Ensure that the options objects are different instances
    assert default_backend.options is not backend.options
    # Ensure that the default options are equal
    assert default_backend.options == backend.options


def test_get_backend_options_validation(mocked_targets) -> None:
    provider = AliceBobRemoteProvider(api_key='foo')
    with pytest.raises(ValueError):
        provider.get_backend('EMU:1Q:LESCANNE_2020', average_nb_photons=40)
    with pytest.raises(ValueError):
        provider.get_backend('EMU:1Q:LESCANNE_2020', average_nb_photons=-1)
    with pytest.raises(ValueError):
        provider.get_backend('EMU:1Q:LESCANNE_2020', shots=0)
    with pytest.raises(ValueError):
        provider.get_backend('EMU:1Q:LESCANNE_2020', shots=1e10)
    with pytest.raises(ValueError):
        provider.get_backend('EMU:1Q:LESCANNE_2020', bad_option=1)


def test_execute_options_validation(mocked_targets) -> None:
    # We are permissive in our options system, allowing the user to both
    # define options when creating the backend and executing.
    # We therefore need to test both behaviors.
    c = QuantumCircuit(1, 1)
    provider = AliceBobRemoteProvider(api_key='foo')
    backend = provider.get_backend('EMU:1Q:LESCANNE_2020')
    with pytest.raises(ValueError):
        backend.run(c, average_nb_photons=40)
    with pytest.raises(ValueError):
        backend.run(c, average_nb_photons=-1)
    with pytest.raises(ValueError):
        backend.run(c, bad_option=1)
    with pytest.raises(ValueError):
        backend.run(c, shots=0)
    with pytest.raises(ValueError):
        backend.run(c, shots=1e10)


def test_run_refuses_average_nb_photons(mocked_targets) -> None:
    backend = AliceBobRemoteProvider(api_key='foo').get_backend(
        'EMU:1Q:LESCANNE_2020'
    )
    with pytest.raises(ValueError, match='get_backend'):
        backend.run(QuantumCircuit(1, 1), average_nb_photons=4)


def test_too_many_qubits_clients_side(mocked_targets) -> None:
    c = QuantumCircuit(3, 1)
    provider = AliceBobRemoteProvider(api_key='foo')
    backend = provider.get_backend('EMU:1Q:LESCANNE_2020')
    with pytest.raises(TranspilerError):
        transpile(c, backend)


def test_input_not_quantum_circuit(mocked_targets) -> None:
    c1 = QuantumCircuit(1, 1)
    c2 = QuantumCircuit(1, 1)
    s1 = object()
    s2 = object()
    provider = AliceBobRemoteProvider(api_key='foo')
    backend = provider.get_backend('EMU:1Q:LESCANNE_2020')
    with pytest.raises(NotImplementedError):
        backend.run([c1, c2])
    with pytest.raises(NotImplementedError):
        backend.run(s1)
    with pytest.raises(NotImplementedError):
        backend.run([s1, s2])


def test_counts_ordering(successful_job: Mocker) -> None:
    c = QuantumCircuit(1, 2)
    c.initialize('+', 0)
    c.measure_x(0, 0)
    c.measure(0, 1)
    provider = AliceBobRemoteProvider(api_key='foo')
    backend = provider.get_backend('EMU:1Q:LESCANNE_2020')
    job = backend.run(c)
    counts = job.result(wait=0).get_counts()
    expected = {'11': 12, '10': 474, '01': 6, '00': 508}
    assert counts == expected
    counts = job.result(wait=0).get_counts()  # testing memoization
    assert counts == expected


def test_counts_have_a_space_between_two_registers(
    successful_job: Mocker,
) -> None:
    first, second = ClassicalRegister(1, 'a'), ClassicalRegister(1, 'b')
    c = QuantumCircuit(QuantumRegister(1), first, second)
    c.initialize('+', 0)
    c.measure_x(0, first[0])
    c.measure(0, second[0])
    provider = AliceBobRemoteProvider(api_key='foo')
    backend = provider.get_backend('EMU:1Q:LESCANNE_2020')
    counts = backend.run(c).result(wait=0).get_counts()
    assert counts == {'1 1': 12, '1 0': 474, '0 1': 6, '0 0': 508}


def test_registers_of_different_sizes_split_with_result_0_last(
    successful_job: Mocker,
) -> None:
    # The server writes result 0 as the last character of a bitstring.
    successful_job.register_uri(
        'GET', '/v1/jobs/my-job/output', text='110,7\n001,3\n'
    )
    first, second = ClassicalRegister(1, 'a'), ClassicalRegister(2, 'b')
    c = QuantumCircuit(QuantumRegister(3), first, second)
    c.measure([0, 1, 2], [0, 1, 2])
    provider = AliceBobRemoteProvider(api_key='foo')
    backend = provider.get_backend('ALL_INSTRUCTIONS')
    counts = backend.run(c).result(wait=0).get_counts()
    assert counts == {'11 0': 7, '00 1': 3}


def _loose_bit_circuit() -> QuantumCircuit:
    c = QuantumCircuit(QuantumRegister(3), ClassicalRegister(2, 'a'))
    c.add_bits([Clbit()])
    return c


def _shared_bit_circuit() -> QuantumCircuit:
    first = ClassicalRegister(2, 'a')
    c = QuantumCircuit(QuantumRegister(3), first)
    c.add_register(ClassicalRegister(bits=[first[1]], name='b'))
    return c


@pytest.mark.parametrize(
    'build, output, expected',
    [
        (_loose_bit_circuit, '110,7\n', {'110': 7}),
        (_shared_bit_circuit, '10,7\n', {'10': 7}),
    ],
)
def test_counts_keep_every_bit_when_registers_do_not_split_the_clbits(
    successful_job: Mocker, build, output: str, expected: dict
) -> None:
    successful_job.register_uri('GET', '/v1/jobs/my-job/output', text=output)
    c = build()
    c.measure(range(c.num_clbits), range(c.num_clbits))
    provider = AliceBobRemoteProvider(api_key='foo')
    backend = provider.get_backend('ALL_INSTRUCTIONS')
    assert backend.run(c).result(wait=0).get_counts() == expected


def test_failed_transpilation(failed_transpilation_job: Mocker) -> None:
    c = QuantumCircuit(1, 1)
    provider = AliceBobRemoteProvider(api_key='foo')
    backend = provider.get_backend('EMU:1Q:LESCANNE_2020')
    job = backend.run(c)
    res: Result = job.result(wait=0)
    assert res.results[0].data.input_qir is not None
    assert res.results[0].data.transpiled_qir is None
    res = job.result(wait=0)  # testing memoization
    assert res.results[0].data.input_qir is not None
    assert res.results[0].data.transpiled_qir is None
    with pytest.raises(QiskitError):
        res.get_counts()


def test_failed_execution(failed_execution_job: Mocker) -> None:
    c = QuantumCircuit(1, 1)
    provider = AliceBobRemoteProvider(api_key='foo')
    backend = provider.get_backend('EMU:1Q:LESCANNE_2020')
    job = backend.run(c)
    res: Result = job.result(wait=0)
    assert res.results[0].data.input_qir is not None
    assert res.results[0].data.transpiled_qir is not None
    with pytest.raises(QiskitError):
        res.get_counts()


def test_cancel_job(cancellable_job: Mocker) -> None:
    c = QuantumCircuit(1, 1)
    provider = AliceBobRemoteProvider(api_key='foo')
    backend = provider.get_backend('EMU:1Q:LESCANNE_2020')
    job = backend.run(c)
    job.cancel()
    res: Result = job.result(wait=0)
    assert res.results[0].data.input_qir is not None
    assert res.results[0].data.transpiled_qir is not None
    with pytest.raises(QiskitError):
        res.get_counts()


def test_failed_server_side_validation(failed_validation_job: Mocker) -> None:
    c = QuantumCircuit(1, 1)
    provider = AliceBobRemoteProvider(api_key='foo')
    backend = provider.get_backend('EMU:1Q:LESCANNE_2020')
    with pytest.raises(AliceBobApiException):
        backend.run(c)


def _job_created(mocker: Mocker) -> bool:
    return any(
        r.method == 'POST' and r.path == '/v1/jobs/'
        for r in mocker.request_history
    )


def test_dt_delay_refused_at_transpilation(successful_job: Mocker) -> None:
    c = QuantumCircuit(1, 1)
    c.delay(100_000, 0, unit='dt')
    c.measure(0, 0)
    provider = AliceBobRemoteProvider(api_key='foo')
    backend = provider.get_backend('EMU:1Q:LESCANNE_2020')
    with pytest.raises(TranspilerError, match='a unit of time'):
        transpile(c, backend)


def test_untranspiled_delay_in_us_refused_before_job_creation(
    successful_job: Mocker,
) -> None:
    c = QuantumCircuit(1, 1)
    c.delay(1.5, 0, unit='us')
    c.measure(0, 0)
    provider = AliceBobRemoteProvider(api_key='foo')
    backend = provider.get_backend('EMU:1Q:LESCANNE_2020')
    with pytest.raises(ValueError, match='has the unit "us", not ns'):
        backend.run(c)
    assert not _job_created(successful_job)


def test_untranspiled_fraction_of_a_nanosecond_refused_before_job_creation(
    successful_job: Mocker,
) -> None:
    c = QuantumCircuit(1, 1)
    c.delay(7.5, 0, unit='ns')
    c.measure(0, 0)
    provider = AliceBobRemoteProvider(api_key='foo')
    backend = provider.get_backend('EMU:1Q:LESCANNE_2020')
    with pytest.raises(ValueError, match='transpile the circuit'):
        backend.run(c)
    assert not _job_created(successful_job)


def test_dt_delay_in_if_test_refused_before_job_creation(
    successful_job: Mocker,
) -> None:
    c = QuantumCircuit(1, 1)
    c.measure(0, 0)
    with c.if_test((c.clbits[0], 1)):
        c.delay(100_000, 0, unit='dt')
    c.measure(0, 0)
    provider = AliceBobRemoteProvider(api_key='foo')
    backend = provider.get_backend('EMU:1Q:LESCANNE_2020')
    with pytest.raises(ValueError, match=r'dt on qubits \[0\]'):
        backend.run(c)
    assert not _job_created(successful_job)


def test_dt_delay_in_block_reports_the_outer_qubit(
    successful_job: Mocker,
) -> None:
    c = QuantumCircuit(3, 1)
    c.measure(0, 0)
    with c.if_test((c.clbits[0], 1)):
        c.delay(100_000, 2, unit='dt')
    provider = AliceBobRemoteProvider(api_key='foo')
    backend = provider.get_backend('ALL_INSTRUCTIONS')
    with pytest.raises(ValueError, match=r'dt on qubits \[2\]'):
        backend.run(c)
    assert not _job_created(successful_job)


def _unbound_delay() -> QuantumCircuit:
    c = QuantumCircuit(1, 1)
    c.initialize('0', 0)
    c.delay(Parameter('t'), 0, unit='us')
    c.measure(0, 0)
    return c


def _two_qubit_initialize() -> QuantumCircuit:
    c = QuantumCircuit(2, 2)
    c.initialize('00')
    c.measure([0, 1], [0, 1])
    return c


@pytest.mark.parametrize(
    'circuit, message',
    [
        (_unbound_delay(), 'are not bound'),
        (_two_qubit_initialize(), 'Cannot prepare the state'),
    ],
)
def test_conversion_error_raised_before_job_creation(
    successful_job: Mocker, circuit: QuantumCircuit, message: str
) -> None:
    provider = AliceBobRemoteProvider(api_key='foo')
    backend = provider.get_backend('EMU:1Q:LESCANNE_2020')
    with pytest.raises(ValueError, match=message):
        backend.run(circuit)
    assert not _job_created(successful_job)


@pytest.mark.parametrize(
    'duration, unit, nanoseconds',
    [(100, 'us', 100_000), (3000, 'ns', 3000), (7.5, 'ns', 8)],
)
def test_transpiled_delay_runs_in_whole_nanoseconds(
    successful_job: Mocker, duration: float, unit: str, nanoseconds: int
) -> None:
    c = QuantumCircuit(1, 1)
    c.delay(duration, 0, unit=unit)
    c.measure(0, 0)
    provider = AliceBobRemoteProvider(api_key='foo')
    backend = provider.get_backend('EMU:1Q:LESCANNE_2020')
    job = backend.run(transpile(c, backend))
    assert job.result(wait=0).get_counts()
    upload = next(
        r
        for r in successful_job.request_history
        if r.method == 'POST' and r.path == '/v1/jobs/my-job/input'
    )
    delay_call = (
        f'call void @__quantum__qis__delay__body(i64 {nanoseconds}, ptr null)'
    )
    assert delay_call in upload.body.decode()


def test_ab_input_params_from_options() -> None:
    options = Options(shots=43, average_nb_photons=3.2, foo_hey='bar')
    params = _ab_input_params_from_options(options)
    assert params == {'nbShots': 43, 'averageNbPhotons': 3.2, 'fooHey': 'bar'}


def test_ab_input_params_from_options_with_numpy() -> None:
    options = Options(shots=43, average_nb_photons=np.int32(3), foo_hey='bar')
    params = _ab_input_params_from_options(options)
    assert params == {'nbShots': 43, 'averageNbPhotons': 3, 'fooHey': 'bar'}


def test_translation_plugin_and_qir(mocked_targets) -> None:
    provider = AliceBobRemoteProvider(api_key='foo')
    backend = provider.get_backend('ALL_INSTRUCTIONS')

    c = QuantumCircuit(4, 4)
    c.initialize('-01+')
    c.measure([0, 1], [2, 3])
    c.measure_x(2, 0)
    c.measure_x(3, 1)

    transpiled = transpile(c, backend)
    qir = circuit_to_qir(transpiled)

    assert (
        dedent(
            Path(
                'tests/resources/test_translation_plugin_and_qir.ll'
            ).read_text(encoding='utf-8')
        )
        in qir
    )


def test_determine_translation_plugin(mocked_targets) -> None:
    p = AliceBobRemoteProvider(api_key='foo')

    # Rotations available
    assert (
        p.get_backend('ALL_INSTRUCTIONS').get_translation_stage_plugin()
        == 'state_preparation'
    )

    # H and T missing
    assert (
        p.get_backend('EMU:1Q:LESCANNE_2020').get_translation_stage_plugin()
        == 'state_preparation'
    )

    # T missing
    assert (
        p.get_backend('H').get_translation_stage_plugin()
        == 'state_preparation'
    )

    # ok
    assert (
        p.get_backend('H_T').get_translation_stage_plugin() == 'sk_synthesis'
    )


def test_y_basis_circuit_converts(mocked_targets) -> None:
    provider = AliceBobRemoteProvider(api_key='foo')
    backend = provider.get_backend('ALL_INSTRUCTIONS')
    c = QuantumCircuit(2, 2)
    c.initialize('lr')
    c.measure_y(0, 0)
    c.measure_y(1, 1)
    qir = circuit_to_qir(transpile(c, backend))
    assert 'call void @__quantum__qis__prepare_y__body(i1 false' in qir
    assert 'call void @__quantum__qis__prepare_y__body(i1 true' in qir
    assert qir.count('call void @__quantum__qis__my__body(') == 2


@pytest.mark.parametrize(
    'name, is_reset_added', [('EMU:1Q:LESCANNE_2020', True), ('H', False)]
)
def test_run_adds_a_reset_only_if_the_target_has_one(
    successful_job: Mocker, name: str, is_reset_added: bool
) -> None:
    c = QuantumCircuit(1, 1)
    c.measure(0, 0)
    backend = AliceBobRemoteProvider(api_key='foo').get_backend(name)
    backend.run(c)
    upload = next(
        r
        for r in successful_job.request_history
        if r.method == 'POST' and r.path == '/v1/jobs/my-job/input'
    )
    assert ('__quantum__qis__reset__body' in upload.body.decode()) == (
        is_reset_added
    )
