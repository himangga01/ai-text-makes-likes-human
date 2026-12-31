import type { RewriteStrength } from './rewrite-policy.js';

/** The owner's terms of one job: words that must stay, words not to use, and the contract word lock. The meaning of each
 * field and the matching live in engine_runtime/sejong/terms.py; this side checks the shape before a job starts, so a
 * mistake costs no model call. Messages are shown to the user and never repeat a word that was sent. */
export const CONTRACT_BASES = [
  { id: 'national', label: '국가계약' }, { id: 'local', label: '지방계약' }, { id: 'private', label: '민간 계약' }
] as const;
export type ContractBasis = typeof CONTRACT_BASES[number]['id'];
/** What kind of text it is. The kind sets which expressions are looked for (`genre`, engine_runtime/sejong/diagnose.py);
 * a safety document also keeps the statutory words of data/safety_terms.json; a contract is chosen by its legal basis
 * instead (`contract`). */
export const DOCUMENT_TYPES = [
  { id: 'report', label: '보고서·제안서', genre: 'report' }, { id: 'safety', label: '안전보건 문서', genre: 'report' }, { id: 'blog', label: '블로그', genre: 'blog' },
  { id: 'notice', label: '공지·안내문', genre: 'notice' }, { id: 'promotion', label: '홍보글', genre: 'notice' }
] as const;
export type DocumentType = typeof DOCUMENT_TYPES[number]['id'];
/** How statements end. Without a choice every sentence keeps its own ending. */
export const ENDINGS = [
  { id: 'nominal', label: '~함, ~음' }, { id: 'haera', label: '~한다' }, { id: 'hapsyo', label: '~합니다' }, { id: 'haeyo', label: '~해요' }
] as const;
export type Ending = typeof ENDINGS[number]['id'];
export interface BanRule { term: string; use?: string }
export interface RewriteRules { version: 1; keep: string[]; ban: BanRule[]; contract?: ContractBasis; strict: boolean;
  documentType?: DocumentType;
  /** Corrections of spelling and spacing only; absent = wording as well. A contract always has it. */
  range?: 'spelling';
  ending?: Ending }

/** What finalize lists beside the text (engine_runtime/sejong/terms.py report): nothing in it was changed. */
export interface RulesFindings {
  left: Array<{ term: string; sentence: string; use?: string }>;
  leftTotal: number;
  basis: Array<{ term: string; expected: string; sentence: string }>;
  basisTotal: number;
  plain: Array<{ term: string; plain: string; sentence: string }>;
  plainTotal: number;
  /** Statements that still end another way than the chosen ending. */
  ending: Array<{ sentence: string }>;
  endingTotal: number;
  /** Report wording that stays: plain final verbs, spoken words, empty openers (report and safety only). */
  style: Array<{ term: string; sentence: string }>;
  styleTotal: number;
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
  if (Object.keys(input).some(key => !['version', 'keep', 'ban', 'contract', 'strict', 'documentType', 'range', 'ending'].includes(key)) ||
      (input.version !== undefined && input.version !== 1)) {
    throw new Error('규칙에는 keep, ban, contract, strict, documentType, range, ending만 넣을 수 있습니다.');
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
  const choice = <T extends string>(value: unknown, allowed: readonly T[], message: string): T | undefined => {
    if (value === undefined || value === null) return undefined;
    if (!allowed.includes(value as T)) throw new Error(message);
    return value as T;
  };
  const documentType = choice(input.documentType, DOCUMENT_TYPES.map(type => type.id), '문서 종류는 report, safety, blog, notice, promotion 중 하나입니다. 계약서는 contract로 정해 주세요.');
  const range = choice(input.range, ['wording', 'spelling'], 'range는 wording(표현까지) 또는 spelling(맞춤법만)입니다.');
  const ending = choice(input.ending, ['keep', ...ENDINGS.map(item => item.id)], '끝맺음은 keep, nominal, haera, hapsyo, haeyo 중 하나입니다.');
  if (contract && documentType) throw new Error('계약서와 다른 문서 종류를 함께 고를 수 없습니다.');
  if (contract && range === 'wording') throw new Error('계약서는 맞춤법만 고칩니다. range를 빼거나 spelling으로 보내 주세요.');
  const spelling = Boolean(contract) || range === 'spelling';
  if (!keep.length && !ban.size && !contract && !documentType && !spelling && (!ending || ending === 'keep')) return undefined;
  return { version: 1, keep, ban: [...ban.values()], ...(contract ? { contract: contract as ContractBasis } : {}), strict: strict ?? true,
    ...(documentType ? { documentType } : {}), ...(spelling ? { range: 'spelling' as const } : {}), ...(ending && ending !== 'keep' ? { ending } : {}) };
}

/** Why this portal cannot apply the rules, or undefined when it can. */
export function rulesProblem(rules: RewriteRules | undefined, engine: 'legacy' | 'v2', strength: RewriteStrength | undefined): string | undefined {
  if (!rules) return undefined;
  if (engine !== 'v2') return '문서 종류와 글 규칙은 슈퍼세종엔진으로 켠 포털에서만 쓸 수 있습니다.';
  if (strength === 'rewrite') return "문서 종류와 글 규칙은 '매우 강하게(다시쓰기)'에서 쓸 수 없습니다. 다른 강도를 골라 주세요.";
  return undefined;
}

/** Nouns inside banned words: the default preservation check would otherwise ask the reply to keep them. */
export function bannedNouns(rules: RewriteRules): string[] {
  return [...new Set(rules.ban.flatMap(rule => rule.term.replace(/^~+/u, '').split(/\s+/u)).filter(part => /^[가-힣]{2,40}$/u.test(part)))];
}
