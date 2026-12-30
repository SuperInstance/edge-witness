#!/usr/bin/env python3
"""Verify a hash-chained measurement tape.

Usage:  verify_tape.py TAPE.jsonl [--json]

Exit code 0 if the chain verifies, 1 otherwise.  Prints a human-readable
report; with --json prints a machine-readable summary.
"""

import json
import sys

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
    if not args:
        print(__doc__)
        return 2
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
