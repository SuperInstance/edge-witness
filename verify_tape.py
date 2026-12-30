#!/usr/bin/env python3
"""Verify a hash-chained measurement tape.

Usage:  verify_tape.py TAPE.jsonl [--json] [--manifest MANIFEST.json]

With --manifest, the chain AND the board's detached ed25519 signature are
checked: the tape's head hash must match the signed head hash, and the
signature must verify against the board public key.

Exit code 0 if the chain verifies (and the signature verifies when a manifest
is given), 1 otherwise.  Prints a human-readable
report; with --json prints a machine-readable summary.
"""

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "signing"))
from tape import GENESIS, iter_records, record_hash


def verify(tape_path):
    errors = []
    prev_hash = GENESIS
    expected_seq = 0
    count = 0
    for lineno, rec in iter_records(tape_path):
        count += 1
        missing = [k for k in ("seq", "ts", "measurement", "prev_hash", "sha256") if k not in rec]
        if missing:
            errors.append({"line": lineno, "error": "missing fields", "fields": missing})
            continue
        if rec["seq"] != expected_seq:
            errors.append({"line": lineno, "error": "seq out of order",
                           "expected": expected_seq, "got": rec["seq"]})
        expected_seq = rec["seq"] + 1
        if rec["prev_hash"] != prev_hash:
            errors.append({"line": lineno, "error": "broken chain",
                           "expected_prev": prev_hash, "got_prev": rec["prev_hash"]})
        fields = {k: rec[k] for k in ("seq", "ts", "measurement", "prev_hash")}
        want = record_hash(fields)
        if want != rec["sha256"]:
            errors.append({"line": lineno, "error": "hash mismatch",
                           "expected": want, "got": rec["sha256"]})
        prev_hash = rec["sha256"]
    return {
        "tape": tape_path,
        "records": count,
        "verified": not errors,
        "errors": errors,
        "head_hash": prev_hash,
    }


def main(argv):
    args = [a for a in argv[1:] if a != "--json"]
    manifest = None
    if "--manifest" in argv[1:]:
        i = argv[1:].index("--manifest")
        manifest = argv[1:][i + 1]
        args = [a for a in args if a != manifest]
    if not args:
        print(__doc__)
        return 2
    if manifest:
        from verify_signature import verify as verify_signed
        signed = verify_signed(args[0], manifest)
        result = {
            "tape": signed["tape"],
            "records": signed["chain"]["records"],
            "verified": signed["verified"],
            "errors": signed["chain"]["errors"],
            "head_hash": signed["chain"]["head_hash"],
            "chain": signed["chain"],
            "signature": signed["signature"],
            "head_hash_matches_manifest": signed["head_hash_matches_manifest"],
            "payload_binds_tape": signed["payload_binds_tape"],
        }
        if "--json" in argv[1:]:
            print(json.dumps(result, indent=2, sort_keys=True))
        else:
            print("tape:     %s" % result["tape"])
            print("records:  %d" % result["records"])
            print("head:     %s" % result["head_hash"])
            print("chain:    %s" % ("YES" if result["chain"]["verified"] else "NO"))
            for e in result["errors"]:
                print("  ERROR line %(line)s: %(error)s" % e)
            print("head == signed head_hash: %s" % (
                "YES" if result["head_hash_matches_manifest"] else "NO"))
            print("signature: %s" % (
                "VALID" if result["signature"]["verified"] else "INVALID"))
            print("  openssl: %s" % result["signature"]["openssl"])
            print("verified: %s" % ("YES" if result["verified"] else "NO"))
        return 0 if result["verified"] else 1
    result = verify(args[0])
    if "--json" in argv[1:]:
        print(json.dumps(result, indent=2, sort_keys=True))
    else:
        print("tape:     %s" % result["tape"])
        print("records:  %d" % result["records"])
        print("head:     %s" % result["head_hash"])
        print("verified: %s" % ("YES" if result["verified"] else "NO"))
        for e in result["errors"]:
            print("  ERROR line %(line)s: %(error)s" % e)
    return 0 if result["verified"] else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
