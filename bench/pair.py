import ast
import csv
import json
import re
import subprocess
import sys
import urllib.request
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from urllib.error import HTTPError

from . import data

RAW = "https://raw.githubusercontent.com/django/django"
LIST = data.HERE.parent / "results" / "round3-pairs.csv"
FUNCTION = (ast.FunctionDef, ast.AsyncFunctionDef)


def files(patch):
    for part in re.split(r"(?=^diff --git )", patch, flags=re.M):
        if name := re.match(r"diff --git a/(\S+\.py) ", part):
            yield name[1], re.findall(r"^@@ -(\d+)(,0)?.*\n((?:[ +\-\\\n].*\n?|\n)*)", part, re.M)


def source(commit, name):
    path = data.CACHE / "django" / commit / name
    if not path.exists():
        try:
            text = urllib.request.urlopen(f"{RAW}/{commit}/{name}", timeout=60).read()
        except HTTPError as e:
            if e.code != 404:
                raise
            text = b""
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text)
    return path.read_text().split("\n")


def apply(old, hunks):
    new, gone, came, at = [], [], [], 0
    for first, empty, body in hunks:
        lines = [x or " " for x in body.rstrip("\n").split("\n") if x[:1] != "\\"]
        want = [x[1:] for x in lines if x[0] != "+"]
        start = int(first) - (not empty)
        if old[start:start + len(want)] != want:
            start = min((k for k in range(at, len(old)) if old[k:k + len(want)] == want), key=lambda k: abs(k - start))
        new += old[at:start]
        at = start
        for x in lines:
            if x[0] != "+":
                at += 1
            if x[0] == "-":
                gone.append(at)
            else:
                new.append(x[1:])
            if x[0] == "+":
                came.append(len(new))
    return new + old[at:], gone, came


def functions(lines, numbers):
    tree, spans = ast.parse("\n".join(lines)), []

    def walk(node, name):
        for c in ast.iter_child_nodes(node):
            if isinstance(c, FUNCTION):
                spans.append((min([c.lineno] + [d.lineno for d in c.decorator_list]), c.end_lineno, name + c.name))
            else:
                walk(c, f"{name}{c.name}." if isinstance(c, ast.ClassDef) else name)

    walk(tree, "")
    docs = {k for c in ast.walk(tree) if isinstance(c, (*FUNCTION, ast.ClassDef)) and ast.get_docstring(c, clean=False) is not None
            for k in range(c.body[0].lineno, c.body[0].end_lineno + 1)}
    code = [n for n in numbers if n not in docs and lines[n - 1].strip() and not lines[n - 1].strip().startswith("#")]
    return {name for a, b, name in spans for n in code if a <= n <= b}


def changed(row):
    out = set()
    for name, hunks in files(row["patch"]):
        old = source(row["base_commit"], name)
        new, gone, came = apply(old, hunks)
        out |= {f"{name} {f}" for f in functions(old, gone) | functions(new, came)}
    return out


def django(rows):
    return sorted((r for r in rows if r["repo"] == "django/django"), key=lambda r: (r["created_at"], r["instance_id"]))


def dates(rows):
    found, bugs = {}, django(rows)
    for k in range(0, len(bugs), 100):
        commits = " ".join(f'c{n}: object(oid: "{r["base_commit"]}") {{ ... on Commit {{ committedDate }} }}' for n, r in enumerate(bugs[k:k + 100]))
        query = f'query {{ repository(owner: "django", name: "django") {{ {commits} }} }}'
        out = json.loads(subprocess.run(["gh", "api", "graphql", "-f", f"query={query}"], check=True, capture_output=True, text=True).stdout)["data"]["repository"]
        found |= {r["instance_id"]: out[f"c{n}"]["committedDate"] for n, r in enumerate(bugs[k:k + 100])}
    return found


def before(old, new, dates):
    return old["created_at"] < new["created_at"] and dates[old["instance_id"]] <= dates[new["instance_id"]]


def title(row):
    return row["problem_statement"].strip().split("\n")[0].strip()


def squash(text):
    return re.sub(r"\s+", " ", text.replace('"', "'"))


def added(patch):
    return {squash(x[1:]).strip() for x in patch.split("\n") if x[:1] == "+" and x[:3] != "+++"}


def answer(new, old):
    seen = {squash(x[1:]).strip() for x in old["patch"].split("\n") if x[:1] in "+- "}
    return {x for x in added(new["patch"]) - seen if len(x) >= 20 and x[-1] not in "([{" and not x.startswith(("#", "import ", "from "))}


def status(new, old, dates):
    if not before(old, new, dates):
        return "older bug has later code"
    a, b = (" ".join(r["problem_statement"].split()) for r in (new, old))
    return "same issue text" if title(old) == title(new) or b in a or a in b else "stays"


def pairs(rows):
    bugs = django(rows)
    with ProcessPoolExecutor() as pool:
        fixes = list(pool.map(changed, bugs, chunksize=8))
    return [(new, old, sorted(a & b)) for k, (new, a) in enumerate(zip(bugs, fixes))
            for old, b in zip(bugs[:k], fixes) if a & b and old["created_at"] < new["created_at"]]


if __name__ == "__main__":
    path = data.FOLDERS[3] / "dates.json"
    if sys.argv[1:] == ["dates"]:
        path.write_text(json.dumps(dates(data.rows(3)), indent=1) + "\n")
        raise SystemExit(f"Wrote {path}")
    for round, name in ((2, "Verified"), (3, "full")):
        rows = [{"newer": new["instance_id"], "older": old["instance_id"], "status": status(new, old, data.dates()), "functions": " | ".join(both)}
                for new, old, both in pairs(data.rows(round))]
        count = Counter(r["status"] for r in rows)
        print(f"{name} set has {len(rows)} pairs over {len({r['newer'] for r in rows})} newer bugs. {count['older bug has later code']} have an older bug with later code, "
              f"{count['same issue text']} share one issue text and {count['stays']} stay.")
    with open(LIST, "w", newline="") as f:
        table = csv.DictWriter(f, rows[0], lineterminator="\n")
        table.writeheader()
        table.writerows(rows)
    print(f"Wrote {LIST}")
