import csv
import json
import sys
from pathlib import Path
from typing import NamedTuple

from . import data, memory
from .config import AGENTS

RESULTS = Path(__file__).resolve().parent.parent / "results"
COLUMNS = ["agent", "issue", "memory", "try", "passed", "steps", "tokens", "minutes", "chunk", "input", "cached", "output"]
MATRIX = 256


class Stage(NamedTuple):
    round: int
    part: str
    csv: Path
    memory: Path | None = None
    agents: tuple = tuple(AGENTS)
    sides: tuple = ("off",)
    tries: int = 1


ONE = (RESULTS / "bench.csv", data.FOLDERS[1] / "memory.jsonl")
TWO = (RESULTS / "round2.csv", data.FOLDERS[2] / "memory.jsonl")
THREE = (RESULTS / "round3.csv", data.FOLDERS[3] / "memory.jsonl")
STAGES = {
    "fill": Stage(1, "memory", *ONE),
    "test": Stage(1, "test", *ONE, sides=("off", "on"), tries=3),
    "screen2": Stage(2, "screen", RESULTS / "round2-screen.csv", agents=("haiku",), tries=4),
    "fill2": Stage(2, "memory", *TWO),
    "test2": Stage(2, "test", *TWO, sides=("off", "on"), tries=5),
    "screen3": Stage(3, "screen", RESULTS / "round3-screen.csv", agents=("haiku",), tries=5),
    "fill3": Stage(3, "memory", RESULTS / "round3-memory.csv", tries=4),
    "test3": Stage(3, "test", *THREE, agents=("haiku",), sides=("off", "word", "hand"), tries=5),
    "screen4": Stage(4, "screen", RESULTS / "round4-screen.csv", agents=("haiku",), tries=2),
    "test4": Stage(4, "test", RESULTS / "round4.csv", agents=("haiku",), sides=("off", "word", "random"), tries=10),
    "fill5": Stage(5, "memory", RESULTS / "round5-memory.csv", agents=("sonnet",), tries=4),
    "test5": Stage(5, "test", RESULTS / "round5.csv", data.FOLDERS[5] / "memory.jsonl", agents=("haiku",), sides=("off", "steps", "fix"), tries=10),
}


def number(issue):
    return issue.rsplit("-", 1)[1]


def key(row):
    return f"{row['agent']}-{number(row['issue'])}-{row['memory']}-{row['try']}"


def runs(stage):
    s = STAGES[stage]
    return [f"{a}-{number(i)}-{m}-{n}" for n in range(1, s.tries + 1) for i in data.issues(s.part, s.round) for a in s.agents for m in s.sides]


def parse(stage, run):
    if run not in runs(stage):
        raise SystemExit(f"Unknown {stage} run {run}. Use a name such as {runs(stage)[0]}.")
    agent, num, mem, n = run.split("-")
    return agent, f"django__django-{num}", mem, int(n)


def rows(path):
    if not Path(path).exists():
        return []
    with open(path, newline="") as f:
        return list(csv.DictReader(f))


def left(stage):
    s = STAGES[stage]
    done = {key(r) for r in rows(s.csv)}
    if s.part == "test" and s.round < 3:
        fill = stage.replace("test", "fill")
        todo = [r for r in runs(fill) if r not in done]
        if todo:
            raise SystemExit(f"The memory needs {len(todo)} more {fill} runs. Start {fill} again.")
        if not memory.load(s.memory):
            raise SystemExit(f"No {fill} run passed, so the memory is empty and {stage} has nothing to compare. Read the {fill} transcripts first.")
    if s.part == "test" and s.round == 3:
        ready = {c["for"] for c in memory.load(s.memory)}
        if gone := [i for i in data.issues("test", 3) if i not in ready]:
            raise SystemExit(f"{len(gone)} test bugs have no hand-picked memory. Run bench.hand lock first.")
    todo = [r for r in runs(stage) if r not in done]
    if stage == "screen4":
        from . import draw

        return draw.due(todo, rows(s.csv))
    return todo


def start(stage, match=""):
    return [r for r in left(stage) if any(m in r for m in match.split() or [""])][:MATRIX]


if __name__ == "__main__":
    print(json.dumps(start(*sys.argv[1:])))
