"""Hash-chained measurement tape (pure stdlib).

A tape is a JSONL file where each line is one record:

    {"seq": 0, "ts": 1700000000.123, "measurement": {...},
     "prev_hash": "<64 hex>", "sha256": "<64 hex>"}

The chain: sha256 of record i is computed over the canonical JSON of
{seq, ts, measurement, prev_hash} (sorted keys, no whitespace).  prev_hash of
record i is the sha256 of record i-1 (genesis = 64 '0' chars).

Any edit to a past record changes its sha256, which changes every subsequent
prev_hash, so the tape is tamper-evident end to end.  This is the seed of the
cross-hardware attestation story: one machine measures, another machine
verifies, and neither shares memory with the other.
"""

import hashlib
import json

GENESIS = "0" * 64


def canonical(record_fields):
    """Canonical JSON bytes that the chain hash is computed over."""
    return json.dumps(record_fields, sort_keys=True, separators=(",", ":")).encode("utf-8")


def record_hash(record_fields):
    return hashlib.sha256(canonical(record_fields)).hexdigest()


def make_record(seq, ts, measurement, prev_hash):
    fields = {
        "seq": seq,
        "ts": ts,
        "measurement": measurement,
        "prev_hash": prev_hash,
    }
    out = dict(fields)
    out["sha256"] = record_hash(fields)
    return out


def append_record(tape_path, measurement, ts=None):
    """Append one measurement to the tape file; returns the record."""
    import os
    import time

    seq = 0
    prev_hash = GENESIS
    if os.path.exists(tape_path):
        last = read_last(tape_path)
        if last is not None:
            seq = int(last["seq"]) + 1
            prev_hash = last["sha256"]
    if ts is None:
        ts = time.time()
    rec = make_record(seq, ts, measurement, prev_hash)
    with open(tape_path, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(rec, sort_keys=True, separators=(",", ":")) + "\n")
    return rec


def read_last(tape_path):
    import os

    if not os.path.exists(tape_path):
        return None
    last = None
    with open(tape_path, "r", encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if line:
                last = json.loads(line)
    return last


def iter_records(tape_path):
    with open(tape_path, "r", encoding="utf-8") as fh:
        for lineno, line in enumerate(fh, 1):
            line = line.strip()
            if not line:
                continue
            yield lineno, json.loads(line)
