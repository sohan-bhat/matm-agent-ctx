import json
import os
import subprocess
import sys
import time

from .config import COMMAND_SECONDS, OUTPUT_CHARS

NAME = "box"
TOOL = {
    "name": "bash",
    "description": f"Run a bash command in /testbed and return the output. A command stops after {COMMAND_SECONDS} seconds, and an output over {OUTPUT_CHARS} characters loses the middle.",
    "inputSchema": {
        "type": "object",
        "properties": {"command": {"type": "string", "description": "The bash command"}},
        "required": ["command"],
        "additionalProperties": False,
    },
}


def cut(text, limit):
    if len(text) <= limit:
        return text
    half = limit // 2
    return f"{text[:half]}\n[{len(text) - 2 * half} characters cut]\n{text[-half:]}"


def read(pipe):
    half = OUTPUT_CHARS // 2
    first, last, size = b"", b"", 0
    while part := pipe.read1(65536):
        size += len(part)
        first += part[:max(0, 4 * OUTPUT_CHARS - len(first))]
        last = (last + part)[-4 * half:]
    if size == len(first):
        return cut(first.decode("utf-8", "replace"), OUTPUT_CHARS)
    return f"{first.decode('utf-8', 'replace')[:half]}\n[{size - 2 * half} characters cut]\n{last.decode('utf-8', 'replace')[-half:]}"


def bash(box, command):
    script = "source /opt/miniconda3/bin/activate testbed\n" + command
    start = time.monotonic()
    p = subprocess.Popen(
        ["docker", "exec", "-w", "/testbed", "-e", "PAGER=cat", "-e", "GIT_PAGER=cat", "-e", "LANG=C.UTF-8", box,
         "timeout", "-k", "5", str(COMMAND_SECONDS), "bash", "-c", script],
        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    text = read(p.stdout)
    code = p.wait()
    if code in (124, 137) and time.monotonic() - start >= COMMAND_SECONDS:
        text += f"\n[stopped after {COMMAND_SECONDS} seconds]"
    elif code:
        text += f"\n[exit code {code}]"
    return text.strip() or "[no output]"


def answer(msg, box):
    method = msg.get("method")
    if method == "initialize":
        return {"protocolVersion": msg["params"]["protocolVersion"], "capabilities": {"tools": {}}, "serverInfo": {"name": NAME, "version": "1"}}
    if method == "ping":
        return {}
    if method == "tools/list":
        return {"tools": [TOOL]}
    if method == "tools/call":
        return {"content": [{"type": "text", "text": bash(box, msg["params"]["arguments"]["command"])}]}
    raise ValueError(f"Unknown method {method}")


def main():
    box = os.environ["BENCH_BOX"]
    for line in sys.stdin:
        msg = json.loads(line)
        if "id" not in msg:
            continue
        reply = {"jsonrpc": "2.0", "id": msg["id"]}
        try:
            reply["result"] = answer(msg, box)
        except Exception as e:
            reply["error"] = {"code": -32603, "message": f"{type(e).__name__} {e}"}
        sys.stdout.write(json.dumps(reply) + "\n")
        sys.stdout.flush()


if __name__ == "__main__":
    main()
