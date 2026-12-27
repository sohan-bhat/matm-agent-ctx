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

Round 2 uses 40 harder bugs, keeps the bugs Haiku fixes 1 to 3 times out of 4, and tests 5 times per bug.

    .venv/bin/python -m bench.pick screen
    gh workflow run round2.yml -f stage=screen2
    git pull
    .venv/bin/python -m bench.table screen2
    .venv/bin/python -m bench.pick lock
    git add bench/round2 && git commit -m "Lock round 2 bugs" && git push
    gh workflow run round2.yml -f stage=fill2
    gh workflow run round2.yml -f stage=test2
    git pull
    .venv/bin/python -m bench.table test2
    .venv/bin/python -m bench.report test2

Round 3 pairs each test bug with an older bug whose fix changed the same function, and tests no memory, the word-match memory from round 2 and a memory picked by hand with the real fixes. Both memories leave out steps with a line that only the newer fix has.

    .venv/bin/python -m bench.pair
    gh workflow run round3.yml -f stage=screen3
    git pull
    .venv/bin/python -m bench.table screen3
    .venv/bin/python -m bench.hand fill
    git add bench/round3 && git commit -m "Add the older bugs" && git push
    gh workflow run round3.yml -f stage=fill3 -f match=off-1
    gh run download RUN_ID --dir runs
    .venv/bin/python -m bench.hand lock runs sonnet-10939-off-1
    git add bench/round3 && git commit -m "Lock round 3 pairs" && git push
    gh workflow run round3.yml -f stage=test3
    git pull
    .venv/bin/python -m bench.table test3
    .venv/bin/python -m bench.report test3

Round 4 tests the word-match memory against no memory and a random memory, with 10 tries per bug. The test holds newer bugs that Haiku fixed in 1 of 2 tries and 11 bugs from round 3, and leaves out bug 8630, because all usable memory for that bug comes from one older bug. The main result is word-match memory minus no memory, and the table shows only the number of finished runs until all runs are done. One start holds at most 256 runs, so start each stage until no runs are left.

    .venv/bin/python -m bench.draw screen
    git add bench/round4 && git commit -m "Save the screening order" && git push
    gh workflow run round4.yml -f stage=screen4
    git pull
    .venv/bin/python -m bench.table screen4
    .venv/bin/python -m bench.draw lock
    git add bench/round4 && git commit -m "Lock round 4 bugs" && git push
    gh workflow run round4.yml -f stage=test4
    git pull
    .venv/bin/python -m bench.table test4
    .venv/bin/python -m bench.report test4

Round 5 measures how much a memory from the same bug helps, and uses the 28 round 4 bugs that Haiku fixed 7 times or fewer out of 10 with no memory. Sonnet tries each bug 4 times, and the lowest numbered passing try with a step before the first source edit gives two memories. The first memory holds up to 5 steps right before that edit, and the second memory holds the same steps with the final patch. A bug with no such try is dropped. The lock stops if the steps show a line that the final patch or the official fix adds and the old code does not have. Both memories come from the same bug, so the result is an upper limit and not a MATM result. The table shows only the number of finished runs until all runs are done.

    .venv/bin/python -m bench.same fill
    git add bench/round5 && git commit -m "Save the 28 bugs" && git push
    gh workflow run round5.yml -f stage=fill5
    gh run download RUN_ID --dir runs
    git pull
    .venv/bin/python -m bench.table fill5
    .venv/bin/python -m bench.same lock runs
    git add bench/round5 && git commit -m "Lock same-bug memories" && git push
    gh workflow run round5.yml -f stage=test5
    git pull
    .venv/bin/python -m bench.table test5
    .venv/bin/python -m bench.report test5

One run on this computer needs Docker and a signed in Claude Code 2.1.358.

    uv pip install --python .venv/bin/python -e ".[bench]"
    .venv/bin/python -m bench.run fill haiku-10880-off-1
