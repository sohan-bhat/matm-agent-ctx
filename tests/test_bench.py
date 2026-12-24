import json
from pathlib import Path

import pytest

from bench import box, collect, data, memory, plan, run, table
from bench.config import AGENTS, CLAUDE_CODE

ROOT = Path(__file__).resolve().parent.parent
MODEL = AGENTS["haiku"]


def row(name, passed=1, steps=5):
    agent, issue, mem, n = plan.parse(name)
    return {"agent": agent, "issue": issue, "memory": mem, "try": n, "passed": passed, "steps": steps, "tokens": 100, "minutes": 1.0,
            "chunk": "", "input": 50, "cached": 40, "output": 10}


def put(folder, record, chunks=()):
    d = folder / plan.key(record)
    d.mkdir(parents=True)
    (d / "row.json").write_text(json.dumps(record))
    if chunks:
        (d / "chunks.jsonl").write_text(memory.dump(chunks))


def steps(n, word="query"):
    return [{"command": f"grep {word}{k}", "output": f"{word} line {k}"} for k in range(n)]


def events(result=None, tools=(run.TOOL,), model=MODEL):
    return [
        {"type": "system", "subtype": "init", "claude_code_version": CLAUDE_CODE, "tools": list(tools), "skills": [], "plugins": [], "model": model},
        {"type": "assistant", "message": {"model": model, "content": [{"type": "tool_use", "id": "a", "name": run.TOOL, "input": {"command": "ls"}}]}},
        {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "a", "content": [{"type": "text", "text": "django"}]}]}},
        {"type": "result", "subtype": "success", "is_error": False, "result": "done"} | (result or {}),
    ]


def test_tasks_split_by_date():
    t = data.tasks()
    assert len(t["memory"]) == len(t["test"]) == 10
    assert len({x["issue"] for x in t["memory"] + t["test"]}) == 20
    assert max(x["created"] for x in t["memory"]) < min(x["created"] for x in t["test"])


def test_run_lists():
    assert len(set(plan.fill())) == 20 and len(set(plan.test())) == 120
    assert not set(plan.fill()) & set(plan.test())
    with pytest.raises(SystemExit):
        plan.parse("haiku-13112-on-4")


def test_finished_runs_are_skipped(tmp_path, monkeypatch):
    csv, store = tmp_path / "bench.csv", tmp_path / "memory.jsonl"
    monkeypatch.setattr(memory.load, "__defaults__", (store,))
    put(tmp_path / "out", row(plan.fill()[0]), memory.split("haiku", data.issues("memory")[0], "text", steps(5)))
    collect.collect(tmp_path / "out", csv, store)
    assert plan.left("fill", csv) == plan.fill()[1:]
    with pytest.raises(SystemExit, match="19 more fill runs"):
        plan.left("test", csv)
    for name in plan.fill()[1:]:
        put(tmp_path / "out", row(name, passed=0))
    put(tmp_path / "out", row(plan.test()[0]))
    collect.collect(tmp_path / "out", csv, store)
    assert plan.left("fill", csv) == [] and plan.left("test", csv) == plan.test()[1:]


def test_first_result_stays(tmp_path):
    csv, store = tmp_path / "bench.csv", tmp_path / "memory.jsonl"
    name = plan.fill()[0]
    put(tmp_path / "one", row(name, passed=0))
    put(tmp_path / "two", row(name), memory.split("haiku", data.issues("memory")[0], "text", steps(5)))
    assert collect.collect(tmp_path / "one", csv, store) == (1, 1, 0)
    assert collect.collect(tmp_path / "two", csv, store) == (0, 1, 0)
    assert plan.rows(csv)[0]["passed"] == "0"


def test_chunks_hold_five_steps_with_agent_and_issue():
    chunks = memory.split("haiku", "django__django-10880", "text", steps(12))
    assert [len(c["steps"]) for c in chunks] == [5, 5, 2]
    assert {(c["agent"], c["issue"]) for c in chunks} == {("haiku", "django__django-10880")}


def test_memory_block_is_the_only_difference():
    chunks = memory.split("haiku", "django__django-10880", "Count with distinct fails", steps(5, "count"))
    chunks += memory.split("sonnet", "django__django-11179", "delete keeps the primary key", steps(5, "delete"))
    issue = {"problem_statement": "delete does not clear the primary key"}
    chunk = memory.search(issue["problem_statement"], chunks)
    assert chunk["issue"] == "django__django-11179"
    assert run.prompt_for(issue, chunk).replace(memory.section(chunk), "") == run.prompt_for(issue, None)


@pytest.mark.parametrize("name, passed, issue", [(plan.test()[0], 1, data.issues("test")[0]), (plan.fill()[0], 0, data.issues("memory")[0])])
def test_memory_takes_no_test_issue_or_failed_run(tmp_path, name, passed, issue):
    put(tmp_path / "out", row(name, passed), memory.split("haiku", issue, "text", steps(5)))
    with pytest.raises(SystemExit):
        collect.collect(tmp_path / "out", tmp_path / "bench.csv", tmp_path / "memory.jsonl")
    assert not (tmp_path / "memory.jsonl").exists()


def test_limits_and_crashes_are_errors():
    assert run.check(events(), "haiku")["result"] == "done"
    assert run.check(events({"subtype": "error_max_turns", "is_error": True}), "haiku")
    for bad in (events({"is_error": True, "result": "usage limit"}), events({"subtype": "error_during_execution", "is_error": True}),
                events()[:-1], events(tools=(run.TOOL, "WebSearch")), events(tools=()), events(model="other")):
        with pytest.raises(run.RunError):
            run.check(bad, "haiku")


def test_steps_come_from_the_events():
    assert run.steps_of(events()) == [{"command": "ls", "output": "django"}]


def test_secrets_are_never_saved(tmp_path, monkeypatch):
    monkeypatch.setattr(run, "private", lambda: ["the-token-value", "me@example.org"])
    for text in ("x the-token-value", "Me@Example.org", "sk-ant-" + "a" * 20, "ghp_" + "a" * 36):
        with pytest.raises(run.RunError):
            run.save(tmp_path / "out", {"fine.txt": "fine", "transcript.json": text})
    assert not (tmp_path / "out").exists()


def test_long_output_loses_the_middle():
    text = box.cut("a" * 50 + "b" * 50, 20)
    assert text.startswith("a" * 10 + "\n[80 characters cut]") and text.endswith("b" * 10)


def test_table_counts_test_issues_only():
    rows = [row("haiku-10880-off-1"), row("haiku-13112-off-1", steps=4), row("haiku-13112-off-2", passed=0, steps=8), row("haiku-13112-on-1", steps=3)]
    assert [(s["memory"], s["fixed"], s["runs"], s["steps"]) for s in table.summary(rows)] == [("off", 1, 2, 6), ("on", 1, 1, 3)]


def test_report_draws_few_and_many_runs(tmp_path):
    report = pytest.importorskip("bench.report", exc_type=ImportError)
    many = [row(name) for name in plan.fill() + plan.test()]
    for draw, rows in ((report.list_page, many[:3]), (report.grid_page, many)):
        draw(rows, tmp_path / "page.pdf")
        assert (tmp_path / "page.pdf").read_bytes().startswith(b"%PDF")
    assert report.used({"chunk": "haiku-10880-2"}) == "steps 6 to 10 of 10880"


def test_workflows_start_by_hand_only():
    for f in (ROOT / ".github" / "workflows").glob("*.yml"):
        on = f.read_text().split("\non:\n")[1].split("\n\n")[0]
        triggers = [x.strip(" :") for x in on.splitlines() if x.startswith("  ") and x[2] != " "]
        assert triggers == (["workflow_call"] if f.name == "bench.yml" else ["workflow_dispatch"])
