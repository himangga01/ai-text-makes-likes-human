import { describe, expect, it } from 'vitest';
import { parseRules, rulesProblem } from '../../src/engine/rules.js';

describe('owner terms of a job', () => {
  it('is nothing when there is nothing to apply', () => {
    for (const value of [undefined, null, {}, { keep: [], ban: [] }]) expect(parseRules(value)).toBeUndefined();
  });

  it('trims and deduplicates words and accepts both ban spellings', () => {
    expect(parseRules({ keep: [' 본사 ', '본사'], ban: ['솔루션', { term: '적습니다 ', use: ' 기재합니다' }], contract: 'local' }))
      .toEqual({ version: 1, keep: ['본사'], ban: [{ term: '솔루션' }, { term: '적습니다', use: '기재합니다' }], contract: 'local', range: 'spelling', strict: true });
    expect(parseRules({ keep: ['본사'], strict: false })?.strict).toBe(false);
    // A replacement may be one syllable: 실험을 통해 → 실험으로.
    expect(parseRules({ ban: [{ term: '~을 통해', use: '로' }] })?.ban).toEqual([{ term: '~을 통해', use: '로' }]);
  });

  it.each([
    ['본사'], [{ keep: '본사' }], [{ keep: ['가'] }], [{ keep: ['나'.repeat(61)] }], [{ keep: ['본사\n지사'] }], [{ keep: [3] }],
    [{ ban: [{ use: '말' }] }], [{ ban: [{ term: '솔루션', extra: 1 }] }], [{ contract: 'federal' }], [{ keep: ['본사'], strict: 'yes' }],
    [{ keep: ['본사'], other: 1 }], [{ keep: Array.from({ length: 301 }, (_, index) => `낱말${index}`) }], [{ keep: ['솔루션'], ban: ['솔루션'] }],
    [{ keep: ['통해서'], ban: ['~통해서'] }]
  ])('refuses %j with a Korean message that never repeats a word', value => {
    let message = '';
    try { parseRules(value); } catch (error) { message = (error as Error).message; }
    expect(message).toMatch(/[가-힣]/u);
    expect(message).not.toContain('솔루션');
    expect(message).not.toContain('본사');
  });

  // An agent writes a banned word the way the page shows it. Read as one long term it matched nothing, and nothing said so.
  it('reads a replacement written behind an arrow, as the page does', () => {
    expect(parseRules({ ban: ['솔루션 → 방법', '적습니다->기재합니다', '당해 => 해당', '시너지 →'] })?.ban).toEqual([
      { term: '솔루션', use: '방법' }, { term: '적습니다', use: '기재합니다' }, { term: '당해', use: '해당' }, { term: '시너지' }]);
    expect(() => parseRules({ ban: ['→ 방법'] })).toThrow('금지어');
    expect(() => parseRules({ ban: ['솔루션 → 방법 → 해결책'] })).toThrow('화살표');
  });

  it('takes a kind of text, a range and an ending, and corrects only the spelling of a contract', () => {
    expect(parseRules({ documentType: 'report', range: 'wording', ending: 'keep' })).toEqual({ version: 1, keep: [], ban: [], strict: true, documentType: 'report' });
    expect(parseRules({ documentType: 'safety' })?.documentType).toBe('safety');
    expect(parseRules({ range: 'spelling', ending: 'nominal' })).toMatchObject({ range: 'spelling', ending: 'nominal' });
    expect(parseRules({ range: 'wording', ending: 'keep' })).toBeUndefined();
    expect(parseRules({ contract: 'local' })).toMatchObject({ contract: 'local', range: 'spelling' });
    for (const bad of [{ documentType: 'poem' }, { range: 'all' }, { ending: '반말' }, { contract: 'local', documentType: 'blog' }, { contract: 'local', range: 'wording' }]) {
      expect(() => parseRules(bad)).toThrow();
    }
  });

  it('works only on Super Sejong and not at the paragraph rewrite strength', () => {
    const rules = parseRules({ keep: ['본사'] })!;
    expect(rulesProblem(rules, 'v2', 'strong')).toBeUndefined();
    expect(rulesProblem(undefined, 'legacy', 'rewrite')).toBeUndefined();
    expect(rulesProblem(rules, 'legacy', 'strong')).toContain('슈퍼세종엔진');
    expect(rulesProblem(rules, 'v2', 'rewrite')).toContain('다시쓰기');
  });
});
