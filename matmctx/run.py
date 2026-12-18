import argparse
import csv
import math
import random
import statistics
from collections import defaultdict
from pathlib import Path

from . import agentctx as ac
from . import matm
from . import score as sc
from .content import AGENTS, TOPICS
from .gen import TYPES, world

ROOT = Path(__file__).resolve().parent.parent
METHODS = ["agentctx_hook", "agentctx_tool", "bm25_project", "bm25_full", "matm_single", "matm_rerank", "matm_rerank_xtopic"]
NATIVE = {"agentctx_hook": "project_named", "agentctx_tool": "project_named", "bm25_project": "same_project",
          "bm25_full": "full", "matm_single": "full", "matm_rerank": "full", "matm_rerank_xtopic": "full"}
ABLATION = [("matm_single", "same_project"), ("matm_single", "cross_project"), ("matm_rerank", "same_project"), ("matm_rerank", "cross_project")]
KS = (1, 3, 5, 10)
FRACTIONS = (0.1, 0.25, 0.5, 0.75, 1.0)
PAIRS = [("matm_rerank", "agentctx_hook"), ("matm_single", "agentctx_hook"), ("matm_rerank", "agentctx_tool"),
         ("bm25_full", "bm25_project"), ("matm_single", "bm25_full"), ("matm_rerank", "matm_single"),
         ("matm_rerank_xtopic", "matm_single"), ("matm_rerank_xtopic", "agentctx_hook")]
TOPIC_IDS = sorted(t["id"] for t in TOPICS)


def fold(topic):
    return TOPIC_IDS.index(topic) % 2


def _header(project):
    return ac.HEADER.replace("NAME", ac._name_of(project, "this-project"))


class Runner:
    def __init__(self, w, items=None, ranker=None):
        self.w = w
        self.items = items if items is not None else w.items
        self.ids = {i["id"] for i in self.items}
        self.by_id = {i["id"]: i for i in self.items}
        self.by_project = defaultdict(list)
        for i in self.items:
            self.by_project[i["project"]].append(i)
        self.index = matm.Index(self.items, w.now)
        self.ranker = ranker or matm.train(self.index, [self._restrict(t) for t in w.train])
        self.xrank = None
        self.xtopics = {}

    def xranker(self, topic):
        if self.xrank is None:
            self.xrank = {}
            for f in (0, 1):
                tasks = [self._restrict(t) for t in self.w.train if fold(t["topic"]) != f]
                self.xtopics[f] = {t["topic"] for t in tasks}
                self.xrank[f] = matm.train(self.index, tasks)
        return self.xrank[fold(topic)]

    def _restrict(self, t):
        return {**t, "right": [r for r in t["right"] if r in self.ids]}

    def _agentctx(self, t, tool):
        own = self.by_project[t["project"]]
        named = [i for k in ac.named_projects(t["prompt"], self.w.projects, t["project"]) for i in self.by_project[k]]
        out = ac.recall(t["project"], own + named, self.w.projects, t["prompt"], self.w.now, tool=tool)
        return out["delivered"] + out["extra"], len(out["text"])

    def _matm_chars(self, t, ranked):
        if not ranked:
            return 0
        text, _ = ac._render(_header(t["project"]), [(ranked[0], ac.block_text(self.by_id[ranked[0]]))], ac.CALL_CHARS)
        return len(text)

    def lists(self, t, methods=METHODS, ablation=()):
        t = self._restrict(t)
        out = {}
        for m in methods:
            if m == "agentctx_hook":
                out[(m, NATIVE[m])] = self._agentctx(t, False)
            elif m == "agentctx_tool":
                out[(m, NATIVE[m])] = self._agentctx(t, True)
            elif m == "bm25_project":
                r = matm.single(self.index, t, "same_project", state=False)
                out[(m, NATIVE[m])] = (r, self._matm_chars(t, r))
            elif m == "bm25_full":
                r = matm.single(self.index, t, "full", state=False)
                out[(m, NATIVE[m])] = (r, self._matm_chars(t, r))
            elif m == "matm_single":
                r = matm.single(self.index, t)
                out[(m, NATIVE[m])] = (r, self._matm_chars(t, r))
            elif m == "matm_rerank":
                r = matm.rerank(self.index, self.ranker, t)
                out[(m, NATIVE[m])] = (r, self._matm_chars(t, r))
            elif m == "matm_rerank_xtopic":
                r = matm.rerank(self.index, self.xranker(t["topic"]), t)
                out[(m, NATIVE[m])] = (r, self._matm_chars(t, r))
        for m, s in ablation:
            r = matm.single(self.index, t, s) if m == "matm_single" else matm.rerank(self.index, self.ranker, t, s)
            out[(m, s)] = (r, self._matm_chars(t, r))
        return t, out


def task_row(seed, t, method, scope, ranked, chars, by_id):
    right = set(t["right"])
    ranks = [str(k) for k, i in enumerate(ranked[:20], 1) if i in right]
    top = by_id.get(ranked[0]) if ranked else None
    return {"seed": seed, "task": t["id"][:8], "query_type": t["query_type"], "consumer": t["consumer"], "method": method,
            "scope": scope, "n_right": len(right), "n_returned": len(ranked), "first_rank": sc.first_rank(ranked, right),
            "right_ranks": ";".join(ranks), "top1_producer": top["origin"]["agent"] if top else "", "chars": chars}


def metric_row(t, ranked, k):
    r = t["right"]
    return {"hit": sc.hit_at(ranked, r, k) if r else float("nan"), "recall": sc.recall_at(ranked, r, k),
            "mrr": sc.mrr_at(ranked, r, k) if r else float("nan"), "ndcg": sc.ndcg_at(ranked, r, k)}


def mean(xs):
    xs = [x for x in xs if not (isinstance(x, float) and math.isnan(x))]
    return sum(xs) / len(xs) if xs else float("nan")


def write(name, rows, fields):
    path = ROOT / "results" / name
    path.parent.mkdir(exist_ok=True)
    with path.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        for r in rows:
            w.writerow({k: (round(v, 4) if isinstance(v, float) else v) for k, v in r.items()})
    return path


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--seeds", type=int, default=5)
    ap.add_argument("--quick", action="store_true")
    a = ap.parse_args(argv)
    seeds = list(range(a.seeds))
    per_task, feats, scaling, sens = [], [], [], []
    produced = defaultdict(lambda: defaultdict(int))
    for seed in seeds:
        w = world(seed)
        run = Runner(w)
        by_id = run.by_id
        for i in w.items:
            produced["index"][i["origin"]["agent"]] += 1
        std = dict(zip(matm.FEATURES, run.ranker.w.tolist()))
        feats += [{"seed": seed, "feature": f, "category": matm.CATEGORIES[f], "weight": v} for f, v in std.items()]
        for t in w.tasks:
            rt, lists = run.lists(t, METHODS, ABLATION)
            for (m, s), (ranked, chars) in lists.items():
                per_task.append(task_row(seed, rt, m, s, ranked, chars, by_id))
                if (m, s) in [(x, NATIVE[x]) for x in METHODS] and ranked:
                    produced[m][by_id[ranked[0]]["origin"]["agent"]] += 1
        if a.quick:
            continue
        r = random.Random(1000 + seed)
        order = {ag: r.sample([i for i in w.items if i["origin"]["agent"] == ag], sum(1 for i in w.items if i["origin"]["agent"] == ag)) for ag in AGENTS}
        for f in FRACTIONS:
            keep = [i for ag in AGENTS for i in order[ag][: math.ceil(f * len(order[ag]))]]
            keep.sort(key=lambda i: -i["created"])
            sub = Runner(w, keep, ranker=run.ranker) if f < 1 else run
            for t in w.tasks:
                if t["query_type"] == "no_memory":
                    continue
                rt, lists = sub.lists({**t}, ["agentctx_hook", "matm_single", "matm_rerank"])
                for (m, s), (ranked, _) in lists.items():
                    scaling.append({"fraction": f, "seed": seed, "method": m, "query_type": t["query_type"],
                                    "hit1": sc.hit_at(ranked, rt["right"], 1), "mrr10": sc.mrr_at(ranked, rt["right"], 10), "covered": float(bool(rt["right"]))})
        for para in ("shared", "disjoint"):
            wp = world(seed, paraphrase=para)
            rp = Runner(wp)
            for t in wp.tasks:
                rt, lists = rp.lists(t, METHODS)
                for (m, s), (ranked, _) in lists.items():
                    sens.append({"paraphrase": para, "seed": seed, "method": m, "query_type": t["query_type"],
                                 "hit1": sc.hit_at(ranked, rt["right"], 1) if rt["right"] else float("nan"),
                                 "hit3": sc.hit_at(ranked, rt["right"], 3) if rt["right"] else float("nan"),
                                 "noise1": sc.noise_at1(ranked, rt["right"])})
        for row in per_task:
            if row["seed"] == seed and (row["method"], row["scope"]) in [(x, NATIVE[x]) for x in METHODS]:
                ranked_hit = lambda k: float(bool(row["right_ranks"]) and min(int(x) for x in row["right_ranks"].split(";")) <= k) if row["n_right"] else float("nan")
                sens.append({"paraphrase": "mixed", "seed": seed, "method": row["method"], "query_type": row["query_type"],
                             "hit1": ranked_hit(1), "hit3": ranked_hit(3), "noise1": float(row["n_returned"] > 0 and row["first_rank"] != 1)})
    write("per_task.csv", per_task, list(per_task[0]))
    summarize(per_task, feats, scaling, sens, produced, seeds)


def _ranks(row):
    return [int(x) for x in row["right_ranks"].split(";")] if row["right_ranks"] else []


def _hit(row, k):
    return float(any(r <= k for r in _ranks(row))) if row["n_right"] else float("nan")


def _recall(row, k):
    return sum(1 for r in _ranks(row) if r <= k) / row["n_right"] if row["n_right"] else float("nan")


def _mrr(row, k):
    if not row["n_right"]:
        return float("nan")
    return 1.0 / row["first_rank"] if 0 < row["first_rank"] <= k else 0.0


def _ndcg(row, k):
    if not row["n_right"]:
        return float("nan")
    dcg = sum(1 / math.log2(r + 1) for r in _ranks(row) if r <= k)
    return dcg / sum(1 / math.log2(n + 1) for n in range(1, min(row["n_right"], k) + 1))


def summarize(per_task, feats, scaling, sens, produced, seeds):
    groups = defaultdict(list)
    for row in per_task:
        groups[(row["method"], row["scope"], row["query_type"])].append(row)
        groups[(row["method"], row["scope"], "all")].append(row)
    out, cost = [], []
    for (m, s, q), rows in sorted(groups.items()):
        scored = [r for r in rows if r["n_right"]]
        for k in KS:
            if scored:
                per_seed = defaultdict(list)
                for r in scored:
                    per_seed[r["seed"]].append(_hit(r, k))
                out.append({"method": m, "scope": s, "query_type": q, "k": k, "n": len(scored),
                            "hit_at_k": mean([_hit(r, k) for r in scored]), "recall_at_k": mean([_recall(r, k) for r in scored]),
                            "mrr_at_k": mean([_mrr(r, k) for r in scored]), "ndcg_at_k": mean([_ndcg(r, k) for r in scored]),
                            "hit_at_k_sd_seed": statistics.pstdev([mean(v) for v in per_seed.values()]) if len(per_seed) > 1 else 0.0})
        cost.append({"method": m, "scope": s, "query_type": q, "n": len(rows),
                     "noise_at_1": mean([float(r["n_returned"] > 0 and r["first_rank"] != 1) for r in rows]),
                     "empty": mean([float(r["n_returned"] == 0) for r in rows]),
                     "chars": mean([float(r["chars"]) for r in rows])})
    write("retrieval.csv", out, list(out[0]))
    write("cost.csv", cost, list(cost[0]))

    native = {(m, NATIVE[m]) for m in METHODS}
    by_task = defaultdict(dict)
    for row in per_task:
        if (row["method"], row["scope"]) in native:
            by_task[(row["seed"], row["task"])][row["method"]] = row
    rpp_rows = []
    for q in list(TYPES) + ["all"]:
        keys = [k for k, v in by_task.items() if q == "all" or next(iter(v.values()))["query_type"] == q]
        if q == "no_memory":
            continue
        for k in (1, 3):
            outcomes = {m: [(_hit(by_task[key][m], k) == 1.0, by_task[key][m]["first_rank"]) for key in keys] for m in METHODS}
            for m, v in sc.mean_rpp(outcomes).items():
                rpp_rows.append({"method": m, "query_type": q, "k": k, "n": len(keys), "rpp_proxy": v})
    write("rpp.csv", rpp_rows, list(rpp_rows[0]))

    diff_rows = []
    for a, b in PAIRS:
        for q in list(TYPES[:3]) + ["all"]:
            keys = sorted(k for k, v in by_task.items() if v[a]["n_right"] and (q == "all" or v[a]["query_type"] == q))
            for metric, fn in (("hit_at_1", lambda r: _hit(r, 1)), ("mrr_at_10", lambda r: _mrr(r, 10))):
                d, lo, hi = sc.bootstrap_diff([fn(by_task[k][a]) for k in keys], [fn(by_task[k][b]) for k in keys])
                diff_rows.append({"method_a": a, "method_b": b, "query_type": q, "metric": metric, "n": len(keys), "diff": d, "ci_lo": lo, "ci_hi": hi})
    write("diff.csv", diff_rows, list(diff_rows[0]))

    prod_rows, eff_rows = [], []
    for src, counts in produced.items():
        total = sum(counts.values())
        for ag in AGENTS:
            prod_rows.append({"source": src, "producer": ag, "share": counts.get(ag, 0) / total if total else 0.0})
        eff_rows.append({"source": src, "n": total, "effective_producers": sc.effective(counts)})
    write("producers.csv", prod_rows, ["source", "producer", "share"])
    write("effective.csv", eff_rows, ["source", "n", "effective_producers"])

    fw = defaultdict(list)
    for f in feats:
        fw[(f["feature"], f["category"])].append(f["weight"])
    frows = [{"feature": f, "category": c, "weight": mean(v), "sd_seed": statistics.pstdev(v), "abs_rank": 0} for (f, c), v in fw.items()]
    for n, r in enumerate(sorted(frows, key=lambda r: -abs(r["weight"])), 1):
        r["abs_rank"] = n
    write("features.csv", sorted(frows, key=lambda r: r["abs_rank"]), ["abs_rank", "feature", "category", "weight", "sd_seed"])

    if scaling:
        sg = defaultdict(list)
        for r in scaling:
            sg[(r["fraction"], r["method"], r["query_type"])].append(r)
            sg[(r["fraction"], r["method"], "all")].append(r)
        srows = [{"fraction": f, "method": m, "query_type": q, "n": len(v), "hit_at_1": mean([x["hit1"] for x in v]),
                  "mrr_at_10": mean([x["mrr10"] for x in v]), "covered": mean([x["covered"] for x in v]),
                  "hit_at_1_sd_seed": statistics.pstdev([mean([x["hit1"] for x in v if x["seed"] == s]) for s in seeds])}
                 for (f, m, q), v in sorted(sg.items())]
        write("scaling.csv", srows, list(srows[0]))
    if sens:
        eg = defaultdict(list)
        for r in sens:
            eg[(r["paraphrase"], r["method"], r["query_type"])].append(r)
        erows = [{"paraphrase": p, "method": m, "query_type": q, "n": len(v), "hit_at_1": mean([x["hit1"] for x in v]),
                  "hit_at_3": mean([x["hit3"] for x in v]), "noise_at_1": mean([x["noise1"] for x in v])}
                 for (p, m, q), v in sorted(eg.items())]
        write("sensitivity.csv", erows, list(erows[0]))


if __name__ == "__main__":
    main()
