# bench

Django bugs fixed by Claude Code with and without MATM shared memory

## Install

    uv venv .venv --python 3.13
    uv pip install --python .venv/bin/python -e ".[dev]"
    claude setup-token
    gh secret set CLAUDE_CODE_OAUTH_TOKEN

## Commands

    gh workflow run fill.yml
    gh workflow run test.yml
    git pull
    .venv/bin/python -m bench.table
    .venv/bin/python -m bench.report

Start fill.yml until all 20 memory runs have a result and then test.yml until all 120 test runs have a result, because each start skips finished runs.

One run on this computer needs Docker and a signed in Claude Code 2.1.358.

    uv pip install --python .venv/bin/python -e ".[bench]"
    .venv/bin/python -m bench.run haiku-10880-off-1
