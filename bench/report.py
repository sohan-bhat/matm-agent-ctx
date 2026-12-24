import sys

from matplotlib import rcParams
from matplotlib.figure import Figure
from matplotlib.patches import Circle

from . import data, plan
from .config import AGENTS, CHUNK_STEPS
from .table import summary

INK, SOFT, LINE, RING, FIXED = "#191919", "#666666", "#e7e7e7", "#b5b5b5", "#257de0"
NAMES = {"haiku": "Haiku 5.5", "sonnet": "Sonnet 5.6"}
WIDTH, LEFT, RIGHT, ROW = 8.5, 0.6, 7.9, 0.31


class Page:
    def __init__(self, title, height):
        rcParams.update({"font.family": ["Arial", "DejaVu Sans"], "pdf.fonttype": 42})
        self.title = title
        self.fig = Figure(figsize=(WIDTH, height))
        self.ax = self.fig.add_axes((0, 0, 1, 1))
        self.ax.set(xlim=(0, WIDTH), ylim=(height, 0))
        self.ax.axis("off")
        self.text(LEFT, 0.62, title, size=15, weight="bold")

    def text(self, x, y, s, align="left", size=9.5, color=INK, weight="normal"):
        self.ax.text(x, y, s, ha=align, va="center", size=size, color=color, weight=weight)

    def line(self, y, color=LINE):
        self.ax.plot([LEFT, RIGHT], [y, y], color=color, lw=0.8)

    def chip(self, x, y, steps, passed):
        self.ax.add_patch(Circle((x, y), 0.125, facecolor=FIXED if passed else "white", edgecolor=FIXED if passed else RING, lw=0.8))
        self.text(x, y + 0.005, steps, "center", 7.5, "white" if passed else SOFT)

    def save(self, path):
        self.fig.savefig(path, metadata={"Title": self.title, "Creator": None, "Producer": None, "CreationDate": None})


def used(row):
    if not row["chunk"]:
        return "none"
    _, issue, part = row["chunk"].split("-")
    return f"steps {(int(part) - 1) * CHUNK_STEPS + 1} to {int(part) * CHUNK_STEPS} of {issue}"


def list_page(rows, path):
    agents = [a for a in AGENTS if any(r["agent"] == a for r in rows)]
    page = Page(" and ".join(NAMES[a] for a in agents) + " on Django bugs", 1.65 + ROW * len(rows))
    columns = [
        ("Bug", 0.6, "left", lambda r: plan.number(r["issue"])),
        ("Memory", 1.45, "left", used),
        ("Fixed", 3.65, "left", lambda r: "yes" if int(r["passed"]) else "no"),
        ("Steps", 4.85, "right", lambda r: r["steps"]),
        ("Minutes", 5.7, "right", lambda r: r["minutes"]),
        ("Tokens", 6.7, "right", lambda r: f"{int(r['tokens']):,}"),
        ("Cached tokens", 7.9, "right", lambda r: f"{int(r['cached']):,}"),
    ]
    if len(agents) > 1:
        columns.append(("Agent", 2.75, "left", lambda r: NAMES[r["agent"]]))
    y = 1.12
    for name, x, align, _ in columns:
        page.text(x, y, name, align, color=SOFT)
    page.line(y + 0.18, INK)
    for r in rows:
        y += ROW
        for _, x, align, show in columns:
            page.text(x, y + 0.03, show(r), align)
        page.line(y + 0.19)
    page.save(path)


def grid_page(rows, path, round=1):
    sides = [(a, m) for a in AGENTS for m in ("off", "on")]
    center = {s: 2.95 + 1.4 * k + 0.15 * (k > 1) for k, s in enumerate(sides)}
    page = Page("Django bugs fixed with and without shared memory", 11)
    page.chip(LEFT + 0.125, 1.04, 9, True)
    page.text(LEFT + 0.32, 1.04, "fixed in 9 steps", color=SOFT)
    page.chip(LEFT + 1.75, 1.04, 9, False)
    page.text(LEFT + 1.95, 1.04, "not fixed in 9 steps", color=SOFT)
    y = 1.52
    for a in AGENTS:
        page.text((center[a, "off"] + center[a, "on"]) / 2, y, NAMES[a], "center", weight="bold")
    y += 0.25
    for s in sides:
        page.text(center[s], y, "memory" if s[1] == "on" else "no memory", "center", color=SOFT)
    page.text(1.45, y, "memory from", color=SOFT)
    for part, label in (("test", "Test bugs"), ("memory", "Bugs that filled the memory")):
        page.text(LEFT, y, label, weight="bold")
        page.line(y + 0.18, INK)
        for issue in data.issues(part, round):
            y += ROW
            page.text(LEFT, y + 0.03, plan.number(issue))
            page.text(1.45, y + 0.03, " ".join(sorted({r["chunk"].split("-")[1] for r in rows if r["issue"] == issue and r["chunk"]})))
            for s in sides:
                tries = sorted((r for r in rows if r["issue"] == issue and (r["agent"], r["memory"]) == s), key=lambda r: int(r["try"]))
                for k, r in enumerate(tries):
                    page.chip(center[s] + 0.36 * (k - (len(tries) - 1) / 2), y + 0.03, r["steps"], int(r["passed"]))
            page.line(y + 0.19)
        y += 0.06
        for name, show in (
            ("Fixed", lambda t: f"{t['fixed']} of {t['runs']}"),
            ("Steps per run", lambda t: f"{t['steps']:.1f}"),
            ("Tokens per run", lambda t: f"{t['tokens']:,.0f}"),
            ("Minutes per run", lambda t: f"{t['minutes']:.1f}"),
        ):
            y += 0.24
            weight = "bold" if name == "Fixed" else "normal"
            page.text(LEFT, y + 0.07, name, weight=weight)
            for t in summary(rows, part, round):
                page.text(center[t["agent"], t["memory"]], y + 0.07, show(t), "center", weight=weight)
        y += 0.5
    page.save(path)


if __name__ == "__main__":
    stage = plan.STAGES[sys.argv[1] if len(sys.argv) > 1 else "test"]
    grid_page(plan.rows(stage.csv), sys.argv[2] if len(sys.argv) > 2 else stage.csv.with_suffix(".pdf"), stage.round)
