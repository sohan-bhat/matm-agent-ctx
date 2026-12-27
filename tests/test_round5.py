import csv
import io
import json
import runpy
import sys
import tarfile
from collections import Counter

import pytest

from bench import collect, data, memory, plan, run, same, table

HARD = "13448 13794 13800 13884 14534 14634 14751 14832 14880 14960 15206 15316 15334 15352 15433 15651 15752 15766 15781 15869 15969 16002 16072 16100 16311 16635 16824 16865".split()
PATCH = """diff --git a/django/forms/forms.py b/django/forms/forms.py
index 111..222 100644
--- a/django/forms/forms.py
+++ b/django/forms/forms.py
@@ -4,3 +4,4 @@ class Form:
     def clean(self):
-        return self.data
+        cleaned = {**self.data, 'late': True}
+        return cleaned
"""
OFFICIAL = PATCH.replace("cleaned = {**self.data, 'late': True}", "values = dict(self.data, late=True)").replace("return cleaned", "return values")
OLD = "class Form:\n    def clean(self):\n        return self.data\n"


def bug(n, date="2021-01-01"):
    return {"repo": "django/django", "instance_id": f"django__django-{n}", "created_at": date, "base_commit": "abc", "problem_statement": f"Title {n}\n\nText {n}", "patch": OFFICIAL}


def test_fill_holds_the_28_bugs_that_haiku_fixed_7_times_or_fewer():
    assert [plan.number(i) for i in data.issues("memory", 5)] == HARD
    rows = [bug(plan.number(x["issue"]), x["created"]) for x in data.bugs("test", 4)["test"]]
    made = same.fill(rows, plan.rows(plan.STAGES["test4"].csv))["memory"]
    saved = data.bugs("memory", 5)["memory"]
    assert {x["issue"]: x["round4_fixes"] for x in made} == {x["issue"]: x["round4_fixes"] for x in saved} and len(made) == 28
    assert len(plan.runs("fill5")) == 112 and {r.split("-")[0] for r in plan.runs("fill5")} == {"sonnet"}


@pytest.fixture
def round5(tmp_path, monkeypatch):
    monkeypatch.setitem(data.FOLDERS, 5, tmp_path)
    for name in ("fill5", "test5"):
        s = plan.STAGES[name]
        monkeypatch.setitem(plan.STAGES, name, s._replace(csv=tmp_path / f"{name}.csv", memory=s.memory and tmp_path / "memory.jsonl"))
    (tmp_path / "fill.json").write_text(json.dumps({"memory": [{"issue": f"django__django-{n}"} for n in (8, 5, 3)]}))
    monkeypatch.setattr(same, "code", lambda commit: OLD)
    return tmp_path


def save(stage, rows):
    with open(plan.STAGES[stage].csv, "w", newline="") as f:
        w = csv.DictWriter(f, rows[0])
        w.writeheader()
        w.writerows(rows)


def tries(n, *edits):
    return [{"agent": "sonnet", "issue": f"django__django-{n}", "memory": "off", "try": k, "passed": int(e != ""), "steps": 9, "tokens": 100, "minutes": 1, "chunk": "", "input": 50, "cached": 40, "output": 10, "edit": e}
            for k, e in enumerate(edits, 1)]


def put(folder, record, steps, patch=PATCH):
    out = folder / plan.key(record) / plan.key(record)
    out.mkdir(parents=True)
    for name, text in (("row.json", json.dumps(record)), ("patch.diff", patch), ("transcript.json", json.dumps({"steps": steps}))):
        (out / name).write_text(text)


def reads(n, **more):
    return [{"command": f"sed -n {k}p django/forms/forms.py", "output": f"line {k}"} | more.get(f"s{k}", {}) for k in range(1, n + 1)]


def test_first_edit_is_the_first_command_that_changes_the_source(monkeypatch):
    ran, calls = [], []
    monkeypatch.setattr(run, "start", lambda image, name: calls.append(("start", image, name)))
    monkeypatch.setattr(run.boxes, "bash", lambda name, command: ran.append(command))
    monkeypatch.setattr(run, "docker", lambda *a, **k: calls.append(a) or (" M django/forms/forms.py\n" if a[0] == "exec" and ran[-1] == "edit" else "\n"))
    steps = [{"command": c} for c in ("read", "test", "edit", "check")]
    assert run.first_edit("image", "box", steps) == 3 and ran == ["read", "test", "edit"]
    assert calls[0] == ("start", "image", "box") and calls[-1] == ("rm", "-f", "box") and calls[-2][-2:] == ("--", "django")
    with pytest.raises(run.RunError, match="No command changed the source"):
        run.first_edit("image", "box", steps[:2])
    assert calls[-1] == ("rm", "-f", "box")


@pytest.mark.parametrize("passed", [True, False])
def test_only_a_passing_fill_run_saves_the_first_edit(round5, monkeypatch, passed):
    result = {"type": "result", "subtype": "success", "is_error": False, "duration_ms": 60000, "result": "Done",
              "modelUsage": {run.AGENTS[a]: {"inputTokens": 1, "cacheCreationInputTokens": 2, "cacheReadInputTokens": 3, "outputTokens": 4} for a in run.AGENTS}}
    (round5 / "tasks.json").write_text(json.dumps({"test": [{"issue": "django__django-8"}]}))
    monkeypatch.setattr(data, "instance", lambda issue, round: bug(8) | {"image": "image"})
    monkeypatch.setattr(run, "start", lambda image, name: "base")
    monkeypatch.setattr(run, "docker", lambda *a, **k: "image@sha256")
    monkeypatch.setattr(run, "patch_of", lambda name, base: PATCH)
    monkeypatch.setattr(run, "claude", lambda *a: [result])
    monkeypatch.setattr(run, "check", lambda events, agent: result)
    monkeypatch.setattr(run, "grade", lambda row, patch, tmp, name: (passed, "OK"))
    monkeypatch.setattr(run, "first_edit", lambda image, name, steps: 4)
    record = run.run("fill5", "sonnet-8-off-1", round5 / "out")
    assert record["edit"] == (4 if passed else "") and "edit" not in run.run("test5", "haiku-8-off-1", round5 / "other")
    assert sorted(f.name for f in (round5 / "out" / "sonnet-8-off-1").iterdir()) == ["patch.diff", "prompt.txt", "row.json", "tests.txt", "transcript.json"]
    assert collect.collect("fill5", round5 / "out") == (1, 1, 0)
    assert plan.rows(plan.STAGES["fill5"].csv)[0]["edit"] == ("4" if passed else "") and "sonnet-8-off-1" not in plan.left("fill5")


def test_lowest_passing_try_with_a_step_before_the_edit_is_chosen(round5):
    rows = tries(8, 1, "", 6, 3) + tries(5, 2, 9, 9, 9)[::-1] + tries(3, 1, "", 1, "")
    picked = same.chosen(rows)
    assert {plan.number(i): r and (r["try"], r["edit"]) for i, r in picked.items()} == {"8": (3, 6), "5": (1, 2), "3": None}


def test_lock_saves_the_steps_before_the_edit_and_the_final_patch(round5):
    rows = tries(8, 1, "", 8, 3) + tries(5, 2, 9, 9, 9) + tries(3, 1, "", 1, "")
    bugs = [bug(n) for n in (3, 5, 8)]
    save("fill5", rows[:-1])
    with pytest.raises(SystemExit, match="need 1 more runs"):
        same.lock(bugs, plan.rows(plan.STAGES["fill5"].csv), round5)
    save("fill5", rows)
    results = plan.rows(plan.STAGES["fill5"].csv)
    with pytest.raises(SystemExit, match="has no files of sonnet-8-off-3"):
        same.lock(bugs, results, round5)
    put(round5 / "runs", rows[2], reads(9, s4={"command": "c" * 3000, "output": "o" * 3000}, s8={"command": "python edit.py", "output": "cleaned"}))
    put(round5 / "runs", rows[4], reads(3))
    made, chunks = same.lock(bugs, results, round5)
    assert made["dropped"] == ["django__django-3"]
    assert [(t["issue"], t["run"], t["edit"], t["steps"], t["fix"]) for t in made["test"]] == [
        ("django__django-8", "sonnet-8-off-3", 8, "sonnet-8-off-3-steps", "sonnet-8-off-3-fix"), ("django__django-5", "sonnet-5-off-1", 2, "sonnet-5-off-1-steps", "sonnet-5-off-1-fix")]
    steps, fix, short, _ = chunks
    assert steps["first"] == 3 and [s["command"][:9] for s in steps["steps"]] == ["sed -n 3p", "c" * 9, "sed -n 5p", "sed -n 6p", "sed -n 7p"]
    assert "[1000 characters cut]" in steps["steps"][1]["command"] and "[2000 characters cut]" in steps["steps"][1]["output"]
    assert short["first"] == 1 and len(short["steps"]) == 1
    assert "change" not in steps and fix["steps"] == steps["steps"] and fix["issue"] == steps["issue"] == "django__django-8"
    text = memory.section(steps)
    assert "Earlier issue\nTitle 8\n" in text and "Step 3\n" in text and "Step 7\n" in text and "Step 8\n" not in text and "cleaned" not in text
    assert memory.section(fix) == text.replace("\n</memory>", "\n\nFinal change\n" + PATCH.replace("index 111..222 100644\n", "").strip("\n") + "\n</memory>")
    assert memory.load(plan.STAGES["test5"].memory) == [] and [json.loads(x)["id"] for x in memory.dump(chunks).split("\n") if x] == ["sonnet-5-off-1-steps", "sonnet-5-off-1-fix", "sonnet-8-off-3-steps", "sonnet-8-off-3-fix"]


@pytest.mark.parametrize("step, stops", [
    ({"command": "python -c \"x = 1; cleaned = {**self.data, 'late': True}\""}, True),
    ({"output": '12-        values = dict(self.data,  late=True)'}, True),
    ({"output": "14:        return cleaned"}, True),
    ({"output": "the test did return cleaned data"}, False),
    ({"output": "7:        return self.data"}, False),
])
def test_lock_stops_when_the_steps_show_a_fix_line(round5, step, stops):
    record = tries(8, 3)[0]
    put(round5 / "runs", record, reads(3, s2=step))
    if stops:
        with pytest.raises(SystemExit, match="The steps of sonnet-8-off-1 show 1 lines of a fix"):
            same.build(round5, record, bug(8))
    else:
        assert len(same.build(round5, record, bug(8))) == 2


def test_a_line_of_the_old_code_is_no_leak(round5, monkeypatch):
    record = tries(8, 3)[0]
    put(round5 / "runs", record, reads(3, s2={"output": "14:        return cleaned"}))
    monkeypatch.setattr(same, "code", lambda commit: OLD + "\n    return cleaned\n")
    assert len(same.build(round5, record, bug(8))) == 2


def test_old_code_comes_from_the_archive_of_the_commit(tmp_path, monkeypatch):
    monkeypatch.setattr(data, "CACHE", tmp_path)
    with tarfile.open(tmp_path / "django-abc.tar.gz", "w:gz") as files:
        for name, text in (("django-abc/django/forms/forms.py", OLD), ("django-abc/django/conf/locale/de/formats.py", "return cleaned")):
            info = tarfile.TarInfo(name)
            info.size = len(text)
            files.addfile(info, io.BytesIO(text.encode()))
    assert same.code("abc") == OLD


def locked(folder, *numbers):
    made = [{"issue": f"django__django-{n}", "steps": f"sonnet-{n}-off-1-steps", "fix": f"sonnet-{n}-off-1-fix"} for n in numbers]
    (folder / "tasks.json").write_text(json.dumps({"dropped": ["django__django-9"], "test": made}))
    base = [{"id": x["steps"], "agent": "sonnet", "issue": x["issue"], "text": "Title", "first": 1, "steps": reads(2)} for x in made]
    (folder / "memory.jsonl").write_text(memory.dump([c for b in base for c in (b, b | {"id": b["id"].replace("steps", "fix"), "change": PATCH})]))


def test_every_try_uses_the_locked_memory_of_the_same_bug(round5):
    locked(round5, 8, 5)
    assert plan.runs("test5")[:4] == ["haiku-8-off-1", "haiku-8-steps-1", "haiku-8-fix-1", "haiku-5-off-1"] and len(plan.runs("test5")) == 60
    row = bug(8)
    assert run.chunk_for("test5", row, "off") is None
    for side in ("steps", "fix"):
        chunk = run.chunk_for("test5", row, side)
        section = memory.section(chunk)
        assert chunk["id"] == f"sonnet-8-off-1-{side}" and ("Final change" in section) == (side == "fix")
        assert run.prompt_for(row, chunk).replace(section, "") == run.prompt_for(row, None)
    tasks = json.loads((round5 / "tasks.json").read_text())
    tasks["test"][0]["steps"], tasks["test"][1]["steps"] = "sonnet-5-off-1-steps", "gone"
    (round5 / "tasks.json").write_text(json.dumps(tasks))
    with pytest.raises(run.RunError, match="does not come from a memory issue"):
        run.chunk_for("test5", row, "steps")
    with pytest.raises(run.RunError, match="has no memory for django__django-5"):
        run.chunk_for("test5", bug(5), "steps")


def test_every_start_mixes_the_three_sides(round5):
    locked(round5, *range(100, 128))
    left = plan.left("test5")
    assert len(left) == 840
    for k in range(0, 840, plan.MATRIX):
        sides = Counter(r.split("-")[2] for r in left[k:k + plan.MATRIX])
        assert set(sides) == {"off", "steps", "fix"} and max(sides.values()) - min(sides.values()) <= 1


def ten(n, off, steps, fix):
    chunks = {"off": "", "steps": f"sonnet-{n}-off-1-steps", "fix": f"sonnet-{n}-off-1-fix"}
    return [{"agent": "haiku", "issue": f"django__django-{n}", "memory": m, "try": k, "passed": int(k <= fixed), "steps": size, "tokens": 1000 * size, "minutes": 1, "chunk": chunks[m]}
            for m, fixed, size in (("off", off, 4), ("steps", steps, 6), ("fix", fix, 7)) for k in range(1, 11)]


def test_table_shows_only_the_count_until_every_run_is_done(round5):
    locked(round5, 8, 5, 3)
    rows = ten(8, 1, 2, 5) + ten(5, 2, 3, 4) + ten(3, 3, 4, 9)
    assert table.markdown("test5") == "0 of 90 runs finished"
    save("test5", rows[:-1])
    assert table.markdown("test5") == "89 of 90 runs finished"
    save("test5", rows)
    text = table.markdown("test5")
    assert "| haiku | no memory | 6 of 30 | 4.0 | 4,000 | 1.0 |" in text and "| haiku | same-bug steps and fix | 18 of 30 | 7.0 | 7,000 | 1.0 |" in text
    lines = [x for x in text.split("\n") if " minus " in x and "| fixed |" in x]
    assert [x.split(" | ")[1:4] for x in lines] == [["same-bug steps minus no memory", "fixed", "+10.0 points"], ["same-bug steps and fix minus no memory", "fixed", "+40.0 points"],
                                                    ["same-bug steps and fix minus same-bug steps", "fixed", "+30.0 points"]]
    assert lines[0].endswith("| +10.0 points to +10.0 points |") and lines[1].endswith("| -9.7 points to +89.7 points |")


def test_fill_table_shows_the_fixes(round5):
    save("fill5", tries(8, 1, "", 6, 3))
    assert "| sonnet | no memory | 3 of 4 | 9.0 | 100 | 1.0 |" in table.markdown("fill5")


def test_page_names_the_limit_and_the_dropped_bugs(round5, monkeypatch):
    report = pytest.importorskip("bench.report", exc_type=ImportError)
    locked(round5, 8, 5, 3)
    drawn = []
    monkeypatch.setattr(report.Page, "text", lambda page, x, y, s, *a, **k: drawn.append((round(y, 3), x, s)))
    report.round4_page(ten(8, 1, 2, 5) + ten(5, 2, 3, 4) + ten(3, 3, 4, 9), round5 / "page.pdf", 5)
    assert (round5 / "page.pdf").read_bytes().startswith(b"%PDF")
    lines = {}
    for y, x, s in sorted(drawn):
        lines.setdefault(y, []).append(s)
    shown = list(lines.values())
    assert ["Both memories come from the same bug, so this is an upper limit and not a MATM result"] in shown and ["Test bugs", "no memory", "same-bug steps", "same-bug steps and fix"] in shown
    assert ["Fixed", "6 of 30", "9 of 30", "18 of 30"] in shown and ["Steps per run", "4.0", "6.0", "7.0"] in shown and ["Tokens per run", "4,000", "6,000", "7,000"] in shown
    assert shown[-5:] == [["same-bug steps minus no memory", "+10.0 points", "+10.0 to +10.0"], ["same-bug steps and fix minus no memory", "+40.0 points", "-9.7 to +89.7"],
                          ["same-bug steps and fix minus same-bug steps", "+30.0 points", "-19.7 to +79.7"], ["Dropped bugs", "9"], ["No Sonnet run passed with a step before the first source edit"]]
    assert not any(s == "older bug" for _, _, s in drawn)


def test_no_page_before_every_run_is_done(round5, monkeypatch):
    pytest.importorskip("matplotlib")
    locked(round5, 8)
    save("test5", ten(8, 1, 5, 2)[:-1])
    for name, message in (("test5", "1 test5 runs are left"), ("fill5", "fill5 has a table and no page")):
        monkeypatch.setattr(sys, "argv", ["report", name])
        monkeypatch.delitem(sys.modules, "bench.report", raising=False)
        with pytest.raises(SystemExit, match=message):
            runpy.run_module("bench.report", run_name="__main__")
    assert not list(round5.glob("*.pdf"))


def test_round5_workflow_starts_by_hand_and_lists_both_stages():
    text = (data.HERE.parent / ".github" / "workflows" / "round5.yml").read_text()
    assert text.split("\non:\n")[1].startswith("  workflow_dispatch:\n") and "pull_request" not in text and "schedule" not in text
    options = text.split("options:\n")[1].split("      match:")[0].split()
    assert [x for x in options if x != "-"] == [name for name, s in plan.STAGES.items() if s.round == 5]


def test_lock_matches_the_fill_runs():
    lock, picked = data.bugs("test", 5), same.chosen(plan.rows(plan.STAGES["fill5"].csv))
    assert plan.left("fill5") == [] and lock["dropped"] == [i for i, r in picked.items() if r is None] == ["django__django-15766"]
    assert {t["issue"]: (t["run"], t["edit"]) for t in lock["test"]} == {i: (plan.key(r), int(r["edit"])) for i, r in picked.items() if r}
    path = plan.STAGES["test5"].memory
    chunks = {c["id"]: c for c in memory.load(path)}
    assert memory.dump(chunks.values()) == path.read_text() and len(chunks) == 54 and len(plan.runs("test5")) == 810
    for t in lock["test"]:
        steps, fix = chunks[f"{t['run']}-steps"], chunks[f"{t['run']}-fix"]
        assert (steps["id"], fix["id"], steps["issue"]) == (t["steps"], t["fix"], t["issue"])
        assert 1 <= len(steps["steps"]) <= 5 and steps["first"] + len(steps["steps"]) == t["edit"] and "change" not in steps
        assert fix == steps | {"id": fix["id"], "change": fix["change"]} and fix["change"].startswith("diff --git a/")
