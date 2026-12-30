#!/usr/bin/env python3
"""Verify a SIGNED witness tape: hash chain AND board signature.

Usage:
    python3 verify_signature.py --tape tape/unoq-tape.jsonl \
        --manifest signing/manifest.json [--json]

Exit code 0 only if BOTH the hash chain verifies and the detached ed25519
signature over the canonical payload verifies against the board public key.
The public key is read from the manifest; the private key lives only on the
board.
"""

import argparse
import base64
import hashlib
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
from verify_tape import verify as verify_chain  # noqa: E402


def openssl_verify(pubkey_pem_path, payload_path, sig_path):
    """Verify a raw ed25519 signature with openssl pkeyutl -verify."""
    cmd = [
        "openssl", "pkeyutl", "-verify", "-rawin",
        "-pubin", "-inkey", pubkey_pem_path,
        "-in", payload_path,
        "-sigfile", sig_path,
    ]
    p = subprocess.run(cmd, capture_output=True, text=True)
    return p.returncode == 0, (p.stdout + p.stderr).strip()


def verify(tape_path, manifest_path):
    result = {"tape": tape_path, "manifest": manifest_path}
    man = json.load(open(manifest_path, "r", encoding="utf-8"))

    # 1. hash chain
    chain = verify_chain(tape_path)
    result["chain"] = {"records": chain["records"],
                       "verified": chain["verified"],
                       "head_hash": chain["head_hash"],
                       "errors": chain["errors"]}
    result["head_hash_matches_manifest"] = (chain["head_hash"] == man["head_hash"])

    # 2. signature over the canonical payload
    mdir = os.path.dirname(os.path.abspath(manifest_path))
    payload_path = os.path.join(mdir, man.get("signed_payload_file", "payload.json"))
    sig_path = os.path.join(mdir, man.get("signature_file", "head.sig"))
    pub_path = os.path.join(mdir, "board_pubkey.pem")

    payload = json.load(open(payload_path, "r", encoding="utf-8"))
    result["payload"] = payload

    sig_ok, msg = openssl_verify(pub_path, payload_path, sig_path)
    result["signature"] = {"algorithm": man["algorithm"],
                            "verified": sig_ok,
                            "openssl": msg}

    # 3. the signed payload must itself name this tape and this head hash
    result["payload_binds_tape"] = (
        payload.get("head_hash") == man["head_hash"] == chain["head_hash"]
        and os.path.basename(payload.get("tape", "")) ==
        os.path.basename(man.get("tape", ""))
    )
    result["board_fingerprint"] = man["board_fingerprint"]

    result["verified"] = bool(
        chain["verified"]
        and sig_ok
        and result["head_hash_matches_manifest"]
        and result["payload_binds_tape"]
    )
    return result


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--tape", required=True)
    ap.add_argument("--manifest", required=True)
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv[1:])
    r = verify(a.tape, a.manifest)
    if a.json:
        print(json.dumps(r, indent=2, sort_keys=True))
    else:
        print("tape:      %s" % r["tape"])
        print("manifest:  %s" % r["manifest"])
        print("chain:     %d records, verified: %s" % (
            r["chain"]["records"], "YES" if r["chain"]["verified"] else "NO"))
        for e in r["chain"]["errors"]:
            print("  ERROR line %(line)s: %(error)s" % e)
        print("head:      %s" % r["chain"]["head_hash"])
        print("head == manifest head_hash: %s" % (
            "YES" if r["head_hash_matches_manifest"] else "NO"))
        print("board:     %s (%s)" % (r["payload"].get("board_host"),
                                     r["board_fingerprint"]))
        print("signature: %s, algorithm %s" % (
            "VALID" if r["signature"]["verified"] else "INVALID",
            r["signature"]["algorithm"]))
        print("  openssl: %s" % r["signature"]["openssl"])
        print("payload binds tape+head: %s" % (
            "YES" if r["payload_binds_tape"] else "NO"))
        print("signed payload: %s" % json.dumps(r["payload"], sort_keys=True))
        print("verified:  %s" % ("YES" if r["verified"] else "NO"))
    return 0 if r["verified"] else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))