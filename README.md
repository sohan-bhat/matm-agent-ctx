# matm-agent-ctx

MATM style retrieval on made up agent-ctx memories, with agent-ctx recall as the baseline.

## Install

    uv venv .venv --python 3.13
    uv pip install --python .venv/bin/python -e ".[dev]"

## Commands

    .venv/bin/python -m pytest -q
    .venv/bin/python -m matmctx.run --seeds 5
    .venv/bin/python -m matmctx.parity 0 1 2 3 4
    AGENT_CTX_REPO=../agent-ctx node tools/lists.mjs

Built by [Sohan Bhat](https://sohanbhat.me/).
