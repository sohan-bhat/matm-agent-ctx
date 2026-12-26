import json
import sys
import urllib.request
from concurrent.futures import ThreadPoolExecutor

from . import data, plan
from .tasks import LABEL as EASY
from .tasks import entry

REPO = "SWE-bench/experiments"
COMMIT = "40f164d5b8f1d249bf95a6df8b74b577fd8e519d"
START = "2020-01-01"
SIZE = 40


def get(url):
    with urllib.request.urlopen(url, timeout=60) as r:
        return json.load(r)


def public():
    tree = get(f"https://api.github.com/repos/{REPO}/git/trees/{COMMIT}?recursive=1")["tree"]
    urls = [f"https://raw.githubusercontent.com/{REPO}/{COMMIT}/{x['path']}" for x in tree
            if x["path"].startswith("evaluation/verified/") and x["path"].endswith("/results/results.json")]
    with ThreadPoolExecutor(8) as pool:
        return [set(x["resolved"]) for x in pool.map(get, urls)]


def django(rows):
    return sorted((r for r in rows if r["repo"] == "django/django"), key=lambda r: (r["created_at"], r["instance_id"]))


def screen(rows, agents):
    strong = [a for a in agents if 2 * len(a) >= len(rows)]
    fixed = {r["instance_id"]: (sum(r["instance_id"] in a for a in strong), sum(r["instance_id"] in a for a in agents)) for r in rows}
    pool = [r for r in django(rows) if r["difficulty"] != EASY and r["created_at"] >= START and fixed[r["instance_id"]][1]]
    hardest = sorted(pool, key=lambda r: (*fixed[r["instance_id"]], int(plan.number(r["instance_id"]))))[:SIZE]
    return {
        "dataset": data.DATASET,
        "revision": data.REVISION,
        "public_results": f"{REPO} {COMMIT}",
        "public_agents": len(strong),
        "candidates": len(pool),
        "screen": [entry(r) | {"label": r["difficulty"], "public_fixes": fixed[r["instance_id"]][0]} for r in hardest],
    }


def kept(results, round=2):
    out = {}
    for i in data.issues("screen", round):
        tries = [r for r in results if r["issue"] == i]
        if 1 <= sum(int(r["passed"]) for r in tries) <= 3 and all(int(r["real_fix"]) for r in tries):
            out[i] = sum(int(r["passed"]) for r in tries)
    return out


def lock(rows, results):
    test = kept(results)
    every = django(rows)
    first = next(k for k, r in enumerate(every) if r["instance_id"] in test)
    return {
        "dataset": data.DATASET,
        "revision": data.REVISION,
        "memory": [entry(r) for r in every[:first]],
        "test": [entry(r) | {"screen_fixes": test[r["instance_id"]]} for r in every if r["instance_id"] in test],
    }


if __name__ == "__main__":
    part = sys.argv[1]
    path = data.FOLDERS[2] / {"screen": "screen.json", "lock": "tasks.json"}[part]
    if path.exists():
        raise SystemExit(f"{path} exists and stays frozen.")
    if part == "lock" and (todo := plan.left("screen2")):
        raise SystemExit(f"The screening needs {len(todo)} more runs. Start screen2 again.")
    made = screen(data.rows(), public()) if part == "screen" else lock(data.rows(), plan.rows(plan.STAGES["screen2"].csv))
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps(made, indent=2, ensure_ascii=False) + "\n")
    print(f"Wrote {path}")
