import math
import sys
from itertools import product
from statistics import mean, stdev

from . import data, pick, plan
from .config import AGENTS


SIDES = {"off": "no memory", "on": "memory", "word": "word-match memory", "hand": "hand-picked memory"}


def summary(rows, part="test", round=1):
    issues = set(data.issues(part, round))
    out = []
    for a in AGENTS:
        for m in SIDES:
            r = [x for x in rows if x["agent"] == a and x["memory"] == m and x["issue"] in issues]
            if r:
                out.append({"agent": a, "memory": m, "runs": len(r), "fixed": sum(int(x["passed"]) for x in r),
                            "steps": mean(int(x["steps"]) for x in r), "tokens": mean(int(x["tokens"]) for x in r),
                            "minutes": mean(float(x["minutes"]) for x in r)})
    return out


def t95(free):
    scale = math.gamma((free + 1) / 2) / (math.sqrt(free * math.pi) * math.gamma(free / 2))
    area = x = 0
    while area < 0.475:
        area += 1e-4 * scale * (1 + (x + 5e-5) ** 2 / free) ** (-(free + 1) / 2)
        x += 1e-4
    return x


def gaps(rows, round=2):
    out = []
    for a, side, column in product(AGENTS, list(SIDES)[1:], ("passed", "steps", "tokens")):
        each = {}
        for i in data.issues("test", round):
            off, on = ([float(r[column]) for r in rows if (r["agent"], r["issue"], r["memory"]) == (a, i, m)] for m in ("off", side))
            if off and on:
                each[i] = mean(on) - mean(off)
        if len(each) > 1:
            half = t95(len(each) - 1) * stdev(each.values()) / math.sqrt(len(each))
            gap = mean(each.values())
            out.append({"agent": a, "memory": side, "column": column, "bugs": len(each), "gap": gap, "low": gap - half, "high": gap + half})
    return out


def screening(rows, round=2):
    kept, bugs = pick.kept(rows, round), data.bugs("screen", round)
    lines = ["| bug | public agents that fixed the bug | Haiku tries fixed | average steps | average tokens | real fix passes | kept |", "|---|---|---|---|---|---|---|"]
    for b in bugs["screen"]:
        r = [x for x in rows if x["issue"] == b["issue"]]
        if r:
            lines.append(f"| {plan.number(b['issue'])} | {b['public_fixes']} of {bugs['public_agents']} | {sum(int(x['passed']) for x in r)} of {len(r)} | {mean(int(x['steps']) for x in r):.1f} | "
                         f"{mean(int(x['tokens']) for x in r):,.0f} | {sum(int(x['real_fix']) for x in r)} of {len(r)} | {'yes' if b['issue'] in kept else 'no'} |")
    return "\n".join(lines)


def markdown(stage="test"):
    s = plan.STAGES[stage]
    rows = plan.rows(s.csv)
    if s.part == "screen":
        return screening(rows, s.round)
    lines = ["| agent | memory | bugs fixed | average steps | average tokens | average minutes |", "|---|---|---|---|---|---|"]
    for x in summary(rows, s.part, s.round):
        lines.append(f"| {x['agent']} | {SIDES[x['memory']]} | {x['fixed']} of {x['runs']} | {x['steps']:.1f} | {x['tokens']:,.0f} | {x['minutes']:.1f} |")
    if s.part == "test" and s.round > 1:
        lines += ["", "| agent | memory | average difference per bug with memory | difference | 95% range |", "|---|---|---|---|---|"]
        for g in gaps(rows, s.round):
            name, unit, show = {"passed": ("fixed", 100, "{:+.0f} points"), "steps": ("steps", 1, "{:+.1f}"), "tokens": ("tokens", 1, "{:+,.0f}")}[g["column"]]
            lines.append(f"| {g['agent']} | {SIDES[g['memory']]} | {name} | {show.format(unit * g['gap'])} | {show.format(unit * g['low'])} to {show.format(unit * g['high'])} |")
    return "\n".join(lines)


if __name__ == "__main__":
    print(markdown(*sys.argv[1:]))
