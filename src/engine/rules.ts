import type { RewriteStrength } from './rewrite-policy.js';

/** The owner's terms of one job: words that must stay, words not to use, and the contract word lock. The meaning of each
 * field and the matching live in engine_runtime/sejong/terms.py; this side checks the shape before a job starts, so a
 * mistake costs no model call. Messages are shown to the user and never repeat a word that was sent. */
export const CONTRACT_BASES = [
  { id: 'national', label: '국가계약' }, { id: 'local', label: '지방계약' }, { id: 'private', label: '민간 계약' }
] as const;
export type ContractBasis = typeof CONTRACT_BASES[number]['id'];
export interface BanRule { term: string; use?: string }
export interface RewriteRules { version: 1; keep: string[]; ban: BanRule[]; contract?: ContractBasis; strict: boolean }

/** What finalize lists beside the text (engine_runtime/sejong/terms.py report): nothing in it was changed. */
export interface RulesFindings {
  left: Array<{ term: string; sentence: string; use?: string }>;
  leftTotal: number;
  basis: Array<{ term: string; expected: string; sentence: string }>;
  basisTotal: number;
  plain: Array<{ term: string; plain: string; sentence: string }>;
  plainTotal: number;
}

const MAX_WORDS = 300, MIN_CHARS = 2, MAX_CHARS = 60;
/** Room for both lists at their limits, written as JSON. */
export const MAX_RULES_BYTES = 256 * 1024;

function word(value: unknown, label: string, shortest = MIN_CHARS): string {
  if (typeof value !== 'string') throw new Error(`${label}은 글자로 적어 주세요.`);
  const trimmed = value.trim();
  const length = Array.from(trimmed).length;
  if (length < shortest || length > MAX_CHARS || /[\u0000-\u001f]/u.test(trimmed)) {
    throw new Error(`${label}은 한 줄에 ${shortest}자 이상 ${MAX_CHARS}자 이하로 적어 주세요.`);
  }
  return trimmed;
}

/** A banned word written as one line: `솔루션`, or `솔루션 → 방법` as on the page (public/rules.js). */
function banLine(value: unknown): BanRule {
  const [term, use, ...rest] = typeof value === 'string' ? value.split(/→|=>|->/u) : [value];
  if (rest.length) throw new Error('금지어 한 줄에는 화살표를 하나만 넣어 주세요.');
  return { term: word(term, '금지어'), ...(typeof use === 'string' && use.trim() ? { use: word(use, '바꿀 말', 1) } : {}) };
}

function list(value: unknown, label: string): unknown[] {
  if (value === undefined || value === null) return [];
  if (!Array.isArray(value)) throw new Error(`${label}은 목록으로 보내 주세요.`);
  if (value.length > MAX_WORDS) throw new Error(`${label}은 ${MAX_WORDS}개까지 넣을 수 있습니다.`);
  return value;
}

/** The rules of a job, or undefined when there is nothing to apply. */
export function parseRules(value: unknown): RewriteRules | undefined {
  if (value === undefined || value === null) return undefined;
  if (typeof value !== 'object' || Array.isArray(value)) throw new Error('규칙 형식을 확인해 주세요.');
  const input = value as Record<string, unknown>;
  if (Object.keys(input).some(key => !['version', 'keep', 'ban', 'contract', 'strict'].includes(key)) ||
      (input.version !== undefined && input.version !== 1)) {
    throw new Error('규칙에는 keep, ban, contract, strict만 넣을 수 있습니다.');
  }
  const keep = [...new Set(list(input.keep, '지킬 낱말').map(item => word(item, '지킬 낱말')))];
  const ban = new Map<string, BanRule>();
  for (const item of list(input.ban, '금지어')) {
    let rule: BanRule;
    if (item && typeof item === 'object' && !Array.isArray(item)) {
      const entry = item as Record<string, unknown>;
      if (Object.keys(entry).some(key => key !== 'term' && key !== 'use')) throw new Error('금지어에는 term과 use만 넣을 수 있습니다.');
      rule = { term: word(entry.term, '금지어'), ...(entry.use === undefined || entry.use === null ? {} : { use: word(entry.use, '바꿀 말', 1) }) };
    } else rule = banLine(item);
    if (!ban.has(rule.term)) ban.set(rule.term, rule);
  }
  const { contract, strict } = input;
  if (contract !== undefined && contract !== null && !CONTRACT_BASES.some(basis => basis.id === contract)) {
    throw new Error('계약 종류는 national, local, private 중 하나입니다.');
  }
  if (strict !== undefined && typeof strict !== 'boolean') throw new Error('strict는 true 또는 false입니다.');
  if ([...ban.keys()].some(term => keep.includes(term.replace(/^~+/u, '')))) throw new Error('같은 말이 지킬 낱말과 금지어에 함께 있습니다.');
  if (!keep.length && !ban.size && !contract) return undefined;
  return { version: 1, keep, ban: [...ban.values()], ...(contract ? { contract: contract as ContractBasis } : {}), strict: strict ?? true };
}

/** Why this portal cannot apply the rules, or undefined when it can. */
export function rulesProblem(rules: RewriteRules | undefined, engine: 'legacy' | 'v2', strength: RewriteStrength | undefined): string | undefined {
  if (!rules) return undefined;
  if (engine !== 'v2') return '지킬 낱말, 금지어, 계약 용어 잠금은 슈퍼세종엔진으로 켠 포털에서만 쓸 수 있습니다.';
  if (strength === 'rewrite') return "지킬 낱말, 금지어, 계약 용어 잠금은 '매우 강하게(다시쓰기)'에서 쓸 수 없습니다. 다른 강도를 골라 주세요.";
  return undefined;
}

/** Nouns inside banned words: the default preservation check would otherwise ask the reply to keep them. */
export function bannedNouns(rules: RewriteRules): string[] {
  return [...new Set(rules.ban.flatMap(rule => rule.term.replace(/^~+/u, '').split(/\s+/u)).filter(part => /^[가-힣]{2,40}$/u.test(part)))];
}
