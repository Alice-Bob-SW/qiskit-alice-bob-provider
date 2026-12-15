# Alice & Bob Qiskit provider

This project contains a provider that allows access to
[Alice & Bob](https://alice-bob.com/) QPUs and emulators using
the Qiskit framework.

Full documentation
[is available here](https://felis.alice-bob.com/docs/)
and sample notebooks using the provider
[are available here](https://github.com/Alice-Bob-SW/felis/tree/main/samples).

## Installation

You can install the provider using `pip`:

```bash
pip install qiskit-alice-bob-provider
```

`pip` will handle installing all the python dependencies automatically and you
will always install the latest (and well-tested) version.

The provider requires Python 3.10 to 3.13 and Qiskit 2.x (2.5 or a later 2.x
release).

## Migration from Qiskit 1.x

If your code was written for Qiskit 1.x, update it as follows:

- Replace `c_if` with `if_test`:

  ```python
  # Qiskit 1.x
  circ.x(0).c_if(0, 1)
  # Qiskit 2.x
  with circ.if_test((circ.clbits[0], 1)):
      circ.x(0)
  ```

- Read the result headers as dictionaries: write
  `result.results[0].header['name']`, not `result.results[0].header.name`.
- `qiskit.execute`, `BackendV1` and `ProviderV1` do not exist. Call
  `transpile(circ, backend)`, then `backend.run(...)`. The provider backends
  are `BackendV2` instances.
- Give the backend to `transpile`. `transpile(circ, basis_gates=[...])` does
  not accept the provider instructions (`initialize`, `measure_x`), and
  `transpile` has no `instruction_durations` argument.
- Bind the parameters with `assign_parameters` before you call `transpile`.
  The durations of `delay` and `rz` and the Solovay-Kitaev synthesis need the
  parameter values, so an unbound parameter causes an error. For the same
  reason, do not give parameter values to `BackendSamplerV2` in a PUB.
- `QuantumCircuit.duration` still works, but Qiskit marks it as deprecated.
  Its replacement, `QuantumCircuit.estimate_duration(backend.target)`, does
  not work with the provider backends yet.
- On `EMU:40Q:PHYSICAL_CATS`, prepare each qubit with its own `initialize`.
  A multi-qubit `initialize`, for example `circ.initialize('0000+')`, stops the
  VF2 layout pass, and the transpiler can then add SWAP gates.

## Remote execution on Alice & Bob QPUs: use your API key

To obtain an API key, get a Felis Cloud subscription on the [Google Cloud Marketplace](https://console.cloud.google.com/marketplace/product/cloud-prod-0/felis-cloud) or [contact Alice & Bob](https://alice-bob.com/contact/).

You can initialize the Alice & Bob remote provider using your API key
locally with:

```python
from qiskit_alice_bob_provider import AliceBobRemoteProvider
ab = AliceBobRemoteProvider('MY_API_KEY')
```

Where `MY_API_KEY` is your API key to the Alice & Bob API.

```python
print(ab.backends())
backend = ab.get_backend('EMU:1Q:LESCANNE_2020')
```

The backend can then be used like a regular Qiskit backend:

```python
from qiskit import QuantumCircuit

c = QuantumCircuit(1, 2)
c.initialize('+', 0)
c.measure_x(0, 0)
c.measure(0, 1)
job = backend.run(c)
res = job.result()
print(res.get_counts())
```

On `QPU:18Q:HELIUM`, a `reset` prepares the qubit in the state 0, like
`initialize('0')`. A reset in the middle of a circuit is at your own risk.
An X or Y preparation or measurement becomes a Z one plus one Q gate. After
an X or Y measurement, the qubit stays in the Z basis, because a measurement
on Helium destroys the qubit.

If the target announces a destructive X measurement and no other X
measurement, `measure_x` becomes `measure_x_destructive`, with no Q gate. You
can also write `circ.measure_x_destructive(qubit, clbit)`, on each backend.
After a `measure_x_destructive` the qubit has no state. The transpilation
refuses each later operation on that qubit, except an `initialize`, a `reset`
or a `delay`.

The routing of Qiskit can add a SWAP on a qubit after its measurement, for a
gate between two qubits that are not neighbours. The transpilation then moves
the `measure_x_destructive` after the SWAP, to the qubit that holds the state
to measure. The results do not change. A SWAP that you write after a
`measure_x_destructive` has the same effect: the other qubit of the SWAP then
has no state.

The transpilation puts qubit i of the circuit on qubit i of the backend if
the circuit then needs no SWAP. If the circuit needs a SWAP, Qiskit can choose
another layout at levels 1 to 3. An `initial_layout` that you give to
`transpile` is always used.

At levels 2 and 3, Qiskit can remove a SWAP gate that you wrote and keep it
as a permutation of the qubits. The rule above then applies to the circuit
without this gate. So a circuit with a SWAP gate can get another layout at
these levels, also if each of its gates is on two neighbour qubits.
Read `transpiled.layout` to know where a qubit is.

A Q gate (`sx`) breaks the noise bias of a cat qubit: it turns phase flips into
bit flips. At optimization level 0, the transpilation writes each X or Y
rotation with Q gates and `rz`: `rx` and `ry` take two Q gates at every angle,
and `sxdg` takes one. At levels 1 to 3, the optimization of Qiskit removes the
Q gates that an angle does not need: `rx(±π/2)` and `ry(±π/2)` take one Q
gate, and `rx(0)`, `ry(0)`, `rx(π)` and `ry(π)` take none. The transpilation
and `run` warn with the count of Q gates of the circuit.

The remote backends run each delay as a whole number of nanoseconds. The
transpilation for the backend converts each delay to nanoseconds, rounds it to
the nearest whole number, a half to the even number, and warns at each
rounding. `run` accepts only a delay in ns that is a whole number of
nanoseconds, so transpile the circuit for the backend, without
`scheduling_method`. The longest delay is 2^63 - 1 ns.

## Execution through Qaptiva: use a myQLM server

A Qaptiva node can have no access to the Alice & Bob API. On such a node, the
provider sends its jobs through an anb-myqlm-server, which runs them on the
API. Install the `qaptiva` extra, which adds
myQLM:

```bash
pip install "qiskit-alice-bob-provider[qaptiva]"
```

Connect the provider to the server with a myQLM `RemoteQPU`. The backends
take the same options as the remote backends:

```python
from qat.qpus import RemoteQPU
from qiskit import transpile
from qiskit_alice_bob_provider.qaptiva import AliceBobQaptivaProvider

ab = AliceBobQaptivaProvider(RemoteQPU(port=1235, ip='10.0.0.1'))
backend = ab.get_backend('EMU:1Q:LESCANNE_2020', average_nb_photons=6.0)
job = backend.run(transpile(c, backend), shots=500)
print(job.result().get_counts())
```

`run` waits until the server returns the counts. The `memory` option is not
available through Qaptiva. The provider refuses a server with another
protocol version: use the anb-myqlm-server release that matches the
provider.

## Local emulation of cat qubit processors

This project contains multiple emulators of multi cat qubit processors.

```python
from qiskit_alice_bob_provider import AliceBobLocalProvider
from qiskit import QuantumCircuit, transpile

provider = AliceBobLocalProvider()
print(provider.backends())
# EMU:6Q:PHYSICAL_CATS, EMU:40Q:PHYSICAL_CATS, EMU:40Q:LOGICAL_TARGET,
# EMU:40Q:LOGICAL_NOISELESS, EMU:15Q:LOGICAL_EARLY, EMU:1Q:LESCANNE_2020,
# EMU:18Q:HELIUM_NOISELESS
```

The `EMU:nQ:PHYSICAL_CATS` backends are theoretical models of quantum processors made
up of physical cat qubits.
They can be used to study the properties of error correction codes implemented
with physical cat qubits, for different hardware performance levels
(see the parameters of class `PhysicalCatProcessor`).

The `EMU:nQ:LOGICAL_*` backends model logical qubits made of physical cat
qubits, assembled with a repetition code that corrects phase flips.
They expose the discrete Clifford+T gate set (`h`, `s`, `sdg`, `t`, `tdg`, `x`,
`z`, `cx`, `ccx`), so the transpiler approximates any other rotation with the
Solovay-Kitaev algorithm.
The default recursion degree is 3, and the default depth of the basic
approximations is 5. A higher degree gives a longer circuit. It gives a more
accurate approximation only if the depth is also high enough. To change them:

```python
transpile(
    circ,
    backend,
    unitary_synthesis_plugin_config={'recursion_degree': 3, 'depth': 10},
)
```

Qiskit 2.5 does not accept a `basic_approximations` value in this
configuration.

The `EMU:1Q:LESCANNE_2020` backend is an interpolated model simulating the processor
used in the [seminal paper](https://arxiv.org/pdf/1907.11729.pdf) by Raphaël
Lescanne in 2020.
This interpolated model is configured to act as a digital twin of the cat qubit
used in this paper.
It does not represent the current performance of Alice & Bob's cat qubits.

The example below schedules and simulates a Bell state preparation circuit on
a `EMU:6Q:PHYSICAL_CATS` processor, for different values of parameters
`average_nb_photons` and `kappa_2`.

```python
from qiskit_alice_bob_provider import AliceBobLocalProvider
from qiskit import QuantumCircuit, transpile

provider = AliceBobLocalProvider()

circ = QuantumCircuit(2, 2)
circ.initialize('0+')
circ.cx(0, 1)
circ.measure(0, 0)
circ.measure(1, 1)

# Default 6-qubit QPU with the ratio of memory dissipation rates set to
# k1/k2=1e-5 and cat size, average_nb_photons, set to 16.
backend = provider.get_backend('EMU:6Q:PHYSICAL_CATS')

print(transpile(circ, backend).draw())
# *Displays a timed and scheduled circuit*

print(backend.run(circ, shots=100000).result().get_counts())
# {'00': 49910, '11': 50090}

# Changing the cat size from 16 (default) to 4 and k1/k2 to 1e-2.
backend = provider.get_backend(
    'EMU:6Q:PHYSICAL_CATS', average_nb_photons=4, kappa_2=1e4
)
print(backend.run(circ, shots=100000).result().get_counts())
# {'01': 1788, '10': 1757, '00': 48122, '11': 48333}
```

## Local emulation of the Helium chip

The backend `EMU:18Q:HELIUM_NOISELESS` emulates the Helium chip on your
machine, with no noise, no API key and no network access: 18 qubits on a
ring, with the native operations of the chip.

```python
from qiskit import QuantumCircuit, transpile
from qiskit_alice_bob_provider import AliceBobLocalProvider

backend = AliceBobLocalProvider().get_backend('EMU:18Q:HELIUM_NOISELESS')

circ = QuantumCircuit(2, 2)
circ.h(0)
circ.cx(0, 1)
circ.measure([0, 1], [0, 1])

transpiled = transpile(circ, backend)
print(backend.run(transpiled, shots=1000).result().get_counts())
```

`transpile` gives the circuit that it gives for the remote Helium target.
`run` takes one circuit and the options `shots` (1 to 100 000) and `memory`.

Before it simulates, `run` checks the circuit as the server does. If the chip
does not accept the circuit, `run` raises `ProgramRefusedError`, and its
`problems` attribute lists each problem:

```python
from qiskit_alice_bob_provider.errors import ProgramRefusedError

try:
    backend.run(circ)  # not transpiled: h is not a native operation
except ProgramRefusedError as refusal:
    print(refusal.problems)
```

The rules of this check are the rules of the Helium target of the Alice & Bob
API at the release of this package.

Measured on a laptop with 16 GB of memory: a circuit on 18 qubits that
measures at the end takes less than 1 second for 100 000 shots. A circuit on
18 qubits with a measurement in the middle and gates that are not Clifford
gates takes about 14 seconds for 1000 shots, and about 3 GB of memory.

## Setting Up Development Environment (for contributors only)

You need [uv](https://docs.astral.sh/uv/). Then run:

```bash
uv sync                        # create .venv/ with dev dependencies
uv run pre-commit install      # install the git hooks
uv run pytest                  # run the tests
uv run ruff format             # format the code
uv run ruff check              # lint the code
uv run mypy .                  # check the types
```

Commit messages follow
[Conventional Commits](https://www.conventionalcommits.org/): release version
numbers are computed from them.
