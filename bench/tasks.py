import json
import re

from . import data

AREA = "django/db/models/"
LABEL = "<15 min fix"
SIZE = 10


def fixed_files(patch):
    return re.findall(r"^diff --git a/(\S+) b/", patch, re.M)


def candidates(rows):
    out = [r for r in rows if r["repo"] == "django/django" and r["difficulty"] == LABEL
           and all(f.startswith(AREA) for f in fixed_files(r["patch"]))]
    return sorted(out, key=lambda r: (r["created_at"], r["instance_id"]))


def entry(r):
    return {"issue": r["instance_id"], "created": r["created_at"][:10], "title": r["problem_statement"].strip().splitlines()[0].strip()}


def build(rows):
    c = candidates(rows)
    return {
        "dataset": data.DATASET,
        "revision": data.REVISION,
        "area": AREA,
        "label": LABEL,
        "candidates": len(c),
        "memory": [entry(r) for r in c[:SIZE]],
        "test": [entry(r) for r in c[-SIZE:]],
    }


if __name__ == "__main__":
    if data.TASKS.exists():
        raise SystemExit(f"{data.TASKS} exists and stays frozen. Delete the file only to start a new benchmark.")
    data.TASKS.write_text(json.dumps(build(data.rows()), indent=2) + "\n")
    print(f"Wrote {data.TASKS}")
