"""Owner terms of Super Sejong Engine v2 (engine_runtime/sejong/terms.py): words that must stay, banned words, and the
contract word lock. Every sentence here is constructed."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from engine_runtime import quantities as Q, sejong_cli  # noqa: E402
from engine_runtime.sejong import check as CK, config as C, io, plan as PL, terms as TM, verify as VF  # noqa: E402
from engine_runtime.sejong.types import Options  # noqa: E402

FLAGS = C.Flags.from_env({})


def rules(**fields):
    return TM.parse({"version": 1, **fields})


class Parse(unittest.TestCase):
    def test_nothing_to_apply_is_no_rules(self):
        self.assertIsNone(TM.parse(None))
        self.assertIsNone(rules())
        self.assertIsNone(rules(keep=[], ban=[], contract=None))

    def test_words_are_trimmed_and_deduplicated(self):
        parsed = rules(keep=[" 본사 ", "본사", "안전관리자"], ban=["솔루션", {"term": " 적습니다 ", "use": "기재합니다"}])
        self.assertEqual(parsed.keep, ["본사", "안전관리자"])
        self.assertEqual([(b.term, b.use) for b in parsed.ban], [("솔루션", None), ("적습니다", "기재합니다")])

    def test_a_replacement_may_be_one_syllable(self):
        self.assertEqual(rules(ban=[{"term": "~을 통해", "use": "로"}]).ban[0].use, "로")

    def test_both_checks_are_on_unless_turned_off(self):
        self.assertTrue(rules(keep=["본사"]).strict)
        self.assertFalse(rules(keep=["본사"], strict=False).strict)

    def test_bad_input_is_refused(self):
        for bad in ("본사", {"version": 2, "keep": ["본사"]}, {"version": 1, "keep": "본사"}, {"version": 1, "keep": [""]},
                    {"version": 1, "keep": ["가"] }, {"version": 1, "keep": ["나" * 61]}, {"version": 1, "keep": ["본사\n지사"]},
                    {"version": 1, "ban": [{"use": "말"}]}, {"version": 1, "ban": [3]}, {"version": 1, "contract": "federal"},
                    {"version": 1, "keep": ["본사"], "strict": "yes"}, {"version": 1, "keep": ["본사"], "extra": 1},
                    {"version": 1, "keep": [f"낱말{i}" for i in range(301)]}):
            with self.subTest(bad=str(bad)[:40]), self.assertRaises(TM.RulesError):
                TM.parse(bad)

    def test_a_word_cannot_be_kept_and_banned(self):
        with self.assertRaises(TM.RulesError):
            rules(keep=["솔루션"], ban=["솔루션"])


class Keep(unittest.TestCase):
    def spans(self, text, *keep):
        return [text[a:b] for a, b in TM.keep_spans(text, keep)]

    def test_every_place_is_found_and_the_longest_word_wins(self):
        self.assertEqual(self.spans("본사는 본사 안전관리자를 둔다.", "본사", "안전관리자", "안전"), ["본사", "본사", "안전관리자"])

    def test_latin_words_match_whole_words(self):
        self.assertEqual(self.spans("AI 도구와 MAIN 화면", "AI"), ["AI"])


class Ban(unittest.TestCase):
    def hits(self, text, *ban):
        return [(text[a:b], rule.use) for a, b, rule in TM.ban_hits(text, rules(ban=list(ban)).ban)]

    def test_a_word_matches_at_its_start_with_any_ending(self):
        self.assertEqual(self.hits("솔루션을 제공합니다.", "솔루션"), [("솔루션", None)])
        self.assertEqual(self.hits("리솔루션을 제공합니다.", "솔루션"), [])

    def test_a_tilde_joins_the_word_before(self):
        self.assertEqual(self.hits("실험을 통해 확인했다.", "~을 통해"), [("을 통해", None)])
        self.assertEqual(self.hits("실험을 통해 확인했다.", "을 통해"), [])

    def test_spacing_inside_a_phrase_may_differ(self):
        self.assertEqual(self.hits("지금  바로 신청하세요.", "지금 바로"), [("지금  바로", None)])

    def test_the_replacement_travels_with_the_hit(self):
        self.assertEqual(self.hits("표에 적습니다.", {"term": "적습니다", "use": "기재합니다"}), [("적습니다", "기재합니다")])

    def test_the_guide_names_the_word_and_its_replacement(self):
        ban = rules(ban=["솔루션", {"term": "적습니다", "use": "기재합니다"}]).ban
        self.assertIn("「솔루션」", TM.ban_guide(ban[0]))
        self.assertIn("「적습니다」", TM.ban_guide(ban[1]))
        self.assertIn("「기재합니다」", TM.ban_guide(ban[1]))

    def test_a_banned_word_the_rewrite_adds_is_reported(self):
        ban = rules(ban=["가정", "솔루션"]).ban
        self.assertEqual(TM.introduced("비용을 계산했다.", "가정에 따라 비용을 계산했다.", ban), ["가정"])
        self.assertEqual(TM.introduced("솔루션을 골랐다.", "솔루션을 선택했다.", ban), [])


class ContractWords(unittest.TestCase):
    """The words that carry legal effect keep their number and order in every sentence of a contract."""
    CHANGED = [
        ("갑은 계약을 해지한다.", "갑은 계약을 해제한다."),
        ("을은 위약금을 갑에게 지급한다.", "을은 손해배상금을 갑에게 지급한다."),
        ("을은 사고를 지체 없이 갑에게 알린다.", "을은 사고를 갑에게 알린다."),
        ("임차인은 임대인에게 차임을 지급한다.", "임대인은 임차인에게 차임을 지급한다."),
        ("검수를 마친 날부터 30일 이내에 지급한다.", "검수를 마친 날부터 30일 이후에 지급한다."),
        ("도급인 및 수급인이 서명한다.", "도급인 또는 수급인이 서명한다."),
        ("직접 손해만 배상한다.", "직접 손해를 배상한다."),
        ("을은 도면, 사양서 등을 제출한다.", "을은 도면, 사양서를 제출한다."),
        ("을은 자료를 제출하여야 한다.", "을은 자료를 제출한다."),
        ("갑은 계약을 해지할 수 있다.", "갑은 계약을 해지하여야 한다."),
        ("을은 정보를 누설하여서는 아니 된다.", "을은 정보를 누설하지 아니한다."),
        ("갑과 을은 연대하여 책임을 진다.", "갑과 을은 함께 책임을 진다."),
        ("고의 또는 중대한 과실로 생긴 손해를 배상한다.", "고의 또는 과실로 생긴 손해를 배상한다."),
        ("위약금은 손해배상액의 예정으로 추정한다.", "위약금은 손해배상액의 예정으로 본다."),
        ("금액은 100만 원 이상으로 한다.", "금액은 100만 원 초과로 한다."),
        ("을은 품질을 유지하도록 노력하여야 한다.", "을은 품질을 유지하여야 한다."),
        ("갑은 하도급을 승인한다.", "갑은 재하도급을 승인한다."),
        ("인도한 날부터 책임을 진다.", "인도한 다음 날부터 책임을 진다."),
        ("갑은 현장을 지휘ㆍ감독한다.", "갑은 현장을 지원한다."),
        ("임차인은 목적물을 사용, 수익한다.", "임차인은 목적물을 사용한다."),
        ("을이 과실 없음을 입증한 경우에는 책임을 면한다.", "을에게 과실이 없는 경우에는 책임을 면한다."),
    ]
    SAME = [
        ("을은 갑의 동의 없이 하도급할수 없다.", "을은 갑의 동의 없이 하도급할 수 없다."),
        ("을은 대리인으로써 서명한다.", "을은 대리인으로서 서명한다."),
        ("계약 기간중 단가를 유지한다.", "계약 기간 중 단가를 유지한다."),
        ("을은 자료를 제출하여야 한다.", "을은 자료를 제출해야 한다."),
        ("을은 자료를 양도하지 아니한다.", "을은 자료를 양도하지 않는다."),
        ("검수가 끝난뒤 대금을 지급한다.", "검수가 끝난 뒤 대금을 지급한다."),
        ("문서로 통지하지만 급하면 전화로 알린다.", "문서로 통지하나 급하면 전화로 알린다."),
    ]

    def test_a_changed_word_is_found(self):
        for source, output in self.CHANGED:
            with self.subTest(output):
                self.assertTrue(TM.contract_changed(source, output))

    def test_spelling_corrections_pass(self):
        for source, output in self.SAME:
            with self.subTest(output):
                self.assertEqual(TM.contract_changed(source, output), [])

    def test_the_owner_may_replace_a_legal_word_with_the_wording_they_gave(self):
        ban = rules(ban=[{"term": "지체상금", "use": "지연배상금"}]).ban
        source = "을은 지체상금을 갑에게 낸다."
        self.assertEqual(TM.contract_changed(source, "을은 지연배상금을 갑에게 낸다.", ban), [])
        self.assertTrue(TM.contract_changed(source, "을은 지연배상금을 갑에게 낼 수 있다.", ban))
        self.assertTrue(TM.contract_changed(source, "을은 위약금을 갑에게 낸다.", ban))

    def test_the_words_come_from_the_researched_list(self):
        listed = json.loads((ROOT / "docs/research/2026-12-31-contract-terms/terms.json").read_text(encoding="utf-8"))
        exact = {m["term"] for m in listed["terms"] if m["lock"] == "exact"}
        self.assertGreater(len(TM.contract_data()["terms"]), 350)
        self.assertLessEqual(set(TM.contract_data()["terms"]), exact)
        # Nouns that end like a verb form must not be lost when the list is built.
        self.assertLessEqual({"기한", "납품기한", "양여", "지연배상금", "계약상대자"}, set(TM.contract_data()["terms"]))
        self.assertEqual([p["national"] for p in TM.contract_data()["basis"]], [p["국가계약"] for p in listed["basisPairs"]])


class WrittenAmounts(unittest.TestCase):
    """오백만 원 is the same amount as 500만 원 and another one than 육백만 원, for every text."""

    def test_an_amount_in_words_equals_its_digits(self):
        for words, digits in (("오백만 원", "500만 원"), ("일천이백만 원", "1,200만 원"), ("삼억 오천만 원", "3억 5,000만 원"),
                              ("이십오만 명", "25만 명"), ("금 만 원", "금 1만 원"), ("일억 원", "1억원"),
                              ("오백이십만 삼천 원", "520만 3천 원"), ("일금 오백만원정", "일금 500만원정")):
            with self.subTest(words):
                self.assertEqual(Q.signed_quantities(words), Q.signed_quantities(digits))

    def test_a_magnitude_after_digits_is_counted_once(self):
        self.assertEqual(Q.signed_quantities("3천 원"), Q.signed_quantities("3,000원"))
        self.assertEqual(Q.signed_quantities("500 만 원"), Q.signed_quantities("500 만 원 "))
        self.assertEqual(Q.number_words("500 만 원"), {})

    def test_a_changed_amount_is_rejected(self):
        for source, output in (("계약금은 오백만 원으로 한다.", "계약금은 육백만 원으로 한다."),
                               ("보증금은 삼억 오천만 원이다.", "보증금은 삼억 원이다."),
                               ("참가자는 이십오만 명이다.", "참가자는 이십만 명이다.")):
            with self.subTest(output):
                self.assertIn("quantity_changed", VF.verify_document(source, output, flags=FLAGS)["hardFailures"])

    def test_ordinary_words_are_not_amounts(self):
        for text in ("꽃이 만개했다.", "만원 버스를 탔다.", "만일 비가 오면 쉰다.", "조 원장이 왔다.", "이만 명령을 마친다.", "수백만 원이 든다."):
            with self.subTest(text):
                self.assertEqual(Q.number_words(text), {})


def plan(text, strength="normal", **fields):
    return PL.build_plan(text, options=Options("text-file", strength, "general"), flags=FLAGS, rules=rules(**fields))


def reply(**texts):
    return {"replacements": [{"id": k, "text": v, "reason": ""} for k, v in texts.items()], "rewrittenText": "", "warnings": []}


class PlanWithTerms(unittest.TestCase):
    TEXT = "본사는 결과를 표에 적습니다. 실험을 통해 원인을 찾았습니다."

    def test_no_rules_leaves_the_plan_as_it_was(self):
        before = PL.build_plan(self.TEXT, options=Options("text-file", "normal", "general"), flags=FLAGS)
        self.assertEqual(plan(self.TEXT).to_json(), before.to_json())
        self.assertNotIn("rules", before.to_json())

    def test_a_kept_word_is_a_protected_span(self):
        spans = [(s.kind, s.policy, self.TEXT[s.start:s.end]) for s in plan(self.TEXT, keep=["본사"]).protected]
        self.assertIn(("term", "freeze", "본사"), spans)

    def test_a_banned_word_is_requested_at_every_strength(self):
        made = plan(self.TEXT, ban=[{"term": "적습니다", "use": "기재합니다"}, "~을 통해"])
        self.assertEqual([(r.sentence, r.rules, r.tier) for r in made.requests],
                         [("S1", ["USER-BAN"], "FIX"), ("S2", ["USER-BAN"], "FIX")])
        self.assertIn("「기재합니다」", made.requests[0].guides[0])
        self.assertTrue(made.needs_model)

    def test_a_kept_word_is_never_requested(self):
        self.assertEqual(plan("본사 솔루션 팀이 맡는다.", keep=["본사 솔루션 팀"], ban=["솔루션"]).requests, [])

    def test_a_job_with_rules_takes_sentence_replies_only(self):
        # A whole-text reply carries no sentence ids, so the caller's own check could not look at each sentence.
        self.assertFalse(plan(self.TEXT, "very-strong", keep=["본사"]).options.allow_full_text)
        self.assertTrue(plan(self.TEXT, "very-strong").options.allow_full_text)

    def test_the_plan_file_carries_the_rules(self):
        made = plan(self.TEXT, keep=["본사"], ban=["적습니다", {"term": "~을 통해", "use": "로"}], strict=False)
        with tempfile.TemporaryDirectory() as folder:
            io.write_plan(Path(folder) / "plan.json", made)
            self.assertEqual(io.read_plan(Path(folder) / "plan.json").rules, made.rules)


class CheckWithTerms(unittest.TestCase):
    def run_check(self, text, answer, **fields):
        made = plan(text, **fields)
        first = CK.check(made, text, response=answer, attempt=1, flags=FLAGS)
        return first, made

    def test_the_replacement_is_accepted(self):
        text = "본사는 결과를 표에 적습니다."
        first, _ = self.run_check(text, reply(R1="본사는 결과를 표에 기재합니다."), keep=["본사"], ban=["적습니다"])
        self.assertEqual(first.text, "본사는 결과를 표에 기재합니다.")
        self.assertEqual(first.report.request_status["FIXED"], 1)

    def test_a_lost_kept_word_is_retried_and_then_put_back(self):
        text = "본사는 결과를 표에 적습니다."
        lost = reply(R1="본부는 결과를 표에 기재합니다.")
        first, made = self.run_check(text, lost, keep=["본사"], ban=["적습니다"])
        self.assertEqual(first.report.policy, "retry")
        self.assertIn("protected_span_changed", [v.code for v in first.report.retry[0].violations])
        second = CK.check(made, text, response=lost, attempt=2, base=first.text, flags=FLAGS)
        self.assertEqual(second.text, text)

    def test_a_banned_word_added_by_the_rewrite_is_a_violation(self):
        text = "비용을 표에 적습니다."
        first, _ = self.run_check(text, reply(R1="가정한 비용을 표에 기재합니다."), ban=["적습니다", "가정"])
        self.assertEqual(first.report.policy, "retry")
        self.assertIn("banned_word_added", [v.code for v in first.report.retry[0].violations])

    def test_an_unanswered_ban_counts_as_still_present(self):
        text = "결과를 표에 적습니다."
        first, _ = self.run_check(text, reply(R1="결과를 표에 잘 적습니다."), ban=["적습니다"])
        self.assertEqual(first.report.request_status["STILL_PRESENT"], 1)

    def test_a_contract_gets_no_optional_rewording(self):
        text = "을은 결과에 대해 분석을 진행한다. 이는 중요한 역할을 한다."
        self.assertTrue(plan(text, "strong", ban=["없는말"]).open_review.enabled)
        made = plan(text, "strong", contract="private")
        self.assertEqual((made.requests, made.open_review.enabled, made.needs_model), ([], False, False))

    def test_a_contract_word_changed_by_the_rewrite_is_put_back(self):
        text = "을은 계약의 해지를 통해 위약금을 청구한다."
        answer = reply(R1="을은 계약의 해제로 위약금을 청구한다.")
        first, made = self.run_check(text, answer, contract="private", ban=["~를 통해"])
        self.assertIn("contract_word_changed", [v.code for v in first.report.retry[0].violations])
        self.assertEqual(CK.check(made, text, response=answer, attempt=2, base=first.text, flags=FLAGS).text, text)

    def test_the_default_engine_check_can_object(self):
        text = "결과를 표에 적습니다."
        made = plan(text, ban=["적습니다"])
        answer = reply(R1="결과를 표에 기재합니다.")
        first = CK.check(made, text, response=answer, attempt=1, flags=FLAGS, objections=["S1"])
        self.assertIn("default_check_failed", [v.code for v in first.report.retry[0].violations])
        self.assertEqual(CK.check(made, text, response=answer, attempt=1, flags=FLAGS).text, "결과를 표에 기재합니다.")


class Report(unittest.TestCase):
    def test_banned_words_that_stay_are_listed_with_their_sentence(self):
        found = TM.report("# 솔루션 안내\n\n솔루션을 제공한다. 그는 “솔루션이 좋다”고 했다. 결과를 표에 적습니다.",
                          rules(ban=["솔루션", {"term": "적습니다", "use": "기재합니다"}]))
        self.assertEqual([(i["term"], i["sentence"], i.get("use")) for i in found["left"]],
                         [("솔루션", "솔루션 안내", None), ("솔루션", "솔루션을 제공한다.", None),
                          ("적습니다", "결과를 표에 적습니다.", "기재합니다")])
        self.assertEqual(found["leftTotal"], 3)

    def test_a_kept_word_is_not_a_leftover(self):
        self.assertEqual(TM.report("본사 솔루션 팀이 맡는다.", rules(keep=["본사 솔루션 팀"], ban=["솔루션"]))["left"], [])

    def test_a_kept_word_in_a_heading_is_not_listed(self):
        # The whole heading is one protected span, which used to hide that a kept word stands in it.
        job = rules(keep=["실시계획"], ban=[{"term": "실시", "use": "시행"}])
        text = "# 연간 목표·세부 실시계획\n\n본문 문장을 여기에 적는다.\n\n# 실시 현황\n\n다음 문장을 여기에 적는다.\n"
        self.assertEqual([item["sentence"] for item in TM.report(text, job)["left"]], ["실시 현황"])

    def test_words_of_the_other_law_are_reported(self):
        text = "계약담당자는 지체상금을 부과한다."
        self.assertEqual([(i["term"], i["expected"]) for i in TM.report(text, rules(contract="local"))["basis"]],
                         [("지체상금", "지연배상금")])
        self.assertEqual([(i["term"], i["expected"]) for i in TM.report(text, rules(contract="national"))["basis"]],
                         [("계약담당자", "계약담당공무원")])
        self.assertEqual(TM.report(text, rules(contract="private"))["basis"], [])

    def test_official_plain_words_are_offered_for_a_contract_only(self):
        text = "을은 익일까지 당해 서류를 제출하고 “당해 연도”라고 적는다."
        self.assertEqual([(i["term"], i["plain"]) for i in TM.report(text, rules(contract="private"))["plain"]],
                         [("익일", "다음 날"), ("당해", "해당")])
        self.assertEqual(TM.report(text, rules(ban=["없는말"]))["plain"], [])

    def test_a_long_list_is_cut_but_counted(self):
        found = TM.report("솔루션을 쓴다.\n" * 80, rules(ban=["솔루션"]))
        self.assertEqual((len(found["left"]), found["leftTotal"]), (50, 80))


class CommandLine(unittest.TestCase):
    TEXT = "본사는 결과를 표에 적습니다. 솔루션을 고릅니다."

    def job(self, folder, **fields):
        run = Path(folder)
        (run / "01_input.txt").write_text(self.TEXT, encoding="utf-8", newline="")
        (run / "rules.json").write_text(json.dumps({"version": 1, **fields}, ensure_ascii=False), encoding="utf-8")
        code = sejong_cli.main(["prepare", "--run-dir", str(run), "--analyse", "--input-kind", "text-file", "--strength", "normal",
                                "--genre", "report", "--rules", str(run / "rules.json")])
        return run, code

    def check(self, run, answer, *extra):
        (run / "reply.json").write_text(json.dumps(answer, ensure_ascii=False), encoding="utf-8")
        code = sejong_cli.main(["check", "--plan", str(run / "plan-01.json"), "--source", str(run / "01_chunk_01_input.txt"),
                                "--response", str(run / "reply.json"), "--attempt", "1", "--out", str(run / "02_chunk_01_rewritten.txt"),
                                "--report", str(run / "check.json"), *extra])
        return code, json.loads((run / "check.json").read_text(encoding="utf-8"))

    def test_rules_go_from_the_job_to_the_leftover_list(self):
        with tempfile.TemporaryDirectory() as folder:
            run, code = self.job(folder, keep=["본사"], ban=[{"term": "적습니다", "use": "기재합니다"}, "솔루션"])
            self.assertEqual(code, 0)
            self.assertEqual(self.check(run, reply(R1="본사는 결과를 표에 기재합니다."))[0], 0)
            self.assertEqual(sejong_cli.main(["finalize", "--run-dir", str(run)]), 0)
            self.assertEqual((run / "03_reassembled.md").read_text(encoding="utf-8"), "본사는 결과를 표에 기재합니다. 솔루션을 고릅니다.")
            left = json.loads((run / "04_terms_report.json").read_text(encoding="utf-8"))["left"]
            self.assertEqual(left, [{"term": "솔루션", "sentence": "솔루션을 고릅니다."}])

    def test_objections_reach_the_check(self):
        with tempfile.TemporaryDirectory() as folder:
            run, _ = self.job(folder, ban=["적습니다"])
            (run / "objections.json").write_text('["S1"]', encoding="utf-8")
            code, report = self.check(run, reply(R1="본사는 결과를 표에 기재합니다."), "--objections", str(run / "objections.json"))
            self.assertEqual((code, report["retry"][0]["violations"][0]["code"]), (1, "default_check_failed"))

    def test_a_job_without_rules_writes_no_list(self):
        with tempfile.TemporaryDirectory() as folder:
            run, _ = self.job(folder)
            self.check(run, reply())
            sejong_cli.main(["finalize", "--run-dir", str(run)])
            self.assertFalse((run / "04_terms_report.json").exists())

    def test_unusable_rules_fail_the_step(self):
        with tempfile.TemporaryDirectory() as folder:
            self.assertEqual(self.job(folder, keep="본사")[1], 1)


if __name__ == "__main__":
    unittest.main()
