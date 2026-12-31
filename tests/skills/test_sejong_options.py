"""How far a job may edit (range: spelling only) and the ending its statements take (ending), engine side."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from engine_runtime.sejong import check as CK, config as C, plan as PL, terms as TM, verify as VF  # noqa: E402
from engine_runtime.sejong.types import Options  # noqa: E402

FLAGS = C.Flags.from_env({})


def rules(**fields):
    return TM.parse({"version": 1, **fields})


def plan(text, strength="normal", kind="text-file", **fields):
    return PL.build_plan(text, options=Options(kind, strength, "report"), flags=FLAGS, rules=rules(**fields))


def reply(**texts):
    return {"replacements": [{"id": k, "text": v, "reason": "16 한글 맞춤법·표준어 규정 위반" if k.startswith("S") else ""}
                             for k, v in texts.items()], "rewrittenText": "", "warnings": []}


def decided(text, answer, strength="normal", objections=(), **fields):
    made = plan(text, strength, **fields)
    return CK.check(made, text, response=answer, attempt=1, flags=FLAGS, objections=objections)


def codes(outcome):
    return sorted({v.code for r in outcome.report.retry for v in r.violations})


class Parse(unittest.TestCase):
    def test_the_defaults_ask_for_nothing(self):
        self.assertIsNone(rules(range="wording", ending="keep"))

    def test_the_choices_are_closed(self):
        self.assertEqual((rules(range="spelling").range, rules(ending="haera").ending), ("spelling", "haera"))
        for bad in ({"range": "all"}, {"ending": "반말"}, {"ending": 1}):
            with self.assertRaises(TM.RulesError):
                rules(**bad)


    def test_a_kind_of_text_alone_is_a_job_with_rules(self):
        chosen = rules(documentType="report")
        self.assertEqual((chosen.keep, chosen.ban, chosen.strict, chosen.range, chosen.ending), ([], [], True, None, None))
        self.assertEqual(TM.report("담당자가 확인합니다.", chosen)["leftTotal"], 0)
        with self.assertRaises(TM.RulesError):
            rules(documentType="poem")


class Ending(unittest.TestCase):
    TEXT = "점검 결과를 정리했습니다. 담당자가 매주 확인합니다."

    def test_every_statement_in_another_ending_is_requested(self):
        self.assertEqual([r.sentence for r in plan(self.TEXT, ending="haera").requests], ["S1", "S2"])
        self.assertEqual(plan(self.TEXT, ending="hapsyo").requests, [])

    def test_questions_commands_headings_quotes_and_noun_endings_are_left_alone(self):
        text = "# 점검을 했습니다\n\n점검했습니까? 지금 확인하십시오. 신청해 주세요. 결과 정리 완료. “끝났습니다.”"
        self.assertEqual(plan(text, ending="haera").requests, [])

    def test_the_chosen_ending_is_accepted(self):
        for ending, first, second in (("haera", "정리했다.", "확인한다."), ("nominal", "정리함.", "확인함."), ("haeyo", "정리했어요.", "확인해요.")):
            answer = reply(R1="점검 결과를 " + first, R2="담당자가 매주 " + second)
            out = decided(self.TEXT, answer, ending=ending)
            self.assertEqual(out.text, "점검 결과를 " + first + " 담당자가 매주 " + second, (ending, codes(out)))
        plain = "점검 결과를 정리했다. 담당자가 매주 확인한다."
        out = decided(plain, reply(R1="점검 결과를 정리했습니다.", R2="담당자가 매주 확인합니다."), ending="hapsyo")
        self.assertEqual(out.text, self.TEXT, codes(out))

    def test_need_and_expectation_are_the_same_in_a_noun_ending(self):
        for source, wanted in (("추가 검토가 필요하다.", "추가 검토가 필요함."), ("비용이 줄어들 것으로 기대된다.", "비용이 줄어들 것으로 기대됨."),
                               ("원인은 누수로 보인다.", "원인은 누수로 보임.")):
            out = decided(source, reply(R1=wanted), ending="nominal")
            self.assertEqual(out.text, wanted, codes(out))
            self.assertEqual(VF.verify_document(source, wanted, flags=FLAGS, level="NOMINAL")["gate"], {"exit_code": 0})
        for source, other in (("추가 검토가 필요하다.", "추가 검토가 가능함."), ("비용이 줄어들 것으로 기대된다.", "비용이 줄어듦."), ("장비를 점검한다.", "장비 점검이 필요함.")):
            self.assertEqual(decided(source, reply(R1=other), ending="nominal").text, source, other)

    def test_a_noun_ending_drops_the_full_stop_only_on_a_line_of_its_own(self):
        lines = "- 점검 결과를 정리했습니다.\n- 담당자가 매주 확인합니다."
        self.assertTrue(all("마침표는 뺀다" in r.guides[0] for r in plan(lines, ending="nominal").requests))
        self.assertTrue(all("마침표는 그대로" in r.guides[0] for r in plan(self.TEXT, ending="nominal").requests))
        out = decided(lines, reply(R1="- 점검 결과를 정리함", R2="- 담당자가 매주 확인함"), ending="nominal")
        self.assertEqual(out.text, "- 점검 결과를 정리함\n- 담당자가 매주 확인함", codes(out))

    def test_another_ending_than_the_chosen_one_is_refused(self):
        out = decided(self.TEXT, reply(R1="점검 결과를 정리했어요."), ending="haera")
        self.assertTrue(out.text.startswith("점검 결과를 정리했습니다."))
        self.assertIn("voice_level", codes(out))

    def test_a_changed_meaning_is_still_refused(self):
        for bad in ("점검 결과를 정리하지 않았다.", "점검 결과를 정리해야 한다."):
            self.assertTrue(decided(self.TEXT, reply(R1=bad), ending="haera").text.startswith("점검 결과를 정리했습니다."), bad)

    def test_the_default_check_does_not_block_the_chosen_ending(self):
        out = decided(self.TEXT, reply(R1="점검 결과를 정리했다."), ending="haera", objections=["S1"])
        self.assertTrue(out.text.startswith("점검 결과를 정리했다."))

    def test_statements_left_in_another_ending_are_listed(self):
        found = TM.report("점검 결과를 정리했다. 담당자가 매주 확인합니다. 확인했습니까?", rules(ending="haera"))
        self.assertEqual((found["ending"], found["endingTotal"]), ([{"sentence": "담당자가 매주 확인합니다."}], 1))
        self.assertEqual(TM.report("담당자가 확인합니다.", rules(keep=["담당자"]))["endingTotal"], 0)


class WholeDocument(unittest.TestCase):
    def test_the_chosen_ending_is_no_fault_of_the_finished_text(self):
        before = "점검 결과를 정리했습니다. 담당자가 매주 확인합니다. 확인했습니까?\n"
        after = "점검 결과를 정리했다. 담당자가 매주 확인한다. 확인했습니까?\n"
        self.assertEqual(VF.verify_document(before, after, flags=FLAGS)["hardFailures"], ["voice_level"])
        self.assertEqual(VF.verify_document(before, after, flags=FLAGS, level="HAERA")["gate"], {"exit_code": 0})
        self.assertEqual(VF.verify_document(before, before.replace("확인했습니까?", "확인했나?"), flags=FLAGS, level="HAERA")["hardFailures"], ["voice_level"])


class SpellingOnly(unittest.TestCase):
    TEXT = "을은 대리인으로써 계약을 체결할수 있다. 이는 중요한 역할을 한다고 볼 수 있다."

    def test_only_spelling_is_asked_for_and_the_model_looks_at_every_sentence(self):
        for strength in ("normal", "strong", "very-strong"):
            made = plan(self.TEXT, strength, range="spelling")
            self.assertEqual([r for r in made.requests if not all(rule.startswith("SSJ-N") for rule in r.rules)], [])
            self.assertEqual((made.open_review.enabled, made.options.allow_full_text), (True, False))
            self.assertGreaterEqual(made.open_review.max_sentences, 2)

    def test_a_contract_with_spelling_only_gets_the_model_pass(self):
        self.assertTrue(plan(self.TEXT, contract="private", range="spelling").open_review.enabled)
        self.assertFalse(plan(self.TEXT, contract="private").open_review.enabled)

    def test_spelling_and_spacing_fixes_pass(self):
        for wrong, right in (("을은 대리인으로써 계약을 체결한다.", "을은 대리인으로서 계약을 체결한다."),
                             ("이 조건은 안되서 다시 정한다.", "이 조건은 안돼서 다시 정한다."),
                             ("몇일 안에 답을 보낸다.", "며칠 안에 답을 보낸다."),
                             ("오랫만에 회의를 열었다.", "오랜만에 회의를 열었다."),
                             ("담당자가 확인 할 예정이다.", "담당자가 확인할 예정이다."),
                             ("담당자이 결과를 확인한다.", "담당자가 결과를 확인한다."),
                             ("보고서을 매주 낸다.", "보고서를 매주 낸다."),
                             ("화일을 매주 보낸다.", "파일을 매주 보낸다."),
                             ("타겟을 다시 정한다.", "타깃을 다시 정한다.")):
            out = decided(wrong, reply(S1=right), range="spelling")
            self.assertEqual(out.text, right, codes(out))

    def test_a_corrected_prohibition_is_no_changed_legal_word(self):
        source = "을은 대리인으로써 처리가 안되서 계약을 미룬다."
        for right in ("을은 대리인으로서 처리가 안돼서 계약을 미룬다.", "을은 대리인으로서 처리가 안 돼서 계약을 미룬다."):
            for fields in ({"contract": "private"}, {"range": "spelling"}):
                out = decided(source, reply(R1=right), **fields)
                self.assertEqual(out.text, right, codes(out))
        self.assertEqual(TM.contract_changed("이 조건은 안 된다.", "이 조건은 된다."), ["PROHIBIT"])

    def test_other_wording_is_refused(self):
        for text, other in (("갑은 대금을 지급한다.", "을은 대금을 지급한다."), ("담당자가 결과를 사용한다.", "담당자가 결과를 쓴다."),
                            ("담당자가 결과를 다시 확인한다.", "담당자가 결과를 확인한다."), ("계약을 해지한다.", "계약을 해제한다."),
                            ("결과를 바로 알린다.", "결과를 즉시 알린다."), ("비가 많이 온다.", "해가 많이 온다."),
                            ("가수가 무대에 선다.", "배우가 무대에 선다.")):
            self.assertEqual(decided(text, reply(S1=other), range="spelling").text, text, other)

    def test_a_banned_word_may_still_be_replaced(self):
        out = decided("결과를 표에 적습니다.", reply(R1="결과를 표에 기재합니다."), range="spelling", ban=[{"term": "적습니다", "use": "기재합니다"}])
        self.assertEqual(out.text, "결과를 표에 기재합니다.")


if __name__ == "__main__":
    unittest.main()
