import random
import re
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone

from .agentctx import cut, project_name
from .content import AGENTS, COMMANDS, DECISIONS, FEATURES, NAMED, PROJECTS, TOPICS, VIEWS

DAY = 86400000
MINUTE = 60000
NOW = int(datetime(2026, 12, 1, tzinfo=timezone.utc).timestamp() * 1000)
HISTORY_DAYS = 120
FAILED = " exit failed"
BUILD_WORDS = re.compile(r"\b(?:test|tests|build|lint|deploy|migrate|install)\b", re.IGNORECASE)
TYPES = ("same_project", "cross_project", "named_project", "no_memory")
TEST_MIX = {"same_project": 60, "cross_project": 60, "named_project": 30, "no_memory": 30}
TRAIN_MIX = {"same_project": 60, "cross_project": 60, "named_project": 30}


def _newest_distinct(values, n):
    seen, out = set(), []
    for v in reversed(values):
        if len(out) >= n:
            break
        if not v or v in seen:
            continue
        seen.add(v)
        out.append(v)
    return out[::-1]


def _commands(events):
    runs = {}
    for e in events:
        if e["t"] != "command" or not e.get("text", "").strip():
            continue
        c = e["text"].strip()
        r = runs.pop(c, {"n": 0, "failed": False, "last_ok": None})
        r["n"] += 1
        if e.get("ok") is False:
            r["failed"] = True
        r["last_ok"] = e.get("ok")
        runs[c] = r
    kept = [(c, r) for c, r in runs.items() if r["n"] >= 2 or r["failed"] or BUILD_WORDS.search(c)]
    return [cut(c, 120) + (FAILED if r["last_ok"] is False else "") for c, r in kept[-8:]]


def auto_card(events):
    asked = [e["text"].strip() for e in events if e["t"] == "prompt" and e.get("text", "").strip() and not re.match(r"^[/!#]", e["text"].strip())]
    paths = [e["path"].strip() for e in events if e["t"] == "edit" and e.get("path", "").strip()]
    if not asked and not paths:
        return None
    changed = _newest_distinct(paths, 20)
    goal = cut(asked[0], 200) if asked else cut("Changed " + ", ".join(p.split("/")[-1] for p in changed[-3:]), 200)
    card = {"goal": goal}
    recent = _newest_distinct([cut(a, 200) for a in asked], 6)
    if recent:
        card["prompts"] = recent
    if changed:
        card["changed"] = [{"path": p} for p in changed]
    cmds = _commands(events)
    if cmds:
        card["commands"] = cmds
    stops = [e for e in events if e["t"] == "stop" and e.get("text", "").strip()]
    if stops:
        card["last"] = cut(stops[-1]["text"].strip(), 600)
    card["auto"] = True
    return card


def auto_handoff(events):
    asked = [e for e in events if e["t"] == "prompt" and e.get("text", "").strip()]
    if not asked:
        return None
    after = events[events.index(asked[-1]) + 1:]
    answered = any(e["t"] == "stop" and e.get("text", "").strip() for e in after)
    body = {"goal": cut(asked[0]["text"].strip(), 200),
            "next": "No open request." if answered else "Unfinished request. " + cut(asked[-1]["text"].strip(), 300)}
    stops = [e for e in events if e["t"] == "stop" and e.get("text", "").strip()]
    if stops:
        body["done"] = cut(stops[-1]["text"].strip(), 400)
    files = _newest_distinct([e["path"].strip() for e in events if e["t"] == "edit" and e.get("path")], 8)
    if files:
        body["files"] = files
    body["auto"] = True
    return body


@dataclass
class World:
    seed: int
    items: list
    truth: dict
    projects: list
    tasks: list = field(default_factory=list)
    train: list = field(default_factory=list)
    held: list = field(default_factory=list)
    now: int = NOW

    def right(self, topic):
        return [i["id"] for i in self.items if self.truth[i["id"]]["topic"] == topic and self.truth[i["id"]]["ok"]]


PARAPHRASE = {"shared": slice(0, 4), "mixed": slice(3, 6), "disjoint": slice(4, 6)}


class Gen:
    def __init__(self, seed, fillers=30, paraphrase="mixed"):
        self.seed = seed
        self.ask = PARAPHRASE[paraphrase]
        self.r = random.Random(seed)
        self.fillers = fillers
        self.items = []
        self.truth = {}
        self.by_key = {p["key"]: p for p in PROJECTS}

    def uid(self):
        return str(uuid.UUID(int=self.r.getrandbits(128), version=4))

    def _item(self, kind, project, body, agent, session, via, at):
        item = {"id": self.uid(), "project": project, "kind": kind, "body": body,
                "origin": {"agent": agent, "model": AGENTS[agent]["model"], "session": session, "via": via, "source": "agent", "at": at},
                "flags": [], "held": False, "pinned": False, "folded": False, "created": at}
        self.items.append(item)
        return item

    def _phrase(self, p):
        return f"in the {self.r.choice(p['nouns'])} {self.r.choice(VIEWS)}"

    def _session(self, p, agent, at, events, tool, topic, ok, handoff=None):
        sid = f"s-{self.r.getrandbits(48):012x}"
        made = []
        for k, e in enumerate(events):
            e["at"] = at + k * MINUTE
        end = at + len(events) * MINUTE
        meta = AGENTS[agent]
        if meta["hooks"]:
            card = auto_card(events)
            if card:
                made.append(self._item("card", p["key"], card, agent, sid, "hook", end))
            h = auto_handoff(events)
            if h:
                made.append(self._item("handoff", p["key"], h, agent, sid, "hook", end + 1))
        if self.r.random() < meta["card"]:
            made.append(self._item("card", p["key"], tool, agent, sid, "tool", end + 2))
            if handoff and not meta["hooks"] and self.r.random() < 0.2:
                made.append(self._item("handoff", p["key"], handoff, agent, sid, "tool", end + 3))
        for i in made:
            self.truth[i["id"]] = {"topic": topic, "ok": ok, "session": sid}
        return made

    def _time(self):
        return NOW - self.r.randint(1 * DAY, HISTORY_DAYS * DAY)

    def topic_session(self, t, p, agent):
        ok = self.r.random() < AGENTS[agent]["ok"]
        files = [x for x in p["files"] if x != t["file"]]
        pf = self.r.choice(files)
        prompts = [f"{self.r.choice(t['prompts'][:4])} {self._phrase(p)}"]
        if self.r.random() < 0.4:
            prompts.append(self.r.choice(t["prompts"][:4]))
        fix, dead = t["fix"], self.r.sample(t["dead"], self.r.choice([1, 2]))
        ev = [{"t": "prompt", "text": prompts[0]}, {"t": "edit", "path": pf}, {"t": "command", "text": t["fail"], "ok": False}]
        if len(prompts) > 1:
            ev.append({"t": "prompt", "text": prompts[1]})
        ev.append({"t": "edit", "path": t["file"]})
        if ok:
            ev += [{"t": "command", "text": fix["cmd"], "ok": True}, {"t": "command", "text": t["fail"], "ok": True},
                   {"t": "stop", "text": f"Applied the change to {fix['what']}. Cause was that {fix['why']}. {t['fail']} works now."}]
        else:
            ev += [{"t": "command", "text": t["fail"], "ok": False},
                   {"t": "stop", "text": f"Still failing after I tried that {dead[0]}. Next idea is to look at {t['file']}."}]
        goal = self.r.choice(t["goals"])
        if self.r.random() < 0.5:
            goal = f"{goal} {self._phrase(p)}"
        tool = {"goal": goal, "changed": [{"path": t["file"], "what": "fix" if ok else "attempt"}, {"path": pf}]}
        if ok:
            tool["decisions"] = [{"what": fix["what"], "why": fix["why"]}]
            tool["commands"] = [fix["cmd"], t["fail"]]
            tool["dead_ends"] = dead
        else:
            tool["commands"] = [t["fail"]]
            tool["dead_ends"] = dead
            tool["open"] = [f"{t['fail']} still fails"]
        handoff = {"goal": goal, "next": "No open request." if ok else f"Find why {t['fail']} still fails", "files": [t["file"], pf]}
        return self._session(p, agent, self._time(), ev, tool, t["id"], ok, handoff)

    def filler_session(self, p, agent):
        n = p["nouns"]
        goal = self.r.choice(FEATURES).format(*self.r.sample(n, 5))
        files = self.r.sample(p["files"], self.r.choice([1, 2, 3]))
        cmds = self.r.sample(COMMANDS[p["stack"]], self.r.choice([1, 2]))
        ev = [{"t": "prompt", "text": goal.lower()}]
        ev += [{"t": "edit", "path": f} for f in files]
        if self.r.random() < 0.2:
            ev.append({"t": "command", "text": cmds[0], "ok": False})
        ev += [{"t": "command", "text": c, "ok": True} for c in cmds]
        ev.append({"t": "stop", "text": f"Finished. {goal}. {cmds[-1]} passes."})
        tool = {"goal": goal, "changed": [{"path": f, "what": "update"} for f in files]}
        if self.r.random() < 0.6:
            what, why = self.r.choice(DECISIONS)
            tool["decisions"] = [{"what": what.format(*self.r.sample(n, 5)), "why": why}]
        tool["commands"] = cmds
        if self.r.random() < 0.3:
            tool["open"] = [f"add tests for {self.r.choice(n)} edge cases"]
        handoff = {"goal": goal, "next": f"Review the {self.r.choice(n)} {self.r.choice(VIEWS)}", "files": files}
        return self._session(p, agent, self._time(), ev, tool, None, False, handoff)

    def history(self):
        agents = list(AGENTS)
        held = [self.r.choice([t["id"] for t in TOPICS if t["stack"] == s]) for s in ("node", "python")]
        for p in PROJECTS:
            for _ in range(self.fillers):
                self.filler_session(p, self.r.choice(agents))
        for t in TOPICS:
            if t["id"] in held:
                continue
            homes = [p for p in PROJECTS if p["stack"] == t["stack"]]
            for p in self.r.sample(homes, self.r.choice([1, 1, 2, 2, 3])):
                for _ in range(self.r.choice([1, 1, 2])):
                    self.topic_session(t, p, self.r.choice(agents))
        self.items.sort(key=lambda i: -i["created"])
        return held

    def task(self, t, p, kind, named=None):
        consumer = self.r.choice(list(AGENTS))
        prompt = f"{self.r.choice(t['prompts'][self.ask])} {self._phrase(p)}"
        if named:
            prompt = f"{prompt}, {self.r.choice(NAMED).format(project_name(named))}"
        pf = self.r.choice([x for x in p["files"] if x != t["file"]])
        edits = [pf] + ([t["file"]] if self.r.random() < 0.5 else [])
        cmds = ([self.r.choice(COMMANDS[p["stack"]])] if self.r.random() < 0.5 else [])
        state = f"{t['fail']}{FAILED} {edits[-1]}"
        context = " ".join(edits[:-1] + cmds)
        return {"id": self.uid(), "project": p["key"], "stack": p["stack"], "consumer": consumer, "topic": t["id"],
                "query_type": kind, "prompt": prompt, "state": state, "context": context,
                "progress": len(edits) + len(cmds) + 1, "named": named}

    def tasks(self, mix, held):
        right = {t["id"]: set(self._right(t["id"])) for t in TOPICS}
        where = {t["id"]: {i["project"] for i in self.items if i["id"] in right[t["id"]]} for t in TOPICS}
        stacks = {s: [p for p in PROJECTS if p["stack"] == s] for s in ("node", "python")}
        cands = {k: [] for k in TYPES}
        for t in TOPICS:
            for p in stacks[t["stack"]]:
                if t["id"] in held:
                    cands["no_memory"].append((t, p, None))
                elif p["key"] in where[t["id"]]:
                    cands["same_project"].append((t, p, None))
                elif where[t["id"]]:
                    cands["cross_project"].append((t, p, None))
                    for q in sorted(where[t["id"]]):
                        cands["named_project"].append((t, p, q))
        out = []
        for kind, n in mix.items():
            for _ in range(n):
                t, p, q = self.r.choice(cands[kind])
                task = self.task(t, p, kind, q)
                task["right"] = sorted(right[t["id"]])
                out.append(task)
        return out

    def _right(self, topic):
        return [i["id"] for i in self.items if self.truth[i["id"]]["topic"] == topic and self.truth[i["id"]]["ok"]]


def world(seed, fillers=30, test_mix=None, train_mix=None, paraphrase="mixed"):
    g = Gen(seed, fillers, paraphrase)
    held = g.history()
    projects = [{"key": p["key"], "names": [project_name(p["key"])]} for p in PROJECTS]
    w = World(seed=seed, items=g.items, truth=g.truth, projects=projects, held=held)
    w.tasks = g.tasks(test_mix or TEST_MIX, held)
    w.train = g.tasks(train_mix or TRAIN_MIX, held)
    return w
