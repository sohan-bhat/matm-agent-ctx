import math
import random


def first_rank(ranked, right, depth=20):
    right = set(right)
    for k, i in enumerate(ranked[:depth], 1):
        if i in right:
            return k
    return 0


def hit_at(ranked, right, k):
    return float(bool(set(ranked[:k]) & set(right)))


def recall_at(ranked, right, k):
    return len(set(ranked[:k]) & set(right)) / len(set(right)) if right else float("nan")


def mrr_at(ranked, right, k=10):
    r = first_rank(ranked, right, k)
    return 1.0 / r if r else 0.0


def ndcg_at(ranked, right, k=10):
    right = set(right)
    if not right:
        return float("nan")
    dcg = sum(1.0 / math.log2(n + 1) for n, i in enumerate(ranked[:k], 1) if i in right)
    ideal = sum(1.0 / math.log2(n + 1) for n in range(1, min(len(right), k) + 1))
    return dcg / ideal


def noise_at1(ranked, right):
    return float(bool(ranked) and ranked[0] not in set(right))


def preference(a, b):
    sa, na = a
    sb, nb = b
    if sa and not sb:
        return 1
    if sb and not sa:
        return -1
    if sa and sb:
        return (na < nb) - (na > nb)
    return 0


def rpp(a, b):
    if not a:
        return 0.0
    return sum(preference(x, y) for x, y in zip(a, b)) / len(a)


def mean_rpp(outcomes):
    names = list(outcomes)
    out = {}
    for m in names:
        others = [o for o in names if o != m]
        out[m] = sum(rpp(outcomes[m], outcomes[o]) for o in others) / len(others) if others else 0.0
    return out


def effective(counts):
    total = sum(counts.values())
    if not total:
        return 0.0
    h = -sum((c / total) * math.log(c / total) for c in counts.values() if c)
    return math.exp(h)


def bootstrap_diff(a, b, n=1000, seed=0):
    r = random.Random(seed)
    pairs = [(x, y) for x, y in zip(a, b) if not (math.isnan(x) or math.isnan(y))]
    if not pairs:
        return float("nan"), float("nan"), float("nan")
    m = len(pairs)
    diff = sum(x - y for x, y in pairs) / m
    stats = []
    for _ in range(n):
        s = 0.0
        for _ in range(m):
            x, y = pairs[r.randrange(m)]
            s += x - y
        stats.append(s / m)
    stats.sort()
    return diff, stats[int(0.025 * n)], stats[int(0.975 * n) - 1]
