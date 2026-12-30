#!/usr/bin/env python3
"""UNO Q witness-node benchmark: measure, then append to the hash-chained tape.

Runs ON THE BOARD (Arduino UNO Q, aarch64 Linux).  Pure stdlib: the board has
no numpy and we do not want to install anything to produce a measurement.

Usage:
    python3 witness_bench.py --tape ~/witness/tape/unoq-tape.jsonl \
                             --model ~/witness/models/LFM2-350M-Q4_K_M.gguf \
                             --llama-dir ~/witness/llama
"""

import argparse
import json
import os
import platform
import re
import subprocess
import sys
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import tape  # noqa: E402

PROMPT = "Write a one sentence summary of what a witness node is."


def sh(cmd):
    try:
        return subprocess.run(cmd, shell=True, capture_output=True, text=True,
                              timeout=120).stdout.strip()
    except Exception as exc:  # pragma: no cover - best effort fingerprint
        return "error: %s" % exc


def read_thermal():
    zones = {}
    base = "/sys/class/thermal"
    if not os.path.isdir(base):
        return zones
    for name in sorted(os.listdir(base)):
        if not name.startswith("thermal_zone"):
            continue
        zpath = os.path.join(base, name)
        try:
            with open(os.path.join(zpath, "type")) as fh:
                ztype = fh.read().strip()
            with open(os.path.join(zpath, "temp")) as fh:
                millideg = int(fh.read().strip())
        except Exception:
            continue
        zones[name + ":" + ztype] = round(millideg / 1000.0, 1)
    return zones


def fingerprint():
    cpuinfo = open("/proc/cpuinfo").read()
    def field(name):
        m = re.search("^" + name + r"\s*:\s*(.+)$", cpuinfo, re.M)
        return m.group(1).strip() if m else ""
    mem = {}
    for line in open("/proc/meminfo"):
        k, _, v = line.partition(":")
        if k in ("MemTotal", "MemAvailable"):
            mem[k] = v.strip()
    freq = {}
    for cpu in ("cpu0", "cpu1", "cpu2", "cpu3"):
        p = "/sys/devices/system/cpu/%s/cpufreq/cpuinfo_max_freq" % cpu
        if os.path.exists(p):
            try:
                freq[cpu] = int(open(p).read().strip()) / 1000.0
            except Exception:
                pass
    return {
        "hostname": platform.node(),
        "kernel": platform.release(),
        "arch": platform.machine(),
        "cpu_implementer": field("CPU implementer"),
        "cpu_part": field("CPU part"),
        "cpu_architecture": field("CPU architecture"),
        "cpu_variant": field("CPU variant"),
        "cpu_bogomips": field("BogoMIPS"),
        "cpu_count": cpuinfo.count("processor\t:"),
        "cpufreq_max_mhz": freq,
        "meminfo": mem,
        "df_root": sh("df -h / | tail -1"),
        "thermal_c": read_thermal(),
    }


def parse_bench(text):
    rows = []
    for line in text.splitlines():
        if "|" not in line or "test" in line or "---" in line:
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) < 7:
            continue
        if not cells[0].startswith("lfm2") and not cells[0].startswith("qwen"):
            continue
        tps = re.match(r"([0-9.]+)(.*)", cells[6])
        rows.append({
            "model": cells[0],
            "size": cells[1],
            "params": cells[2],
            "backend": cells[3],
            "threads": int(cells[4]),
            "test": cells[5],
            "tps_mean": float(tps.group(1)),
            "tps_spread": tps.group(2).strip(),
        })
    return rows


def run_with_rss(cmd, env, poll=0.02):
    """Run cmd; sample the child's VmHWM (peak RSS) while it lives."""
    proc = subprocess.Popen(cmd, env=env, stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, text=True)
    peak_kb = 0
    out = []

    def sampler():
        nonlocal peak_kb
        path = "/proc/%d/status" % proc.pid
        while proc.poll() is None:
            try:
                with open(path) as fh:
                    for l in fh:
                        if l.startswith("VmHWM:"):
                            peak_kb = max(peak_kb, int(l.split()[1]))
                            break
            except Exception:
                pass
            time.sleep(poll)

    t = threading.Thread(target=sampler, daemon=True)
    t.start()
    t0 = time.time()
    stdout, _ = proc.communicate()
    wall = time.time() - t0
    t.join(timeout=1.0)
    return stdout, wall, peak_kb, proc.returncode


def parse_perf(text):
    """Extract prompt-eval / eval / total tok/s from llama.cpp perf output.

    Parsed per line so that "prompt eval time" is never mistaken for "eval time".
    """
    out = {}
    num = r"([0-9.]+)"
    for line in text.splitlines():
        if "prompt eval time" in line:
            key = "prompt_eval"
        elif "eval time" in line:
            key = "eval"
        elif "total time" in line:
            key = "total"
        else:
            continue
        m = re.search(num + r"\s*ms\s*/\s*" + num + r"\s+(?:tokens|runs)", line)
        if not m:
            continue
        entry = {"ms": float(m.group(1)), "tokens": int(float(m.group(2)))}
        m2 = re.search(num + r"\s*ms per token,\s*" + num + r"\s*tokens per second", line)
        if m2:
            entry["ms_per_token"] = float(m2.group(1))
            entry["tps"] = float(m2.group(2))
        out[key] = entry
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tape", required=True)
    ap.add_argument("--model", required=True)
    ap.add_argument("--llama-dir", required=True)
    ap.add_argument("--threads", type=int, default=4)
    ap.add_argument("--predict", type=int, default=64)
    args = ap.parse_args()

    os.makedirs(os.path.dirname(os.path.abspath(args.tape)), exist_ok=True)
    env = dict(os.environ)
    env["LD_LIBRARY_PATH"] = args.llama_dir + ":" + env.get("LD_LIBRARY_PATH", "")
    bench_bin = os.path.join(args.llama_dir, "llama-bench")
    cli_bin = os.path.join(args.llama_dir, "llama-completion")

    # 1. fingerprint
    fp = fingerprint()
    rec = tape.append_record(args.tape, {"kind": "fingerprint", "host": fp})
    print("tape seq %d fingerprint recorded" % rec["seq"])

    # 2. llama-bench (prompt eval + token gen throughput)
    cmd = [bench_bin, "-m", args.model, "-t", str(args.threads),
           "-p", "128", "-n", "64", "-r", "2"]
    out, wall, peak_kb, rc = run_with_rss(cmd, env)
    rows = parse_bench(out)
    rec = tape.append_record(args.tape, {
        "kind": "llama_bench",
        "cmd": " ".join(cmd),
        "exit_code": rc,
        "wall_s": round(wall, 3),
        "peak_rss_kb": peak_kb,
        "model": os.path.basename(args.model),
        "model_sha256": sh("sha256sum %s | cut -d' ' -f1" % args.model),
        "rows": rows,
        "raw": out,
    })
    print("tape seq %d llama_bench recorded: %s" % (rec["seq"], json.dumps(rows)))

    # 3. single-stream generation: latency + peak RSS + thermal delta
    thermal_before = read_thermal()
    cmd = [cli_bin, "-m", args.model, "-t", str(args.threads), "-c", "512",
           "-n", str(args.predict), "-p", PROMPT, "--perf", "--no-warmup", "-no-cnv"]
    out, wall, peak_kb, rc = run_with_rss(cmd, env)
    thermal_after = read_thermal()
    perf = parse_perf(out)
    rec = tape.append_record(args.tape, {
        "kind": "generation",
        "cmd": " ".join(cmd),
        "exit_code": rc,
        "wall_s": round(wall, 3),
        "peak_rss_kb": peak_kb,
        "prompt": PROMPT,
        "perf": perf,
        "thermal_before_c": thermal_before,
        "thermal_after_c": thermal_after,
        "raw_tail": out[-6000:],
    })
    print("tape seq %d generation recorded: %s" % (rec["seq"], json.dumps(perf)))

    # 4. thermal after sustained load + storage state
    rec = tape.append_record(args.tape, {
        "kind": "post_load_state",
        "thermal_c": read_thermal(),
        "df_root": sh("df -h / | tail -1"),
        "free": sh("free -m"),
    })
    print("tape seq %d post_load_state recorded" % rec["seq"])
    print("tape head: %s" % tape.read_last(args.tape)["sha256"])


if __name__ == "__main__":
    main()
