# edge-witness

A **physically-distributed measurement witness**: one machine measures, another machine
verifies, and neither shares memory with the other.

This repository is the first working instance. The measurer is an **Arduino UNO Q**
(4 GB, 4x Kryo-V2 @ 2.016 GHz, aarch64, no NPU, fanless, 2.6 GB free eMMC) running a
real llama.cpp CPU inference benchmark. The verifier is a **Jetson "Thor"** box. They
exchange a hash-chained JSONL tape over the LAN, and the Thor checks the chain with code
that never saw the board's memory.

## What is here

| file | what it does |
|---|---|
| `tape.py` | hash-chained tape writer/reader (pure stdlib) |
| `witness_bench.py` | runs **on the board**: fingerprint + llama-bench + generation + thermal + RSS, and appends each measurement to the tape |
| `crosscheck.py` | deterministic integer-only SHA-256 chain crosscheck — identical digest on any machine |
| `record_crosscheck.py` | appends a crosscheck record to a tape (run on either machine) |
| `verify_tape.py` | **verifier**: checks seq ordering, chain linkage and every record hash; exit 1 on tamper |
| `compare_tapes.py` | verifies several tapes and reports whether the machines agree on the crosscheck digest |
| `make_tampered_copy.py` | builds the negative fixture (one measurement edited) |
| `fetch_assets.sh` | end-to-end reproduction: builds/copies the runtime + model, runs the board, pulls and verifies the tape, cleans up |
| `tape/unoq-tape.jsonl` | the board's tape (5 records) |
| `tape/thor-tape.jsonl` | the Thor's tape (5 records) |
| `tape/unoq-tape-tampered.jsonl` | negative fixture — `verify_tape.py` **must** fail on this |
| `signing/` | **signed attestation**: board-signed manifest, detached ed25519 signature, public key, clock-skew bound, and the verify/sign scripts |
| `tape/unoq-tape-forged.jsonl` | negative fixture — chain is *self-consistent* (chain-only passes) but the signature must fail |
| `docs/unoq-edge-witness.md` | the full report with raw command output |

## Tape format

One JSON object per line:

```json
{"seq":0,"ts":1767100000.123,"measurement":{...},"prev_hash":"<64 hex>","sha256":"<64 hex>"}
```

`sha256` is computed over the canonical JSON (`sort_keys=True`, no whitespace) of
`{seq, ts, measurement, prev_hash}`; `prev_hash` is the previous record's `sha256`
(genesis = 64 zeros). Any edit to any past record breaks every later `prev_hash`.

## Verify (on any machine, needs only python3)

```bash
python3 verify_tape.py tape/unoq-tape.jsonl          # -> verified: YES, exit 0
python3 compare_tapes.py tape/unoq-tape.jsonl tape/thor-tape.jsonl
                                                   # -> cross-hardware agreement: YES
python3 verify_tape.py tape/unoq-tape-tampered.jsonl # -> verified: NO, exit 1 (expected)
```

## Signed attestation (chain **and** signature)

The board generates an ed25519 keypair on itself (`~/.ssh/witness_ed25519.pem`, private
key never leaves the board) and signs the tape's head hash. The Thor verifies the
detached signature against the board's public key:

```bash
python3 verify_tape.py tape/unoq-tape.jsonl --manifest signing/manifest.json
                                                   # -> chain: YES / signature: VALID / verified: YES
python3 verify_tape.py tape/unoq-tape-forged.jsonl --manifest signing/manifest.json
                                                   # -> chain: YES but head != signed head -> verified: NO
```

`sha256` in the chain only proves *internal consistency*. The signature proves *the
board said so*. A forger who recomputes the whole chain still cannot produce the board's
signature.

## Clock skew bound

```bash
PYTHONPATH=signing/vendor python3 signing/measure_clock_skew.py --out signing/clock_skew.json
```

Solves the board-vs-Thor clock offset as an actor-clocks temporal network over
persistent-SSH round trips; the recorded bound is o ∈ [−18 ms, −9 ms] (the board's clock
reads 9–18 ms ahead of the Thor's), so a board timestamp `ts` has true time in
[ts − 18 ms, ts − 9 ms]. See `signing/README.md` for how to build the `actor_clocks`
Python module.

## The headline numbers (real, 2026-12-29)

Same llama.cpp build (CPU-only, `GGML_NATIVE=OFF`), same model
(LFM2-350M-Q4_K_M.gguf, 229 MB, sha256 `a4d000c7…d575957d`), same 4 threads:

| | board (UNO Q) | Thor |
|---|---|---|
| prompt eval (pp128) | 23.36 t/s | 112.51 t/s |
| token generation (tg64) | 13.49 t/s | 74.52 t/s |
| per-token latency | 74.25 ms | 13.42 ms |
| peak RSS | 282 768 kB | 282 328 kB |
| CPU die temp (idle → load) | 43.4 → 51.8 °C | n/a (no CPU thermal zone) |
| model that fits | 219 MB (4B models do not) | 62 GB free |

Both machines independently computed the crosscheck digest
`1fe05fa2f8ea11d0ff80a7df56cc90dbfa8fd711e4fe675c926fe1cf42b40ff5`.

## Reproduce

```bash
./fetch_assets.sh arduino@192.168.0.92
```

Copies a CPU-only aarch64 llama.cpp build and the small GGUF to the board, runs the
benchmark, pulls the tape, verifies it on the Thor, then removes the large files from the
board again (~267 MB total, well inside the board's 2.6 GB free eMMC).

## Honest limits

The tape is now signed, but the board's key is a plain file in `~/.ssh`, not a secure
element, and the signature covers only the head hash (a tape extended after signing
would need a fresh signature). Timestamps still come from the board's own clock; the
clock offset is now *bounded* against the Thor (o ∈ [−18 ms, −9 ms]) but neither machine
has a trusted time source, and the board has no NTP client. The Thor-side numbers in the report were taken while the GPU was
98% busy with unrelated work, so the 5.4x contrast is conservative.
