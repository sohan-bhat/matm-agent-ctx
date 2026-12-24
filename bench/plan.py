import csv
import json
import sys
from pathlib import Path

from . import data, memory
from .config import AGENTS, TRIES

CSV = Path(__file__).resolve().parent.parent / "results" / "bench.csv"
COLUMNS = ["agent", "issue", "memory", "try", "passed", "steps", "tokens", "minutes", "chunk", "input", "cached", "output"]


def number(issue):
    return issue.rsplit("-", 1)[1]


def key(row):
    return f"{row['agent']}-{number(row['issue'])}-{row['memory']}-{row['try']}"


def parse(run):
    if run not in fill() + test():
        raise SystemExit(f"Unknown run {run}. Use a name such as {test()[1]}.")
    agent, num, mem, n = run.split("-")
    return agent, f"django__django-{num}", mem, int(n)


def fill():
    return [f"{a}-{number(i)}-off-1" for i in data.issues("memory") for a in AGENTS]


def test():
    return [f"{a}-{number(i)}-{m}-{n}" for n in range(1, TRIES + 1) for i in data.issues("test") for a in AGENTS for m in ("off", "on")]


def rows(path=CSV):
    if not Path(path).exists():
        return []
    with open(path, newline="") as f:
        return list(csv.DictReader(f))


def left(kind, path=CSV):
    done = {key(r) for r in rows(path)}
    todo = [r for r in fill() if r not in done]
    if kind == "fill":
        return todo
    if todo:
        raise SystemExit(f"The memory needs {len(todo)} more fill runs. Run fill.yml again.")
    if not memory.load():
        raise SystemExit("No fill run passed, so the memory is empty and test.yml has nothing to compare. Read the fill transcripts first.")
    return [r for r in test() if r not in done]


if __name__ == "__main__":
    kind, match = sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else ""
    print(json.dumps([r for r in left(kind) if match in r]))
