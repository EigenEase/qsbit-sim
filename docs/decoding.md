# Decoder feedback

The decoder receives measurement bits through memory-mapped I/O (MMIO)
registers and returns correction bits to the controller. A session is identified
by core ID and decoder ID. The built-in configuration specifies
the decoder algorithm, transfer bandwidth, link delay, processing latency and
queue capacities. The [surface-code memory example](../examples/qec/README.md)
uses these registers to obtain a logical observable flip bit and correct the
recorded logical result. The [repetition-code loop](../examples/qec/README.md#correct-data-qubits-during-a-loop)
uses the decoder's correction mask to apply X to data qubits before the next round.

## External decoding systems

At compile time, `qsbitc` records the measurement submissions and observable
queries in the controller program and traces how each flip prediction can
reach a branch or output through classical operations. The external simulator
receives this information before the first packet, chooses when to start work,
and models transfers, queuing and execution.

At runtime, a query requests the flip prediction for one observable in one
execution instance. The controller waits for that bit and XORs it with the raw
parity. Unrelated work can continue. A query imposes no window boundary.

### Compile and run the example

Build with `QSBIT_PYTHON_BACKENDS=ON` and use a `qsbitc` with
`submit_measurements_ui64` and `query_observable_ui64` support. From the
simulator repository root, run the following with the selected Python environment.

```sh
python examples/observable-query/run.py --compiler ../qsbit-compiler/build-clang/qsbitc \
  --sim build-clang/qsbit-sim --output out/observable-query
```

The [controller](../examples/observable-query/feedback.ll) sends two bits
in packet 11. The [example backend](../examples/observable-query/example_decoder.py)
uses each bit as a synthetic flip prediction. It schedules both jobs on
submission and uses the compiler's `consumers` list to give branch inputs
the shorter latency. Observable 7 becomes available after 2,000 ns and
controls an X gate. Observable 8 becomes available after 60,000 ns. The script checks the
branch, the output bits `1, 0` and both response times in `feedback.trace.jsonl`.
The example tests timing and routing with mock measurements.

### Compile-time information

Set `decoding.mmio_base` and `decoding.external` in the compiler
[target](../examples/observable-query/target.json). Specify `factory` as
`module:factory` and supply `decoders`, each with a unique 32-bit `id` and a
nonempty list of `observables` with IDs unique within that decoder. Each
decoder and observable may carry application data such as detector definitions,
packet bit positions, parity expressions and branch conditions. Put shared
backend settings in the optional `options` object. The program generator
supplies these physical definitions.

The compiler adds `sites` to `decoding.external` in the manifest and run
configuration. Each site identifies the decoder and the zero-based basic block
and instruction in the prepared QIR. A submit site carries a `packet` tag. A
query site carries an `observable` ID and its possible `consumers`. A branch
lists its true and false successor blocks in that order. These are potential
uses. The actual path, iteration count and request times depend on execution.

### Python adapter

Set `python_path` in the run file if the factory module is outside the Python
environment. The factory receives the complete `external` object and returns
one backend shared by all cores and decoder IDs. It owns the links, queues,
windowing policy and decoding algorithm. Implement two methods.

- `accept(event) -> bool` runs on a controller command write. Return `True` to
  take ownership or `False` to stall the write. A refused command must have no
  side effects. The controller retries it on a later memory edge.
- `advance(tick) -> (next_tick, responses)` runs after all memory accesses at
  a tick with an accepted command or a scheduled wakeup. Return the next
  absolute wakeup in nanoseconds, strictly greater than `tick`, or `None` if
  no timed work remains. Each call replaces the previous wakeup. Return every
  response due now as a pair `(query_request_id, flip)` with a Boolean flip.
  For an already computed result, return it during the query tick if the
  return path permits. A core can read it on a subsequent memory edge.

Each event is a dictionary with `kind`, `tick` in nanoseconds, reset `epoch`,
request `id`, `core` and `decoder`. Only accepted IDs are committed.

| Kind | Additional fields | Meaning |
| --- | --- | --- |
| `measurement` | `instance`, `tag`, `count`, `data` | The low `count` bits carry 1–64 measurements in least-significant-bit-first order. |
| `query` | `instance`, `observable` | Return one flip for this request ID. |
| `reset` | None | Cancel all work and cached results for this core and decoder before accepting the reset. |

Use a distinct 64-bit instance ID for each iteration or attempt. Repeated
queries for the same instance and observable should reuse the same prediction.
Each core and decoder pair has one response slot. A new query requires the
previous response to be consumed. Other pairs can receive responses in any
order. Unknown, duplicate or cancelled responses cause a protocol fault.
A simulator reset recreates the Python backend and clears all slots and
wakeups. The simulation waits for pending queries and scheduled wakeups
before stopping. Callback wall time never advances simulated time.

### External MMIO

The external interface uses the same 32-byte address range. Writes to offsets
24 and 28 stage the low and high words of `instance`. Offset 16 stages the
packet tag for command 1 or the observable ID for command 4. Write commands
to offset 20. Command 1 submits the staged packet, command 4 issues a query,
command 3 consumes the selected response and command 2 resets the session.

Reading offset 20 reports 0 for no query, 2 for a pending query and 1 for a
ready response, regardless of unrelated work. Offset 4 reads as 1. Read the
flip from offset 24 when ready. Offset 28 reads as 0 for a ready response.
`DecoderQuerySubmitted`, `DecoderResultReturned` and `DecoderResultConsumed`
share a request ID and report the instance and observable. The built-in queue
counters remain zero in external mode.

## Configure a built-in decoder

Install the `qec` extra and build with `QSBIT_PYTHON_BACKENDS=ON`.
Add a `decoding` object to the run file. All fields below are required.
`--backend-schema` includes its editor schema.
Decoder feedback runs execute the complete program; repeated-simulation
strategies are unsupported.

This configuration decodes the two parity bits of a three-qubit repetition
code into three X-correction bits. Its MMIO base is `0x40000000`; the program
must use that address and keep its RAM outside the 32-byte register range.
Transport and processing times are in nanoseconds.

```json
{
  "decoding": {
    "mmio_base": 1073741824,
    "request_capacity": 2,
    "result_capacity": 1,
    "link_latency": 5,
    "bytes_per_tick": 1,
    "packet_overhead": 16,
    "decoders": [{
      "id": 0,
      "measurements": 2,
      "outputs": 3,
      "latency": 100,
      "initiation_interval": 20,
      "backend": "pymatching",
      "options": {
        "check_matrix": [[1, 1, 0], [0, 1, 1]],
        "observables": [[1, 0, 0], [0, 1, 0], [0, 0, 1]],
        "measurement_to_detector": [[1, 0], [0, 1]],
        "weights": [1, 1, 1]
      }
    }]
  }
}
```

| Field | Meaning |
| --- | --- |
| `mmio_base` | Aligned start address of 32 bytes outside every core's RAM. |
| `request_capacity` | Maximum syndrome packets waiting for delivery or decoder admission. |
| `result_capacity` | Maximum sessions with an active job or unread corrections. |
| `link_latency` | Positive one-way propagation delay in nanoseconds. |
| `bytes_per_tick` | Positive transfer bandwidth in bytes per nanosecond. |
| `packet_overhead` | Header bytes per request and response; zero is allowed. |
| `decoders` | Nonempty array of decoder configurations. |

Each decoder has a unique 32-bit `id`, `measurements` from 1 to 1048576,
`outputs` from 1 to 64, positive `latency` and `initiation_interval` in
nanoseconds, a `backend` name and an `options` object. Transport capacities,
bandwidth and timing values are positive 32-bit integers. IDs, overhead and
the base address may be zero.

`measurements` is the number of input bits in one decoding window. Packets
append bits in arrival order to the selected session.
A complete window starts one decoding job. Another window for the same session
waits until that job returns. Returned correction bits accumulate by XOR until
the CPU consumes them or resets the decoder.

### PyMatching

Set `backend` to `pymatching`. Its options are:

| Option | Shape and meaning |
| --- | --- |
| `check_matrix` | Binary matrix with one row per detector and one column per error mechanism. Each column has at most two nonzero entries. |
| `observables` | Binary matrix with `outputs` rows and one column per error mechanism; maps a correction to returned bits. |
| `measurement_to_detector` | Binary matrix with one row per detector and `measurements` columns. |
| `weights` | One finite matching weight per error mechanism. |

The adapter computes detector bits by multiplying `measurement_to_detector`
by the input vector modulo two, then calls PyMatching. The `observables`
matrix determines whether the returned bits represent physical corrections
or logical observable flips. See the repetition-code target in the
[compiler examples](https://github.com/EigenEase/qsbit-compiler/tree/main/examples/qec).

### Custom algorithms

Set `backend` to `module:factory`. The factory receives the decoder configuration
and returns a callable accepting a list of `measurements` binary values. It
returns a list of `outputs` binary values. Each call decodes a complete window
independently. Use the run file's `python_path` to locate an external module.

The algorithm runs synchronously when a complete window is admitted. Its host
execution time does not advance simulation time. The configured processing
and transport delays determine when the CPU can observe its result.

## Built-in timing and capacity

Each direction has one shared FIFO link. A packet occupies that link for
`max(1, ceil((packet_overhead + payload_bytes) / bytes_per_tick))` nanoseconds,
then incurs `link_latency`. Syndrome payloads use `ceil(count / 8)` bytes;
responses use `ceil(outputs / 8)` bytes; reset packets have no payload.

The decoder starts a job no earlier than one nanosecond after admission and no
earlier than `initiation_interval` after the previous start on that decoder ID.
Completion occurs `latency` later. An idle response link sends the completed
job with the earliest completion time, breaking ties by request ID. Transmission
is nonpreemptive. The next response can start when transmission ends, while the
previous response is still propagating. Different cores share these resources
but keep separate input windows and correction bits.

A full request queue holds syndrome-submit writes pending. Reset commands use
one separate slot shared by all cores and decoders. An occupied slot holds
further reset writes pending. Both kinds of request share the same transmission
bandwidth and propagation delay.

A full result queue holds the final packet of a window at the request queue
head. Reset bypasses that head when its packet arrives. Queue pressure does not
discard packets or replace unread results. Core memory edges run before
decoder progress at the same tick, so a result returned at that tick becomes
readable on a later memory edge.

Place `wait 0` before decoder polling to let the TCU pause when its queue
empties. CPU polling and decoder processing continue in physical time. See
[pause and deadline rules](module-architecture.md#start-deadlines-and-empty-queues).

## Built-in registers

Each core has separate staging registers at the same MMIO address. Accesses
must be aligned 32-bit data loads or stores.

| Byte offset | Write | Read |
| --- | --- | --- |
| 0 | Select decoder ID. | Invalid. |
| 4 | Set packet bit count. | Selected decoder's output width. |
| 8 | Set payload bits 0–31. | Invalid. |
| 12 | Set payload bits 32–63. | Invalid. |
| 16 | Set 32-bit logging tag. | Invalid. |
| 20 | Command: 1 submits, 2 resets, 3 consumes corrections. | Status: bit 0 means corrections are ready; bit 1 means syndrome requests, reset, processing or an incomplete window remain. |
| 24 | Invalid. | Correction bits 0–31. |
| 28 | Invalid. | Correction bits 32–63. |

Command 1 snapshots the selected ID, count, payload and tag. The least
significant payload bit is the first measurement.

Command 2 travels through the request link. On arrival, it clears the selected
core's session on the selected decoder: partial input, earlier queued syndrome
requests, the active job and unread corrections. Later requests and other
sessions remain unchanged. Reset takes precedence over job completion and
result delivery at the same tick. A cancelled job cannot return corrections.
A response that has already started transmitting occupies the link until its
transmission ends. Request link and decoder start reservations remain intact.
Poll status bit 1 until it clears to wait for reset completion before submitting
new work.

Command 3 clears completed corrections locally. Consuming an unfinished result
or reading corrections before any result has returned is a protocol error.

A simulator reset clears all sessions, queued requests, the reset slot, jobs
and reservations. A pending decoder reset prevents a successful drain.
An incomplete window prevents a successful drain; the watchdog terminates a
program that exits without completing it. An unread completed result does not
prevent drain.

## Trace

In external mode, a packet's request ID identifies a single submission.
A query gets a distinct ID that follows the response through consumption.
See [external MMIO](#external-mmio) for query fields.

### Built-in trace

`DecoderRequestSubmitted`, `DecoderRequestSent` and `DecoderRequestArrived`
record the request path. `DecoderStarted`, `DecoderCompleted` and
`DecoderResultReturned` record processing and the response path. A job uses
the ID of the packet that completes its measurement window.
`DecoderReset` and `DecoderResultConsumed` record result lifetime changes.

These records use `core` for the requesting controller and `id` for request or
job identity. The `decoder` object contains `id`, `tag`, `requests`, `resets` and
`jobs`: the decoder identifier, logging tag and current queue counts. Ticks are
nanoseconds. Result consumption uses request ID zero.

See [decoder transport and processing](modules/decoder-transport-and-processing.md)
for C++ ownership, scheduling and tests.
