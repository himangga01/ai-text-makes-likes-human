"""Owner terms of Super Sejong Engine v2: words that must stay, banned words and the contract word lock.

The rules arrive with a job (rules.json in the run directory, `prepare --rules`) and travel in the plan (Plan.rules), so
every later step reads the same ones. Nothing here calls a model.

    parse(value)                 -> Rules | None    validates the JSON a caller sent; RulesError names the field only
    keep_spans(text, words)      -> [(start, end)]  every place of a kept word, the longest word first
    ban_hits(text, ban)          -> [(start, end, BanRule)]
    introduced(source, output, ban) -> [term]       banned words the output holds more often than the source
    contract_changed(source, output) -> [word]      legal words whose number or order differs (contracts only)
    report(text, rules)          -> dict            what stays for the user to see: nothing in it was changed

A kept word is a freeze span (protect.py, kind "term"): the writer sees it as protected, no rule fires inside it and the
floor rejects a sentence that lost one. A banned word is a FIX request on its sentence (rule USER-BAN, plan.py); a word
that stays is listed for the user and never fails a job. A kept word wins over a banned one that touches it.

How a banned word matches: from the start of a word, with any ending ("솔루션" finds 솔루션을, not 리솔루션). A leading
"~" lets it follow another word ("~을 통해" finds 실험을 통해). Spaces inside a phrase match any run of spaces.

In a contract (contract = national, local or private) only corrections are requested, and every sentence must keep its
legal words: the researched nouns of data/contract_terms.json and the endings and function words of _MARKS.
"""
from __future__ import annotations

import json
import re
from collections import Counter
from difflib import SequenceMatcher
from functools import lru_cache
from pathlib import Path
from typing import Any, Iterable, List, Optional, Sequence, Tuple

from .types import BanRule, Rules

BAN_RULE = "USER-BAN"
CONTRACTS = ("national", "local", "private")      # 국가계약, 지방계약, 민간 계약
MAX_WORDS, MIN_CHARS, MAX_CHARS = 300, 2, 60
ENDING_RULE = "USER-ENDING"
# The ending the owner may choose for statements, and its speech level (voice.py). "keep" is the source's own ending.
ENDINGS = {"nominal": "NOMINAL", "haera": "HAERA", "hapsyo": "HAPSYO", "haeyo": "HAEYO"}
RANGES = ("wording", "spelling")
DOCUMENT_TYPES = ("report", "safety", "blog", "notice", "promotion")     # src/engine/rules.ts turns the kind into the genre
REPORTS = ("report", "safety")                    # the kinds with the owner's report rules (report_rules.py)
_FIELDS = {"version", "keep", "ban", "contract", "strict", "documentType", "range", "ending"}


class RulesError(ValueError):
    """The rules cannot be used. The message names a field, never a word the caller sent."""


def _word(value: Any, field: str, shortest: int = MIN_CHARS) -> str:
    if not isinstance(value, str):
        raise RulesError(f"{field} must hold text")
    word = value.strip()
    if not shortest <= len(word) <= MAX_CHARS or any(ord(ch) < 32 for ch in word):
        raise RulesError(f"{field} words must be {shortest} to {MAX_CHARS} characters on one line")
    return word


def _list(value: Any, field: str) -> list:
    if value is None:
        return []
    if not isinstance(value, list) or len(value) > MAX_WORDS:
        raise RulesError(f"{field} must be a list of at most {MAX_WORDS} words")
    return value


def parse(value: Any) -> Optional[Rules]:
    """The rules of a job, or None when there is nothing to apply."""
    if value is None:
        return None
    if not isinstance(value, dict) or value.get("version") != 1 or set(value) - _FIELDS:
        raise RulesError("rules must be an object of version 1")
    keep = list(dict.fromkeys(_word(item, "keep") for item in _list(value.get("keep"), "keep")))
    ban = {}
    for item in _list(value.get("ban"), "ban"):
        if isinstance(item, dict) and set(item) <= {"term", "use"} and "term" in item:
            use = item.get("use")
            rule = BanRule(term=_word(item["term"], "ban"), use=None if use is None else _word(use, "ban", 1))
        elif isinstance(item, str):
            rule = BanRule(term=_word(item, "ban"))
        else:
            raise RulesError("ban must hold words or {term, use} objects")
        ban.setdefault(rule.term, rule)
    contract, strict = value.get("contract"), value.get("strict", True)
    if contract is not None and contract not in CONTRACTS:
        raise RulesError("contract must be national, local or private")
    if not isinstance(strict, bool):
        raise RulesError("strict must be true or false")
    if set(keep) & {term.lstrip("~") for term in ban}:
        raise RulesError("a word cannot be both kept and banned")
    reach, ending = value.get("range"), value.get("ending")
    if reach is not None and reach not in RANGES:
        raise RulesError("range must be wording or spelling")
    if ending is not None and (not isinstance(ending, str) or ending not in ("keep", *ENDINGS)):
        raise RulesError("ending must be keep, nominal, haera, hapsyo or haeyo")
    reach, ending = (None if reach == "wording" else reach), (None if ending == "keep" else ending)
    kind = value.get("documentType")
    if kind is not None and kind not in DOCUMENT_TYPES:
        raise RulesError("documentType must be report, safety, blog, notice or promotion")
    if not keep and not ban and contract is None and reach is None and ending is None and kind is None:
        return None
    return Rules(keep=keep, ban=list(ban.values()), contract=contract, strict=strict, range=reach, ending=ending,
                 document_type=kind)


# --------------------------------------------------------------------------
# the chosen ending, and what counts as a spelling fix
# --------------------------------------------------------------------------
_ENDING_GUIDE = {"nominal": "「~함」, 「~음」처럼 명사형으로 끝내", "haera": "「~한다」, 「~했다」, 「~이다」로 끝내",
                 "hapsyo": "「~합니다」, 「~했습니다」, 「~입니다」로 끝내", "haeyo": "「~해요」, 「~했어요」, 「~예요」로 끝내"}


def ending_guide(ending: str, alone: bool = True) -> str:
    """`alone`: the sentence has its line to itself. A noun ending drops its full stop there; between two sentences of
    one line the stop stays, or they would run together."""
    mark = "" if ending != "nominal" else " 마침표는 뺀다." if alone else " 마침표는 그대로 둔다."
    return f"글쓴이가 고른 끝맺음: 마지막 서술어만 {_ENDING_GUIDE[ending]}고, 시제·부정·의무·추측과 나머지 낱말은 그대로 둔다.{mark}"


def ending_wanted(unit: Any, ending: Optional[str]) -> bool:
    """A plain statement that ends otherwise. Questions, commands, proposals and requests, headings, quotations and
    lines without a predicate keep their form: the choice is about how statements end."""
    from . import voice as V
    if not ending or unit.kind not in ("body", "list"):
        return False
    found = V.features(unit.text, unit.kind)
    return (found.sig.level in V.FINITE and found.sig.level != ENDINGS[ending] and found.sig.mood == "DECL"
            and not found.directive and not found.question)


_NOUN_ENDING = re.compile(r"(보임|함|됨|임|음)(?=[\s.!)\]”\"'’]*\Z)")
_AS_STATEMENT = {"보임": "보인다", "함": "하다", "됨": "된다", "임": "이다", "음": "다"}


def as_statement(text: str) -> str:
    """The sentence with its noun ending read as a plain one (필요함 -> 필요하다, 기대됨 -> 기대된다): the meaning check
    knows need and expectation only in that form."""
    return _NOUN_ENDING.sub(lambda m: _AS_STATEMENT[m.group(1)], text)


# The five consonant families that spelling mixes up (께/게, 째/채, 겟/깃): each first consonant by its plain one.
_PLAIN_INITIAL = {1: 0, 15: 0, 4: 3, 16: 3, 8: 7, 17: 7, 10: 9, 13: 12, 14: 12}
# Corrections whose syllables have less in common: the subject particle, and 화일/파일, 후라이/프라이.
_SPELLING_PAIRS = {("이", "가"), ("가", "이"), ("화", "파"), ("후", "프")}


def _near(a: str, b: str) -> bool:
    """Two syllables that spelling could confuse: at least two of first consonant, vowel and final are the same."""
    x, y = ord(a) - 0xAC00, ord(b) - 0xAC00
    if not (0 <= x < 11172 and 0 <= y < 11172):
        return a == b
    first = [_PLAIN_INITIAL.get(n // 588, n // 588) for n in (x, y)]
    same = (first[0] == first[1]) + (x % 588 // 28 == y % 588 // 28) + (x % 28 == y % 28)
    return same >= 2 or (a, b) in _SPELLING_PAIRS


def spelling_sized(before: str, after: str) -> bool:
    """Whether every difference looks like spelling: spaces and marks may change freely, a run of at most two syllables
    may change into as many syllables that are each near the old one (써/서, 되/돼, 몇일/며칠). A longer run, a dropped or
    added syllable and a syllable that sounds otherwise (갑/을, 비/해) are other words."""
    a, b = (re.sub(r"[^0-9A-Za-z가-힣]", "", text) for text in (before, after))
    for tag, i, j, k, m in SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if tag == "equal":
            continue
        if tag != "replace" or j - i != m - k or j - i > 2:
            return False
        if not all(_near(x, y) for x, y in zip(a[i:j], b[k:m])):
            return False
    return True


# --------------------------------------------------------------------------
# matching
# --------------------------------------------------------------------------
def _body(word: str) -> str:
    return r"\s+".join(re.escape(part) for part in word.split())


@lru_cache(maxsize=64)
def _keep_pattern(words: Tuple[str, ...]) -> "re.Pattern":
    parts = []
    for word in sorted(words, key=len, reverse=True):
        head = r"(?<![A-Za-z0-9])" if re.match(r"[A-Za-z0-9]", word) else ""
        tail = r"(?![A-Za-z0-9])" if re.search(r"[A-Za-z0-9]\Z", word) else ""
        parts.append(head + re.escape(word) + tail)
    return re.compile("|".join(parts))


def keep_spans(text: str, words: Iterable[str]) -> List[Tuple[int, int]]:
    words = tuple(words)
    return [m.span() for m in _keep_pattern(words).finditer(text)] if words else []


@lru_cache(maxsize=1024)
def _ban_pattern(term: str) -> "re.Pattern":
    joined, word = term.startswith("~"), term.strip("~").strip()
    if joined:
        head = ""
    else:
        head = r"(?<![A-Za-z0-9])" if re.match(r"[A-Za-z0-9]", word) else r"(?<![가-힣])"
    return re.compile(head + _body(word))


@lru_cache(maxsize=1)
def safety_terms() -> Tuple[str, ...]:
    """data/safety_terms.json: statutory words of occupational safety, with every middle dot a document may use."""
    path = Path(__file__).resolve().parent / "data" / "safety_terms.json"
    terms = [item["term"] for item in json.loads(path.read_text(encoding="utf-8"))["terms"]]
    return tuple(dict.fromkeys(term.replace("ㆍ", dot) for term in terms for dot in "ㆍ·・"))


def kept_words(rules: Optional[Rules]) -> Tuple[str, ...]:
    """The words a job keeps as they are: the owner's, and the statutory ones of a safety document."""
    if not rules:
        return ()
    return (*rules.keep, *safety_terms()) if rules.document_type == "safety" else tuple(rules.keep)


def ban_hits(text: str, ban: Sequence[BanRule]) -> List[Tuple[int, int, BanRule]]:
    hits = [(m.start(), m.end(), rule) for rule in ban for m in _ban_pattern(rule.term).finditer(text)]
    return sorted(hits, key=lambda hit: (hit[0], hit[1]))


def ban_guide(rule: BanRule) -> str:
    """The request line the writer sees for one banned word."""
    word = rule.term.strip("~").strip()
    how = f"「{rule.use}」로 바꾼다" if rule.use else "뜻이 같은 다른 말로 바꾸거나 뺀다"
    return (f"글쓴이가 쓰지 않기로 한 말 「{word}」: {how}. 문장 끝에 있으면 마지막 낱말을 바꿔도 되지만 "
            "말투 등급(합니다체·한다체 등)은 그대로 둔다.")


def introduced(source: str, output: str, ban: Sequence[BanRule]) -> List[str]:
    return [rule.term for rule in ban
            if len(_ban_pattern(rule.term).findall(output)) > len(_ban_pattern(rule.term).findall(source))]


# --------------------------------------------------------------------------
# contracts
# --------------------------------------------------------------------------
# Words with legal effect that are not plain nouns: (name, pattern). Spellings that mean the same share a name
# (하여야 = 해야, 아니하 = 않, 아니 되 = 안 되), so correcting one is no change.
_MARKS: Tuple[Tuple[str, str], ...] = (
    ("EFFORT", r"노력(?=[하한할함합해])"), ("SUBCONTRACT_AGAIN", r"재하도급"), ("NEXT_DAY", r"다음\s?날"),
    ("SUPERVISE", r"지휘[ㆍ·]감독"), ("PROFIT", r"수익"), ("PROVE", r"입증|증명"),
    ("DUTY", r"[가-힣]야\s?(?:한|하|할|함|합|된|될)"),
    ("CAN", r"수\s?있"), ("CANNOT", r"수\s?없"),
    ("PROHIBIT", r"(?:아니|안)\s?(?:된|되|될|됨|됩|돼|됐)"),
    ("NEG", r"아니[하한할함합]|않|못[하한할함합]"),
    ("AND", r"및"), ("OR", r"또는|혹은"), ("TO", r"내지"), ("PROVISO", r"다만|(?<![가-힣])단,"),
    ("ETC", r"(?<=[가-힣\d)”\"'’」])\s?등(?=[을이은의에과도으,.)\s]|\Z)"),
    ("ONLY", r"(?<=[가-힣)])(?<![지다라이그])만(?=[을이은의으에,.)\s]|\Z)"),
    ("LIMITED", r"한정[하한할함]|한[하한]여|한한다"),
    ("UNTIL", r"까지"), ("FROM", r"부터"), ("WITHIN", r"이내"), ("AT_LEAST", r"이상(?![한하적])"), ("AT_MOST", r"이하"),
    ("ABOVE", r"초과"), ("BELOW", r"미만"), ("BEFORE", r"이전"), ("AFTER", r"이후"),
    ("AT_ONCE", r"즉시"), ("NO_DELAY", r"지체\s?없이"), ("SOON", r"조속히"), ("REASONABLE_TIME", r"상당한\s?기간"),
    ("JOINTLY", r"연대하여"), ("GROSS_FAULT", r"중대한\s?과실|중과실"), ("INTENT", r"고의"), ("FAULT", r"과실"),
    ("AT_FAULT", r"책임\s?있는\s?사유"), ("NOT_AT_FAULT", r"책임\s?없는\s?사유"), ("GOOD_FAITH", r"선의"), ("BAD_FAITH", r"악의"),
    ("PRESUME", r"추정[하한할함합]"), ("DEEM", r"간주|(?:로|고|것으로)\s?본다"), ("MUTATIS", r"준용"), ("APPLY", r"적용"),
    ("INSTEAD", r"갈음"), ("DESPITE", r"불구하고"), ("EXCEPT", r"제외"), ("INCLUDE", r"포함"),
    ("EACH", r"각각"), ("ALL", r"모두|전부"), ("SOME", r"일부"), ("ANY_ONE", r"어느\s?하나"),
    ("RELEASED", r"면[하한할함]|면제"), ("VOID", r"무효"), ("EFFECT", r"효력"), ("OPPOSE", r"대항"),
    ("JUST_CAUSE", r"정당한\s?(?:사유|이유)"), ("SPECIAL_CAUSE", r"특별한\s?(?:사유|사정)"), ("UNAVOIDABLE", r"부득이"),
    ("IN_WRITING", r"서면"), ("NOT_SO", r"그러하지"),
)


@lru_cache(maxsize=1)
def contract_data() -> dict:
    """data/contract_terms.json, generated from the researched list by scripts/build_contract_terms.py."""
    path = Path(__file__).resolve().parent / "data" / "contract_terms.json"
    return json.loads(path.read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def _contract_pattern() -> "re.Pattern":
    nouns = sorted(contract_data()["terms"], key=len, reverse=True)
    parts = [r"\s?".join(re.escape(part) for part in noun.split()) for noun in nouns]
    marks = [f"(?P<{name}>{pattern})" for name, pattern in _MARKS]
    return re.compile("|".join([f"(?P<NOUN>{'|'.join(parts)})", *marks]))


def contract_words(text: str) -> List[str]:
    """The legal words of a sentence in order: nouns without spaces, other words by name."""
    return [re.sub(r"\s+", "", m[0]) if m.lastgroup == "NOUN" else str(m.lastgroup)
            for m in _contract_pattern().finditer(text)]


def contract_changed(source: str, output: str, ban: Sequence[BanRule] = ()) -> List[str]:
    """The legal words that differ between a contract sentence and its rewrite; [] when number and order agree. A legal
    word the owner banned may become the wording they gave for it (지체상금 -> 지연배상금)."""
    before, after = contract_words(source), contract_words(output)
    if before == after:
        return []
    asked = source
    for rule in ban:
        if rule.use:
            asked = _ban_pattern(rule.term).sub(lambda _m, use=rule.use: use, asked)
    if asked != source and contract_words(asked) == after:
        return []
    moved = [word for word, other in zip(before, after) if word != other]
    return list(dict.fromkeys(list((Counter(before) - Counter(after)) + (Counter(after) - Counter(before))) or moved))


# --------------------------------------------------------------------------
# what is left for the user
# --------------------------------------------------------------------------
MAX_LISTED, MAX_SENTENCE = 50, 200
REPORT_LISTED = ("RPT-VERB", "RPT-SPOKEN", "RPT-OPENER")   # report wording asked for at every strength
_HIDDEN = ("quote", "code", "url", "email", "term")      # text the lists never read


@lru_cache(maxsize=128)
def _plain_pattern(term: str) -> "re.Pattern":
    stem = _body(term[:-2]) + r"[하한할함합해했]" if term.endswith("하다") else _body(term[:-1] if term.endswith("다") else term)
    return re.compile(r"(?<![가-힣])" + stem)


def report(text: str, rules: Rules) -> dict:
    """What the user should see beside the delivered text: banned words that stay (left), names of the other contract
    law (basis), official plain wordings (plain, contracts only) and report wording that stays (style, reports only).
    Nothing listed here was changed. Each list holds at
    most MAX_LISTED entries and its total."""
    from . import diagnose as D, protect as P, text as T          # late: protect imports this module
    doc = T.segment(text)
    hidden = [s for s in P.protected_spans(doc, keep_words=kept_words(rules)) if s.kind in _HIDDEN]
    masked = D.masked_text(text, hidden)
    if kept_words(rules):                                        # inside a heading the span above is the heading's
        masked = _keep_pattern(kept_words(rules)).sub(lambda m: T.MASK_CHAR * len(m.group()), masked)
    left, basis, plain, ending = [], [], [], []
    other = {"national": "local", "local": "national"}.get(rules.contract or "")
    for unit in doc.units:
        body = masked[unit.start:unit.end]
        sentence = re.sub(r"\A(?:[#>\s]+|[-*+]\s+)+", "", unit.text)[:MAX_SENTENCE]
        if ending_wanted(unit, rules.ending):
            ending.append({"sentence": sentence})
        for start, end, rule in ban_hits(body, rules.ban):
            left.append({"term": rule.term, "sentence": sentence, **({"use": rule.use} if rule.use else {})})
        if other:
            for pair in contract_data()["basis"]:
                for _ in re.finditer(_body(pair[other]), body):
                    basis.append({"term": pair[other], "expected": pair[str(rules.contract)], "sentence": sentence})
        if rules.contract:
            hits = [(m.start(), item) for item in contract_data()["plain"] for m in _plain_pattern(item["term"]).finditer(body)]
            plain += [{"term": item["term"], "plain": item["plain"], "sentence": sentence} for _, item in sorted(hits, key=lambda h: h[0])]
    style = [] if rules.document_type not in REPORTS or rules.range == "spelling" else [
        {"term": text[start:end], "sentence": re.sub(r"\A(?:[#>\s]+|[-*+]\s+)+", "", T.unit_at(doc, start).text)[:MAX_SENTENCE]}
        for _rule, start, end, _fix in sorted(D.raw_hits(doc, P.protected_spans(doc, keep_words=kept_words(rules)), REPORT_LISTED),
                                              key=lambda hit: hit[1])]
    return {"left": left[:MAX_LISTED], "leftTotal": len(left), "basis": basis[:MAX_LISTED], "basisTotal": len(basis),
            "plain": plain[:MAX_LISTED], "plainTotal": len(plain), "style": style[:MAX_LISTED], "styleTotal": len(style),
            "ending": ending[:MAX_LISTED], "endingTotal": len(ending)}
