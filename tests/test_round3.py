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
    assert [(a["instance_id"], b["instance_id"], c) for a, b, c in pair.pairs(rows)] == [("django__django-3", "django__django-1", ["client.py Client.run"])]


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


def test_status_drops_later_code_and_one_issue_text():
    old, new = (bug(n, "", f"202{n}-01-01") | {"problem_statement": f"Title {n}\n\nText"} for n in (1, 2))
    dates = {"django__django-1": "2021-01-01", "django__django-2": "2022-01-01"}
    assert pair.status(new, old, dates) == "stays"
    assert pair.status(new, old | {"problem_statement": "Title 2"}, dates) == "same issue text"
    whole = {"problem_statement": "Title 2\n" + old["problem_statement"].replace("\n", "  ")}
    assert pair.status(new | whole, old, dates) == "same issue text"
    assert pair.status(new, old, dates | {"django__django-1": "2023-01-01"}) == "older bug has later code"


def test_answer_holds_lines_that_only_the_newer_fix_has():
    old = bug(1, PATCH, "2020-01-01")
    fix = '+    env["PGPASSWORD"] = password\n+    # a comment that is long enough\n+    parser.add_argument(\n+    env["PGSSLMODE"] = str(mode)\n+    x = 1'
    assert pair.answer(bug(2, fix, "2021-01-01"), old) == {"env['PGSSLMODE'] = str(mode)"}


def test_word_memory_is_older_and_holds_no_answer():
    rows = [bug(n, "+        env['PGSSLMODE'] = str(mode)" if n == 4 else "", f"202{n}-01-01") for n in (1, 2, 3, 4, 5)]
    chunks = [{"id": str(n), "issue": f"django__django-{n}", "text": "T", "first": 1, "steps": []} for n in (1, 2, 3, 4, 5)]
    chunks.append(chunks[0] | {"id": "6", "steps": [{"command": 'env["PGSSLMODE"] =  str(mode)', "output": ""}]})
    dates = {f"django__django-{n}": f"202{n}-01-01" for n in (1, 2, 4, 5)} | {"django__django-3": "2029-01-01"}
    assert [c["id"] for c in memory.usable(chunks, rows[3], rows, dates, ["django__django-2"])] == ["1"]
    assert memory.usable(chunks, rows[3], rows, dates, ["django__django-2"], ["haiku-1-off-1", "1"]) == []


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
    run = folder / name / name
    run.mkdir(parents=True)
    agent, n = name.split("-")[:2]
    (run / "row.json").write_text(json.dumps({"passed": passed, "issue": f"django__django-{n}", "agent": agent}))
    (run / "patch.diff").write_text(patch)
    (run / "transcript.json").write_text(json.dumps({"steps": [{"command": "cat client.py", "output": OLD}]}))


def test_lock_takes_the_strongest_pair_with_a_passing_run(round3):
    fix = PATCH.replace("env['PGPASSWORD'] = password", "env['PGPASSWORD'] = str(password)")
    rows = [bug(1, PATCH, "2020-01-01") | {"problem_statement": "Use PGPASSWORD"}, *(bug(n, fix, f"202{n}-01-01") | {"problem_statement": "New"} for n in (3, 4, 5))]
    save_screen({3: 2, 4: 3})
    with pytest.raises(SystemExit, match="needs 5 more runs"):
        hand.fill(rows)
    save_screen({3: 2, 4: 3, 5: 5})
    assert [x["issue"] for x in hand.fill(rows)["memory"]] == ["django__django-1"]
    save_run(round3 / "runs", "haiku-1-off-1", passed=0)
    save_run(round3 / "runs", "haiku-1-off-2", PATCH.replace("def run", "def other").split("@@")[0])
    save_run(round3 / "runs", "haiku-1-off-3", fix)
    save_run(round3 / "runs", "sonnet-1-off-1")
    made, chunks = hand.lock(rows, round3 / "runs")
    assert [(t["issue"], t["run"], t["screen_fixes"]) for t in made["test"]] == [("django__django-4", "sonnet-1-off-1", 3)]
    assert [(c["id"], c["for"], c["issue"]) for c in chunks] == [("sonnet-1-for-4", "django__django-4", "django__django-1")]
    with pytest.raises(SystemExit, match="Only 0 pairs have a memory. Start more fill3 runs for 1\\."):
        hand.lock(rows, round3 / "runs", ["sonnet-1-off-1"])


def test_start_takes_more_than_one_text(round3):
    save_screen({3: 0, 4: 0})
    assert plan.start("screen3", "off-1 django") == ["haiku-5-off-1"]
    assert plan.start("screen3", "5-off-2 5-off-4") == ["haiku-5-off-2", "haiku-5-off-4"]
    assert len(plan.start("screen3")) == 5


def test_every_stage_saves_a_run(round3, tmp_path, monkeypatch):
    row = bug(4, PATCH, "2024-01-01") | {"problem_statement": "New", "image": "image"}
    result = {"type": "result", "subtype": "success", "is_error": False, "duration_ms": 60000, "result": "Done",
              "modelUsage": {run.AGENTS["haiku"]: {"inputTokens": 1, "cacheCreationInputTokens": 2, "cacheReadInputTokens": 3, "outputTokens": 4}}}
    (round3 / "fill.json").write_text(json.dumps({"memory": [{"issue": "django__django-4"}]}))
    (round3 / "tasks.json").write_text(json.dumps({"skipped": [], "test": [{"issue": "django__django-4", "older": "django__django-1"}]}))
    monkeypatch.setattr(data, "instance", lambda issue, round: row)
    monkeypatch.setattr(run, "start", lambda image, name: "base")
    monkeypatch.setattr(run, "docker", lambda *a, **k: "image@sha256")
    monkeypatch.setattr(run, "patch_of", lambda name, base: PATCH)
    monkeypatch.setattr(run, "claude", lambda *a: [result])
    monkeypatch.setattr(run, "check", lambda events, agent: result)
    monkeypatch.setattr(run, "grade", lambda row, patch, tmp, name: (True, "OK"))
    for stage in ("screen3", "fill3", "test3"):
        record = run.run(stage, "haiku-4-off-1", tmp_path / stage)
        assert record["passed"] == 1 and record["memory"] == "off" and record["tokens"] == 10
        assert ("real_fix" in record) == (stage == "screen3")
        assert sorted(f.name for f in (tmp_path / stage / "haiku-4-off-1").iterdir()) == ["patch.diff", "prompt.txt", "row.json", "tests.txt", "transcript.json"]


def test_word_memory_leaves_out_skipped_chunks(round3, monkeypatch):
    rows = [bug(n, PATCH, f"202{n}-01-01") | {"problem_statement": "Use PGPASSWORD"} for n in (1, 2, 4)]
    chunks = [{"id": f"haiku-{n}-1", "agent": "haiku", "issue": f"django__django-{n}", "text": "Use PGPASSWORD", "first": 1, "steps": []} for n in (1, 2)]
    (round3 / "round2.jsonl").write_text(memory.dump(chunks))
    (round3 / "tasks.json").write_text(json.dumps({"skipped": ["haiku-1-1"], "test": [{"issue": "django__django-4", "older": "django__django-1"}]}))
    monkeypatch.setitem(plan.STAGES, "test2", plan.STAGES["test2"]._replace(memory=round3 / "round2.jsonl"))
    monkeypatch.setattr(data, "rows", lambda round=1: rows)
    monkeypatch.setattr(data, "dates", lambda: {f"django__django-{n}": f"202{n}-01-01" for n in (1, 2, 4)})
    issues = data.issues
    monkeypatch.setattr(data, "issues", lambda part, round=1: ["django__django-1", "django__django-2"] if round == 2 else issues(part, round))
    assert run.chunk_for("test3", rows[2], "word")["id"] == "haiku-2-1"


def test_test3_needs_a_memory_for_every_bug(round3):
    (round3 / "tasks.json").write_text(json.dumps({"test": [{"issue": "django__django-4", "older": "django__django-1"}]}))
    with pytest.raises(SystemExit, match="1 test bugs have no hand-picked memory"):
        plan.left("test3")
    plan.STAGES["test3"].memory.write_text(memory.dump([{"id": "haiku-1-for-4", "for": "django__django-4", "agent": "haiku", "issue": "django__django-1", "text": "T", "first": 1, "steps": []}]))
    assert len(plan.left("test3")) == 15
    chunk = run.chunk_for("test3", bug(4, PATCH, "2024-01-01") | {"problem_statement": "New"}, "hand")
    assert chunk["id"] == "haiku-1-for-4" and run.chunk_for("test3", bug(4, PATCH, "2024-01-01"), "off") is None


def test_page_names_the_older_bug_of_each_memory(round3, tmp_path, monkeypatch):
    report = pytest.importorskip("bench.report", exc_type=ImportError)
    (round3 / "tasks.json").write_text(json.dumps({"test": [{"issue": f"django__django-{n}"} for n in (4, 5)]}))
    chunks = {"off": "", "word": "haiku-12-1", "hand": "sonnet-34-for-4"}
    rows = [{"agent": "haiku", "issue": f"django__django-{n}", "memory": m, "try": k, "passed": k % 2, "steps": 3, "tokens": 9, "minutes": 1, "chunk": c}
            for n in (4, 5) for m, c in chunks.items() for k in range(1, 6)]
    drawn = []
    monkeypatch.setattr(report.Page, "text", lambda page, x, y, s, *a, **k: drawn.append((x, s)))
    report.grid_page(rows, tmp_path / "page.pdf", 3)
    x = {s: x for x, s in drawn}
    assert x["no memory"] < x["12"] < x["word-match memory"] < x["34"] < x["hand-picked memory"]
    assert [s for _, s in drawn].count("older bug") == 2
