import csv
import json
import sys
from pathlib import Path

from . import data, memory, plan


def collect(stage, folder):
    s = plan.STAGES[stage]
    rows = {plan.key(r): r for r in plan.rows(s.csv)}
    chunks = {c["id"]: c for c in memory.load(s.memory)} if s.memory else {}
    added = 0
    for f in sorted(Path(folder).glob("*/row.json")):
        r = json.loads(f.read_text())
        if plan.key(r) in rows:
            continue
        rows[plan.key(r)] = r
        added += 1
        for c in memory.load(f.with_name("chunks.jsonl")):
            if s.part != "memory" or c["issue"] not in data.issues("memory", s.round) or not r["passed"]:
                raise SystemExit(f"Chunk {c['id']} does not come from a passing memory run. Remove {f.parent} and run again.")
            chunks[c["id"]] = c
    names = [r for x, y in plan.STAGES.items() if y.csv == s.csv for r in plan.runs(x)]
    order = {k: n for n, k in enumerate(names)}
    more = ["real_fix"] if s.part == "screen" else ["edit"] if stage == "fill5" else []
    s.csv.parent.mkdir(parents=True, exist_ok=True)
    with open(s.csv, "w", newline="") as out:
        w = csv.DictWriter(out, plan.COLUMNS + more, lineterminator="\n")
        w.writeheader()
        w.writerows(sorted(rows.values(), key=lambda r: order[plan.key(r)]))
    if chunks:
        s.memory.write_text(memory.dump(chunks.values()))
    return added, len(rows), len(chunks)


if __name__ == "__main__":
    print("{} runs added, {} runs saved, {} chunks saved".format(*collect(*sys.argv[1:])))
