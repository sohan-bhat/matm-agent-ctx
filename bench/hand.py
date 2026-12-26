import json
import re
from pathlib import Path

NEAR = 8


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
    return {"id": run.name, "for": newer, "agent": row["agent"], "issue": older, "text": text, "first": 1, "steps": steps, "change": change(patch)}
