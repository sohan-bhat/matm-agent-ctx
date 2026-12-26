import csv
import json

import pytest

from bench import data, hand, memory, pair, plan, run

OLD = """import os


class Client:
    def run(self, password):
        args = ['psql']
        os.environ['PGPASSFILE'] = password
        return args

    def stop(self):
        \"\"\"Stop the client.\"\"\"
        return None
"""
PATCH = """diff --git a/client.py b/client.py
index 111..222 100644
--- a/client.py
+++ b/client.py
@@ -4,5 +4,6 @@ class Client:
     def run(self, password):
         args = ['psql']
-        os.environ['PGPASSFILE'] = password
+        env = os.environ.copy()
+        env['PGPASSWORD'] = password
         return args
 
"""


@pytest.fixture
def source(tmp_path, monkeypatch):
    monkeypatch.setenv("BENCH_CACHE", str(tmp_path))
    monkeypatch.setattr(data, "CACHE", tmp_path)
    (tmp_path / "django" / "abc").mkdir(parents=True)
    (tmp_path / "django" / "abc" / "client.py").write_text(OLD)


def bug(n, patch, date):
    return {"repo": "django/django", "instance_id": f"django__django-{n}", "created_at": date, "base_commit": "abc", "patch": patch}


def test_pairs_share_a_changed_function(source):
    docs = PATCH.split("@@")[0] + '@@ -10,3 +10,3 @@ class Client:\n     def stop(self):\n-        """Stop the client."""\n+        """Stop the client now."""\n         return None\n'
    rows = [bug(3, PATCH, "2021-01-01"), bug(1, PATCH, "2020-01-01"), bug(2, docs, "2020-06-01")]
    assert pair.pairs(rows) == [("django__django-3", "django__django-1", ["client.py Client.run"])]


def test_hand_memory_holds_the_read_step_and_the_change(tmp_path):
    code = "\n".join(OLD.split("\n")[3:8])
    steps = [{"command": "git log", "output": "abc base"}, {"command": "cat client.py", "output": "x" * 10 + "\n[90 characters cut]\n" + code},
             {"command": "sed -n 4,8p client.py", "output": code}, {"command": "python edit.py \"env['PGPASSWORD'] = password\"", "output": ""},
             {"command": "python runtests.py", "output": "Ran 12 tests in 0.1s\nOK"}]
    record = {"passed": 1, "issue": "django__django-1", "agent": "haiku"}
    for name, text in (("row.json", json.dumps(record)), ("patch.diff", PATCH), ("transcript.json", json.dumps({"steps": steps}))):
        (tmp_path / name).write_text(text)
    chunk = hand.build(tmp_path, "django__django-1", "django__django-3", "Use PGPASSWORD\n\nText")
    text = memory.section(chunk)
    assert [s["command"] for s in chunk["steps"]] == ["sed -n 4,8p client.py"] and "PGPASSFILE'] = password" in chunk["steps"][0]["output"]
    assert "Earlier issue\nUse PGPASSWORD\n" in text and "Final change\ndiff --git a/client.py b/client.py\n--- a/client.py" in text
    assert "characters cut" not in text and "Ran 12 tests" not in text
    (tmp_path / "row.json").write_text(json.dumps(record | {"passed": 0}))
    with pytest.raises(SystemExit):
        hand.build(tmp_path, "django__django-1", "django__django-3", "")


def test_word_memory_is_older_than_the_bug():
    chunks = [{"id": str(n), "issue": f"django__django-{n}"} for n in (1, 2, 3, 4)]
    dates = {f"django__django-{n}": f"202{n}-01-01T00:00:00Z" for n in (1, 2, 3, 4)}
    assert [c["id"] for c in memory.older(chunks, bug(3, "", "2023-01-01T00:00:00Z"), dates, ["django__django-2"])] == ["1"]


def test_rounds_1_and_2_keep_the_same_data():
    assert data.SETS[1] == data.SETS[2] == data.VERIFIED and data.SETS[3] == data.FULL


@pytest.fixture
def round3(tmp_path, monkeypatch, source):
    for name, s in plan.STAGES.items():
        if s.round == 3:
            monkeypatch.setitem(plan.STAGES, name, s._replace(csv=tmp_path / s.csv.name, memory=s.memory and tmp_path / "memory.jsonl"))
    monkeypatch.setitem(data.FOLDERS, 3, tmp_path)
    monkeypatch.setattr(hand, "SIZE", 1)
    pairs = [{"issue": f"django__django-{n}", "older": "django__django-1", "functions": ["client.py Client.run"], "strength": s} for n, s in ((3, "medium"), (4, "strong"), (5, "strong"))]
    (tmp_path / "screen.json").write_text(json.dumps({"screen": pairs}))
    return tmp_path


def save_screen(fixes):
    rows = [{"agent": "haiku", "issue": f"django__django-{n}", "memory": "off", "try": k, "passed": int(k <= f), "real_fix": 1} for n, f in fixes.items() for k in range(1, 6)]
    with open(plan.STAGES["screen3"].csv, "w", newline="") as f:
        w = csv.DictWriter(f, rows[0])
        w.writeheader()
        w.writerows(rows)


def save_run(folder, name, patch=PATCH, passed=1):
    run = folder / name
    run.mkdir(parents=True)
    agent, n = name.split("-")[:2]
    (run / "row.json").write_text(json.dumps({"passed": passed, "issue": f"django__django-{n}", "agent": agent}))
    (run / "patch.diff").write_text(patch)
    (run / "transcript.json").write_text(json.dumps({"steps": [{"command": "cat client.py", "output": OLD}]}))


def test_lock_takes_the_strongest_pair_with_a_passing_run(round3):
    rows = [bug(1, PATCH, "2020-01-01") | {"problem_statement": "Use PGPASSWORD"}, *(bug(n, PATCH, f"202{n}-01-01") | {"problem_statement": "New"} for n in (3, 4, 5))]
    save_screen({3: 2, 4: 3})
    with pytest.raises(SystemExit, match="needs 5 more runs"):
        hand.fill(rows)
    save_screen({3: 2, 4: 3, 5: 5})
    assert [x["issue"] for x in hand.fill(rows)["memory"]] == ["django__django-1"]
    save_run(round3 / "runs", "haiku-1-off-1", passed=0)
    save_run(round3 / "runs", "haiku-1-off-2", PATCH.replace("def run", "def other").split("@@")[0])
    save_run(round3 / "runs", "sonnet-1-off-1")
    made, chunks = hand.lock(rows, round3 / "runs")
    assert [(t["issue"], t["run"], t["screen_fixes"]) for t in made["test"]] == [("django__django-4", "sonnet-1-off-1", 3)]
    assert [(c["id"], c["for"], c["issue"]) for c in chunks] == [("sonnet-1-for-4", "django__django-4", "django__django-1")]
    with pytest.raises(SystemExit, match="Only 0 pairs"):
        hand.lock(rows, round3 / "runs", ["sonnet-1-off-1"])


def test_test3_needs_a_memory_for_every_bug(round3):
    (round3 / "tasks.json").write_text(json.dumps({"test": [{"issue": "django__django-4", "older": "django__django-1"}]}))
    with pytest.raises(SystemExit, match="1 test bugs have no hand-picked memory"):
        plan.left("test3")
    plan.STAGES["test3"].memory.write_text(memory.dump([{"id": "haiku-1-for-4", "for": "django__django-4", "agent": "haiku", "issue": "django__django-1", "text": "T", "first": 1, "steps": []}]))
    assert len(plan.left("test3")) == 15
    chunk = run.chunk_for("test3", bug(4, PATCH, "2024-01-01") | {"problem_statement": "New"}, "hand")
    assert chunk["id"] == "haiku-1-for-4" and run.chunk_for("test3", bug(4, PATCH, "2024-01-01"), "off") is None
