import json
from pathlib import Path

import pytest

from bench import box, collect, data, memory, pick, plan, run, table
from bench.config import AGENTS, CLAUDE_CODE

ROOT = Path(__file__).resolve().parent.parent
MODEL = AGENTS["haiku"]
FILL, TEST, SCREEN = plan.runs("fill"), plan.runs("test"), plan.runs("screen2")


@pytest.fixture
def stages(tmp_path, monkeypatch):
    for name, s in plan.STAGES.items():
        monkeypatch.setitem(plan.STAGES, name, s._replace(csv=tmp_path / s.csv.name, memory=s.memory and tmp_path / f"round{s.round}.jsonl"))
    return plan.STAGES


@pytest.fixture
def round2(tmp_path, monkeypatch, stages):
    folder = tmp_path / "round2"
    folder.mkdir()
    (folder / "screen.json").write_text((data.FOLDERS[2] / "screen.json").read_text())
    monkeypatch.setitem(data.FOLDERS, 2, folder)
    return folder


def row(name, passed=1, steps=5, **more):
    agent, num, mem, n = name.split("-")
    return {"agent": agent, "issue": f"django__django-{num}", "memory": mem, "try": int(n), "passed": passed, "steps": steps, "tokens": 100, "minutes": 1.0,
            "chunk": "", "input": 50, "cached": 40, "output": 10} | more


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
    t = data.bugs("test")
    assert len(t["memory"]) == len(t["test"]) == 10
    assert len({x["issue"] for x in t["memory"] + t["test"]}) == 20
    assert max(x["created"] for x in t["memory"]) < min(x["created"] for x in t["test"])


def test_run_lists():
    assert len(set(FILL)) == 20 and len(set(TEST)) == 120 and len(set(SCREEN)) == 160
    assert not set(FILL) & set(TEST)
    assert all(r.startswith("haiku-") and "-off-" in r for r in SCREEN)
    with pytest.raises(SystemExit):
        plan.parse("test", "haiku-13112-on-4")


def test_finished_runs_are_skipped(tmp_path, stages):
    put(tmp_path / "one", row(FILL[0]), memory.split("haiku", data.issues("memory")[0], "text", steps(5)))
    collect.collect("fill", tmp_path / "one")
    assert plan.start("fill") == FILL[1:] and plan.start("fill", "sonnet-10880") == ["sonnet-10880-off-1"]
    with pytest.raises(SystemExit, match="19 more fill runs"):
        plan.left("test")
    for name in FILL[1:]:
        put(tmp_path / "two", row(name, passed=0))
    collect.collect("fill", tmp_path / "two")
    put(tmp_path / "three", row(TEST[0]))
    collect.collect("test", tmp_path / "three")
    assert plan.left("fill") == [] and plan.left("test") == TEST[1:]


def test_first_result_stays(tmp_path, stages):
    put(tmp_path / "one", row(FILL[0], passed=0))
    put(tmp_path / "two", row(FILL[0]), memory.split("haiku", data.issues("memory")[0], "text", steps(5)))
    assert collect.collect("fill", tmp_path / "one") == (1, 1, 0)
    assert collect.collect("fill", tmp_path / "two") == (0, 1, 0)
    assert plan.rows(stages["fill"].csv)[0]["passed"] == "0"


def test_screen_list_holds_the_hardest_bugs():
    d = data.bugs("screen", 2)
    fixes = [x["public_fixes"] for x in d["screen"]]
    assert len({x["issue"] for x in d["screen"]}) == 40 and fixes == sorted(fixes) and fixes[0] > 0
    assert all(x["label"] != pick.EASY and x["created"] >= pick.START for x in d["screen"])


def test_lock_keeps_bugs_fixed_sometimes(round2):
    bugs = data.issues("screen", 2)[:5]
    fixed = dict(zip(bugs, (0, 4, 2, 1, 3)))
    results = [row(f"haiku-{plan.number(i)}-off-{n}", passed=int(n <= fixed[i]), real_fix=int((i, n) != (bugs[3], 4))) for i in bugs for n in range(1, 5)]
    assert pick.kept(results) == {bugs[2]: 2, bugs[4]: 3}
    issue = lambda i, date: {"repo": "django/django", "instance_id": i, "created_at": date, "problem_statement": f"Title of {i}\n\nText"}
    dates = {bugs[2]: "2021-05-01T00:00:00Z", bugs[4]: "2020-06-01T00:00:00Z", bugs[0]: "2020-02-01T00:00:00Z", bugs[1]: "2022-01-01T00:00:00Z"}
    made = pick.lock([issue(i, d) for i, d in dates.items()] + [issue("django__django-1", "2019-01-01T00:00:00Z")], results)
    assert [x["issue"] for x in made["test"]] == [bugs[4], bugs[2]]
    assert [x["issue"] for x in made["memory"]] == ["django__django-1", bugs[0]]


def test_round2_list_matches_the_screening():
    d = data.bugs("test", 2)
    assert {x["issue"]: x["screen_fixes"] for x in d["test"]} == pick.kept(plan.rows(plan.STAGES["screen2"].csv))
    assert not {x["issue"] for x in d["memory"]} & {x["issue"] for x in d["test"]}
    assert max(x["created"] for x in d["memory"]) <= min(x["created"] for x in d["test"])
    assert len(plan.runs("fill2")) == 2 * len(d["memory"]) and len(plan.runs("test2")) == 20 * len(d["test"])


def test_screening_saves_the_real_fix_and_no_memory(tmp_path, stages):
    put(tmp_path / "one", row(SCREEN[0], real_fix=1))
    collect.collect("screen2", tmp_path / "one")
    assert plan.rows(stages["screen2"].csv)[0]["real_fix"] == "1" and plan.left("screen2") == SCREEN[1:]
    put(tmp_path / "two", row(SCREEN[1], real_fix=1), memory.split("haiku", data.issues("screen", 2)[1], "text", steps(5)))
    with pytest.raises(SystemExit):
        collect.collect("screen2", tmp_path / "two")


def test_round2_starts_hold_256_runs(round2):
    with pytest.raises(SystemExit, match="does not exist"):
        plan.start("test2")
    entry = lambda n: {"issue": f"django__django-{n}", "created": "2020-01-01", "title": ""}
    (round2 / "tasks.json").write_text(json.dumps({"memory": [entry(1)], "test": [entry(n) for n in range(100, 115)]}))
    plan.STAGES["fill2"].memory.write_text(memory.dump(memory.split("haiku", "django__django-1", "text", steps(5))))
    assert plan.runs("fill2") == ["haiku-1-off-1", "sonnet-1-off-1"] and len(plan.runs("test2")) == 300
    for name in plan.runs("fill2"):
        put(round2 / "out", row(name, passed=0))
    collect.collect("fill2", round2 / "out")
    assert plan.start("test2") == plan.runs("test2")[:256]


def test_gap_is_the_average_over_bugs(round2):
    (round2 / "tasks.json").write_text(json.dumps({"memory": [], "test": [{"issue": f"django__django-{n}"} for n in (1, 2, 3)]}))
    fixes = {1: (0, 1), 2: (1, 3), 3: (2, 5)}
    rows = [row(f"haiku-{i}-{m}-{n}", passed=int(n <= fixes[i][k])) for i in fixes for k, m in enumerate(("off", "on")) for n in range(1, 6)]
    gap = next(g for g in table.gaps(rows) if g["column"] == "passed")
    assert gap["bugs"] == 3 and gap["gap"] == pytest.approx(0.4)
    assert gap["high"] - gap["gap"] == pytest.approx(4.3027 * 0.2 / 3 ** 0.5, abs=1e-3)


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


@pytest.mark.parametrize("stage, name, passed, issue", [("test", TEST[0], 1, data.issues("test")[0]), ("fill", FILL[0], 1, data.issues("test")[0]),
                                                        ("fill", FILL[0], 0, data.issues("memory")[0])])
def test_memory_takes_no_test_issue_or_failed_run(tmp_path, stages, stage, name, passed, issue):
    put(tmp_path / "out", row(name, passed), memory.split("haiku", issue, "text", steps(5)))
    with pytest.raises(SystemExit):
        collect.collect(stage, tmp_path / "out")
    assert not stages[stage].memory.exists()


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


def test_report_draws_every_page(tmp_path, round2):
    report = pytest.importorskip("bench.report", exc_type=ImportError)
    (round2 / "tasks.json").write_text(json.dumps({"memory": [{"issue": "django__django-1"}], "test": [{"issue": f"django__django-{n}"} for n in (2, 3)]}))
    rows = lambda *names: [row(r, passed=k % 2, real_fix=1) for name in names for k, r in enumerate(plan.runs(name))]
    pages = [(report.grid_page, rows("fill", "test"), 1), (report.grid_page, rows("fill2", "test2"), 2), (report.screen_page, rows("screen2"))]
    for draw, data_rows, *round in pages:
        draw(data_rows, tmp_path / "page.pdf", *round)
        assert (tmp_path / "page.pdf").read_bytes().startswith(b"%PDF")


def test_workflows_start_by_hand_only():
    for f in (ROOT / ".github" / "workflows").glob("*.yml"):
        on = f.read_text().split("\non:\n")[1].split("\n\n")[0]
        triggers = [x.strip(" :") for x in on.splitlines() if x.startswith("  ") and x[2] != " "]
        assert triggers == (["workflow_call"] if f.name == "bench.yml" else ["workflow_dispatch"])
    options = (ROOT / ".github" / "workflows" / "round2.yml").read_text().split("options:\n")[1].split("      match:")[0].split()
    assert [x for x in options if x != "-"] == [name for name, s in plan.STAGES.items() if s.round == 2]
