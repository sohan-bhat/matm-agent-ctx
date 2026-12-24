CLAUDE_CODE = "2.1.358"
AGENTS = {"haiku": "claude-haiku-5-5", "sonnet": "claude-sonnet-5-6"}
EFFORT = "medium"
MAX_TURNS = 60
AGENT_MINUTES = 45
COMMAND_SECONDS = 300
OUTPUT_CHARS = 10000
TRIES = 3
CHUNK_STEPS = 5
CHUNK_COMMAND_CHARS = 2000
CHUNK_OUTPUT_CHARS = 1000

SYSTEM = """You are a software engineer who fixes bugs in Django. The repository is at /testbed. The bash tool runs a command in a container that holds the repository, and the container has no network. Every command starts a new shell in /testbed, so cd and variables do not carry over to the next command."""

PROMPT = """Fix this issue in the Django repository at /testbed.

<issue>
{issue}
</issue>

{memory}Change the source code only, because other tests will check the fix. Check the fix yourself before you finish. Nobody can answer questions, so make your own choices, and stop when the issue is fixed."""

MEMORY = """<memory>
A coding agent took the steps below while fixing an earlier Django issue, and the fix passed the tests. Use the steps as a reference where helpful.

Earlier issue
{title}

{steps}
</memory>

"""
