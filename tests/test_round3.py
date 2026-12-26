import json

import pytest

from bench import data, hand, memory, pair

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
