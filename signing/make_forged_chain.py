#!/usr/bin/env python3
"""Build a FORGED tape: the hash chain is internally consistent but the head
hash differs from the signed one, so only the signature catches it.

Usage: python3 make_forged_chain.py [SRC.jsonl] [DST.jsonl]
"""

import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
from tape import GENESIS, make_record  # noqa: E402


def main(argv):
    src = argv[1] if len(argv) > 1 else "tape/unoq-tape.jsonl"
    dst = argv[2] if len(argv) > 2 else "tape/unoq-tape-forged.jsonl"
    recs = []
    with open(src, "r", encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if line:
                recs.append(json.loads(line))

    # falsify the board's reported generation throughput
    for r in recs:
        m = r.get("measurement", {})
        if m.get("kind") == "generation":
            m["perf"]["eval"]["tps"] = 99.99

    # rebuild the chain so it verifies perfectly again
    out = []
    prev = GENESIS
    for i, r in enumerate(recs):
        nr = make_record(i, r["ts"], r["measurement"], prev)
        out.append(nr)
        prev = nr["sha256"]
    with open(dst, "w", encoding="utf-8") as fh:
        for r in out:
            fh.write(json.dumps(r, sort_keys=True, separators=(",", ":")) + "\n")
    print("forged tape written: %s" % dst)
    print("forged head: %s" % prev)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))