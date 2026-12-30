#!/usr/bin/env python3
"""Bound the board's clock offset relative to the Thor.

Method (the actor-clocks idea, solved as a temporal network):

For each sample we hold a persistent SSH channel to the board and ask it to
print its own clock.  We record

    t_send   = Thor clock just before the request goes out
    L        = the board's clock reading
    t_recv   = Thor clock just after the reply comes back

The board's reading L happened at some true time inside [t_send, t_recv], so
the board's clock is offset from world (Thor) time by an unknown amount.
Written as an interval:

    offset = L - t_true   with   t_true in [t_send, t_recv]

so each sample contributes a constraint interval
    offset in [L - t_recv, L - t_send],
where offset = world_time - board_local_time (negative means the board's own
clock runs ahead of the Thor's).

The board clock is modelled as a node in the actor-clocks temporal network
(Thor = reference clock with offset [0,0]); each sample is an anchor pair
(observation window on the Thor clock, reading window on the board clock)
joined by a zero-gap equality constraint, because both describe the SAME
event.  `check()` returns the exact set of board offsets that stay consistent
with every sample at once -- the intersection, not a guess.

An event recorded at board clock time `ts` therefore has true (Thor/world)
time in
    [ts + offset_lo, ts + offset_hi]
i.e. the board's clock is bounded, not assumed.

Usage:
    python3 measure_clock_skew.py [--board arduino@192.168.0.92] [--samples 60]
                                   [--out clock_skew.json]

Requires the `actor_clocks` Python module (from the actor-clocks crate).  If
it is not importable the script falls back to a plain round-trip bound:
skew = max observed RTT, and the interval is reported from the raw samples.
"""

import argparse
import json
import os
import subprocess
import sys
import time


def measure(board, n):
    cmd = ["ssh", "-o", "BatchMode=yes", "-T", board,
           "while read l; do date +%s.%N; done"]
    p = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                         text=True, bufsize=1)
    samples = []

    def one():
        t_send = time.time()
        p.stdin.write("go\n")
        p.stdin.flush()
        line = p.stdout.readline().strip()
        t_recv = time.time()
        return t_send, t_recv, float(line)

    try:
        one()
        one()  # warm-up: first exchange pays connection/TLS setup
        for _ in range(n):
            samples.append(one())
    finally:
        p.stdin.close()
        p.wait()
    return samples


def raw_bound(samples):
    """Fallback: offset interval without the temporal network.

    Sign convention matches actor-clocks: offset = world - board_local, so a
    negative offset means the board's own clock runs ahead of the Thor's.
    This is the conservative UNION of the per-sample windows (each sample
    alone permits a range); the actor-clocks network below tightens it to the
    exact intersection, because every sample describes the same constant
    offset.
    """
    offs = [(t_send - L, t_recv - L) for t_send, t_recv, L in samples]
    lo = min(o[0] for o in offs)
    hi = max(o[1] for o in offs)
    rtts = sorted((t_recv - t_send) * 1000.0 for t_send, t_recv, L in samples)
    return lo, hi, rtts


def solve_with_actor_clocks(samples):
    import actor_clocks as ac

    base = samples[0][0]

    def ms(x):
        return int(round((x - base) * 1000.0))

    decl_lo = min(ms(t_send) - ms(L) for t_send, t_recv, L in samples)
    decl_hi = max(ms(t_recv) - ms(L) for t_send, t_recv, L in samples)

    clocks = [{"id": 0, "offset": [0, 0]},                       # Thor = reference
              {"id": 1, "offset": [decl_lo, decl_hi]}]            # board, free
    anchors = []
    cons = []
    for i, (t_send, t_recv, L) in enumerate(samples):
        anchors.append({"id": "obs%d" % i, "clock": 0,
                        "window": [ms(t_send), ms(t_recv)], "source": "ssh-rtt"})
        anchors.append({"id": "rd%d" % i, "clock": 1,
                        "window": [ms(L) - 1, ms(L) + 1], "source": "board-date"})
        cons.append({"id": "eq%d" % i, "before": "rd%d" % i, "after": "obs%d" % i,
                     "min_gap": 0, "max_gap": 0, "source": "same-event"})
    net = ac.Network(clocks=clocks, anchors=anchors, constraints=cons)
    check = net.check()
    board = [o for o in check["offsets"] if o["clock"] == 1][0]
    return {
        "method": "actor-clocks temporal network (exact interval)",
        "consistent": check["consistent"],
        "declared_board_offset_ms": [decl_lo, decl_hi],
        "board_offset_ms": [board["lo"], board["hi"]],
        "board_offset_full": board["full"],
    }


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--board", default="arduino@192.168.0.92")
    ap.add_argument("--samples", type=int, default=60)
    ap.add_argument("--out", default=None)
    a = ap.parse_args(argv[1:])

    samples = measure(a.board, a.samples)
    lo, hi, rtts = raw_bound(samples)
    result = {
        "board": a.board,
        "samples": len(samples),
        "rtt_ms": {"min": rtts[0], "median": rtts[len(rtts) // 2], "max": rtts[-1]},
        "raw_offset_ms": [lo * 1000.0, hi * 1000.0],
        "conservative_skew_ms": rtts[-1] / 2.0,
        "event_true_time": "[t_board + offset_lo, t_board + offset_hi]",
    }
    try:
        result["actor_clocks"] = solve_with_actor_clocks(samples)
        oc = result["actor_clocks"]
        result["offset_ms"] = oc["board_offset_ms"]
        result["offset_lo_ms"], result["offset_hi_ms"] = oc["board_offset_ms"]
    except ImportError:
        result["actor_clocks"] = None
        result["offset_ms"] = [lo * 1000.0, hi * 1000.0]
        result["offset_lo_ms"], result["offset_hi_ms"] = lo * 1000.0, hi * 1000.0
        result["method"] = "round-trip bound (actor_clocks not importable)"

    print(json.dumps(result, indent=2, sort_keys=True))
    if a.out:
        with open(a.out, "w", encoding="utf-8") as fh:
            json.dump(result, fh, indent=2, sort_keys=True)
            fh.write("\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))