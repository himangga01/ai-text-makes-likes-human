import { execFileSync } from 'node:child_process';
import { expect, it } from 'vitest';
import { checkDirectTextFidelity } from '../../src/engine/direct-text-fidelity.js';

// Engine 2.5.x entries ask for edits the direct-text preservation check may reject. Those must be in
// DIRECT_TEXT_REJECTED (engine_runtime/lexical_check.py), or one such hint costs the whole first attempt.
// When an engine update adds entries, this test names the ones to add.
const PROBE = `
import json, re, sys
sys.path.insert(0, "engine_runtime")
import lexical_check as L
rows = []
for e in L._layer(L.DEFAULT_VENDOR).load_lexicon()["entries"]:
    pairs = {p for how in e["how"].values() for p in re.findall(r'["“]([^"”]+)["”]\\s*→\\s*["“]([^"”]+)["”]', how or "")}
    for before, after in sorted(pairs):
        rows.append({"id": e["id"], "before": before, "after": after, "excluded": e["id"] in L.DIRECT_TEXT_REJECTED,
                     "nouns": L.lexical_check(before)["replaceableNouns"]})
print(json.dumps(rows))
`;
// Conditional entries from 2.4.x, sent since 0.5.4; their examples are fragments, not sentences.
const EARLIER = new Set(['X-12', 'X-15', 'X-16']);

it('leaves out of direct text exactly the lexicon entries whose example edit the preservation check rejects', () => {
  const python = process.env.PYTHON_COMMAND ?? (process.platform === 'win32' ? 'python' : 'python3');
  const rows = JSON.parse(execFileSync(python, ['-c', PROBE], { encoding: 'utf8', env: { ...process.env, PYTHONUTF8: '1', PYTHONDONTWRITEBYTECODE: '1' } })) as
    Array<{ id: string; before: string; after: string; excluded: boolean; nouns: string[] }>;
  expect(rows.length).toBeGreaterThan(80);
  const rejected = new Set(rows.filter(row => checkDirectTextFidelity(row.before, row.after, row.nouns).violations > 0).map(row => row.id));
  const ids = [...new Set(rows.map(row => row.id))].filter(id => !EARLIER.has(id));
  expect(ids.filter(id => rejected.has(id))).toEqual(ids.filter(id => rows.some(row => row.id === id && row.excluded)));
}, 30_000);
