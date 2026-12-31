"""The owner's wording rules for reports and safety documents (report_rules.py), engine side."""
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from engine_runtime.sejong import check as CK, config as C, diagnose as D, plan as PL, terms as TM, verify as VF  # noqa: E402
from engine_runtime.sejong.types import Options  # noqa: E402

FLAGS = C.Flags.from_env({})

# (source, the wording the rule asks for): one plain verb of the owner's list per line
VERBS = [line.split("|") for line in """
결과를 노트에 씁니다.|결과를 노트에 기록합니다.
오류 건수를 셉니다.|오류 건수를 집계합니다.
설정값을 바꿨다.|설정값을 변경했다.
측정값을 표에 적었습니다.|측정값을 표에 기재했습니다.
시험 조건을 넣는다.|시험 조건을 추가한다.
중복 항목을 뺍니다.|중복 항목을 제외합니다.
표기 오류를 고쳤다.|표기 오류를 수정했다.
시제품을 만듦|시제품을 제작함
임시 파일을 지웁니다.|임시 파일을 삭제합니다.
시험 코드를 돌렸습니다.|시험 코드를 실행했습니다.
시험 서버를 끕니다.|시험 서버를 종료합니다.
측정 장비를 켠다.|측정 장비를 가동한다.
담당자에게 권한을 줍니다.|담당자에게 권한을 부여합니다.
센서 신호를 받았다.|센서 신호를 수신했다.
관련 문헌을 찾습니다.|관련 문헌을 조회합니다.
표본 크기를 늘린다.|표본 크기를 확대한다.
전력 소비를 줄입니다.|전력 소비를 감소시킵니다.
측정 구간을 나눕니다.|측정 구간을 분할합니다.
두 결과를 묶었다.|두 결과를 통합했다.
실행 로그를 봅니다.|실행 로그를 확인합니다.
기준값을 0.5로 둡니다.|기준값을 0.5로 설정합니다.
안전모를 쓴다.|안전모를 착용한다.
필터에서 냄새가 새는지 봄|필터에서 냄새가 새는지 확인함""".strip().splitlines()]

# not the plain verb: an adjective, an auxiliary, a judgment, a fixed expression, a passive, a noun
OTHER = """비용이 적습니다.|참여자가 적었다.|결과를 화면에 보여 준다.|비용을 줄여 준다.|표에 적어 둔다.|기준을 다시 확인해 본다.|이를 위반으로 본다.
승인을 받는다.|안전 교육을 받았습니다.|도움을 줍니다.|신경을 쓴다.|교육에 중점을 둔다.|손해를 봅니다.|의견을 나눈다.|올해 봄|그런 셈이다.|예산이 적음|업무를 기준으로 나눈 9개 평가 묶음""".replace("\n", "|").split("|")


def plan(text, strength="normal", document_type="report", **fields):
    rules = TM.parse({"version": 1, "documentType": document_type, **fields})
    genre = "report" if document_type in TM.REPORTS else "blog"
    return PL.build_plan(text, options=Options("text-file", strength, genre), flags=FLAGS, rules=rules)


def answered(text, strength="medium", *, replies, **fields):
    made = plan(text, strength, **fields)
    response = {"replacements": [{"id": k, "text": v, "reason": ""} for k, v in replies.items()], "rewrittenText": "", "warnings": []}
    return CK.check(made, text, response=response, attempt=1, flags=FLAGS)


def codes(outcome):
    return sorted({v.code for r in outcome.report.retry for v in r.violations})


def fired(text, rule):
    return D.rule_fires(rule, text)


class PlainVerbs(unittest.TestCase):
    def test_every_verb_of_the_list_is_asked_for_at_every_strength_and_the_wanted_wording_passes(self):
        for source, wanted in VERBS:
            for strength in ("normal", "strong"):
                made = plan(source, strength)
                self.assertEqual([r.rules for r in made.requests], [["RPT-VERB"]], (strength, source))
            out = answered(source, replies={"R1": wanted})
            self.assertEqual(out.text, wanted, codes(out))
            self.assertFalse(fired(wanted, "RPT-VERB"), wanted)

    def test_the_request_names_the_words_for_this_verb(self):
        guide = plan("측정값을 표에 적었습니다.").requests[0].guides[0]
        self.assertIn("기재하다", guide)
        self.assertNotIn("삭제하다", guide)
        self.assertIn("말투 등급", guide)
        self.assertNotIn("말투 등급", " ".join(plan("측정값을 표에 적었습니다.", ending="nominal").requests[0].guides[:1]))

    def test_other_words_with_the_same_sound_are_left_alone(self):
        for text in OTHER:
            self.assertFalse(fired(text, "RPT-VERB"), text)

    def test_only_reports_have_these_rules(self):
        self.assertEqual(plan("결과를 노트에 씁니다.", document_type="blog").requests, [])
        self.assertEqual(plan("결과를 노트에 씁니다.", range="spelling").requests, [])

    def test_a_verb_and_the_chosen_ending_are_one_request(self):
        made = plan("측정값을 표에 적었습니다.", ending="nominal")
        self.assertEqual([r.rules for r in made.requests], [["RPT-VERB", "USER-ENDING"]])
        out = answered("측정값을 표에 적었습니다.", ending="nominal", replies={"R1": "측정값을 표에 기재함"})
        self.assertEqual(out.text, "측정값을 표에 기재함", codes(out))


class Wording(unittest.TestCase):
    def test_spoken_words_and_empty_openers_may_go(self):
        for source, wanted in (("온도가 좀 높았습니다.", "온도가 높았습니다."), ("그냥 기본값을 사용했습니다.", "기본값을 사용했습니다."),
                               ("사실 두 결과의 차이는 작았습니다.", "두 결과의 차이는 작았습니다."),
                               ("일단 기본값으로 시험했습니다.", "기본값으로 시험했습니다."),
                               ("한마디로 비용이 줄었습니다.", "비용이 줄었습니다."), ("결론부터 말씀드리면 비용이 줄었습니다.", "비용이 줄었습니다.")):
            self.assertEqual(plan(source).requests[0].tier, "FIX", source)
            out = answered(source, "normal", replies={"R1": wanted})
            self.assertEqual(out.text, wanted, codes(out))

    def test_the_same_words_with_another_meaning_stay(self):
        for text in ("일단 정지 후 좌우를 확인한다.", "사실관계를 확인한다.", "사실을 기록한다.", "좀 더 살펴본다."):
            self.assertFalse(fired(text, "RPT-SPOKEN"), text)

    def test_the_first_person_may_go_from_medium_on(self):
        source, wanted = "우리는 표본 30개를 측정했습니다.", "표본 30개를 측정했습니다."
        self.assertEqual(plan(source).requests, [])
        out = answered(source, replies={"R1": wanted})
        self.assertEqual(out.text, wanted, codes(out))

    def test_a_first_person_nobody_asked_to_drop_stays(self):
        source = "결과를 노트에 우리가 씁니다."
        self.assertEqual(answered(source, "normal", replies={"R1": "결과를 노트에 기록합니다."}).text, source)

    def test_connectives_from_medium_on(self):
        for source, wanted in (("측정 결과에 대해 검증했습니다.", "측정 결과를 검증했습니다."),
                               ("반복 실험을 통해 원인을 확인했습니다.", "반복 실험으로 원인을 확인했습니다."),
                               ("현장 점검을 수행했습니다.", "현장을 점검했습니다."), ("이 장치는 오차를 줄이는 것이다.", "이 장치는 오차를 감소시킨다.")):
            self.assertEqual(plan(source).requests, [], source)
            out = answered(source, replies={"R1": wanted})
            self.assertEqual(out.text, wanted, codes(out))

    def test_a_duty_is_carried_out(self):
        self.assertFalse(fired("관리감독자가 법정 업무를 수행한다.", "RPT-PERFORM"))

    def test_requests_in_a_row_are_not_questioned(self):
        self.assertEqual(plan("문을 닫기 바랍니다. 불을 끄기 바랍니다. 자리를 비우기 바랍니다.", "medium").requests, [])

    def test_a_definition_keeps_its_ending(self):
        self.assertFalse(fired("이 사업의 목적은 비용을 줄이는 것이다.", "RPT-GEOT"))

    def test_statute_wording_is_not_questioned(self):
        for rule in ("RPT-ABOUT", "RPT-THROUGH"):
            self.assertFalse(fired("법률 제36조에 대하여 고시를 통해 정한다.", rule))

    def test_the_third_same_ending_in_a_row(self):
        made = plan("밸브를 확인함. 배관을 확인함. 계기를 확인함. 도면을 검토함.", "medium")
        self.assertEqual([(r.sentence, r.rules) for r in made.requests], [("S3", ["RPT-RUN"])])


class FullStop(unittest.TestCase):
    def test_a_noun_ending_on_its_own_line_loses_the_full_stop(self):
        source = "- 점검 결과를 정리함.\n- 예산 절감 효과 확보.\n- 담당자가 확인한다.\n"
        made = plan(source)
        self.assertEqual([(f.before, f.after) for f in made.deterministic], [(".", ""), (".", "")])
        self.assertEqual(CK.check(made, source, response=None, attempt=1, flags=FLAGS).text,
                         "- 점검 결과를 정리함\n- 예산 절감 효과 확보\n- 담당자가 확인한다.\n")

    def test_it_does_not_come_back_with_an_edit_of_the_line(self):
        source = "- 점검 결과를 표에 적음.\n- 예산을 확정함.\n"
        out = answered(source, replies={"R1": "- 점검 결과를 표에 기재함."})
        self.assertEqual(out.text, "- 점검 결과를 표에 기재함\n- 예산을 확정함\n", codes(out))

    def test_between_sentences_of_one_line_it_stays(self):
        self.assertEqual(plan("점검 결과를 정리함. 담당자가 확인함.").deterministic, [])


class Safety(unittest.TestCase):
    def test_statutory_words_are_protected_with_any_middle_dot(self):
        for dot in "ㆍ·・":
            source = f"안전관리자가 유해{dot}위험요인을 표에 적는다."
            kept = {source[s.start:s.end] for s in plan(source, document_type="safety").protected if s.policy == "freeze"}
            self.assertEqual(kept, {"안전관리자", f"유해{dot}위험요인"})
            out = answered(source, document_type="safety", replies={"R1": f"안전담당자가 유해{dot}위험요인을 표에 기재한다."})
            self.assertEqual(out.text, source)
            out = answered(source, document_type="safety", replies={"R1": f"안전관리자가 유해{dot}위험요인을 표에 기재한다."})
            self.assertEqual(out.text, f"안전관리자가 유해{dot}위험요인을 표에 기재한다.", codes(out))

    def test_a_plain_report_does_not_protect_them(self):
        self.assertEqual([s for s in plan("안전관리자가 표에 적는다.").protected if s.kind == "term"], [])

    def test_every_term_names_its_law(self):
        data = json.loads((ROOT / "engine_runtime/sejong/data/safety_terms.json").read_text(encoding="utf-8"))
        laws = {source["id"] for source in data["sources"]}
        self.assertEqual({item["law"] for item in data["terms"]}, laws)
        self.assertEqual(len({item["term"] for item in data["terms"]}), len(data["terms"]))


class Leftovers(unittest.TestCase):
    def test_report_wording_that_stays_is_listed(self):
        rules = TM.parse({"version": 1, "documentType": "report"})
        found = TM.report("- 결과를 표에 적습니다.\n- 온도가 좀 높았다.\n- 결과를 기록한다.\n", rules)
        self.assertEqual((found["style"], found["styleTotal"]), ([{"term": "적습니다", "sentence": "결과를 표에 적습니다."},
                                                                 {"term": "좀", "sentence": "온도가 좀 높았다."}], 2))
        for other in ({"documentType": "blog"}, {"documentType": "report", "range": "spelling"}):
            self.assertEqual(TM.report("결과를 표에 적습니다.", TM.parse({"version": 1, **other}))["styleTotal"], 0)


class WholeDocument(unittest.TestCase):
    def test_what_a_report_asked_to_drop_is_no_fault_of_the_finished_text(self):
        before = "저는 온도를 25도로 설정했습니다. 사실 두 결과의 차이는 작았습니다.\n"
        after = "온도를 25도로 설정했습니다. 두 결과의 차이는 작았습니다.\n"
        self.assertNotEqual(VF.verify_document(before, after, flags=FLAGS, genre="report")["gate"], {"exit_code": 0})
        self.assertEqual(VF.verify_document(before, after, flags=FLAGS, genre="report", report=True)["gate"], {"exit_code": 0})


if __name__ == "__main__":
    unittest.main()
