import numpy as np

from matmctx import matm
from matmctx.gen import world

W = world(0)
IDX = matm.Index(W.items, W.now)
CARD = {"id": "c", "project": "p", "kind": "card", "created": W.now,
        "origin": {"agent": "codex", "via": "tool"},
        "body": {"goal": "g1", "prompts": ["p1"], "changed": [{"path": "a.py", "what": "w"}], "decisions": [{"what": "d", "why": "y"}],
                 "commands": ["pytest -q"], "dead_ends": ["e"], "open": ["o"], "last": "l"}}
HANDOFF = {"id": "h", "project": "p", "kind": "handoff", "created": W.now, "origin": {"agent": "codex", "via": "hook"},
           "body": {"goal": "g", "next": "n", "done": "dn", "files": ["f.py"], "check": "c"}}


def test_doc_fields_map_key_and_value():
    f = matm.doc_fields(CARD)
    assert f["goal"] == "g1\np1" and f["state"] == "pytest -q\na.py" and f["context"] == "d y\ne\no\nl"
    h = matm.doc_fields(HANDOFF)
    assert h["goal"] == "g" and h["state"] == "f.py\nc" and h["context"] == "dn\nn"


def test_query_fields_with_and_without_state():
    t = W.tasks[0]
    q = matm.query_fields(t)
    assert q["goal"] == t["prompt"] and q["state"] == t["state"] and t["prompt"] in q["text"] and t["state"] in q["text"]
    assert matm.query_fields(t, state=False)["text"] == t["prompt"]


def test_bm25_scope_filters():
    t = next(x for x in W.tasks if x["query_type"] == "cross_project")
    same = matm.first_stage(IDX, t, "same_project")
    cross = matm.first_stage(IDX, t, "cross_project")
    assert all(IDX.items[d]["project"] == t["project"] for d, _ in same)
    assert all(IDX.items[d]["project"] != t["project"] for d, _ in cross)
    full = matm.first_stage(IDX, t)
    assert [s for _, s in full] == sorted((s for _, s in full), reverse=True) and len(full) == matm.DEPTH


def test_bm25_prefers_the_rare_term():
    items = [{**CARD, "id": "x", "body": {"goal": "EADDRINUSE on port"}}, {**CARD, "id": "y", "body": {"goal": "port list view"}},
             {**CARD, "id": "z", "body": {"goal": "list view sorting"}}]
    idx = matm.Index(items, W.now)
    assert idx.items[idx.bm25("EADDRINUSE port")[0][0]]["id"] == "x"


def test_features_shape_and_query_constants():
    t = W.tasks[0]
    c = matm.first_stage(IDX, t)
    x = matm.features(IDX, t, c)
    assert x.shape == (len(c), len(matm.FEATURES))
    col = {f: k for k, f in enumerate(matm.FEATURES)}
    for f in ("q_len", "q_progress", f"cons_{t['consumer']}"):
        assert np.all(x[:, col[f]] == x[0, col[f]])
    same = [float(IDX.items[d]["project"] == t["project"]) for d, _ in c]
    assert x[:, col["same_project"]].tolist() == same
    assert x[0, col["bm25_rank"]] == 1 and x[0, col["bm25_rel"]] == 1.0


def test_pairwise_ranker_learns_and_ignores_query_constants():
    rng = np.random.default_rng(0)
    groups = []
    for q in range(30):
        x = rng.normal(size=(10, 3))
        x[:, 2] = q
        y = (x[:, 0] > 0.5).astype(float)
        groups.append((x, y))
    r = matm.PairwiseRanker(epochs=300).fit(groups)
    assert r.w[0] > 0 and abs(r.w[2]) < 1e-12
    x, y = groups[0]
    s = r.score(x)
    assert s[y > 0].min() > np.median(s[y <= 0])


def test_rerank_permutes_the_first_stage():
    rk = matm.train(IDX, W.train[:40], epochs=50)
    t = W.tasks[1]
    assert sorted(matm.rerank(IDX, rk, t)) == sorted(matm.single(IDX, t))
