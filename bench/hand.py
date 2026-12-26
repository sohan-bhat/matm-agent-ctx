import json
import re
import sys
from pathlib import Path

from . import data, memory, pair, pick, plan
from .tasks import entry

NEAR = 8
SIZE = 10
STRENGTH = ("strong", "medium", "weak")


def hunks(patch):
    for part in re.split(r"(?=^diff --git )", patch, flags=re.M):
        for text in re.split(r"(?=^@@ )", part, flags=re.M)[1:]:
            yield [x[1:].strip() for x in text.split("\n")[1:] if x[:1] in " -" and x.strip()]


def plain(line):
    return re.sub(r"^(\S+?[:-])?\s*\d+([:-]|\t)", "", line).strip()


def spot(lines, old):
    best, at = 0, None
    for k in range(len(lines)):
        same = sum(a == b for a, b in zip(lines[k:k + len(old)], old))
        if same > best:
            best, at = same, k
    return at if old and best >= 0.8 * len(old) else None


def shown(output, olds):
    lines = output.split("\n")
    full = [k for k, x in enumerate(lines) if plain(x)]
    keep = set()
    for old in olds:
        at = spot([plain(lines[k]) for k in full], old)
        keep |= set(range(max(0, full[at] - NEAR), min(len(lines), full[min(at + len(old), len(full)) - 1] + NEAR + 1)))
    out, last = [], None
    for k in sorted(keep):
        if last is not None and k > last + 1:
            out.append("...")
        out.append(lines[k])
        last = k
    return "\n".join(out).strip("\n")


def whole(output, old):
    seen = spot([plain(x) for x in output.split("\n") if plain(x)], old) is not None
    return seen and " characters cut]" not in shown(output, [old])


def reads(steps, patch):
    added = [x[1:].strip() for x in patch.split("\n") if x[:1] == "+" and x[:3] != "+++" and len(x) > 12]
    first = next((k for k, s in enumerate(steps) if any(a in s["command"] for a in added)), len(steps))
    found = {}
    for old in hunks(patch):
        sees = [k for k, s in enumerate(steps[:first]) if whole(s["output"], old)]
        if sees:
            found.setdefault(sees[-1], []).append(old)
    if not found:
        gone = [[x[1:].strip()] for x in patch.split("\n") if x[:1] == "-" and x[:3] != "---" and len(x) > 12]
        sees = [k for k, s in enumerate(steps[:first]) if any(whole(s["output"], old) for old in gone)]
        found = {k: [old for old in gone if whole(steps[k]["output"], old)] for k in sees[-1:]}
    return [{"command": steps[k]["command"], "output": shown(steps[k]["output"], olds)} for k, olds in sorted(found.items())]


def change(patch):
    return "\n".join(x for x in patch.strip("\n").split("\n") if not x.startswith(("index ", "old mode", "new mode")))


def build(folder, older, newer, text):
    run = Path(folder)
    row, patch = json.loads((run / "row.json").read_text()), (run / "patch.diff").read_text()
    if not row["passed"] or row["issue"] != older:
        raise SystemExit(f"{run} is not a passing run of {older}. Choose another run.")
    steps = reads(json.loads((run / "transcript.json").read_text())["steps"], patch)
    return {"id": f"{row['agent']}-{plan.number(older)}-for-{plan.number(newer)}", "for": newer, "agent": row["agent"], "issue": older, "text": text,
            "first": 1, "steps": steps, "change": change(patch)}


def screened():
    if todo := plan.left("screen3"):
        raise SystemExit(f"The screening needs {len(todo)} more runs. Start screen3 again.")
    fixes = pick.kept(plan.rows(plan.STAGES["screen3"].csv), 3)
    pairs = [p | {"screen_fixes": fixes[p["issue"]]} for p in data.bugs("screen", 3)["screen"] if p["issue"] in fixes]
    return sorted(pairs, key=lambda p: (STRENGTH.index(p["strength"]), int(plan.number(p["issue"]))))


def fill(rows):
    older = {p["older"] for p in screened()}
    return {"memory": [entry(r) for r in pick.django(rows) if r["instance_id"] in older]}


def choose(folder, p, bugs, skip):
    old, new = bugs[p["older"]], bugs[p["issue"]]
    for name in (f"{a}-{plan.number(p['older'])}-off-{n}" for a in plan.STAGES["fill3"].agents for n in range(1, plan.STAGES["fill3"].tries + 1)):
        row = next(Path(folder).glob(f"**/{name}/row.json"), None)
        if name in skip or row is None or not json.loads(row.read_text())["passed"]:
            continue
        patch = (row.parent / "patch.diff").read_text()
        if pair.changed(old | {"patch": patch}) & set(p["functions"]) and not pair.answer(new, old) & pair.added(patch):
            return row.parent
    return None


def lock(rows, folder, skip=()):
    bugs, test, chunks, gone = {r["instance_id"]: r for r in rows}, [], [], []
    for p in screened():
        if len(test) == SIZE:
            break
        if p["older"] in {t["issue"] for t in test} or p["issue"] in {t["older"] for t in test}:
            continue
        run = choose(folder, p, bugs, skip)
        if run is None:
            gone.append(plan.number(p["older"]))
            continue
        test.append(p | {"run": run.name})
        chunks.append(build(run, p["older"], p["issue"], bugs[p["older"]]["problem_statement"]))
    if len(test) < SIZE:
        raise SystemExit(f"Only {len(test)} pairs have a memory. Start more fill3 runs for {' '.join(dict.fromkeys(gone)) or 'more pairs'}.")
    return {"skipped": sorted(skip), "test": sorted(test, key=lambda t: bugs[t["issue"]]["created_at"])}, chunks


if __name__ == "__main__":
    part, rest = sys.argv[1], sys.argv[2:]
    path = data.FOLDERS[3] / {"fill": "fill.json", "lock": "tasks.json"}[part]
    if path.exists():
        raise SystemExit(f"{path} exists and stays frozen.")
    if part == "fill":
        made = fill(data.rows(3))
    else:
        made, chunks = lock(data.rows(3), rest[0], rest[1:])
        plan.STAGES["test3"].memory.write_text(memory.dump(chunks))
    path.write_text(json.dumps({"dataset": data.FULL[1], "revision": data.FULL[2]} | made, indent=2, ensure_ascii=False) + "\n")
    print(f"Wrote {path}")
