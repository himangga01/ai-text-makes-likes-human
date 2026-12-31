"""Detectors of the owner's rules for reports and research notes (document types report and safety).

The words are the owner's own list (2026-12-31): plain one- or two-syllable verbs that end a sentence, spoken words, the
first person, translated connectives and stock phrases of generated text. diagnose.py gives each a tier: FIX is asked for
at every strength, SUGGEST from medium on. They run on one masked sentence and never on quotations, headings, table rows
or protected words.

A plain verb is only found as the last word of a sentence. Inside a sentence the same syllables are too often another word
(적은 few, 준 a week, 본 this, 센 strong), and an auxiliary (보여 준다, 적어 둔다) is not the plain verb either.
"""
from __future__ import annotations

import re
from typing import Dict, List, Optional, Tuple

Hit = Tuple[int, int, Optional[str]]

# --------------------------------------------------------------------------
# plain sentence-final verbs
# --------------------------------------------------------------------------
# dictionary form: (final forms, wordings, objects that make it a fixed expression). The first wordings are the owner's; the
# ones after "/" were added from the safety documents the rules were tried on (소화기를 둔다 -> 비치하다).
_VERBS: Dict[str, Tuple[str, str, str]] = {
    "쓰다": ("씁니다|쓴다|씀|써요|썼습니다|썼다|썼음|썼어요", "사용하다·적용하다·기록하다·작성하다/착용하다", "신경|힘|애|마음|억지|떼|누명"),
    "세다": ("셉니다|센다|셈|셌습니다|셌다|셌음|셌어요|세었습니다|세었다", "산출하다·계산하다·집계하다·측정하다", ""),
    "바꾸다": ("바꿉니다|바꾼다|바꿈|바꿔요|바꿨습니다|바꿨다|바꿨음|바꿨어요|바꾸었습니다|바꾸었다", "변경하다·교체하다·수정하다·전환하다", ""),
    "적다": ("적습니다|적는다|적음|적어요|적었습니다|적었다|적었음|적었어요", "기재하다·기록하다·명시하다·정리하다", ""),
    "넣다": ("넣습니다|넣는다|넣음|넣어요|넣었습니다|넣었다|넣었음|넣었어요", "입력하다·추가하다·삽입하다/투입하다", ""),
    "빼다": ("뺍니다|뺀다|뺌|빼요|뺐습니다|뺐다|뺐음|뺐어요", "제거하다·제외하다", ""),
    "고치다": ("고칩니다|고친다|고침|고쳐요|고쳤습니다|고쳤다|고쳤음|고쳤어요", "수정하다·보완하다/개선하다·갱신하다", ""),
    "만들다": ("만듭니다|만든다|만듦|만들어요|만들었습니다|만들었다|만들었음|만들었어요", "제작하다·구현하다·생성하다/작성하다·수립하다·조성하다", ""),
    "지우다": ("지웁니다|지운다|지움|지워요|지웠습니다|지웠다|지웠음|지웠어요", "삭제하다", "책임|부담|짐"),
    "돌리다": ("돌립니다|돌린다|돌림|돌려요|돌렸습니다|돌렸다|돌렸음|돌렸어요", "실행하다·구동하다/가동하다·회전시키다", "눈|발길|시선|관심|탓"),
    "끄다": ("끕니다|끈다|끔|꺼요|껐습니다|껐다|껐음|껐어요", "중지하다·종료하다/차단하다·소화하다", "시간"),
    "켜다": ("켭니다|켠다|켬|켜요|켰습니다|켰다|켰음|켰어요", "활성화하다·가동하다/점등하다", ""),
    "주다": ("줍니다|준다|줌|줘요|줬습니다|줬다|줬음|줬어요|주었습니다|주었다", "제공하다·부여하다/지급하다", "도움|상|벌|힘|피해|부담"),
    "받다": ("받습니다|받는다|받음|받아요|받았습니다|받았다|받았음|받았어요", "수신하다·확보하다/접수하다·수령하다", ""),
    "찾다": ("찾습니다|찾는다|찾음|찾아요|찾았습니다|찾았다|찾았음|찾았어요", "탐색하다·조회하다/확인하다·파악하다·발굴하다", ""),
    "늘리다": ("늘립니다|늘린다|늘림|늘려요|늘렸습니다|늘렸다|늘렸음|늘렸어요", "확대하다·증가시키다/강화하다", ""),
    "줄이다": ("줄입니다|줄인다|줄임|줄여요|줄였습니다|줄였다|줄였음|줄였어요", "축소하다·감소시키다", ""),
    "나누다": ("나눕니다|나눈다|나눔|나눠요|나눴습니다|나눴다|나눴음|나눴어요|나누었습니다|나누었다", "분할하다·구분하다/배분하다·공유하다", "의견|이야기|대화"),
    "묶다": ("묶습니다|묶는다|묶음|묶어요|묶었습니다|묶었다|묶었음|묶었어요", "통합하다·병합하다", ""),
    "보다": ("봅니다|본다|봄|봐요|봤습니다|봤다|봤음|봤어요|보았습니다|보았다", "확인하다·검토하다·판단하다/점검하다", "손해|이익|시험|눈치|효과|피해|맛|볼일"),
    "두다": ("둡니다|둔다|둠|둬요|뒀습니다|뒀다|뒀음|뒀어요|두었습니다|두었다", "유지하다·설정하다·배치하다/비치하다·보관하다·마련하다", "중점|목적|목표|무게|관심|거리|초점"),
}
_FINAL = re.compile("(?<![가-힣])(?:" + "|".join(f"(?P<v{k}>{forms})" for k, (forms, _, _) in enumerate(_VERBS.values())) +
                    r")(?=[\s.!)\]」』”\"'’]*\Z)")
_NAMES = tuple(_VERBS)
_WORD_BEFORE = re.compile(r"([^\s]+)\s+\Z")
_OBJECT = re.compile(r"([가-힣A-Za-z0-9)\]ㅇ]+?)(을|를)(?=\s)")
# 승인을 받다, 교육을 받다: a passive with a verbal noun, not the plain verb.
_RECEIVED = re.compile(r"(?:영향|도움|교육|훈련|진료|주목|지원|보호|평가|인정|승인|허가|허락|처벌|처분|심사|검사|점검|진단|확인|지시|지도|지적|"
                       r"요청|제한|통보|통지|안내|상담|보상|배상|치료|검진|조사|감독|인증|결재|동의|신고|보고|추천|요구|질문|제안|의뢰|"
                       r"지급|위임|압력|충격|손상|피해|스트레스|상|벌|표창|선고|판정|자문|협조|양해|서명|날인)\Z")


_WORN = re.compile(r"(?:모자|안전모|마스크|안경|보안경|보안면|보호구|고글|헬멧|두건|귀마개|귀덮개|장갑)\Z")
_WORDINGS = {**{verb: wordings.replace("/", "·") for verb, (_, wordings, _) in _VERBS.items()}, "쓰다(몸에)": "착용하다"}


def _plain_verb(s: str) -> Optional[Tuple[int, int, str]]:
    """(start, end, dictionary form) of the plain verb that ends the sentence."""
    m = _FINAL.search(s)
    if m is None:
        return None
    verb = _NAMES[int(m.lastgroup[1:])]
    before = _WORD_BEFORE.search(s[:m.start()])
    if before is None:                                              # a line that is the verb alone
        return None
    if verb == "보다" and re.search(r"[는은인을할]지\Z", before.group(1)):      # 새는지 본다: checks
        return m.start(), m.end(), verb
    clause = s[max(0, m.start() - 40):m.start()]
    objects = [o.group(1) for o in _OBJECT.finditer(clause)]
    if not objects:                                                 # 비용이 적습니다, 표에 적음(few), 봄, 셈
        return None
    word = before.group(1)
    if m.group(0) == "묶음" and not re.search(r"(?:을|를|로|씩|고|서)\Z", word):
        return None                                                 # 9개 평가 묶음: the noun
    direct = word.endswith(("을", "를"))
    if not direct:
        # 보여 준다, 적어 둔다, 해 본다: an auxiliary; 것으로 본다: a judgment
        if verb in ("주다", "보다", "두다") and not (verb == "두다" and re.search(r"(?:로|에)\Z", word)):
            return None
        if re.search(r"(?:이|가)\Z", word) and verb in ("적다", "세다"):
            return None
    if verb == "쓰다" and _WORN.search(objects[-1]):
        verb = "쓰다(몸에)"
        return m.start(), m.end(), verb
    fixed = _VERBS[verb][2]
    if fixed and re.search(rf"(?:{fixed})\Z", objects[-1]) and direct:
        return None
    if verb == "받다" and (_RECEIVED.search(objects[-1]) or objects[-1].endswith("ㅇ")):      # ㅇ: a protected word, unread
        return None
    return m.start(), m.end(), verb


def plain_verb(s: str) -> List[Hit]:
    found = _plain_verb(s)
    return [(found[0], found[1], None)] if found else []


def verb_guide(s: str, keep_level: bool = True) -> Optional[str]:
    """The request line for the verb this sentence ends with, with the wordings the owner named. `keep_level` is false when
    the job also chooses the ending, which another line of the request then asks for."""
    found = _plain_verb(s)
    if found is None:
        return None
    return (f"보고서에서는 문장을 '{found[2].split('(')[0]}'로 끝맺지 않는다. 문맥에 맞는 말({_WORDINGS[found[2]]})로 마지막 서술어를 바꾼다. "
            f"{'시제와 말투 등급은' if keep_level else '시제는'} 그대로 두고, 맞는 말이 없으면 뜻이 같은 다른 한자어 동사를 쓴다.")


# --------------------------------------------------------------------------
# spoken words, first person, connectives, stock phrases
# --------------------------------------------------------------------------
_LEAD = r"\A[\s\"“‘(\[*>#\-·•○□※]*"


def _all(pattern: str, group: int = 0):
    compiled = re.compile(pattern)
    return lambda s: [(m.start(group), m.end(group), None) for m in compiled.finditer(s)]


# 일단 정지, 일단 멈춤: a traffic term. 사실 + a particle is the noun.
spoken = _all(r"(?<![가-힣])(?:좀(?=\s)(?!\s*더)|그냥(?=\s)|일단(?=[\s,])(?!\s*(?:정지|멈춤)))|" + _LEAD + r"(사실)(?=[\s,])(?!\s*(?:관계|확인|조사|여부))")


def spoken_words(s: str) -> List[Hit]:
    out = []
    for start, end, _ in spoken(s):
        while start < end and not "가" <= s[start] <= "힣":
            start += 1
        out.append((start, end, None))
    return out


first_person = _all(_LEAD + r"((?:저|저희|우리)는|제가|저희가|우리가)(?=\s)", 1)

_COPULA_TOPIC = re.compile(r"(?:목적|목표|방법|이유|원인|특징|과제|취지|문제|내용|역할|차이|점|것|원칙|기준|의미|방향|방안|대책|조건|"
                           r"계획|요지|결론|장점|단점|효과|의의|방침|전략|결과)(?:은|는)\s")
_GEOT = re.compile(r"[가-힣](는\s?것(?:이다|입니다|이었다|이었습니다|임))(?=[\s.!)”\"'’]*\Z)")


def geot_ending(s: str) -> List[Hit]:
    m = _GEOT.search(s)
    return [] if m is None or _COPULA_TOPIC.search(s[:m.start()]) else [(m.start(1), m.end(1), None)]


_LEGAL = re.compile(r"제\s*\d+\s*(?:조|항|호)|법률|시행령|시행규칙|조례|약관|정관|법령")
_THROUGH = re.compile(r"(?<!이)[을를]\s(통(?:해서?|하여))(?![가-힣])")
_ABOUT = re.compile(r"[가-힣ㅇ0)]에\s?(대(?:해서?|하여|한))(?=\s)")


def through(s: str) -> List[Hit]:
    return [] if _LEGAL.search(s) else [(m.start(1), m.end(1), None) for m in _THROUGH.finditer(s)]


def about(s: str) -> List[Hit]:
    return [] if _LEGAL.search(s) else [(m.start(1), m.end(1), None) for m in _ABOUT.finditer(s)]


# only a noun that is an action itself (점검을 수행하다); 업무, 역할 and 작업 are carried out
perform = _all(r"(?:점검|검토|확인|평가|분석|조사|시험|측정|검사|검증|훈련|실험|심사|감사|진단|교육|정비|보수|청소|모니터링|관리|감독|비교|계산)"
               r"[을를]\s(수행(?:하|합|한|했|해|함))", 1)

# Openers without content: leaving them out changes nothing.
opener = _all(r"(?<![가-힣])(?:결론부터\s?말(?:씀드리|하)면|여기서\s?중요한\s?(?:건|것은|점은)|한마디로(?:\s?말해)?|그야말로|쉽게\s?말해서?|"
              r"놀랍게도|아이러니하게도|(?:흥미로운|주목할(?:\s?만한)?)\s?(?:점은|것은)|본질적으로|더\s?나아가)(?=[\s,])")
# Stock words: they need another word, not only a deletion.
stock = _all(r"(?<![가-힣])(?:핵심은(?=\s)|단순한\s[가-힣]{1,10}[을를]\s넘어|새로운\s패러다임|패러다임|시너지|인사이트|솔루션(?!즈)|혁신적(?:인|으로))")
dash = _all(r"—|–(?=\s)|(?<=\s)–")


# What a report asks the writer to drop, and the voice lock that otherwise keeps it: the lock does not hold for a sentence
# that was asked and no longer has the word.
LICENSED = {"RPT-SPOKEN": ("voice_discourse_dropped",), "RPT-FIRST": ("voice_persona_dropped",),
            "RPT-OPENER": ("voice_humble_dropped", "voice_discourse_dropped")}      # 결론부터 말씀드리면
SHORTENS = ("RPT-SPOKEN", "RPT-OPENER")          # dropping the phrase may halve a short sentence


# --------------------------------------------------------------------------
# rules that read more than one sentence
# --------------------------------------------------------------------------
_TAIL = re.compile(r"[\s.!?…)\]」』”\"'’]*\Z")


_REQUEST = re.compile(r"(?:바랍니다|주십시오|하십시오|주세요|하세요|합시다)\Z")      # its strength is locked


def noun_stop(ctx) -> List[Hit]:
    """The full stop after a noun ending (점검 결과를 정리함.) in a sentence that has its line to itself."""
    from . import voice as V
    out: List[Hit] = []
    text = ctx.doc.text
    for unit in ctx.doc.units:
        body = ctx.masked[unit.start:unit.end].rstrip()
        if unit.kind not in ("body", "list") or not re.search(r"[가-힣]\.\Z", body):
            continue
        end = unit.start + len(body)
        before, after = text[text.rfind("\n", 0, unit.start) + 1:unit.start], text[end:].split("\n", 1)[0]
        if re.search(r"[0-9A-Za-z가-힣]", before + after) or V.level_of(unit.text) != V.NOMINAL:
            continue
        out.append((end - 1, end, ""))
    return out


def same_verb_run(ctx) -> List[Hit]:
    """The third sentence in a row of one paragraph that ends with the same word (확인함, 확인함, 확인함)."""
    out: List[Hit] = []
    previous, run, para = "", 0, -1
    for unit in ctx.doc.units:
        body = _TAIL.sub("", ctx.masked[unit.start:unit.end])
        word = re.search(r"(?<![^\s])[가-힣]{3,}\Z", body)
        key = word.group(0) if word and not _REQUEST.search(word.group(0)) else ""
        run = run + 1 if key and key == previous and unit.para == para else (1 if key else 0)
        previous, para = key, unit.para
        if run >= 3:
            out.append((unit.start + word.start(), unit.start + word.end(), None))
            run = 0
    return out
