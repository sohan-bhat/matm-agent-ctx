import csv
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from . import agentctx as ac
from .gen import world

ROOT = Path(__file__).resolve().parent.parent


def python_side(w):
    out = []
    by = {}
    for i in w.items:
        by.setdefault(i["project"], []).append(i)
    for t in w.tasks:
        own = by.get(t["project"], [])
        pool = [i for i in own if i["kind"] in ("card", "handoff")]
        named = [i for k in ac.named_projects(t["prompt"], w.projects, t["project"]) for i in by.get(k, [])]
        items = own + named
        hook = ac.recall(t["project"], items, w.projects, t["prompt"], w.now, tool=False)
        tool = ac.recall(t["project"], items, w.projects, t["prompt"], w.now, tool=True)
        out.append({"id": t["id"], "rank": [h[0]["id"] for h in ac.rank_items(pool, t["prompt"], w.now)],
                    "hook": hook["delivered"], "tool": tool["delivered"], "extra": tool["extra"]})
    return out


def check(seed, repo=None):
    w = world(seed)
    texts = [ac.item_text(i) for i in w.items] + [t["prompt"] for t in w.tasks]
    payload = {"items": w.items, "projects": w.projects, "texts": texts,
               "cases": [{"id": t["id"], "project": t["project"], "query": t["prompt"], "now": w.now} for t in w.tasks]}
    env = dict(os.environ)
    if repo:
        env["AGENT_CTX_REPO"] = repo
    with tempfile.TemporaryDirectory() as d:
        src, dst = Path(d, "in.json"), Path(d, "out.json")
        src.write_text(json.dumps(payload))
        subprocess.run(["node", str(ROOT / "tools" / "parity.mjs"), str(src), str(dst)], check=True, env=env)
        js = json.loads(dst.read_text())
    py = python_side(w)
    rows = []
    for key in ("rank", "hook", "tool", "extra"):
        same = sum(1 for a, b in zip(py, js["cases"]) if a[key] == b[key])
        rows.append({"seed": seed, "check": key, "n": len(py), "equal": same})
    tok_same = sum(1 for t, j in zip(texts, js["tokens"]) if ac.tokens(ac.join_phrases(t)) == j)
    rows.append({"seed": seed, "check": "tokens", "n": len(texts), "equal": tok_same})
    return rows


def main(argv=None):
    argv = argv if argv is not None else sys.argv[1:]
    seeds = [int(x) for x in argv] or [0, 1, 2, 3, 4]
    rows = [r for s in seeds for r in check(s)]
    out = ROOT / "results" / "parity.csv"
    out.parent.mkdir(exist_ok=True)
    with out.open("w", newline="") as f:
        wr = csv.DictWriter(f, fieldnames=["seed", "check", "n", "equal"])
        wr.writeheader()
        wr.writerows(rows)
    for r in rows:
        print(r["seed"], r["check"], r["equal"], r["n"])
    return 0 if all(r["equal"] == r["n"] for r in rows) else 1


if __name__ == "__main__":
    raise SystemExit(main())
