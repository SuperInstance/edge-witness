# Signed attestation

The board signs its own tape head with an ed25519 key whose private half never
leaves the board.

| file | what it is |
|---|---|
| `sign_head.sh` | runs **on the board**: reads the tape head hash, signs the canonical payload, writes `payload.json`, `head.sig`, `manifest.json` and the public key |
| `manifest.json` | `{algorithm, board_fingerprint, board_pubkey_*, head_hash, signature_b64, ...}` — the signed attestation |
| `payload.json` | the exact canonical bytes that were signed |
| `head.sig` | raw 64-byte ed25519 signature over `payload.json` |
| `board_pubkey.pem` / `board_pubkey.pub` | the board's **public** key (PEM + ssh format) |
| `board_fingerprint.txt` | `SHA256:…` fingerprint of the raw 32-byte public key |
| `verify_signature.py` | verifies chain AND signature; exit 0 only if both hold |
| `make_forged_chain.py` | negative fixture: a self-consistent but re-chained tape (chain passes, signature must fail) |
| `measure_clock_skew.py` | bounds the board's clock offset vs the Thor via the actor-clocks temporal network |
| `clock_skew.json` | the recorded skew interval |

## Verify

```bash
python3 verify_signature.py --tape tape/unoq-tape.jsonl --manifest signing/manifest.json
python3 verify_tape.py     tape/unoq-tape.jsonl --manifest signing/manifest.json
```

## Clock skew

`measure_clock_skew.py` needs the `actor_clocks` Python module from the
actor-clocks crate (0.1.1). Build it locally:

```bash
cd ~/actor-clocks/python && cargo build --release --offline
cp target/release/libactor_clocks.so <repo>/signing/vendor/actor_clocks.so
PYTHONPATH=signing/vendor python3 signing/measure_clock_skew.py --out signing/clock_skew.json
```

Without the module the script still runs and falls back to the plain round-trip
bound (max observed RTT / 2).
