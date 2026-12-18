from matmctx.gen import world
from matmctx.run import METHODS, NATIVE, Runner, fold

W = world(2)
R = Runner(W)


def test_cross_topic_ranker_never_saw_the_topic():
    for t in W.tasks:
        if t["query_type"] == "no_memory":
            continue
        R.xranker(t["topic"])
        assert t["topic"] not in R.xtopics[fold(t["topic"])]
    assert R.xtopics[0] and R.xtopics[1] and not (R.xtopics[0] & R.xtopics[1])


def test_every_method_returns_known_ids():
    t, lists = R.lists(W.tasks[0], METHODS)
    assert set(lists) == {(m, NATIVE[m]) for m in METHODS}
    for ranked, chars in lists.values():
        assert set(ranked) <= R.ids and chars >= 0


def test_subset_restricts_right_memories():
    keep = W.items[::2]
    sub = Runner(W, keep, ranker=R.ranker)
    t = next(x for x in W.tasks if x["right"])
    rt, _ = sub.lists(t, ["matm_single"])
    assert set(rt["right"]) <= {i["id"] for i in keep}
