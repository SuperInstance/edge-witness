#!/usr/bin/env bash
# Reproduce the UNO Q edge-witness setup on the board (run FROM THE THOR).
#
#   ./fetch_assets.sh arduino@192.168.0.92
#
# Copies: a CPU-only aarch64 llama.cpp build, the LFM2-350M Q4_K_M GGUF,
# and the witness scripts.  Total on the board: ~267 MB (fits the 2.6 GB free
# eMMC with room to spare).
set -euo pipefail

HOST="${1:-arduino@192.168.0.92}"
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
LLAMA_SRC="${LLAMA_SRC:-/home/caseydigennaro/llama.cpp/build-cpu-witness/bin}"
MODEL="${MODEL:-/home/caseydigennaro/models/LFM2-350M/LFM2-350M-Q4_K_M.gguf}"

echo "==> copying llama.cpp (CPU-only, no CUDA) to ${HOST}"
ssh -o BatchMode=yes "${HOST}" 'mkdir -p ~/witness/llama ~/witness/models ~/witness/tape'
scp -q -o BatchMode=yes "${LLAMA_SRC}"/*.so* "${LLAMA_SRC}"/llama-bench "${LLAMA_SRC}"/llama-completion \
    "${HOST}":~/witness/llama/

echo "==> copying model"
scp -q -o BatchMode=yes "${MODEL}" "${HOST}":~/witness/models/

echo "==> copying witness scripts"
scp -q -o BatchMode=yes "${HERE}/tape.py" "${HERE}/witness_bench.py" "${HERE}/verify_tape.py" \
    "${HERE}/crosscheck.py" "${HERE}/record_crosscheck.py" "${HERE}"/compare_tapes.py \
    "${HOST}":~/witness/

echo "==> running the witness benchmark on the board"
ssh -o BatchMode=yes "${HOST}" 'cd ~/witness && python3 witness_bench.py \
    --tape ~/witness/tape/unoq-tape.jsonl \
    --model ~/witness/models/LFM2-350M-Q4_K_M.gguf \
    --llama-dir ~/witness/llama --threads 4 --predict 64 &&
  python3 record_crosscheck.py --tape ~/witness/tape/unoq-tape.jsonl'

echo "==> pulling the tape and verifying it here (independent machine)"
scp -q -o BatchMode=yes "${HOST}":~/witness/tape/unoq-tape.jsonl "${HERE}/tape/unoq-tape.jsonl"
python3 "${HERE}/verify_tape.py" "${HERE}/tape/unoq-tape.jsonl"

echo "==> cleaning the large files off the board (keeps scripts + tape)"
ssh -o BatchMode=yes "${HOST}" 'python3 - <<PY
import os, shutil
os.remove(os.path.expanduser("~/witness/models/LFM2-350M-Q4_K_M.gguf"))
shutil.rmtree(os.path.expanduser("~/witness/llama"), ignore_errors=True)
shutil.rmtree(os.path.expanduser("~/witness/__pycache__"), ignore_errors=True)
PY
du -sh ~/witness/* ; df -h / | tail -1'
