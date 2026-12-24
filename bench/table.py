import sys

from . import data, plan
from .config import AGENTS


def mean(xs):
    return sum(xs) / len(xs)


def summary(rows, part="test"):
    issues = set(data.issues(part))
    out = []
    for a in AGENTS:
        for m in ("off", "on"):
            r = [x for x in rows if x["agent"] == a and x["memory"] == m and x["issue"] in issues]
            if r:
                out.append({"agent": a, "memory": m, "runs": len(r), "fixed": sum(int(x["passed"]) for x in r),
                            "steps": mean([int(x["steps"]) for x in r]), "tokens": mean([int(x["tokens"]) for x in r]),
                            "minutes": mean([float(x["minutes"]) for x in r])})
    return out


def markdown(rows):
    lines = ["| agent | memory | bugs fixed | average steps | average tokens | average minutes |", "|---|---|---|---|---|---|"]
    for s in summary(rows):
        lines.append(f"| {s['agent']} | {s['memory']} | {s['fixed']} of {s['runs']} | {s['steps']:.1f} | {s['tokens']:,.0f} | {s['minutes']:.1f} |")
    return "\n".join(lines)


if __name__ == "__main__":
    print(markdown(plan.rows(*sys.argv[1:])))
