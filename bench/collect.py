import csv
import json
import sys
from pathlib import Path

from . import data, memory, plan


def collect(folder, table=plan.CSV, store=memory.FILE):
    rows = {plan.key(r): r for r in plan.rows(table)}
    chunks = {c["id"]: c for c in memory.load(store)}
    added = 0
    for f in sorted(Path(folder).glob("*/row.json")):
        r = json.loads(f.read_text())
        if plan.key(r) in rows:
            continue
        rows[plan.key(r)] = r
        added += 1
        for c in memory.load(f.with_name("chunks.jsonl")):
            if c["issue"] not in data.issues("memory") or not r["passed"]:
                raise SystemExit(f"Chunk {c['id']} does not come from a passing memory run. Remove {f.parent} and run again.")
            chunks[c["id"]] = c
    order = {k: n for n, k in enumerate(plan.fill() + plan.test())}
    Path(table).parent.mkdir(parents=True, exist_ok=True)
    with open(table, "w", newline="") as out:
        w = csv.DictWriter(out, plan.COLUMNS, lineterminator="\n")
        w.writeheader()
        w.writerows(sorted(rows.values(), key=lambda r: order[plan.key(r)]))
    if chunks:
        Path(store).write_text(memory.dump(chunks.values()))
    return added, len(rows), len(chunks)


if __name__ == "__main__":
    print("{} runs added, {} runs saved, {} chunks saved".format(*collect(*sys.argv[1:])))
