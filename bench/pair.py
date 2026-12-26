import ast
import re
import urllib.request
from concurrent.futures import ProcessPoolExecutor
from urllib.error import HTTPError

from . import data

RAW = "https://raw.githubusercontent.com/django/django"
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


def pairs(rows):
    bugs = sorted((r for r in rows if r["repo"] == "django/django"), key=lambda r: (r["created_at"], r["instance_id"]))
    with ProcessPoolExecutor() as pool:
        fixes = list(pool.map(changed, bugs, chunksize=8))
    return [(new["instance_id"], old["instance_id"], sorted(a & b)) for k, (new, a) in enumerate(zip(bugs, fixes))
            for old, b in zip(bugs[:k], fixes) if a & b and old["created_at"] < new["created_at"]]


if __name__ == "__main__":
    for round, name in ((2, "Verified"), (3, "full")):
        found = pairs(data.rows(round))
        print(f"{name} set has {len(found)} pairs over {len({new for new, _, _ in found})} newer bugs")
