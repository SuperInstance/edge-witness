# UNO Q edge-witness: a physically-distributed measurement witness

*2026-12-29 AKST. North-star recommendation C ("the UNO Q as a physically-distributed
witness node"). First-hand, over SSH, no ADB.*

**Result in one paragraph.** The Arduino UNO Q (4 GB, 4x Kryo-V2 @ 2.016 GHz, no NPU,
3.6 GiB RAM, 2.6 GB free eMMC) ran a real llama.cpp CPU inference benchmark
(LFM2-350M Q4_K_M, 4 threads) and emitted a **hash-chained measurement tape** in JSONL. The
tape was copied to the Thor and verified there by an independent Python verifier that
never touched the board: 5/5 records verified, chain intact. A deterministic
integer-only crosscheck produced the **same SHA-256 digest on both machines**
(`1fe05fa2f8ea11d0ff80a7df56cc90dbfa8fd711e4fe675c926fe1cf42b40ff5`) — two machines
that share no memory agreeing over a wire. Tampering with one measurement in the tape was
detected by the verifier (exit 1, "hash mismatch"). This is the cross-hardware
attestation seed, running end to end on real hardware. **Since then the tape has been
signed**: the board holds an ed25519 private key that never leaves it and signs its own
tape head, so a re-chained forgery — which passes any chain-only check — is caught
(section 6), and the board's clock offset is bounded against the Thor by an
actor-clocks temporal network at o ∈ [−18 ms, −9 ms] (section 6.5).

---

## 1. Access and re-fingerprint

Passwordless SSH from the Thor (key auth, no password set or changed on the board):

```
$ ssh -o BatchMode=yes arduino@192.168.0.92 'uname -a; free -h; df -h /'
Linux uno-q 6.16.7-g0dd6551ae96b #1 SMP PREEMPT Tue Sep 23 12:46:06 UTC 2025 aarch64 GNU/Linux
               total        used        free      shared  buff/cache   available
Mem:           3.6Gi       542Mi       2.5Gi        38Mi       776Mi       3.1Gi
Swap:          1.8Gi          0B       1.8Gi
Filesystem      Size  Used Avail Use% Mounted on
/dev/mmcblk0p68  9.8G  6.7G  2.6G  73% /
```

Fingerprint captured by the board itself into tape record 0 (from `/proc/cpuinfo`,
`/sys/devices/system/cpu/*/cpufreq`, `/sys/class/thermal`):

| field | board (uno-q) | Thor |
|---|---|---|
| CPU implementer / part | 0x51 / 0x801 (Qualcomm Kryo-V2) | 0x41 / 0xd83 (ARM Cortex-A78AE) |
| cores | 4 | 14 |
| max freq | 2016 MHz (all 4) | 2601 MHz |
| arch | aarch64, ARMv8 | aarch64 |
| MemTotal | 3 758 020 kB | 128 702 716 kB |
| MemAvailable (idle) | 3 185 552 kB | 30 276 768 kB |
| root fs | /dev/mmcblk0p68 9.8G, 2.6G free (73%) | /dev/nvme0n1p1 936G, 62G free (94%) |
| NPU | none | none visible to this workload |
| thermal zones | 10 (`cpuss0/1`, `gpu`, `mdm0/1`, `mapss`, …) | 1 (`gpu-thermal`) |

The board has ten thermal zones; the Thor exposes one. That asymmetry matters later: the
board can report its own CPU die temperature, the Thor cannot.

## 2. What fits on the board (and what does not)

Board budget: **2.6 GB free eMMC, 3.6 GiB RAM** (plus 1.8 GiB swap), with docker
bridges and `arduino-app-cli` running.

Candidate models on the Thor:

| model | size | fits the board? |
|---|---|---|
| Dory2.0-4B BF16 GGUF | 8 243 634 912 B (8.24 GB) | **no** — >2.6 GB free disk, >3.6 GB RAM |
| Dory2.0-4B NVFP4 (safetensors) | 3.49 GB | **no** — NVFP4 needs a GPU/NVFP4 path the board does not have; also > free disk |
| LFM2-350M Q4_K_M GGUF | 229 309 376 B (219 MiB) | **yes** — fits disk and RAM with room to spare |
| Qwen3-0.6B BF16 GGUF | 1.51 GB | marginal (fits disk, but 1.5 GB of the 3.6 GB RAM); not used |

Chosen: **LFM2-350M-Q4_K_M.gguf** (229 MB), verified by checksum on the board:

```
$ sha256sum ~/witness/models/LFM2-350M-Q4_K_M.gguf
a4d000c7064bd3b2e42c6845836286a899a4e79cf1791da1a6797b58d575957d  /home/arduino/witness/models/LFM2-350M-Q4_K_M.gguf
```

(The same checksum appears inside the tape record, so the tape binds *which* weights
produced the numbers.)

## 3. The runtime: CPU-only llama.cpp, built on the Thor, run on the board

There was no llama.cpp on the board and no compiler either, so the runtime was built
**CPU-only** (no CUDA, no GPU offload — the board has no NPU and an Adreno 702 that
llama.cpp does not use) and shipped over the wire:

```
$ cmake -B build-cpu-witness -DCMAKE_BUILD_TYPE=Release -DGGML_CUDA=OFF \
        -DLLAMA_CURL=OFF -DGGML_NATIVE=OFF -DLLAMA_BUILD_TESTS=OFF \
        -DLLAMA_BUILD_SERVER=OFF -DLLAMA_BUILD_EXAMPLES=OFF -DLLAMA_BUILD_TOOLS=ON
$ cmake --build build-cpu-witness --target llama-bench llama-completion -j 14
[100%] Built target llama-completion
```

`GGML_NATIVE=OFF` matters: the Thor's Cortex-A78AE binary must not contain
instructions the board's Kryo-V2 lacks, so both machines run the *same* baseline ARMv8
code. Binaries + shared libs (38 MB) were copied to `~/witness/llama` on the board.
On the board:

```
$ export LD_LIBRARY_PATH=$HOME/witness/llama
$ $HOME/witness/llama/llama-bench --version
version: 0.7.0-dev (build 1, commit 21ec307)
built with GNU 13.3.0 for Linux aarch64
```

The build ran on the board with:

```
CPU : NEON = 1 | ARM_FMA = 1 | LLAMAFILE = 1 | OPENMP = 1 | REPACK = 1
```

## 4. Real measurements (same binary, same model, same thread count, two machines)

### 4.1 llama-bench, LFM2-350M Q4_K_M, 4 threads

Board (`uno-q`), tape record 1:

```
| model                          |       size |     params | backend    | threads |            test |                  t/s |
| ------------------------------ | ---------: | ---------: | ---------- | ------: | --------------: | -------------------: |
| lfm2 350M Q4_K - Medium        | 216.41 MiB |   354.48 M | CPU        |       4 |           pp128 |         23.36 ± 0.02 |
| lfm2 350M Q4_K - Medium        | 216.41 MiB |   354.48 M | CPU        |       4 |            tg64 |         13.49 ± 0.11 |

build: 21ec307 (1)
```

Thor, same binary and same model, tape record 2 of `thor-tape.jsonl`:

```
| lfm2 350M Q4_K - Medium        | 216.41 MiB |   354.48 M | CPU        |       4 |           pp128 |        112.51 ± 0.00 |
| lfm2 350M Q4_K - Medium        | 216.41 MiB |   354.48 M | CPU        |       4 |            tg64 |         74.52 ± 0.34 |
```

**Ratio: Thor / board ≈ 4.8x on prompt eval, 5.5x on token generation** — with 14 vs 4
cores (Thor cores are also ~29% faster per clock: 2601 vs 2016 MHz).

### 4.2 Single-stream generation (latency, per-token cost, peak RSS)

Both machines ran the identical command and prompt:

```
llama-completion -m LFM2-350M-Q4_K_M.gguf -t 4 -c 512 -n 64 \
  -p "Write a one sentence summary of what a witness node is." --perf --no-warmup -no-cnv
```

| metric | board (uno-q) | Thor | ratio |
|---|---|---|---|
| prompt eval | 589.21 ms / 13 tok (45.32 ms/tok, **22.06 t/s**) | 128.30 ms / 13 tok (9.87 ms/tok, **101.32 t/s**) | 4.6x |
| generation | 4677.45 ms / 63 tok (74.25 ms/tok, **13.47 t/s**) | 845.33 ms / 63 tok (13.42 ms/tok, **74.53 t/s**) | 5.5x |
| total | 5323.60 ms / 76 tok | 981.42 ms / 76 tok | 5.4x |
| wall (incl. model load) | 6.531 s | 1.204 s | 5.4x |
| **peak RSS** | **282 768 kB (276 MiB)** | 282 328 kB (276 MiB) | ~1.00x |

Note the peak RSS is essentially identical — same weights, same runtime, same memory
cost — while the *time* differs 5.4x. Memory footprint is architecture-invariant here;
throughput is not.

The board actually produced a coherent answer (raw tape tail, from the board's own log):

```
user
Write a one sentence summary of what a witness node is.
assistant
A witness node is a specialized component in a distributed system used for verifying
the validity of other nodes by providing a mechanism for them to report whether their
data matches expected values or has been modified since it was last verified.
```

### 4.3 Thermal

The board is the only one of the two that can report CPU die temperature:

| zone | idle (fingerprint) | after sustained load | Δ |
|---|---|---|---|
| cpuss0-thermal | 43.4 °C | 51.8 °C | +8.4 |
| cpuss1-thermal | 44.3 °C | 51.8 °C | +7.5 |
| mapss-thermal (SoC) | 41.8 °C | 50.3 °C | +8.5 |
| gpu-thermal | 39.0 °C | 46.8 °C | +7.8 |

No thermal throttling, no trip point hit, no instability during the run. The board
self-regulates: ~52 °C after a 26.7 s benchmark + 6.5 s generation at full 4-thread load.

### 4.4 Contrast, in one line

**Fanless 4 GB edge board, 4 cores, no NPU: 13.5 tok/s at 74 ms/token, 276 MiB RSS,
52 °C, 2.6 GB of disk.** **Thor: 74.5 tok/s at 13 ms/token, same 276 MiB RSS, 122 GB RAM,
14 cores, 62 GB free NVMe, and a GPU that was already 98% busy with someone else's job.**

### 4.5 A larger model on the Thor, for scale

Dory2.0-4B BF16 GGUF (8.24 GB) does not fit the board at all. On the Thor it was served
by the `dory2`-capable llama.cpp fork (`~/dory2-lab/llama.cpp/build-dory2`, CUDA):

```
prompt_n 8, prompt_per_second 18.60
predicted_n 64, predicted_per_second 5.57
```

Caveats stated honestly: the Thor's GPU was at **98% utilization** from an unrelated
`thor_math_queue` job during this measurement, and the `dory2` architecture support is
an in-house fork (not upstream llama.cpp — upstream `llama.cpp` at commit 21ec307 rejects
the model with `unknown model architecture: 'dory2'`). These numbers are therefore a
contended, non-upstream datapoint, not a headline.

## 5. The witness tape

### 5.1 Format

One JSON object per line:

```
{"seq": 0, "ts": 1767100000.123, "measurement": {...},
 "prev_hash": "<sha256 of the previous record>",
 "sha256": "<sha256 over canonical JSON of {seq, ts, measurement, prev_hash}>"}
```

Canonical JSON = `json.dumps(fields, sort_keys=True, separators=(",", ":"))`. Genesis
`prev_hash` is 64 zeros. Editing any past record changes its `sha256`, which changes
every following `prev_hash`, so the chain is tamper-evident end to end.

### 5.2 What the board emitted (5 records)

| seq | kind | content |
|---|---|---|
| 0 | fingerprint | CPU/memory/df/thermal identity of the board |
| 1 | llama_bench | pp128 + tg64 tok/s, peak RSS, model sha256, raw table |
| 2 | generation | per-token latency, peak RSS, thermal before/after, raw log tail |
| 3 | post_load_state | thermal after sustained load, `free -m`, `df` |
| 4 | crosscheck | deterministic SHA-256 chain digest + throughput |

### 5.3 Verification on the Thor (different machine, no shared memory)

```
$ cd ~/fleet-handoff/data/unoq-witness
$ python3 compare_tapes.py tape/unoq-tape.jsonl tape/thor-tape.jsonl
tape:     tape/unoq-tape.jsonl
  records: 5  verified: YES
  head:    7080c0202d8ffaa2ed7c8690b3a3963ce39c13407021c35e3bae518b99ed60a6
  crosscheck seq 4 host uno-q/aarch64 digest 1fe05fa2f8ea11d0ff80a7df56cc90dbfa8fd711e4fe675c926fe1cf42b40ff5 (259.02 MB/s)
tape:     tape/thor-tape.jsonl
  records: 5  verified: YES
  head:    e7a53dc0135c6a658563180b7f6a192855950dee4f9a041da17b9b7c1958d111
  crosscheck seq 0 host thor/aarch64 digest 1fe05fa2f8ea11d0ff80a7df56cc90dbfa8fd711e4fe675c926fe1cf42b40ff5 (729.51 MB/s)

cross-hardware agreement: YES
  digest 1fe05fa2f8ea11d0ff80a7df56cc90dbfa8fd711e4fe675c926fe1cf42b40ff5 <- thor, uno-q
overall: PASS
```

Two independent chains (different lengths, different orderings, different hosts) both
verify, and both carry the **same** crosscheck digest. The Thor's crosscheck is 2.8x
faster in raw SHA-256 throughput (729.5 vs 259.0 MB/s) — but the *digest is identical*,
which is the point: the machines agree on the value, and the tape proves each one said so.

### 5.4 Tamper test (the point of the chain)

A copy of the tape with one number changed (the board's reported generation tok/s
13.47 → 99.99):

```
$ python3 make_tampered_copy.py
tampered copy written: .../tape/unoq-tape-tampered.jsonl
$ python3 verify_tape.py tape/unoq-tape-tampered.jsonl
tape:     tape/unoq-tape-tampered.jsonl
records:  5
head:     7080c0202d8ffaa2ed7c8690b3a3963ce39c13407021c35e3bae518b99ed60a6
verified: NO
  ERROR line 3: hash mismatch
$ echo $?
1
```

The verifier fails loudly and exits non-zero. (The tampered file is kept in the repo as
a negative test fixture — `verify_tape.py` on it is *supposed* to fail.)

### 5.5 The crosscheck itself

`crosscheck.py` runs a SHA-256 chain over a 2 000 000-byte stream generated by a 64-bit
LCG using **integer arithmetic only** — no floats, no platform-dependent libraries. It is
therefore bit-identical on any machine, which is exactly what a cross-hardware agreement
test needs. Implementation: `sha256` seeded with each 32 KiB block and re-seeded with
its own digest.

## 6. Signed attestation (north-star C, continued)

*2026-12-29 AKST. The tape is no longer merely tamper-evident: the board now **signs**
its own tape head with an ed25519 key whose private half never leaves the board, and
the board's clock offset is bounded against the Thor's.*

### 6.1 Key on the board

The keypair was generated **on the board** and the private key never moved:

```
$ ssh -o BatchMode=yes arduino@192.168.0.92 \
    'openssl genpkey -algorithm ed25519 -out ~/.ssh/witness_ed25519.pem; chmod 600 ~/.ssh/witness_ed25519.pem'
$ ssh -o BatchMode=yes arduino@192.168.0.92 'ls -la ~/.ssh/'
-rw------- 1 arduino arduino  119 Dec 30 05:33 witness_ed25519.pem
-rw------- 1 arduino arduino  113 Dec 30 05:33 witness_ed25519.pem.pub
```

Only the **public** key was copied to the Thor (`signing/board_pubkey.pem`,
`signing/board_pubkey.pub`). Board fingerprint (SHA-256 of the raw 32-byte ed25519
public key):

```
SHA256:8STiZuq/6cvemv3ZFQa/Sdnn8zRe++/jd9B8a5XvTKA
```

### 6.2 What was signed

The board signs a canonical payload that binds the tape, the head hash, the algorithm
and the board's own fingerprint. `signing/sign_head.sh` runs on the board:

```
$ ssh -o BatchMode=yes arduino@192.168.0.92 \
    '~/witness/sign_head.sh ~/witness/tape/unoq-tape.jsonl ~/witness/signing'
signed head_hash 7080c0202d8ffaa2ed7c8690b3a3963ce39c13407021c35e3bae518b99ed60a6
signature written to /home/arduino/witness/signing/head.sig
```

Signed payload (`signing/payload.json`, canonical JSON, sorted keys, no whitespace):

```json
{"algorithm":"ed25519","board_fingerprint":"SHA256:8STiZuq/6cvemv3ZFQa/Sdnn8zRe++/jd9B8a5XvTKA","board_host":"uno-q","head_hash":"7080c0202d8ffaa2ed7c8690b3a3963ce39c13407021c35e3bae518b99ed60a6","tape":"unoq-tape.jsonl"}
```

Detached signature: raw 64-byte ed25519 over those exact bytes, `signing/head.sig`,
base64
`8sEpojY6Zct4zk6C4j8X8XH00DTAre09E+c64dk6UmjPWsSxwls1qbbdHsHNVk01ZQglNlA5godO/WUSayo5BQ==`.
The manifest (`signing/manifest.json`) carries the public key, the fingerprint, the
head hash, the algorithm and the signature.

The signed head hash is the head of the tape the board itself wrote; the copy on the
Thor is byte-identical to the board's file:

```
$ ssh arduino@192.168.0.92 'sha256sum ~/witness/tape/unoq-tape.jsonl'
415669d62545adc3cab2aa732707a016fdd0e6c0acdbed5342d02b6ea3a393a0  /home/arduino/witness/tape/unoq-tape.jsonl
$ sha256sum tape/unoq-tape.jsonl
415669d62545adc3cab2aa732707a016fdd0e6c0acdbed5342d02b6ea3a393a0  tape/unoq-tape.jsonl
```

### 6.3 Verification on the Thor (real output)

Both checks must pass — the chain **and** the signature:

```
$ cd ~/fleet-handoff/data/unoq-witness
$ python3 verify_tape.py tape/unoq-tape.jsonl --manifest signing/manifest.json
tape:     tape/unoq-tape.jsonl
records:  5
head:     7080c0202d8ffaa2ed7c8690b3a3963ce39c13407021c35e3bae518b99ed60a6
chain:    YES
head == signed head_hash: YES
signature: VALID
  openssl: Signature Verified Successfully
verified: YES
$ echo $?
0
```

The same check in the fuller form:

```
$ python3 signing/verify_signature.py --tape tape/unoq-tape.jsonl --manifest signing/manifest.json
tape:      tape/unoq-tape.jsonl
manifest:  signing/manifest.json
chain:     5 records, verified: YES
head:      7080c0202d8ffaa2ed7c8690b3a3963ce39c13407021c35e3bae518b99ed60a6
head == manifest head_hash: YES
board:     uno-q (SHA256:8STiZuq/6cvemv3ZFQa/Sdnn8zRe++/jd9B8a5XvTKA)
signature: VALID, algorithm ed25519
  openssl: Signature Verified Successfully
payload binds tape+head: YES
signed payload: {"algorithm": "ed25519", "board_fingerprint": "SHA256:8STiZuq/6cvemv3ZFQa/Sdnn8zRe++/jd9B8a5XvTKA", "board_host": "uno-q", "head_hash": "7080c0202d8ffaa2ed7c8690b3a3963ce39c13407021c35e3bae518b99ed60a6", "tape": "unoq-tape.jsonl"}
verified:  YES
$ echo $?
0
```

The plain chain-only path is unchanged and still verifies the 5-record tape:

```
$ python3 verify_tape.py tape/unoq-tape.jsonl
tape:     tape/unoq-tape.jsonl
records:  5
head:     7080c0202d8ffaa2ed7c8690b3a3963ce39c13407021c35e3bae518b99ed60a6
verified: YES
```

### 6.4 Two ways to fail the check

**(a) Tampered tape** — the classic edit. The chain breaks; the signature over the
*original* head is still valid (the signature is over the payload, not over the file),
but the tape's head no longer matches the signed head, and the chain itself fails:

```
$ python3 verify_tape.py tape/unoq-tape-tampered.jsonl --manifest signing/manifest.json
tape:     tape/unoq-tape-tampered.jsonl
records:  5
head:     7080c0202d8ffaa2ed7c8690b3a3963ce39c13407021c35e3bae518b99ed60a6
chain:    NO
  ERROR line 3: hash mismatch
head == signed head_hash: YES
signature: VALID
  openssl: Signature Verified Successfully
verified: NO
$ echo $?
1
```

**(b) Re-chained forgery** — the interesting one. Here the forger edits the board's
reported generation throughput (13.47 → 99.99 t/s) **and recomputes the whole chain**,
so the tape is internally perfect. Chain-only verification cannot see it:

```
$ python3 signing/make_forged_chain.py tape/unoq-tape.jsonl tape/unoq-tape-forged.jsonl
forged tape written: tape/unoq-tape-forged.jsonl
forged head: e5ed4e5d12856d7a537b343c36101c5db0efccd761575ee0d40206a31f29e2c7
$ python3 verify_tape.py tape/unoq-tape-forged.jsonl
tape:     tape/unoq-tape-forged.jsonl
records:  5
head:     e5ed4e5d12856d7a537b343c36101c5db0efccd761575ee0d40206a31f29e2c7
verified: YES          <-- chain-only: forgery passes
$ python3 verify_tape.py tape/unoq-tape-forged.jsonl --manifest signing/manifest.json
tape:     tape/unoq-tape-forged.jsonl
records:  5
head:     e5ed4e5d12856d7a537b343c36101c5db0efccd761575ee0d40206a31f29e2c7
chain:    YES
head == signed head_hash: NO
signature: VALID
  openssl: Signature Verified Successfully
verified: NO           <-- signature: forgery caught
$ echo $?
1
```

This is the whole point of the step: the chain alone says "internally consistent",
the signature says "*this board* said so". A tamperer who can rewrite the tape can
forge a chain; a tamperer who cannot hold the board's private key cannot forge the
head.

And a tampered **payload** fails the signature directly:

```
$ openssl pkeyutl -verify -rawin -pubin -inkey board_pubkey.pem \
      -in payload.json -sigfile head.sig
Signature Verification Failure
$ echo $?
1
```

### 6.5 Bounding the board's clock

The tape's timestamps come from the board's own clock, with no trusted time source on
the board. The last open question was: *how far can the board's clock be from the
Thor's?* Measured with the actor-clocks crate (0.1.1) as a temporal network.

`signing/measure_clock_skew.py` holds a **persistent** SSH channel to the board and
asks it to print its own clock, recording `t_send` (Thor, before) / `L` (board) /
`t_recv` (Thor, after). The board's reading happened at some true time inside
`[t_send, t_recv]`, so each sample is a constraint on the constant offset
`o = world − board_local`:

```
o ∈ [t_send − L, t_recv − L]
```

Modelled as actor-clocks: the Thor is the reference clock (`offset [0,0]`), the board
clock is free, and every sample becomes an anchor pair (Thor observation window, board
reading window) joined by a zero-gap equality constraint, because both anchors describe
the *same event*. `check()` returns the exact set of offsets consistent with every
sample at once — the intersection, not a guess.

```
$ PYTHONPATH=signing/vendor python3 signing/measure_clock_skew.py --samples 60 \
      --out signing/clock_skew.json
{
  "actor_clocks": {
    "board_offset_full": false,
    "board_offset_ms": [-18, -9],
    "consistent": true,
    "declared_board_offset_ms": [-58, -5],
    "method": "actor-clocks temporal network (exact interval)"
  },
  "board": "arduino@192.168.0.92",
  "conservative_skew_ms": 25.182008743286133,
  "event_true_time": "[t_board + offset_lo, t_board + offset_hi]",
  "offset_hi_ms": -9,
  "offset_lo_ms": -18,
  "offset_ms": [-18, -9],
  "raw_offset_ms": [-58.382272720336914, -5.041360855102539],
  "rtt_ms": {"max": 50.364017486572266, "median": 13.378143310546875, "min": 8.24427604675293},
  "samples": 60
}
```

**The bound.** The board's clock offset relative to Thor/world time is

> **o ∈ [−18 ms, −9 ms]** (negative ⇒ the board's own clock reads *ahead* of the
> Thor's by 9–18 ms)

so an event stamped `ts` on the board has true (Thor/world) time in

> **[ts − 18 ms, ts − 9 ms]**

The declared, un-tightened range was [−58 ms, −5 ms]; the temporal network narrowed it
to a 9 ms window, and the network is consistent (`"consistent": true`) — no sample
contradicts any other. Round-trip context: median 13.4 ms, max 50.4 ms, min 8.2 ms over
60 samples on a persistent channel; the plain ICMP picture is comparable
(`ping -c 10`: min 10.2 / avg 46.9 / max 123.4 ms — ICMP is noisier here than the SSH
channel). The conservative one-way bound from round-trip alone is max RTT / 2 ≈ 25 ms,
which is *wider* than the 9 ms the network actually proves.

**Honest limits of this bound.** It is a *network* bound: it assumes the two clocks run
at the same rate and that the SSH round trip is the only uncertainty. It does not
correct the tape's timestamps — it states what interval the truth lies in. The
measurement was taken minutes after the benchmark ran, so it bounds the *current*
offset; drift between measurement and signing is not covered. And the offset is
measured against the Thor, which is itself not a trusted time source — for a real
temporal claim you would want a third anchor (an NTP server, or another board).

### 6.6 What this closes and what it does not

Closed: the tape is now **attributed** to a specific board key, and the board's clock
is **bounded** rather than assumed. Still open: the board's key is not in a secure
element, the board has no trusted time source, and only the head hash is signed — so
a tape that was *extended* after signing would need a fresh signature (the head hash
covers the whole predecessor chain, so an edited predecessor is caught, but the
signature says nothing about records added later). A longer tape would want a signed
head every N records.
## 7. Cleanup on the board

After the run, the 219 MB model and the 38 MB llama.cpp binaries were removed from the
board; the scripts and the tape remain at `~/witness/` (12 KB + scripts). Disk returned
to its original state:

```
$ du -sh ~/witness/*
4.0K  crosscheck.py      4.0K  models        4.0K  record_crosscheck.py
12K   tape               4.0K  tape.py       4.0K  verify_tape.py
12K   witness_bench.py
$ df -h / | tail -1
/dev/mmcblk0p68  9.8G  6.7G  2.6G  73% /
```

Nothing on the board was flashed, no password changed, no Wi-Fi credential touched, no
firmware written. The board's Linux is exactly as it was; only `~/witness/` was added.

## 8. What was blocked / not done

- **No 4B model on the board.** Dory2-4B (8.24 GB BF16 / 3.49 GB NVFP4) does not fit
  2.6 GB free disk / 3.6 GiB RAM. Quantizing Dory2-4B to Q4_K_M (~2.3 GB) would *barely*
  fit the RAM but leaves ~300 MB of disk and risks OOM with docker running; not attempted
  in this bounded pass. Next step if wanted: quantize on the Thor and stream it.
- **Upstream llama.cpp cannot load Dory2.** `unknown model architecture: 'dory2'` — the
  in-house fork can; the board has no path to that fork's `dory2` support (and would
  not want it: the fork is CUDA-oriented).
- **The Thor's numbers are contended** (GPU 98%, load average ~7/14 cores, a Godot
  process and a math queue running). The 5.4x contrast is therefore conservative — the
  Thor's own dedicated run would be faster. The board was idle.
- **No STM32U585 Bridge RPC jitter measurement** (ranked #3 in unoq-recon) — out of scope
  for this pass, and it needs the MCU side of the stack.
- ~~**The tape is not yet *signed*.**~~ **Done** — see section 6. The board signs its
  own head hash with an ed25519 key held on the board; `verify_tape.py --manifest`
  now checks chain *and* signature, and a re-chained forgery is caught.
- ~~**No attestation of *when* the measurement happened.**~~ **Partly done** — see
  section 6.5. The board's clock offset is now bounded against the Thor by an
  actor-clocks temporal network (o ∈ [−18 ms, −9 ms]). Still open: the board has no
  trusted time source of its own, and the Thor is not a trusted anchor either.

## 9. Files

- `~/fleet-handoff/data/unoq-witness/` — tapes, verifier, prototype (source of truth on the Thor)
- `~/fleet-handoff/data/unoq-witness/tape/unoq-tape.jsonl` — the board's tape (5 records)
- `~/fleet-handoff/data/unoq-witness/tape/thor-tape.jsonl` — the Thor's tape (5 records)
- `~/fleet-handoff/data/unoq-witness/tape/unoq-tape-tampered.jsonl` — negative fixture
- `~/fleet-handoff/data/unoq-witness/tape/unoq-tape-forged.jsonl` — negative fixture (re-chained forgery: chain passes, signature fails)
- `~/fleet-handoff/data/unoq-witness/signing/` — manifest, payload, detached signature, board public key, clock-skew record
- `https://github.com/SuperInstance/edge-witness` — published prototype + verifier + tapes
- Board-side copies: `~/witness/` on `uno-q` (scripts + tape, no binaries, no model)
