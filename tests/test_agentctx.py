import os
import shutil
from pathlib import Path

import pytest

from matmctx import agentctx as ac

NOW = 1_800_000_000_000


def item(i, project, goal, days=1, kind="card", **body):
    b = {"goal": goal, **body}
    if kind == "handoff":
        b.setdefault("next", "go on")
    return {"id": f"{i:08d}-0000-4000-8000-000000000000", "project": project, "kind": kind, "body": b,
            "origin": {"agent": "codex", "session": f"s-{i}", "via": "tool", "source": "agent", "at": NOW - days * ac.DAY},
            "flags": [], "held": False, "pinned": False, "folded": False, "created": NOW - days * ac.DAY}


def fillers(project, n, start):
    words = ["sort tide rows", "chart colors", "station names", "export rows", "header layout", "paginate rows",
             "offline cache", "dark theme", "search stations", "audit logs", "unit rules", "detail panel"]
    return [item(start + k, project, f"{words[k % len(words)]} part {k}") for k in range(n)]


A, B = "github.com/example/tide-tables", "folder:recipe-box"
PROJECTS = [{"key": A, "names": ["tide-tables"]}, {"key": B, "names": ["recipe-box"]}]
TARGET = item(900, A, "Free the dev server port held by a stale process", commands=["lsof -ti tcp:5173 | xargs kill"])
OTHER = item(901, B, "Free the dev server port held by a stale process EADDRINUSE", commands=["lsof -ti tcp:5173"])
ITEMS = fillers(A, 12, 0) + [TARGET] + fillers(B, 12, 100) + [OTHER]


def test_tokens_and_synonyms_match_agent_ctx():
    assert ac.tokens("The quickRunning pytest-fixtures can't log in; Sign-in fails with ENV vars") == [
        "quick", "runn", "pytest", "fixtur", "log", "sign", "fail", "env", "var"]
    assert ac.synonyms_of("login") == ["signin", "logon", "auth", "authentication", "authenticat"]
    assert ac.join_phrases("Sign in with an API key") == "signin with an apikey"
    assert ac.stem("caches") == "cach" and ac.stem("ran") == "ran"


def test_rank_items_finds_the_distinctive_card():
    hits = ac.rank_items([i for i in ITEMS if i["project"] == A], "dev server port held by a stale process", NOW)
    assert hits and hits[0][0]["id"] == TARGET["id"]


def test_rank_items_returns_nothing_without_confident_match():
    assert ac.rank_items([i for i in ITEMS if i["project"] == A], "kubernetes helm chart rollout", NOW) == []


def test_recall_keeps_to_the_project_unless_named():
    own = [i for i in ITEMS if i["project"] == B]
    out = ac.recall(B, own, PROJECTS, "dev server port held by a stale process", NOW)
    assert TARGET["id"] not in out["delivered"]
    both = own + [i for i in ITEMS if i["project"] == A]
    out = ac.recall(B, both, PROJECTS, "dev server port held by a stale process like in tide-tables", NOW)
    assert TARGET["id"] in out["delivered"]


def test_tool_recall_lists_topics_when_nothing_matches():
    own = [i for i in ITEMS if i["project"] == A]
    hook = ac.recall(A, own, PROJECTS, "kubernetes helm chart rollout", NOW)
    tool = ac.recall(A, own, PROJECTS, "kubernetes helm chart rollout", NOW, tool=True)
    assert hook["delivered"] == [] and tool["delivered"] == []
    assert 1 <= len(tool["extra"]) <= ac.TOPICS and "TOPICS" in tool["text"]


def test_render_respects_the_call_budget():
    long = [item(500 + k, A, "x " * 400) for k in range(6)]
    text, delivered = ac._render("h", [(i["id"], ac.block_text(i)) for i in long], ac.CALL_CHARS)
    assert len(text) <= ac.CALL_CHARS and 1 <= len(delivered) < 6


def test_recency_weight():
    assert ac.recency(NOW, NOW) == 1.0 and 0.4 < ac.recency(NOW - 60 * ac.DAY, NOW) < 0.5


REPO = Path(os.environ.get("AGENT_CTX_REPO", Path(__file__).resolve().parents[2] / "agent-ctx"))


@pytest.mark.skipif(not shutil.which("node") or not (REPO / "core" / "src" / "recall.ts").exists(), reason="needs node and the agent-ctx repo")
def test_port_matches_agent_ctx_code():
    from matmctx.parity import check
    for row in check(0, str(REPO)):
        assert row["equal"] == row["n"], row
