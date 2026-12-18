import math
import os

for _v in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "VECLIB_MAXIMUM_THREADS"):
    os.environ.setdefault(_v, "2")

import numpy as np

from . import agentctx as ac
from .content import AGENTS

K1, B = ac.K1, ac.B
DEPTH = 20
FIELDS = ("text", "goal", "state", "context")
AGENT_IDS = list(AGENTS)


def _join(xs):
    return "\n".join(x for x in xs if x)


def doc_fields(item):
    b = item["body"]
    if item["kind"] == "handoff":
        goal = _join([b.get("goal"), b.get("task")])
        state = _join(list(b.get("files", [])) + [b.get("check")])
        context = _join([b.get("done"), b.get("next"), b.get("question")] + list(b.get("blockers", [])))
    else:
        goal = _join([b.get("goal")] + list(b.get("prompts", [])))
        state = _join(list(b.get("commands", [])) + [c["path"] for c in b.get("changed", [])])
        context = _join([f"{d['what']} {d.get('why', '')}" for d in b.get("decisions", [])] + list(b.get("dead_ends", [])) + list(b.get("open", [])) + [b.get("last")])
    return {"text": ac.item_text(item), "goal": goal, "state": state, "context": context}


def query_fields(task, state=True):
    if not state:
        return {"text": task["prompt"], "goal": task["prompt"], "state": "", "context": ""}
    return {"text": _join([task["prompt"], task["state"], task["context"]]), "goal": task["prompt"], "state": task["state"], "context": task["context"]}


def toks(text):
    return ac.tokens(ac.join_phrases(text or ""))


def bigrams(t):
    return [f"{a} {b}" for a, b in zip(t, t[1:])]


class Tfidf:
    def __init__(self, docs):
        self.n = len(docs)
        self.df = {}
        for d in docs:
            for t in set(d):
                self.df[t] = self.df.get(t, 0) + 1

    def vec(self, terms):
        tf = {}
        for t in terms:
            tf[t] = tf.get(t, 0) + 1
        v = {t: c * (math.log((1 + self.n) / (1 + self.df.get(t, 0))) + 1) for t, c in tf.items()}
        norm = math.sqrt(sum(x * x for x in v.values()))
        return {t: x / norm for t, x in v.items()} if norm else {}


def cosine(a, b):
    if len(a) > len(b):
        a, b = b, a
    return sum(x * b.get(t, 0.0) for t, x in a.items())


def overlap(q, d):
    q, d = set(q), set(d)
    return len(q & d) / len(q) if q else 0.0


def jaccard(q, d):
    q, d = set(q), set(d)
    u = q | d
    return len(q & d) / len(u) if u else 0.0


class Index:
    def __init__(self, items, now):
        self.items = items
        self.now = now
        self.fields = [doc_fields(i) for i in items]
        self.ftoks = [{f: toks(x[f]) for f in FIELDS} for x in self.fields]
        self.postings = {}
        self.lens = []
        for doc, ft in enumerate(self.ftoks):
            tf = {}
            for t in ft["text"]:
                tf[t] = tf.get(t, 0) + 1
            for t, c in tf.items():
                self.postings.setdefault(t, []).append((doc, c))
            self.lens.append(len(ft["text"]))
        self.n = len(items)
        self.avg = sum(self.lens) / self.n if self.n else 1
        self.uni = {f: Tfidf([ft[f] for ft in self.ftoks]) for f in FIELDS}
        self.bi = {f: Tfidf([bigrams(ft[f]) for ft in self.ftoks]) for f in FIELDS}
        self.uvec = [{f: self.uni[f].vec(ft[f]) for f in FIELDS} for ft in self.ftoks]
        self.bvec = [{f: self.bi[f].vec(bigrams(ft[f])) for f in FIELDS} for ft in self.ftoks]

    def bm25(self, text, allowed=None):
        scores = {}
        for t in dict.fromkeys(toks(text)):
            post = self.postings.get(t)
            if not post:
                continue
            w = ac.idf(self.n, len(post))
            for doc, tf in post:
                if allowed is not None and not allowed(self.items[doc]):
                    continue
                scores[doc] = scores.get(doc, 0.0) + w * tf * (K1 + 1) / (tf + K1 * (1 - B + B * self.lens[doc] / self.avg))
        return sorted(scores.items(), key=lambda x: (-x[1], self.items[x[0]]["id"]))


def scope_filter(task, scope):
    if scope == "full":
        return None
    if scope == "same_project":
        return lambda i: i["project"] == task["project"]
    if scope == "cross_project":
        return lambda i: i["project"] != task["project"]
    raise ValueError(scope)


def first_stage(index, task, scope="full", state=True, depth=DEPTH):
    q = query_fields(task, state)
    return index.bm25(q["text"], scope_filter(task, scope))[:depth]


CATEGORIES = {}


def _cat(name, cat):
    CATEGORIES[name] = cat
    return name


FEATURES = (
    [_cat(f"prod_{a}", "producer") for a in AGENT_IDS] + [_cat("prod_hook", "producer")]
    + [_cat(f"cons_{a}", "consumer") for a in AGENT_IDS] + [_cat("same_agent", "consumer")]
    + [_cat(x, "first_stage") for x in ("bm25", "bm25_rel", "bm25_rank")]
    + [_cat(x, "query") for x in ("q_len", "q_progress")]
    + [_cat(x, "memory") for x in ("d_len", "d_steps", "d_failed", "d_decided", "d_handoff", "d_age_days")]
    + [_cat(f"{m}_{f}", "interaction") for f in FIELDS for m in ("tfidf1", "tfidf2", "overlap", "jaccard")]
    + [_cat("same_project", "interaction"), _cat("file_match", "interaction")]
)


def features(index, task, cands, state=True):
    q = query_fields(task, state)
    qt = {f: toks(q[f]) for f in FIELDS}
    qu = {f: index.uni[f].vec(qt[f]) for f in FIELDS}
    qb = {f: index.bi[f].vec(bigrams(qt[f])) for f in FIELDS}
    qfiles = set((task["state"] + " " + task["context"]).split()) if state else set()
    top = cands[0][1] if cands else 1.0
    rows = []
    for rank, (doc, score) in enumerate(cands, 1):
        item = index.items[doc]
        b = item["body"]
        agent = item["origin"]["agent"]
        cmds = b.get("commands", [])
        paths = {c["path"] for c in b.get("changed", [])} | set(b.get("files", []))
        x = {f"prod_{a}": float(agent == a) for a in AGENT_IDS}
        x["prod_hook"] = float(item["origin"]["via"] == "hook")
        x.update({f"cons_{a}": float(task["consumer"] == a) for a in AGENT_IDS})
        x["same_agent"] = float(agent == task["consumer"])
        x["bm25"] = score
        x["bm25_rel"] = score / top if top else 0.0
        x["bm25_rank"] = float(rank)
        x["q_len"] = float(len(qt["text"]))
        x["q_progress"] = float(task["progress"]) if state else 0.0
        x["d_len"] = float(len(index.ftoks[doc]["text"]))
        x["d_steps"] = float(len(cmds) + len(paths))
        x["d_failed"] = float(any(c.endswith(" exit failed") for c in cmds) or bool(b.get("open")) or b.get("next", "").startswith("Unfinished"))
        x["d_decided"] = float(bool(b.get("decisions")) or bool(b.get("done")) or bool(b.get("last")))
        x["d_handoff"] = float(item["kind"] == "handoff")
        x["d_age_days"] = (index.now - item["created"]) / ac.DAY
        for f in FIELDS:
            dt = index.ftoks[doc][f]
            x[f"tfidf1_{f}"] = cosine(qu[f], index.uvec[doc][f])
            x[f"tfidf2_{f}"] = cosine(qb[f], index.bvec[doc][f])
            x[f"overlap_{f}"] = overlap(qt[f], dt)
            x[f"jaccard_{f}"] = jaccard(qt[f], dt)
        x["same_project"] = float(item["project"] == task["project"])
        x["file_match"] = float(len(qfiles & paths))
        rows.append([x[n] for n in FEATURES])
    return np.array(rows, dtype=float).reshape(len(cands), len(FEATURES))


class PairwiseRanker:
    def __init__(self, lam=0.01, epochs=400, lr=0.5, seed=0):
        self.lam, self.epochs, self.lr, self.seed = lam, epochs, lr, seed
        self.w = None
        self.mu = None
        self.sd = None

    def fit(self, groups):
        xs = np.vstack([x for x, _ in groups if len(x)])
        self.mu = xs.mean(axis=0)
        sd = xs.std(axis=0)
        self.sd = np.where(sd > 0, sd, 1.0)
        diffs = []
        for x, y in groups:
            z = (x - self.mu) / self.sd
            pos, neg = np.where(y > 0)[0], np.where(y <= 0)[0]
            for p in pos:
                diffs.append(z[p] - z[neg])
        d = np.vstack(diffs) if diffs else np.zeros((0, xs.shape[1]))
        w = np.zeros(xs.shape[1])
        for e in range(self.epochs):
            if not len(d):
                break
            m = d @ w
            act = m < 1
            g = self.lam * w - (d[act].sum(axis=0) / len(d))
            w -= self.lr / (1 + 0.01 * e) * g
        self.w = w
        self.pairs = len(d)
        return self

    def score(self, x):
        if not len(x):
            return np.zeros(0)
        return ((x - self.mu) / self.sd) @ self.w

    def weights(self):
        return dict(zip(FEATURES, (self.w / self.sd).tolist())), dict(zip(FEATURES, self.w.tolist()))


def labels(index, task, cands):
    right = set(task["right"])
    return np.array([1.0 if index.items[d]["id"] in right else 0.0 for d, _ in cands])


def train(index, tasks, scope="full", **kw):
    groups = []
    for t in tasks:
        c = first_stage(index, t, scope)
        if c:
            groups.append((features(index, t, c), labels(index, t, c)))
    return PairwiseRanker(**kw).fit(groups)


def rerank(index, ranker, task, scope="full"):
    c = first_stage(index, task, scope)
    if not c:
        return []
    s = ranker.score(features(index, task, c))
    order = sorted(range(len(c)), key=lambda k: (-s[k], k))
    return [index.items[c[k][0]]["id"] for k in order]


def single(index, task, scope="full", state=True):
    return [index.items[d]["id"] for d, _ in first_stage(index, task, scope, state)]
