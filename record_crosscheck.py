#!/usr/bin/env python3
"""Record a crosscheck measurement into a hash-chained tape.

Runs on any machine.  Appends one tape record containing the host identity and
the deterministic crosscheck digest.  Two tapes produced by two different
machines must contain the same digest -- that is the cross-hardware agreement
the witness node is for.

Usage:
    python3 record_crosscheck.py --tape PATH [--ops N]
"""

import argparse
import os
import platform
import socket
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import tape  # noqa: E402
from crosscheck import crosscheck  # noqa: E402


def host_identity():
    return {
        "hostname": socket.gethostname(),
        "kernel": platform.release(),
        "arch": platform.machine(),
        "python": platform.python_version(),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tape", required=True)
    ap.add_argument("--ops", type=int, default=2000000)
    args = ap.parse_args()
    d = os.path.dirname(os.path.abspath(args.tape))
    if d:
        os.makedirs(d, exist_ok=True)
    res = crosscheck(args.ops)
    rec = tape.append_record(args.tape, {
        "kind": "crosscheck",
        "host": host_identity(),
        "result": res,
    })
    print("recorded seq %d digest %s" % (rec["seq"], res["digest"]))
    print("tape head: %s" % rec["sha256"])


if __name__ == "__main__":
    main()
