#!/usr/bin/env python3
"""Deterministic crosscheck: the same integer-only computation on any machine.

Two machines that do not share memory must be able to agree on a value over a
wire.  This computes a SHA-256 chain over a deterministic pseudo-random byte
stream generated with pure integer arithmetic (a 64-bit LCG), so the result is
bit-identical on any platform, any Python, any CPU -- no floats involved.

Usage:
    python3 crosscheck.py [--ops 200000] [--json]

Prints a JSON object with the digest and the elapsed time.
"""

import argparse
import hashlib
import json
import time


def lcg_stream(nbytes, seed=0x2545F4914F6CDD1D):
    """Deterministic byte stream from a 64-bit LCG (integer only)."""
    state = seed & 0xFFFFFFFFFFFFFFFF
    out = bytearray()
    while len(out) < nbytes:
        state = (state * 6364136223846793005 + 1442695040888963407) & 0xFFFFFFFFFFFFFFFF
        out += state.to_bytes(8, "little")
    return bytes(out[:nbytes])


def crosscheck(nbytes=2000000):
    data = lcg_stream(nbytes)
    t0 = time.time()
    h = hashlib.sha256()
    # chain 64 blocks of 32 KiB: exercises the hash implementation
    block = 32768
    for i in range(0, len(data), block):
        h.update(data[i:i + block])
        h = hashlib.sha256(h.digest() + data[i:i + block])
    digest = h.hexdigest()
    elapsed = time.time() - t0
    return {
        "algo": "sha256-chain-v1",
        "bytes": nbytes,
        "digest": digest,
        "elapsed_s": round(elapsed, 6),
        "throughput_mb_s": round(nbytes / elapsed / 1e6, 2) if elapsed > 0 else None,
        "python": "%d.%d.%d" % tuple(__import__("sys").version_info[:3]),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ops", type=int, default=2000000,
                    help="number of bytes in the deterministic stream")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()
    res = crosscheck(args.ops)
    print(json.dumps(res, sort_keys=True))


if __name__ == "__main__":
    main()
