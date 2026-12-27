import sys

from matplotlib import rcParams
from matplotlib.figure import Figure
from matplotlib.patches import Circle

from . import data, pick, plan
from .config import AGENTS
from .table import PAIRS, SIDES, gaps, summary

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

    def chip(self, x, y, steps, passed, radius=0.125, size=7.5):
        self.ax.add_patch(Circle((x, y), radius, facecolor=FIXED if passed else "white", edgecolor=FIXED if passed else RING, lw=0.8))
        self.text(x, y + 0.005, steps, "center", size, "white" if passed else SOFT)

    def save(self, path):
        self.fig.savefig(path, metadata={"Title": self.title, "Creator": None, "Producer": None, "CreationDate": None})


def screen_page(rows, path, round=2):
    bugs, kept = data.bugs("screen", round), pick.kept(rows, round)
    page = Page(f"Haiku 5.5 on {len(bugs['screen'])} hard Django bugs", 1.75 + 0.225 * len(bugs["screen"]))
    legend(page)
    y = 1.5
    columns = (("Bug", LEFT, "left"), ("Title", 1.2, "left"), ("Fixed by public agents", 5.6, "center"), ("Tries", 6.75, "center"), ("Kept", RIGHT, "right"))
    for name, x, align in columns:
        page.text(x, y, name, align, 8, SOFT)
    page.line(y + 0.13, INK)
    for b in bugs["screen"]:
        y += 0.225
        keep = b["issue"] in kept
        page.text(LEFT, y + 0.02, plan.number(b["issue"]), size=8, weight="bold" if keep else "normal")
        page.text(1.2, y + 0.02, b["title"] if len(b["title"]) < 69 else b["title"][:66].rstrip() + "...", size=8, color=INK if keep else SOFT)
        page.text(5.6, y + 0.02, f"{100 * b['public_fixes'] / bugs['public_agents']:.0f}%", "center", 8, INK if keep else SOFT)
        tries = sorted((r for r in rows if r["issue"] == b["issue"]), key=lambda r: int(r["try"]))
        for k, r in enumerate(tries):
            page.chip(6.75 + 0.24 * (k - (len(tries) - 1) / 2), y + 0.02, r["steps"], int(r["passed"]), 0.095, 6)
        page.text(RIGHT, y + 0.02, "yes" if keep else "", "right", 8, weight="bold")
        page.line(y + 0.13)
    page.save(path)


def legend(page, y=1.04):
    page.chip(LEFT + 0.125, y, 9, True)
    page.text(LEFT + 0.32, y, "fixed in 9 steps", color=SOFT)
    page.chip(LEFT + 1.75, y, 9, False)
    page.text(LEFT + 1.95, y, "not fixed in 9 steps", color=SOFT)


def points(x, places=0):
    return f"{100 * x:+.{places}f}"


def grid_page(rows, path, round=1):
    sides, source, label = [(a, m) for a in AGENTS for m in ("off", "on")], {"on": 1.45}, "memory from"
    if round == 1:
        title, height = "Django bugs fixed with and without shared memory", 11
        center, gap = {s: 2.95 + 1.4 * k + 0.15 * (k > 1) for k, s in enumerate(sides)}, 0.36
    elif round == 2:
        title, height = "Hard Django bugs fixed with and without shared memory", 5.6 + ROW * len(data.issues("test", round))
        center, gap = {s: 2.72 + 1.45 * k + 0.1 * (k > 1) for k, s in enumerate(sides)}, 0.28
    else:
        title, height = "Django bugs fixed with word-match and hand-picked memory", 4.0 + ROW * len(data.issues("test", round))
        sides, source, label = [("haiku", m) for m in ("off", "word", "hand")], {"word": 3.2, "hand": 5.6}, "older bug"
        center, gap = dict(zip(sides, (2.2, 4.7, 7.1))), 0.3
    page = Page(title, height)
    legend(page)
    y = 1.52
    for a in dict(sides):
        x = [center[s] for s in sides if s[0] == a]
        page.text((x[0] + x[-1]) / 2, y, NAMES[a], "center", weight="bold")
    y += 0.25
    for s in sides:
        page.text(center[s], y, SIDES[s[1]], "center", color=SOFT)
    for x in source.values():
        page.text(x, y, label, color=SOFT)
    for part, label in (("test", "Test bugs"), ("memory", "Bugs that filled the memory"))[:2 if round < 3 else 1]:
        page.text(LEFT, y, label, weight="bold")
        page.line(y + 0.18, INK)
        for issue in data.issues(part, round) if part == "test" or round == 1 else ():
            y += ROW
            page.text(LEFT, y + 0.03, plan.number(issue))
            chunks = {r["memory"]: r["chunk"].split("-")[1] for r in rows if r["issue"] == issue and r["chunk"]}
            for m, x in source.items():
                page.text(x, y + 0.03, chunks.get(m, ""))
            for s in sides:
                tries = sorted((r for r in rows if r["issue"] == issue and (r["agent"], r["memory"]) == s), key=lambda r: int(r["try"]))
                for k, r in enumerate(tries):
                    page.chip(center[s] + gap * (k - (len(tries) - 1) / 2), y + 0.03, r["steps"], int(r["passed"]))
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
        if part == "test" and round > 1:
            y += 0.28
            page.text(LEFT, y + 0.07, "Fixed with memory minus", weight="bold")
            page.text(LEFT, y + 0.25, "without, average per bug", weight="bold")
            for g in gaps(rows, round):
                if g["column"] == "passed":
                    x = center[g["agent"], g["memory"]] if round == 3 else (center[g["agent"], "off"] + center[g["agent"], "on"]) / 2
                    page.text(x, y + 0.07, f"{points(g['gap'])} points", "center", weight="bold")
                    page.text(x, y + 0.25, f"95% range {points(g['low'])} to {points(g['high'])}", "center")
            y += 0.2
        y += 0.5
    page.save(path)


def round4_page(rows, path, round=4):
    issues, step, down, dropped = data.issues("test", round), 0.215, 0, data.bugs("test", round).get("dropped", [])
    if round == 4:
        title, note = "Django bugs fixed with word-match and random memory", ""
        center, source = {"off": 2.16, "word": 4.57, "random": 6.98}, {"word": 3.2, "random": 5.61}
    else:
        title, note = "Django bugs fixed with a memory from the same bug", "Both memories come from the same bug, so this is an upper limit and not a MATM result"
        center, source, down = {"off": 2.5, "steps": 4.72, "fix": 6.94}, {}, 0.32
    _, middle, last = center.values()
    page = Page(title, 4.95 + down + 0.72 * bool(dropped) + step * len(issues))
    if note:
        page.text(LEFT, 0.96, note)
    legend(page, 1.04 + down)
    y = 1.52 + down
    page.text(middle, y, NAMES["haiku"], "center", weight="bold")
    y += 0.25
    page.text(LEFT, y, "Test bugs", weight="bold")
    for m, x in center.items():
        page.text(x, y, SIDES[m], "center", color=SOFT)
    for x in source.values():
        page.text(x, y, "older bug", color=SOFT)
    page.line(y + 0.18, INK)
    y += 0.08
    for issue in issues:
        y += step
        page.text(LEFT, y, plan.number(issue), size=8)
        for m, x in center.items():
            tries = sorted((r for r in rows if r["issue"] == issue and r["memory"] == m), key=lambda r: int(r["try"]))
            if m in source:
                page.text(source[m], y, tries[0]["chunk"].split("-")[1], size=8)
            for k, r in enumerate(tries):
                page.chip(x + 0.186 * (k - (len(tries) - 1) / 2), y, r["steps"], int(r["passed"]), 0.083, 6)
        page.line(y + step / 2)
    y += 0.06
    sides = summary(rows, "test", round)
    for name, show in (("Fixed", lambda t: f"{t['fixed']} of {t['runs']}"), ("Steps per run", lambda t: f"{t['steps']:.1f}"),
                       ("Tokens per run", lambda t: f"{t['tokens']:,.0f}"), ("Minutes per run", lambda t: f"{t['minutes']:.1f}")):
        y += 0.24
        weight = "bold" if name == "Fixed" else "normal"
        page.text(LEFT, y, name, weight=weight)
        for t in sides:
            page.text(center[t["memory"]], y, show(t), "center", weight=weight)
    y += 0.5
    page.text(LEFT, y, "Fixed, average difference per bug", weight="bold")
    page.text(middle, y, "difference", "center", color=SOFT)
    page.text(last, y, "95% range", "center", color=SOFT)
    page.line(y + 0.18, INK)
    y += 0.08
    for g in (g for g in gaps(rows, round) if g["column"] == "passed"):
        y += 0.25
        weight = "bold" if (g["memory"], g["base"]) == PAIRS[round][0] else "normal"
        page.text(LEFT, y, f"{SIDES[g['memory']]} minus {SIDES[g['base']]}", weight=weight)
        page.text(middle, y, f"{points(g['gap'], 1)} points", "center", weight=weight)
        page.text(last, y, f"{points(g['low'], 1)} to {points(g['high'], 1)}", "center", weight=weight)
    if dropped:
        page.text(LEFT, y + 0.5, "Dropped bugs", weight="bold")
        page.text(LEFT + 1.1, y + 0.5, "  ".join(map(plan.number, dropped)))
        page.text(LEFT, y + 0.72, "No Sonnet run passed with a step before the first source edit", color=SOFT)
    page.save(path)


if __name__ == "__main__":
    name = sys.argv[1] if len(sys.argv) > 1 else "test"
    stage = plan.STAGES[name]
    path = sys.argv[2] if len(sys.argv) > 2 else stage.csv.with_suffix(".pdf")
    if stage.round > 3:
        if stage.part != "test" or (todo := plan.left(name)):
            raise SystemExit(f"{name} has a table and no page. Run bench.table {name}." if stage.part != "test" else f"{len(todo)} {name} runs are left. Start {name} again first.")
        round4_page(plan.rows(stage.csv), path, stage.round)
    elif stage.part == "screen":
        screen_page(plan.rows(stage.csv), path, stage.round)
    else:
        grid_page(plan.rows(stage.csv), path, stage.round)
