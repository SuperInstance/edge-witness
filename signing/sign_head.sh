#!/usr/bin/env bash
# sign_head.sh -- run ON THE BOARD. Signs the witness tape HEAD with the board's
# ed25519 private key. The private key NEVER leaves the board.
#
# Usage (on the board):
#   ./sign_head.sh [TAPE.jsonl] [OUTDIR]
#
# Outputs into OUTDIR:
#   payload.json    canonical bytes that were signed (also written to the manifest)
#   head.sig        raw ed25519 signature (64 bytes) over payload.json
#   manifest.json   {algorithm, board_fingerprint, board_pubkey_*, head_hash, ...}
#
# The public key is exported so the Thor can verify; the private key stays here.
set -euo pipefail

TAPE="${1:-$HOME/witness/tape/unoq-tape.jsonl}"
OUT="${2:-$HOME/witness/signing}"
KEY="$HOME/.ssh/witness_ed25519.pem"
TAPE_DIR="$(cd "$(dirname "$TAPE")" && pwd)"

[ -f "$KEY" ] || { echo "no key at $KEY" >&2; exit 1; }
mkdir -p "$OUT"

cd "$TAPE_DIR"
HEAD="$(python3 "$HOME/witness/verify_tape.py" "$TAPE" | awk '/^head:/{print $2}')"
[ -n "$HEAD" ] || { echo "could not read head hash" >&2; exit 1; }

# board fingerprint: ssh-style SHA256 of the raw 32-byte ed25519 public key
FPR="$(openssl pkey -pubout -in "$KEY" -outform DER | tail -c 32 \
        | openssl dgst -sha256 -binary | base64 | tr -d '=\n' | sed 's/^/SHA256:/')"

# canonical payload: everything the signature binds
PAYLOAD="$OUT/payload.json"
python3 - "$PAYLOAD" "$HEAD" "$FPR" "$(basename "$TAPE")" "$(hostname)" <<'PY'
import json, sys
path, head, fpr, tape, host = sys.argv[1:6]
obj = {
    "algorithm": "ed25519",
    "board_fingerprint": fpr,
    "board_host": host,
    "head_hash": head,
    "tape": tape,
}
open(path, "w").write(json.dumps(obj, sort_keys=True, separators=(",", ":")) + "\n")
PY

openssl pkeyutl -sign -rawin -inkey "$KEY" -in "$PAYLOAD" -out "$OUT/head.sig"

# public key material for export (public only)
openssl pkey -pubout -in "$KEY" -out "$OUT/board_pubkey.pem"
python3 - "$OUT/board_pubkey.pub" <<'PY'
import base64, os, struct, subprocess
der = subprocess.run(["openssl", "pkey", "-pubout", "-outform", "DER",
                      "-in", os.path.expanduser("~/.ssh/witness_ed25519.pem")],
                     capture_output=True, check=True).stdout
raw = der[-32:]
blob = b"ssh-ed25519" + struct.pack(">I", len(raw)) + raw
open(os.path.expanduser("~/witness/signing/board_pubkey.pub"), "w").write(
    "ssh-ed25519 " + base64.b64encode(blob).decode() + " unoq-witness-board\n")
PY
echo "$FPR" > "$OUT/board_fingerprint.txt"

# manifest (public; safe to copy to the Thor)
python3 - "$OUT" "$HEAD" "$FPR" <<'PY'
import base64, hashlib, json, os, struct, subprocess, sys
out, head, fpr = sys.argv[1:4]
der = subprocess.run(["openssl", "pkey", "-pubout", "-outform", "DER",
                      "-in", os.path.expanduser("~/.ssh/witness_ed25519.pem")],
                     capture_output=True, check=True).stdout
raw = der[-32:]
sig = open(os.path.join(out, "head.sig"), "rb").read()
pub = open(os.path.join(out, "board_pubkey.pem")).read()
man = {
    "algorithm": "ed25519",
    "board_fingerprint": fpr,
    "board_host": "uno-q",
    "board_pubkey_pem": pub,
    "board_pubkey_ssh": "ssh-ed25519 " + base64.b64encode(
        b"ssh-ed25519" + struct.pack(">I", 32) + raw).decode() + " unoq-witness-board",
    "head_hash": head,
    "signature_b64": base64.b64encode(sig).decode(),
    "signature_file": "head.sig",
    "signed_payload_file": "payload.json",
    "tape": "tape/unoq-tape.jsonl",
}
open(os.path.join(out, "manifest.json"), "w").write(
    json.dumps(man, indent=2, sort_keys=True) + "\n")
print("signed head_hash", head)
PY
echo "signature written to $OUT/head.sig"