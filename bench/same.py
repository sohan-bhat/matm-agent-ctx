import json
import re
import sys
import tarfile
import urllib.request
from pathlib import Path

from . import data, hand, memory, pair, plan
from .config import CHUNK_STEPS
from .tasks import entry

MOST = 7
LONG = 20
DJANGO = "https://codeload.github.com/django/django/tar.gz"


def fill(rows, results):
    fixed = {i: sum(int(r["passed"]) for r in results if (r["issue"], r["memory"]) == (i, "off")) for i in data.issues("test", 4)}
    return {"memory": [entry(r) | {"round4_fixes": f"{fixed[r['instance_id']]} of 10"} for r in pair.django(rows)
                       if r["instance_id"] in fixed and fixed[r["instance_id"]] <= MOST]}


def chosen(results):
    usable = [r for r in results if int(r["passed"]) and int(r["edit"]) > 1]
    return {i: min((r for r in usable if r["issue"] == i), key=lambda r: int(r["try"]), default=None) for i in data.issues("memory", 5)}


def code(commit):
    path = data.CACHE / f"django-{commit}.tar.gz"
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(urllib.request.urlopen(f"{DJANGO}/{commit}", timeout=120).read())
    with tarfile.open(path) as files:
        return "\n".join(files.extractfile(f).read().decode("utf-8", "replace") for f in files if f.isfile() and "/locale/" not in f.name)


def view(text):
    return {pair.squash(hand.plain(x)).strip() for x in text.split("\n")}, pair.squash(text)


def holds(seen, line):
    return line in seen[0] or len(line) >= LONG and line in seen[1]


def leaks(chunk, patches, commit):
    seen = view(memory.section(chunk))
    shown = [x for x in sorted(set().union(*map(pair.added, patches))) if re.search(r"\w", x) and holds(seen, x)]
    old = view(code(commit)) if shown else None
    return [x for x in shown if not holds(old, x)]


def build(folder, record, bug):
    name = plan.key(record)
    run = next((f.parent for f in Path(folder).glob(f"**/{name}/row.json")), None)
    if run is None:
        raise SystemExit(f"{folder} has no files of {name}. Download the fill5 runs first.")
    steps, patch = json.loads((run / "transcript.json").read_text())["steps"], (run / "patch.diff").read_text()
    edit = int(record["edit"]) - 1
    first = max(0, edit - CHUNK_STEPS)
    chunk = memory.split(record["agent"], bug["instance_id"], bug["problem_statement"], steps[first:edit])[0] | {"id": f"{name}-steps", "first": first + 1}
    if found := leaks(chunk, (patch, bug["patch"]), bug["base_commit"]):
        raise SystemExit(f"The steps of {name} show {len(found)} lines of a fix, first {found[0]!r}. Read the run before the lock.")
    return chunk, chunk | {"id": f"{name}-fix", "change": hand.change(patch)}


def lock(rows, results, folder):
    if todo := plan.left("fill5"):
        raise SystemExit(f"The memories need {len(todo)} more runs. Start fill5 again.")
    bugs, picked, test, chunks = {r["instance_id"]: r for r in rows}, chosen(results), [], []
    for x in data.bugs("memory", 5)["memory"]:
        if record := picked[x["issue"]]:
            steps, fix = build(folder, record, bugs[x["issue"]])
            test.append(x | {"run": plan.key(record), "edit": int(record["edit"]), "steps": steps["id"], "fix": fix["id"]})
            chunks += [steps, fix]
    return {"dropped": [i for i, record in picked.items() if record is None], "test": test}, chunks


if __name__ == "__main__":
    part = sys.argv[1]
    path = data.FOLDERS[5] / {"fill": "fill.json", "lock": "tasks.json"}[part]
    if path.exists():
        raise SystemExit(f"{path} exists and stays frozen.")
    path.parent.mkdir(exist_ok=True)
    if part == "fill":
        made = fill(data.rows(5), plan.rows(plan.STAGES["test4"].csv))
    else:
        made, chunks = lock(data.rows(5), plan.rows(plan.STAGES["fill5"].csv), sys.argv[2])
        plan.STAGES["test5"].memory.write_text(memory.dump(chunks))
    path.write_text(json.dumps({"dataset": data.FULL[1], "revision": data.FULL[2]} | made, indent=2, ensure_ascii=False) + "\n")
    print(f"Wrote {path}")
