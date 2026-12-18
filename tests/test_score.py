import math

from matmctx import score as sc


def test_hit_recall_mrr_ndcg():
    ranked = ["a", "b", "c", "d"]
    right = ["c", "x"]
    assert sc.hit_at(ranked, right, 2) == 0.0 and sc.hit_at(ranked, right, 3) == 1.0
    assert sc.recall_at(ranked, right, 4) == 0.5
    assert sc.mrr_at(ranked, right, 10) == 1 / 3 and sc.mrr_at(ranked, right, 2) == 0.0
    assert math.isclose(sc.ndcg_at(ranked, right, 10), (1 / math.log2(4)) / (1 + 1 / math.log2(3)))
    assert sc.ndcg_at(["c", "x"], right, 10) == 1.0
    assert math.isnan(sc.recall_at(ranked, [], 3))


def test_first_rank_and_noise():
    assert sc.first_rank(["a", "b"], ["b"]) == 2 and sc.first_rank(["a"], ["z"]) == 0
    assert sc.noise_at1(["a"], ["b"]) == 1.0 and sc.noise_at1(["b"], ["b"]) == 0.0 and sc.noise_at1([], ["b"]) == 0.0


def test_rpp_follows_appendix_b():
    assert sc.preference((True, 5), (False, 0)) == 1
    assert sc.preference((False, 0), (True, 9)) == -1
    assert sc.preference((True, 2), (True, 4)) == 1
    assert sc.preference((True, 4), (True, 4)) == 0
    assert sc.preference((False, 1), (False, 9)) == 0
    a = [(True, 1), (False, 0), (True, 3)]
    b = [(True, 2), (True, 1), (True, 3)]
    assert sc.rpp(a, b) == 0.0 and sc.rpp(a, b) == -sc.rpp(b, a)
    m = sc.mean_rpp({"x": a, "y": b, "z": [(False, 0)] * 3})
    assert math.isclose(sum(m.values()), 0.0, abs_tol=1e-12)


def test_effective_producers():
    assert math.isclose(sc.effective({"a": 5, "b": 5, "c": 5, "d": 5}), 4.0)
    assert sc.effective({"a": 7}) == 1.0 and sc.effective({}) == 0.0


def test_bootstrap_is_seeded_and_brackets_the_mean():
    a = [1.0, 0.0, 1.0, 1.0, 0.0, 1.0]
    b = [0.0, 0.0, 1.0, 0.0, 0.0, 1.0]
    d1 = sc.bootstrap_diff(a, b, n=200, seed=3)
    assert d1 == sc.bootstrap_diff(a, b, n=200, seed=3)
    assert math.isclose(d1[0], 1 / 3) and d1[1] <= d1[0] <= d1[2]
