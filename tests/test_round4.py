import random

from bench import data, draw, memory, plan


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
