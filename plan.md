# MATM retrieval for agent-ctx

| | |
|---|---|
| Paper | To Eun Kim, Xuhong He, Dishank Jain, Ambuj Agrawal, Negar Arabzadeh, Fernando Diaz. Multi-Agent Transactive Memory. arXiv 2606.19911v3, 28 Nov 2026, EACL 2027 Findings |
| Code | github.com/kimdanny/matm, commit a90e008, 21 Nov 2026, read only, not run |
| agent-ctx | /Users/sohanb/code/projects/agent-ctx, commit 140ed45 |
| Question | does the MATM gain hold for coding agents that share one agent-ctx memory |

## 1 MATM parts on agent-ctx

| MATM part | Paper | agent-ctx today | Data needed | Baseline | Metric |
|---|---|---|---|---|---|
| Shared repository, producers write trajectories, consumers retrieve | §3 | one memory file, items from 5 agent products, docs/format.md | every card and handoff of every project | recall, current project plus named | hit@1, then SR |
| Producer identity | §3.2, App J | origin.agent, origin.model, origin.via | as stored | recall, origin unused | reranker weight, effective producers per App H |
| Consumer identity | §3.2 | caller agent known at recall, not stored | consumer id per recall | recall, consumer unused | SR per consumer, mean over consumers per §4.3 |
| State conditioned key, task plus last l steps plus current observation, value is the next l steps, l = 5 | §3.1, §4.3 | hook events per session, prompt, edit, command with exit status, stop. Query is the prompt alone | session events before the prompt | recall, prompt only | hit@k, MRR@10 |
| Index only successful continuations, θ = 1 | §3.1, §4.1 | failures kept as dead_ends, open, "exit failed" | success label per card | recall, all cards | noise@1 |
| First stage, E5-Base dense, top 20 | §4.3 | BM25 with K1 1.2, B 0.75, stems, synonyms, typo fix, thresholds, recency, top 3 of the project, top 2 per named project | none | recall, rankItems in core/src/rank.ts | hit@k, nDCG@10 |
| LTRT reranker, 44 features in 6 groups, FFN, LambdaMART, SVMRank | §3.2, §4.2, App J | none | label per candidate | recall, no reranker | hit@1, nDCG@10 as in App K |
| Label by marginal utility, score with the chunk minus score without | §3.2, §4.2, Alg 1 | none | consumer reruns per candidate | recall, settings tuned on corpus2.ts labels per AGENTS.md | the label itself |
| RetrievalPlanner decides at each step whether to retrieve | §4.3, App U.1 | prompts under 15 chars skipped, thresholds return nothing, tool call on demand | tasks with no right memory | recall, thresholds and the 15 char rule | noise@1, empty rate |
| Scope, full, same task type, cross task type | §5.4, Table 2 | current project, other projects only when named in the query | project key per item | recall, current project | hit@1 per scope |
| Memory size 10 to 100 percent | §5.5 | store cap 10 MiB, folding from 80 percent | nested subsets per producer | recall on the same subsets | hit@1 per size |
| Cost per success | §5.1, App P | 2,400 chars per call, 600 per item, core/src/model.ts | chars or tokens injected | recall, up to 2,400 chars | tokens per success |

agent-ctx sources. Item fields and caps in docs/format.md. Auto card and auto handoff from hook events in core/src/events.ts and service/src/engine.ts rebuild. Hook hosts claude-code and codex in core/src/recall.ts. First prompt of a session gets the newest handoff, the rules and 3 recent cards. Every later prompt of 15 chars or more is the query, service/src/engine.ts. Up to 400 items per project in the pool, service/src/engine.ts.

## 2 Key fields used in E0

| Field | Query side | Memory side, card | Memory side, handoff |
|---|---|---|---|
| goal | prompt | goal, prompts | goal |
| state | failing command with exit status, last edited file | commands, changed paths | files, check |
| context | earlier edits and commands of the session | decisions with why, dead_ends, open, last | done, next, question |

Same four fields as parse_query_components in ltr/runtime_features.py of the MATM code.

## 3 Stages

| Stage | Test set | Methods | Metric | State |
|---|---|---|---|---|
| E0 | made up memories, 5 seeds, 424 items per seed on average, 8 projects, 5 agents, 16 topics with 2 held out, 180 test and 150 train tasks per seed | 7, table 4 | hit@k, recall@k, MRR@k, nDCG@k, noise@1, RPP proxy | done, results/ |
| E1 | agent-ctx core/test/corpus2.ts, 172 items, 4 projects, 120 labeled queries, 15 want an item of another project, 30 want nothing. corpus3 and corpus4 stay blind per AGENTS.md | agent-ctx recall, bm25_full, matm_single | found, precision@3, empty correct from core/test/precision.ts, plus hit@1 | next, Sohan runs it |
| E2 | Sohan's own memory, on his computer only, nothing leaves it | same as E1 plus matm_rerank | hit@k, noise@1 | needs labels, question 3 |
| E3 | coding tasks with tests deciding success, train and test split as in §4 | no retrieval, agent-ctx recall, MATM single stage, MATM rerank | SR, steps as tool calls, RPP per App B, tokens per success per App P | design, cost unknown |

E3 build. Memory from at least 3 agent products with agent-ctx installed, train split only, as in §4.1. Labels by Alg 1 with T = 1 and ranks 1, 5, 10, 15, 20 as in §4.2. Five allocation offsets as in §4.3 and App F.

## 4 E0 numbers

5 seeds, 750 tasks with a right memory, 150 with none. Means over seeds.

| Method | Retrieval | hit@1 same project | hit@1 cross project | hit@1 named project | hit@1 all | noise@1 no memory | chars per call |
|---|---|---|---|---|---|---|---|
| agentctx_hook | agent-ctx recall as the hook runs it | 0.420 | 0 | 0.393 | 0.247 | 0.053 | 254 |
| agentctx_tool | recall tool call, hits then topic ids | 0.750 | 0 | 0.693 | 0.439 | 1.000 | 1116 |
| bm25_project | BM25 on the prompt, current project | 0.633 | 0 | 0 | 0.253 | 1.000 | 551 |
| bm25_full | BM25 on the prompt, all projects | 0.650 | 0.553 | 0.640 | 0.609 | 1.000 | 637 |
| matm_single | BM25 on prompt plus session state, all projects | 0.637 | 0.530 | 0.600 | 0.587 | 1.000 | 635 |
| matm_rerank | top 20 of matm_single, pairwise hinge reranker, 41 features | 0.920 | 0.887 | 0.940 | 0.911 | 1.000 | 686 |
| matm_rerank_xtopic | same, reranker trained on the other half of the topics | 0.873 | 0.830 | 0.867 | 0.855 | 1.000 | 683 |

Shows

- Python port equals agent-ctx recall. 900 of 900 tasks with identical delivered lists in the hook and tool paths, 3,020 of 3,020 identical token lists, results/parity.csv
- recall reads another project only when the query names it, core/src/recall.ts. Cross project hit@1 of 0 is by construction
- all project scope costs nothing on same project tasks here. bm25_full minus bm25_project +0.017, 95% CI -0.020 to +0.053, results/diff.csv
- session state in the query. hit@1 -0.023, CI -0.056 to +0.013. hit@3 0.800 against 0.728, results/retrieval.csv
- reranker over matm_single +0.324 hit@1, CI 0.288 to 0.359. Topics unseen in training +0.268, CI 0.231 to 0.303
- consumer one hot and query features get weight 0.000 in a pairwise linear ranker, results/features.csv
- top 1 retrieval always injects a memory. noise@1 1.000 on no memory tasks against 0.053 for agentctx_hook, which returns nothing on 0.947 of them, results/cost.csv
- effective producers 4.19 in the index, 3.98 to 4.66 in top 1 retrievals, results/effective.csv
- index size 10 to 100 percent. matm_single hit@1 0.229 to 0.587, share of tasks with a right memory left 0.364 to 1.000, results/scaling.csv

Does not show

- anything about real coding agents. No agent run, no SR, no steps
- a reranker gain that would transfer. Top weights d_failed -0.73, d_len +0.53, both planted by the generator. Labels come from generator truth in place of marginal utility per §4.2
- stable absolute values. agentctx_hook same project hit@1 0.403, 0.420, 0.660 for disjoint, mixed and shared phrasing, results/sensitivity.csv
- RPP as defined. App B compares agent runs. Here success is a right memory within k and steps is the rank of the first right memory, results/rpp.csv
- dense retrieval. BM25 stands in for E5-Base of §4.3

## 5 Open questions for To Eun

1. Share of cross project tasks. The E0 gain over agent-ctx comes from tasks whose right memory sits in another project. §5.4 has cross task type retrieval above no retrieval on ALFWorld, 0.599 against 0.471. Measure that share first, in E2?
2. Same project memories resemble the near duplicate oracle of App O, same task and same environment. Keep them for coding, where repeats inside one repo are common, or exclude them as in App O?
3. Labels. Marginal utility needs consumer reruns per candidate, §4.2. Acceptable cheaper proxy for coding, such as a later session editing a file the memory changed, or labels by Sohan?
4. Failures. agent-ctx keeps dead ends and failed commands. MATM indexes successes only and leaves failures to future work, §3.1 and Limitations. Negative signal, feature, or drop?
5. Personalization. A feature constant over the candidates of one query cancels in a pairwise linear ranker, E0 weights 0.000. Table 6 lists a consumer agent ID. Interaction features, or one ranker per consumer?
6. Shipped LTR data at a90e008. ltr/data_out/alfworld/ltr_train.tsv has 300 rows, 60 query ids, integer labels 0 to 10. The WebArena file has 469 rows, 346 query ids. §4.2 gives 3,550 and 290 tuples with label s minus s_base. traj_retrieval/evaluation/ltr_data/generate_disagreements.py adds +1 or -1 per disagreeing pair of runs. Which labels trained the Table 1 rerankers?
7. Consumer column. The shipped TSVs hold 12 source columns, 11 benchmark scores and the context window, and 29 and 30 agent_type one hot columns read from the stored chunk row, so they name the producer. No column names the consumer. Added elsewhere?
8. When to retrieve. agent-ctx returns nothing below its thresholds. MATM injects a chunk unless the RetrievalPlanner skips the step, §4.3. Compare the two by RPP in E3?
9. Step windows. agent-ctx keeps one card per session, MATM indexes windows of l = 5 steps, §3.1. Worth keeping raw session events to build windows?
10. Tasks for E3. SWE-bench pairs GitHub issues from 12 Python repositories with tests that decide success, Jimenez et al., ICLR 2024. Good fit, or tasks from Sohan's own repos?
11. Budget. LLM calls for the paper cost about 2,000 USD, App S. Shared runs or credits possible for E3?
