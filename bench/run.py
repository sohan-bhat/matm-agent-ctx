import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

from . import box as boxes
from . import data, memory
from .config import AGENT_MINUTES, AGENTS, CLAUDE_CODE, EFFORT, MAX_TURNS, PROMPT, SYSTEM
from .plan import STAGES, parse

ROOT = Path(__file__).resolve().parent.parent
TOOL = f"mcp__{boxes.NAME}__bash"
PASS_ENV = ("PATH", "HOME", "USER", "LANG", "TMPDIR", "DOCKER_HOST", "DOCKER_CONFIG", "CLAUDE_CODE_OAUTH_TOKEN")
SET_ENV = {
    "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
    "CLAUDE_CODE_DISABLE_CLAUDE_MDS": "1",
    "CLAUDE_CODE_DISABLE_AUTO_MEMORY": "1",
    "CLAUDE_CODE_MCP_AUTO_BACKGROUND_MS": "0",
    "DISABLE_AUTOUPDATER": "1",
    "ENABLE_TOOL_SEARCH": "false",
}
SECRET = re.compile(r"sk-ant-[\w-]{8,}|gh[pousr]_\w{20,}|github_pat_\w{20,}")


class RunError(Exception):
    pass


def docker(*args, check=True):
    p = subprocess.run(["docker", *args], capture_output=True)
    if check and p.returncode:
        raise RunError(f"docker {args[0]} failed. {p.stderr.decode('utf-8', 'replace').strip()[-500:]}")
    return p.stdout.decode("utf-8", "replace")


def start(image, name):
    docker("rm", "-f", name, check=False)
    docker("run", "-d", "--name", name, "--network", "none", image, "tail", "-f", "/dev/null")
    return docker("exec", "-w", "/testbed", name, "bash", "-c",
                  "set -e; rm -rf .git; git init -q; git add -A; git -c user.name=bench -c user.email=bench@localhost commit -q -m base; git rev-parse HEAD").strip()


def patch_of(name, base):
    return docker("exec", "-w", "/testbed", name, "bash", "-c", f"git add -A && git diff --cached --binary {base} -- . ':(exclude)tests'")


def first_edit(image, name, steps):
    try:
        start(image, name)
        for k, s in enumerate(steps, 1):
            boxes.bash(name, s["command"])
            if docker("exec", "-w", "/testbed", name, "git", "status", "--porcelain", "--", "django").strip():
                return k
    finally:
        docker("rm", "-f", name, check=False)
    raise RunError("No command changed the source in a second container.")


def chunk_for(stage, row, side):
    if side == "off":
        return None
    s = STAGES[stage]
    source = s.memory or STAGES["test2"].memory
    issue, chunks = row["instance_id"], memory.load(source)
    if s.round > 3:
        locked = next(t for t in data.bugs("test", s.round)["test"] if t["issue"] == issue)
        chunk = next((c for c in chunks if c["id"] == locked[side]), None)
        allowed = data.issues("memory", 2) if s.round == 4 else [issue]
    elif side == "hand":
        chunk = next((c for c in chunks if c["for"] == issue), None)
        allowed = {x["older"] for x in data.bugs("test", s.round)["test"] if x["issue"] == issue}
    elif side == "word":
        locked = data.bugs("test", s.round)
        store = memory.usable(memory.load(STAGES["test2"].memory), row, data.rows(s.round), data.dates(), [t["issue"] for t in locked["test"]], locked["skipped"])
        chunk = memory.search(row["problem_statement"], store)
        allowed = data.issues("memory", 2)
    else:
        chunk = memory.search(row["problem_statement"], chunks)
        allowed = data.issues("memory", s.round)
    if chunk is None:
        raise RunError(f"{source} has no memory for {issue}. Fill the memory first.")
    if chunk["issue"] not in allowed:
        raise RunError(f"Chunk {chunk['id']} does not come from a memory issue.")
    return chunk


def prompt_for(row, chunk):
    return PROMPT.format(issue=row["problem_statement"].strip(), memory=memory.section(chunk))


def claude(agent, prompt, name, cwd):
    server = {"type": "stdio", "command": sys.executable, "args": ["-m", "bench.box"],
              "env": {"BENCH_BOX": name, "PYTHONPATH": str(ROOT), "CLAUDE_CODE_OAUTH_TOKEN": "", **{k: os.environ[k] for k in ("DOCKER_HOST", "DOCKER_CONFIG") if k in os.environ}}}
    cmd = ["claude", "-p", "--model", AGENTS[agent], "--effort", EFFORT, "--max-turns", str(MAX_TURNS),
           "--system-prompt", SYSTEM, "--output-format", "stream-json", "--verbose",
           "--restricted", "--tools", "", "--strict-mcp-config", "--mcp-config", json.dumps({"mcpServers": {boxes.NAME: server}}),
           "--allowedTools", TOOL, "--permission-mode", "dontAsk", "--permission-prompts", "none",
           "--no-session-persistence", "--disable-slash-commands"]
    env = {k: os.environ[k] for k in PASS_ENV if k in os.environ} | SET_ENV
    try:
        p = subprocess.run(cmd, input=prompt, env=env, cwd=cwd, capture_output=True, text=True, timeout=AGENT_MINUTES * 60)
    except subprocess.TimeoutExpired:
        raise RunError(f"The agent passed {AGENT_MINUTES} minutes.")
    events = [json.loads(x) for x in p.stdout.split("\n") if x.startswith("{")]
    if not events:
        raise RunError(f"Claude Code gave no output, exit code {p.returncode}. {p.stderr.strip()[-500:]}")
    return events


def check(events, agent):
    init = next((e for e in events if e["type"] == "system" and e.get("subtype") == "init"), None)
    result = next((e for e in reversed(events) if e["type"] == "result"), None)
    if init is None or result is None:
        raise RunError("Claude Code stopped before the end of the run.")
    if result["subtype"] != "error_max_turns" and (result["is_error"] or result["subtype"] != "success"):
        raise RunError(f"Claude Code ended with an error. {result.get('result') or result.get('errors')}")
    if init["claude_code_version"] != CLAUDE_CODE:
        raise RunError(f"Claude Code is {init['claude_code_version']}. Install {CLAUDE_CODE}.")
    extra = [x["name"] for x in init["plugins"] if x["path"] != "builtin"] + init["skills"] + [x for x in init["tools"] if x != TOOL]
    if extra or TOOL not in init["tools"]:
        raise RunError(f"The agent had the wrong tools. {init['tools']} {extra}")
    models = {e["message"]["model"] for e in events if e["type"] == "assistant"} | {init["model"]}
    if models != {AGENTS[agent]}:
        raise RunError(f"The run used {sorted(models)} and not {AGENTS[agent]} alone.")
    return result


def steps_of(events):
    steps, by_id = [], {}
    for e in events:
        if e["type"] not in ("assistant", "user") or isinstance(e["message"]["content"], str):
            continue
        for b in e["message"]["content"]:
            if b["type"] == "tool_use" and b["name"] == TOOL:
                by_id[b["id"]] = {"command": b["input"].get("command", ""), "output": ""}
                steps.append(by_id[b["id"]])
            elif b["type"] == "tool_result" and b["tool_use_id"] in by_id:
                c = b["content"]
                by_id[b["tool_use_id"]]["output"] = c if isinstance(c, str) else "\n".join(x.get("text", "") for x in c)
    return steps


def grade(row, patch, tmp, name):
    if not patch.strip():
        return False, "The patch is empty."
    tmp = Path(tmp)
    issue = row["instance_id"]
    (tmp / "data.json").write_text(json.dumps([row]))
    (tmp / "patch.json").write_text(json.dumps([{"instance_id": issue, "model_name_or_path": "agent", "model_patch": patch}]))
    p = subprocess.run([sys.executable, "-m", "swebench.harness.run_evaluation", "-d", "data.json", "-p", "patch.json", "-id", name,
                        "-i", issue, "--max_workers", "1", "-t", "1200"], cwd=tmp, capture_output=True, text=True,
                       env={k: v for k, v in os.environ.items() if k != "CLAUDE_CODE_OAUTH_TOKEN"})
    logs = tmp / "logs" / "run_evaluation" / name / "agent" / issue
    output = logs / "test_output.txt"
    text = output.read_text(errors="replace") if output.exists() else ""
    if (logs / "report.json").exists():
        return json.loads((logs / "report.json").read_text())[issue]["resolved"], text
    if "Test timed out" in p.stdout or "Patch Apply Failed" in p.stdout:
        return False, text
    log = logs / "run_instance.log"
    reason = log.read_text(errors="replace") if log.exists() else p.stdout + p.stderr
    raise RunError(f"The official tests did not finish. {reason.strip()[-800:]}")


def private():
    p = subprocess.run(["claude", "auth", "status", "--json"], capture_output=True, text=True)
    email = json.loads(p.stdout or "{}").get("email")
    return [x for x in (os.environ.get("CLAUDE_CODE_OAUTH_TOKEN"), email) if x]


def save(out, files):
    words = private()
    for name, text in files.items():
        if SECRET.search(text) or any(w.lower() in text.lower() for w in words):
            raise RunError(f"{name} holds a secret or the account email, so nothing was saved.")
    out.mkdir(parents=True, exist_ok=True)
    for name, text in files.items():
        (out / name).write_text(text)


def run(stage, name, out):
    s = STAGES[stage]
    agent, issue, mem, n = parse(stage, name)
    row = data.instance(issue, s.round)
    chunk = chunk_for(stage, row, mem)
    prompt = prompt_for(row, chunk)
    container = f"bench-{name}"
    with tempfile.TemporaryDirectory() as tmp:
        try:
            base = start(row["image"], container)
            events = claude(agent, prompt, container, tmp)
            result = check(events, agent)
            patch = patch_of(container, base)
        finally:
            docker("rm", "-f", container, check=False)
        passed, tests = grade(row, patch, tmp, name)
        real = {"real_fix": int(grade(row, row["patch"], tmp, f"{name}-real")[0])} if s.part == "screen" else {}
    steps = steps_of(events)
    edit = {"edit": first_edit(row["image"], container, steps) if passed else ""} if stage == "fill5" else {}
    use = result["modelUsage"][AGENTS[agent]]
    tokens = {"input": use["inputTokens"] + use["cacheCreationInputTokens"], "cached": use["cacheReadInputTokens"], "output": use["outputTokens"]}
    record = {"agent": agent, "issue": issue, "memory": mem, "try": n, "passed": int(passed), "steps": len(steps), "tokens": sum(tokens.values()),
              "minutes": round(result["duration_ms"] / 60000, 1), "chunk": chunk["id"] if chunk else "", **tokens, **real, **edit}
    transcript = {"model": AGENTS[agent], "claude_code": CLAUDE_CODE, "effort": EFFORT, "end": result["subtype"],
                  "image": docker("image", "inspect", "-f", "{{index .RepoDigests 0}}", row["image"]).strip(), "steps": steps, "answer": result.get("result", "")}
    files = {"row.json": json.dumps(record, indent=2) + "\n", "transcript.json": json.dumps(transcript, indent=2, ensure_ascii=False) + "\n",
             "prompt.txt": prompt, "patch.diff": patch, "tests.txt": tests}
    if passed and s.part == "memory" and s.memory:
        files["chunks.jsonl"] = memory.dump(memory.split(agent, issue, row["problem_statement"], steps))
    save(Path(out) / name, files)
    return record


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("stage", choices=STAGES)
    p.add_argument("run")
    p.add_argument("--out", default="out")
    a = p.parse_args()
    try:
        print(json.dumps(run(a.stage, a.run, a.out)))
    except RunError as e:
        raise SystemExit(f"{a.run} has no result. {e} Start the run again.")
