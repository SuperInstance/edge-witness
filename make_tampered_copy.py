import json, os
root = os.path.dirname(os.path.abspath(__file__))
src = os.path.join(root, "tape", "unoq-tape.jsonl")
dst = os.path.join(root, "tape", "unoq-tape-tampered.jsonl")
os.makedirs(os.path.dirname(dst), exist_ok=True)
lines = [json.loads(l) for l in open(src) if l.strip()]
for rec in lines:
    m = rec["measurement"]
    if m.get("kind") == "generation":
        m["perf"]["eval"]["tps"] = 99.99
with open(dst, "w") as fh:
    for rec in lines:
        fh.write(json.dumps(rec, sort_keys=True, separators=(",", ":")) + "\n")
print("tampered copy written:", dst)
