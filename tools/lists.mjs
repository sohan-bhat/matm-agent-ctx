import { writeFileSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const here = dirname(fileURLToPath(import.meta.url));
const repo = resolve(process.env.AGENT_CTX_REPO ?? resolve(here, '../../agent-ctx'));
const out = process.argv[2] ?? resolve(here, '../matmctx/agentctx_lists.json');
const t = await import(`${repo}/core/src/text.ts`);
writeFileSync(out, JSON.stringify({ STOP_LISTS: t.STOP_LISTS, FULL_LISTS: t.FULL_LISTS, GROUPS: t.GROUPS }) + '\n');
