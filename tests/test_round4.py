import csv
import json
import random
import runpy
import sys

import pytest

from bench import data, draw, memory, plan, run, table


def bug(n, date, text="", patch=""):
    return {"repo": "django/django", "instance_id": f"django__django-{n}", "created_at": date, "problem_statement": text or f"Title {n}\n\nText {n}", "patch": patch}


def test_pool_holds_newer_bugs_that_never_ran():
    rows = [bug(1, "2020-01-01"), bug(2, "2020-02-01"), bug(9, "2021-01-01"), bug(3, "2021-02-01"), bug(4, "2021-03-01"), bug(5, "2021-04-01", "Title 2\n\nMore"),
            bug(6, "2021-05-01", "New\n\nTitle 1  Text 1"), bug(7, "2020-01-15"), bug(8, "2021-06-01"), bug(10, "2021-07-01") | {"repo": "other/other"}]
    dates = {r["instance_id"]: r["created_at"] for r in rows} | {"django__django-7": "2020-03-01", "django__django-8": "2020-02-01"}
    made = draw.pool(rows, dates, {"django__django-1", "django__django-2"}, {"django__django-4"})
    assert [plan.number(r["instance_id"]) for r in made] == ["3", "7", "9"]


def test_saved_order_is_the_pool_shuffled_with_seed_4():
    listed, dates = data.bugs("screen", 4), data.dates()
    ran = {r["issue"] for s in plan.STAGES.values() if s.round < 4 for r in plan.rows(s.csv)}
    last = max(dates[c["issue"]] for c in memory.load(plan.STAGES["test2"].memory))
    order = sorted((i for i, d in dates.items() if d > last and i not in ran), key=lambda i: int(plan.number(i)))
    assert len(order) == 369
    random.Random(4).shuffle(order)
    assert [x["issue"] for x in listed["screen"]] == order
    assert (listed["seed"], listed["first"], listed["keep"]) == (4, 306, 42)


@pytest.fixture
def round4(tmp_path, monkeypatch):
    monkeypatch.setitem(data.FOLDERS, 4, tmp_path)
    for name in ("screen4", "test4"):
        monkeypatch.setitem(plan.STAGES, name, plan.STAGES[name]._replace(csv=tmp_path / f"{name}.csv"))
    (tmp_path / "screen.json").write_text(json.dumps({"first": 4, "keep": 2, "screen": [{"issue": f"django__django-{n}"} for n in (8, 3, 9, 5, 7, 6, 4)]}))
    return tmp_path


def save(stage, rows):
    with open(plan.STAGES[stage].csv, "w", newline="") as f:
        w = csv.DictWriter(f, rows[0])
        w.writeheader()
        w.writerows(rows)


def tries(n, fixed, real=(1, 1)):
    return [{"agent": "haiku", "issue": f"django__django-{n}", "memory": "off", "try": k + 1, "passed": p, "steps": 5, "tokens": 100, "minutes": 1, "chunk": "", "real_fix": r}
            for k, (p, r) in enumerate(zip(fixed, real))]


def test_kept_bugs_are_fixed_once_in_two_tries(round4):
    rows = tries(4, (1, 0)) + tries(7, (0, 1)) + tries(9, (1, 1)) + tries(5, (0, 0)) + tries(3, (1, 0), (1, 0)) + tries(6, (1,)) + tries(8, (0, 1))
    assert draw.kept(rows) == ["django__django-8", "django__django-7"]
    assert draw.kept(rows[2:]) == ["django__django-8", "django__django-7"]
    assert draw.kept(rows[:2]) == ["django__django-4"]


def test_bug_with_one_older_bug_is_never_kept(round4):
    (round4 / "screen.json").write_text(json.dumps({"first": 2, "keep": 1, "screen": [{"issue": f"django__django-{n}"} for n in (8630, 7)]}))
    assert draw.kept(tries(8630, (1, 0)) + tries(7, (0, 1))) == ["django__django-7"]
    older = {x["issue"]: x["created"] for x in data.bugs("memory", 2)["memory"]}
    assert [i for i in {c["issue"] for c in memory.load(plan.STAGES["test2"].memory)} if older[i] < "2017-06-11"] == ["django__django-7530"]


def test_screening_goes_down_the_list_only_when_short(round4):
    first = [f"haiku-{n}-off-{k}" for k in (1, 2) for n in (8, 3, 9, 5)]
    assert plan.left("screen4") == first and len(plan.runs("screen4")) == 14
    short = tries(8, (1, 0)) + tries(3, (1, 1)) + tries(9, (0, 0)) + tries(5, (0, 0))
    save("screen4", short[:-1])
    assert plan.left("screen4") == ["haiku-5-off-2"]
    save("screen4", short)
    assert plan.left("screen4") == [f"haiku-{n}-off-{k}" for k in (1, 2) for n in (7, 6, 4)]
    save("screen4", short[:-2] + tries(5, (0, 1)))
    assert plan.left("screen4") == []
    save("screen4", short + tries(7, (1,)) + tries(6, (1, 0)))
    assert plan.left("screen4") == ["haiku-7-off-2"]
    save("screen4", short + [r for n in (7, 6, 4) for r in tries(n, (0, 0))])
    assert plan.left("screen4") == [] and draw.kept(plan.rows(plan.STAGES["screen4"].csv)) == ["django__django-8"]


def chunk(agent, n, k, word):
    return {"id": f"{agent}-{n}-{k}", "agent": agent, "issue": f"django__django-{n}", "text": f"Title {n}", "first": 5 * k - 4, "steps": [{"command": f"grep {word}", "output": ""}]}


def test_lock_saves_one_word_and_one_random_chunk(round4, monkeypatch):
    monkeypatch.setattr(draw, "MORE", ["django__django-2"])
    more = [r | {"issue": "django__django-2"} for r in tries(2, (1, 1, 0, 1, 1), (1,) * 5)]
    monkeypatch.setitem(plan.STAGES, "screen3", plan.STAGES["screen3"]._replace(csv=round4 / "screen3.csv"))
    save("screen3", more)
    memories = [bug(n, f"2019-01-{n}") for n in range(10, 30)]
    rows = memories + [bug(2, "2019-01-20T12", "Slow forms\n\nforms"), bug(8, "2021-01-01", "Slow media\n\nmedia", "+    answer = media_of(newer)"), bug(5, "2020-01-01", "Slow forms\n\nforms")]
    dates = {r["instance_id"]: r["created_at"] for r in rows}
    chunks = [chunk(a, n, k, {(12, 1): "forms", (28, 2): "forms", (15, 1): "media"}.get((n, k), "query")) for n in range(10, 30) for a in ("haiku", "sonnet") for k in (1, 2)]
    leak = chunk("haiku", 29, 3, "media media media") | {"steps": [{"command": "media answer = media_of(newer)", "output": ""}]}
    save("screen4", tries(8, (1, 0)) + tries(3, (1, 1)) + tries(9, (0, 0)) + tries(5, (0,)))
    with pytest.raises(SystemExit, match="needs 1 more runs"):
        draw.lock(rows, dates, chunks)
    save("screen4", tries(8, (1, 0)) + tries(3, (1, 1)) + tries(9, (0, 0)) + tries(5, (0, 1)))
    made = draw.lock(rows, dates, chunks + [leak])["test"]
    assert [(t["issue"], t["screen_fixes"], t["word"]) for t in made] == [("django__django-2", "4 of 5", "haiku-12-1"), ("django__django-5", "1 of 2", "haiku-12-1"), ("django__django-8", "1 of 2", "haiku-15-1")]
    assert draw.lock(rows, dates, chunks + [leak])["test"] == made


def test_random_chunk_never_comes_from_the_word_bug(round4, monkeypatch):
    monkeypatch.setattr(draw, "MORE", [])
    screened = [f"django__django-{n}" for n in range(100, 300)]
    monkeypatch.setattr(draw, "fixes", lambda stage, issues: dict.fromkeys(screened, "1 of 2") if stage == "screen4" else {})
    monkeypatch.setattr(plan, "left", lambda stage: [])
    memories = [bug(n, f"2019-01-{n}") for n in range(10, 14)]
    rows = memories + [bug(n, f"2020-01-01T{n}", "Slow forms\n\nforms") for n in range(100, 300)]
    chunks = [chunk(a, n, k, "forms forms" if (a, n, k) == ("haiku", 12, 1) else "query") for n in range(10, 14) for a in ("haiku", "sonnet") for k in (1, 2)]
    made = draw.lock(rows, {r["instance_id"]: r["created_at"] for r in rows}, chunks)["test"]
    assert {t["word"] for t in made} == {"haiku-12-1"}
    assert {t["random"] for t in made} == {c["id"] for c in chunks if c["issue"] != "django__django-12"}


def test_every_try_uses_the_locked_chunk(round4, monkeypatch):
    (round4 / "tasks.json").write_text(json.dumps({"test": [{"issue": "django__django-8", "word": "haiku-12143-1", "random": "sonnet-12193-1"}, {"issue": "django__django-5", "word": "haiku-12143-1", "random": "haiku-1-1"}]}))
    monkeypatch.setattr(memory, "search", None)
    row = bug(8, "2021-01-01")
    assert plan.runs("test4")[:3] == ["haiku-8-off-1", "haiku-8-word-1", "haiku-8-random-1"] and len(plan.runs("test4")) == 60
    assert run.chunk_for("test4", row, "off") is None
    assert [run.chunk_for("test4", row, m)["id"] for m in ("word", "random")] == ["haiku-12143-1", "sonnet-12193-1"]
    for m in ("word", "random"):
        section = memory.section(run.chunk_for("test4", row, m))
        assert section and run.prompt_for(row, run.chunk_for("test4", row, m)).replace(section, "") == run.prompt_for(row, None)
    with pytest.raises(run.RunError, match="has no memory for django__django-5"):
        run.chunk_for("test4", bug(5, "2021-01-01"), "random")


def ten(n, off, word, other):
    return [{"agent": "haiku", "issue": f"django__django-{n}", "memory": m, "try": k, "passed": int(k <= fixed), "steps": steps, "tokens": 1000 * steps, "minutes": 1, "chunk": ""}
            for m, fixed, steps in (("off", off, 4), ("word", word, 6), ("random", other, 7)) for k in range(1, 11)]


def test_table_shows_only_the_count_until_every_run_is_done(round4):
    (round4 / "tasks.json").write_text(json.dumps({"test": [{"issue": f"django__django-{n}"} for n in (8, 5, 3)]}))
    rows = ten(8, 1, 5, 2) + ten(5, 2, 4, 3) + ten(3, 3, 9, 4)
    assert table.markdown("test4") == "0 of 90 runs finished"
    save("test4", rows[:-1])
    assert table.markdown("test4") == "89 of 90 runs finished"
    save("test4", rows)
    text = table.markdown("test4")
    assert "| haiku | no memory | 6 of 30 | 4.0 | 4,000 | 1.0 |" in text and "| haiku | random memory | 9 of 30 | 7.0 | 7,000 | 1.0 |" in text
    lines = [x for x in text.split("\n") if " minus " in x and "| fixed |" in x]
    assert [x.split(" | ")[1:4] for x in lines] == [["word-match memory minus no memory", "fixed", "+40.0 points"], ["word-match memory minus random memory", "fixed", "+30.0 points"],
                                                    ["random memory minus no memory", "fixed", "+10.0 points"]]
    assert lines[2].endswith("| +10.0 points to +10.0 points |") and lines[0].endswith("| -9.7 points to +89.7 points |")


def test_screening_table_counts_kept_bugs(round4):
    save("screen4", tries(8, (1, 0)) + tries(3, (1, 1)))
    text = table.markdown("screen4").split("\n")
    assert text[0] == "4 runs finished, 1 of 2 bugs kept"
    assert text[-2:] == ["| 8 | 1 of 2 | 5.0 | 100 | 2 of 2 | yes |", "| 3 | 2 of 2 | 5.0 | 100 | 2 of 2 | no |"]


def test_round4_workflow_starts_by_hand_and_lists_both_stages():
    text = (data.HERE.parent / ".github" / "workflows" / "round4.yml").read_text()
    assert text.split("\non:\n")[1].startswith("  workflow_dispatch:\n") and "pull_request" not in text and "schedule" not in text
    options = text.split("options:\n")[1].split("      match:")[0].split()
    assert [x for x in options if x != "-"] == [name for name, s in plan.STAGES.items() if s.round == 4]


def test_page_shows_the_three_differences(round4, monkeypatch):
    report = pytest.importorskip("bench.report", exc_type=ImportError)
    (round4 / "tasks.json").write_text(json.dumps({"test": [{"issue": f"django__django-{n}"} for n in (8, 5, 3)]}))
    older = {"off": "", "word": "haiku-12-1", "random": "sonnet-34-2"}
    rows = [r | {"chunk": older[r["memory"]]} for r in ten(8, 1, 5, 2) + ten(5, 2, 4, 3) + ten(3, 3, 9, 4)]
    drawn = []
    monkeypatch.setattr(report.Page, "text", lambda page, x, y, s, *a, **k: drawn.append((round(y, 3), x, s)))
    report.round4_page(rows, round4 / "page.pdf")
    assert (round4 / "page.pdf").read_bytes().startswith(b"%PDF")
    lines = {}
    for y, x, s in sorted(drawn):
        lines.setdefault(y, []).append(s)
    assert list(lines.values())[-3:] == [["word-match memory minus no memory", "+40.0 points", "-9.7 to +89.7"], ["word-match memory minus random memory", "+30.0 points", "-19.7 to +79.7"],
                                         ["random memory minus no memory", "+10.0 points", "+10.0 to +10.0"]]
    assert ["Fixed", "6 of 30", "18 of 30", "9 of 30"] in lines.values() and ["Tokens per run", "4,000", "6,000", "7,000"] in lines.values()
    x = {s: x for _, x, s in drawn}
    assert x["no memory"] < x["12"] < x["word-match memory"] < x["34"] < x["random memory"]


def test_no_page_before_every_run_is_done(round4, monkeypatch):
    pytest.importorskip("matplotlib")
    (round4 / "tasks.json").write_text(json.dumps({"test": [{"issue": "django__django-8"}]}))
    save("test4", ten(8, 1, 5, 2)[:-1])
    monkeypatch.setattr(sys, "argv", ["report", "test4"])
    monkeypatch.delitem(sys.modules, "bench.report", raising=False)
    with pytest.raises(SystemExit, match="1 test4 runs are left"):
        runpy.run_module("bench.report", run_name="__main__")
    assert not list(round4.glob("*.pdf"))


def test_lock_matches_the_screening():
    lock, dates = data.bugs("test", 4)["test"], data.dates()
    kept = draw.kept(plan.rows(plan.STAGES["screen4"].csv))
    assert plan.left("screen4") == [] and len(kept) == 32
    assert {t["issue"] for t in lock} == {*kept, *draw.MORE} and len(plan.runs("test4")) == 30 * len(lock) == 1290
    issue = {c["id"]: c["issue"] for c in memory.load(plan.STAGES["test2"].memory)}
    created = {x["issue"]: x["created"] for x in data.bugs("memory", 2)["memory"]}
    for t in lock:
        older = {issue[t["word"]], issue[t["random"]]}
        assert len(older) == 2 and all(created[i] <= t["created"] and dates[i] <= dates[t["issue"]] for i in older)
