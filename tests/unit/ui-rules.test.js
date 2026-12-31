import { describe, expect, it } from 'vitest';
import { parseRules } from '../../src/engine/rules.js';
import { reportSections, rulesFromForm } from '../../public/rules.js';

describe('rules form', () => {
  it('sends nothing when the form is empty', () => {
    expect(rulesFromForm({ keep: ' \n', ban: '', type: '', range: '', ending: '', strict: true })).toBeUndefined();
  });

  it('reads one word a line and an arrow as the wording to use', () => {
    const rules = rulesFromForm({ keep: '본사\n\n 안전관리자 ', ban: '솔루션\n적습니다 → 기재합니다\n~을 통해 -> 로\n가정=>', type: 'contract-local', strict: false });
    expect(rules).toEqual({ keep: ['본사', '안전관리자'], contract: 'local', range: 'spelling', strict: false,
      ban: ['솔루션', { term: '적습니다', use: '기재합니다' }, { term: '~을 통해', use: '로' }, '가정'] });
  });

  it('makes rules the server accepts', () => {
    const rules = rulesFromForm({ keep: '본사', ban: '적습니다 → 기재합니다', type: 'contract-private', strict: true });
    expect(parseRules(rules)).toEqual({ version: 1, keep: ['본사'], ban: [{ term: '적습니다', use: '기재합니다' }], contract: 'private', range: 'spelling', strict: true });
    expect(parseRules(rulesFromForm({ keep: '', ban: '', type: 'blog', range: '', ending: 'haeyo', strict: true })))
      .toEqual({ version: 1, keep: [], ban: [], documentType: 'blog', ending: 'haeyo', strict: true });
  });
});

describe('rules report', () => {
  const empty = { left: [], leftTotal: 0, basis: [], basisTotal: 0, plain: [], plainTotal: 0 };

  it('has a section only for what was found', () => {
    expect(reportSections(empty)).toEqual([]);
    const sections = reportSections({ ...empty, left: [{ term: '솔루션', sentence: '솔루션을 고른다.', use: '해결책' }, { term: '가정', sentence: '가정한다.' }], leftTotal: 7,
      basis: [{ term: '지체상금', expected: '지연배상금', sentence: '지체상금을 낸다.' }], basisTotal: 1 });
    expect(sections.map(section => section.title)).toEqual(['남은 금지어 7곳', '다른 법의 용어 1곳']);
    expect(sections[0].items).toEqual([{ words: '솔루션 → 해결책', sentence: '솔루션을 고른다.' }, { words: '가정', sentence: '가정한다.' }]);
    expect(sections[0].rest).toBe(5);
    expect(sections[1].rest).toBe(0);
    expect(reportSections({ ...empty, style: [{ term: '씁니다', sentence: '표에 씁니다.' }], styleTotal: 1 }))
      .toEqual([{ title: '보고서 말투로 바꾸지 못한 말 1곳', rest: 0, items: [{ words: '씁니다', sentence: '표에 씁니다.' }] }]);
  });
});
