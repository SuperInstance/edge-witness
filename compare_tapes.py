#!/usr/bin/env python3
"""Verify one or more witness tapes and check cross-hardware agreement.

Usage:
    python3 compare_tapes.py TAPE_A TAPE_B [TAPE_C ...]

Prints, per tape, whether the hash chain verifies; then compares the
crosscheck digests found in the tapes and reports whether the machines agree.

Exit code 0 if every chain verifies and all crosscheck digests agree.
"""

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from verify_tape import verify  # noqa: E402


def crosschecks(tape_path):
    out = []
    with open(tape_path, "r", encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            rec = json.loads(line)
            m = rec.get("measurement", {})
            if m.get("kind") == "crosscheck":
                out.append((rec.get("seq"), m.get("host", {}), m.get("result", {})))
    return out


def main(argv):
    paths = argv[1:]
    if not paths:
        print(__doc__)
        return 2
    results = []
    digests = {}
    for p in paths:
        v = verify(p)
        results.append(v)
        print("tape:     %s" % p)
        print("  records: %d  verified: %s" % (v["records"], "YES" if v["verified"] else "NO"))
        print("  head:    %s" % v["head_hash"])
        for e in v["errors"]:
            print("  ERROR line %(line)s: %(error)s" % e)
        for seq, host, res in crosschecks(p):
            print("  crosscheck seq %s host %s/%s digest %s (%.2f MB/s)" % (
                seq, host.get("hostname"), host.get("arch"), res.get("digest"),
                res.get("throughput_mb_s") or 0.0))
            digests.setdefault(res.get("digest"), []).append((p, host.get("hostname")))
    agree = len(digests) == 1 and all(len(v) >= 1 for v in digests.values())
    print("")
    print("cross-hardware agreement: %s" % ("YES" if agree else "NO"))
    for d, hosts in digests.items():
        print("  digest %s <- %s" % (d, ", ".join(sorted(set(h[1] for h in hosts)))))
    ok = all(r["verified"] for r in results) and agree
    print("overall: %s" % ("PASS" if ok else "FAIL"))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
