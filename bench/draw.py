import json
import random
import sys

from . import data, memory, pair, plan
from .tasks import entry

SEED = 4
FIRST = 306
KEEP = 42
MORE = [f"django__django-{n}" for n in (12519, 13165, 13448, 14043, 14282, 14407, 14832, 15352, 15969, 16002, 16865)]
ALONE = {"django__django-8630"}  # one older bug holds all usable memory, so no random chunk from another bug exists


def alike(a, b):
    x, y = (" ".join(r["problem_statement"].split()) for r in (a, b))
    return pair.title(a) == pair.title(b) or x in y or y in x


def pool(rows, dates, filled, ran):
    old = [r for r in rows if r["instance_id"] in filled]
    last = max(dates[r["instance_id"]] for r in old)
    new = [r for r in pair.django(rows) if dates[r["instance_id"]] > last and r["instance_id"] not in ran]
    return sorted((r for r in new if not any(alike(r, o) for o in old)), key=lambda r: int(plan.number(r["instance_id"])))


def screen(rows, dates, filled, ran):
    bugs = pool(rows, dates, filled, ran)
    random.Random(SEED).shuffle(bugs)
    return {"seed": SEED, "first": FIRST, "keep": KEEP, "screen": [entry(r) for r in bugs]}


def kept(results):
    listed, tries, out = data.bugs("screen", 4), plan.STAGES["screen4"].tries, []
    for x in listed["screen"]:
        rows = [r for r in results if r["issue"] == x["issue"]]
        if x["issue"] not in ALONE and len(rows) == tries and sum(int(r["passed"]) for r in rows) == 1 and all(int(r["real_fix"]) for r in rows):
            out.append(x["issue"])
    return out[:listed["keep"]]


def due(todo, results):
    listed, found = data.bugs("screen", 4), kept(results)
    order = [x["issue"] for x in listed["screen"]]
    end = order.index(found[-1]) + 1 if len(found) == listed["keep"] else len(order)
    for size in (listed["first"], end):
        numbers = {plan.number(i) for i in order[:size]}
        if now := [r for r in todo if r.split("-")[1] in numbers]:
            return now
    return []


def fixes(stage, issues):
    s = plan.STAGES[stage]
    rows = plan.rows(s.csv)
    return {i: f"{sum(int(r['passed']) for r in rows if r['issue'] == i)} of {s.tries}" for i in issues}


def lock(rows, dates, chunks):
    if todo := plan.left("screen4"):
        raise SystemExit(f"The screening needs {len(todo)} more runs. Start screen4 again.")
    screened = fixes("screen3", MORE) | fixes("screen4", kept(plan.rows(plan.STAGES["screen4"].csv)))
    rng, test = random.Random(SEED), []
    for r in pair.django(rows):
        if r["instance_id"] in screened:
            usable = memory.usable(chunks, r, rows, dates, screened)
            word = memory.search(r["problem_statement"], usable)
            other = rng.choice([c for c in usable if c["issue"] != word["issue"]])
            test.append(entry(r) | {"screen_fixes": screened[r["instance_id"]], "word": word["id"], "random": other["id"]})
    return {"seed": SEED, "test": test}


if __name__ == "__main__":
    part = sys.argv[1]
    path = data.FOLDERS[4] / {"screen": "screen.json", "lock": "tasks.json"}[part]
    if path.exists():
        raise SystemExit(f"{path} exists and stays frozen.")
    chunks = memory.load(plan.STAGES["test2"].memory)
    ran = {r["issue"] for s in plan.STAGES.values() if s.round < 4 for r in plan.rows(s.csv)}
    made = screen(data.rows(4), data.dates(), {c["issue"] for c in chunks}, ran) if part == "screen" else lock(data.rows(4), data.dates(), chunks)
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps({"dataset": data.FULL[1], "revision": data.FULL[2]} | made, indent=2, ensure_ascii=False) + "\n")
    print(f"Wrote {path}")
