import { readFileSync, writeFileSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const here = dirname(fileURLToPath(import.meta.url));
const repo = resolve(process.env.AGENT_CTX_REPO ?? resolve(here, '../../agent-ctx'));
const { recall } = await import(`${repo}/core/src/recall.ts`);
const { rankItems, namedProjects } = await import(`${repo}/core/src/rank.ts`);
const { tokens, joinPhrases } = await import(`${repo}/core/src/text.ts`);

const input = JSON.parse(readFileSync(process.argv[2], 'utf8'));
const byProject = new Map();
for (const i of input.items) {
  const list = byProject.get(i.project) ?? [];
  list.push(i);
  byProject.set(i.project, list);
}
const cases = input.cases.map((c) => {
  const own = byProject.get(c.project) ?? [];
  const pool = own.filter((i) => i.kind === 'card' || i.kind === 'handoff');
  const keys = namedProjects(c.query, input.projects, c.project);
  const named = keys.flatMap((k) => byProject.get(k) ?? []);
  const items = [...own, ...named];
  const base = { project: c.project, items, projects: input.projects, query: c.query, first: false, seen: [], now: c.now };
  const hook = recall({ ...base, tool: false });
  const tool = recall({ ...base, tool: true });
  return {
    id: c.id,
    rank: rankItems(pool, c.query, c.now).map((h) => h.item.id),
    hook: hook.delivered,
    tool: tool.delivered,
    extra: tool.others ?? tool.topics ?? [],
  };
});
const toks = (input.texts ?? []).map((t) => tokens(joinPhrases(t)));
writeFileSync(process.argv[3], JSON.stringify({ cases, tokens: toks }));
