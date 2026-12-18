import json

from matmctx.content import TOPICS
from matmctx.gen import TYPES, auto_card, auto_handoff, world

W = world(0)
BY = {i["id"]: i for i in W.items}
TOPIC = {t["id"]: t for t in TOPICS}


def test_same_seed_same_world():
    assert json.dumps(world(0).items) == json.dumps(W.items)
    assert json.dumps(world(1).items) != json.dumps(W.items)


def test_items_follow_the_export_format():
    keys = ["id", "project", "kind", "body", "origin", "flags", "held", "pinned", "folded", "created"]
    for i in W.items:
        assert list(i) == keys
        assert i["kind"] in ("card", "handoff")
        assert i["body"]["goal"]
        assert i["origin"]["via"] in ("hook", "tool")
        if i["kind"] == "handoff":
            assert i["body"]["next"]
        assert len(json.dumps(i["body"]).encode()) <= 2048


def test_text_is_ascii():
    assert all(ord(c) < 128 for i in W.items for c in json.dumps(i["body"]))


def test_hook_items_only_from_hook_agents():
    for i in W.items:
        if i["origin"]["via"] == "hook":
            assert i["origin"]["agent"] in ("claude-code", "codex")


def test_task_mix():
    assert {t["query_type"] for t in W.tasks} == set(TYPES)
    assert len(W.tasks) == 180 and len(W.train) == 150


def test_right_memories_match_the_task_topic():
    for t in W.tasks + W.train:
        for r in t["right"]:
            assert W.truth[r]["topic"] == t["topic"] and W.truth[r]["ok"]
        assert sorted(t["right"]) == sorted(W.right(t["topic"]))


def test_query_types_hold_by_construction():
    for t in W.tasks + W.train:
        where = {BY[r]["project"] for r in t["right"]}
        if t["query_type"] == "same_project":
            assert t["project"] in where
        elif t["query_type"] == "cross_project":
            assert where and t["project"] not in where
        elif t["query_type"] == "named_project":
            assert t["named"] in where and t["project"] not in where
            assert t["named"].split("/")[-1].split(":")[-1] in t["prompt"]
        else:
            assert not t["right"] and t["topic"] in W.held


def test_held_topics_leave_no_memory():
    assert not any(W.truth[i["id"]]["topic"] in W.held for i in W.items)


def test_consumer_phrasing_differs_from_producer_phrasing():
    for t in W.tasks:
        phr = TOPIC[t["topic"]]["prompts"]
        assert any(t["prompt"].startswith(p) for p in phr[3:])


def test_auto_card_keeps_failed_and_build_commands():
    ev = [{"t": "prompt", "text": "fix the bus route list"}, {"t": "edit", "path": "app/x.ts"},
          {"t": "command", "text": "ls", "ok": True}, {"t": "command", "text": "npm test", "ok": False},
          {"t": "command", "text": "node a.js", "ok": False}, {"t": "command", "text": "node a.js", "ok": True},
          {"t": "stop", "text": "done here"}]
    c = auto_card(ev)
    assert c["goal"] == "fix the bus route list"
    assert c["commands"] == ["npm test exit failed", "node a.js"]
    assert c["changed"] == [{"path": "app/x.ts"}] and c["last"] == "done here" and c["auto"]
    h = auto_handoff(ev)
    assert h["next"] == "No open request." and h["done"] == "done here"
