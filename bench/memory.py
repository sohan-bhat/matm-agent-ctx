import json
from pathlib import Path

from .box import cut
from .config import CHUNK_COMMAND_CHARS, CHUNK_OUTPUT_CHARS, CHUNK_STEPS, MEMORY


def split(agent, issue, text, steps):
    number = issue.rsplit("-", 1)[1]
    out = []
    for k in range(0, len(steps), CHUNK_STEPS):
        out.append({
            "id": f"{agent}-{number}-{k // CHUNK_STEPS + 1}",
            "agent": agent,
            "issue": issue,
            "text": text,
            "first": k + 1,
            "steps": [{"command": cut(s["command"], CHUNK_COMMAND_CHARS), "output": cut(s["output"], CHUNK_OUTPUT_CHARS)}
                      for s in steps[k:k + CHUNK_STEPS]],
        })
    return out


def load(path):
    return [json.loads(x) for x in Path(path).read_text().split("\n") if x] if Path(path).exists() else []


def dump(chunks):
    chunks = sorted(chunks, key=lambda c: (c["issue"], c["agent"], c["first"]))
    return "".join(json.dumps(c, ensure_ascii=False) + "\n" for c in chunks)


def item(chunk):
    body = {"goal": chunk["text"], "commands": [s["command"] for s in chunk["steps"]], "last": "\n".join(s["output"] for s in chunk["steps"])}
    return {"id": chunk["id"], "kind": "card", "body": body}


def older(chunks, row, dates, tests):
    return [c for c in chunks if dates[c["issue"]] < row["created_at"] and c["issue"] not in tests]


def search(text, chunks):
    from matmctx import matm

    ranked = matm.Index([item(c) for c in chunks], now=0).bm25(text) if chunks else []
    return chunks[ranked[0][0]] if ranked else None


def section(chunk):
    if chunk is None:
        return ""
    parts = [f"Step {chunk['first'] + k}\nCommand\n{s['command']}\nOutput\n{s['output']}" for k, s in enumerate(chunk["steps"])]
    if chunk.get("change"):
        parts.append(f"Final change\n{chunk['change']}")
    return MEMORY.format(title=chunk["text"].strip().splitlines()[0].strip(), steps="\n\n".join(parts))
