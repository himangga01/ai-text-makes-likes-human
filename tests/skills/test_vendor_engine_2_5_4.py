"""Behaviour the portal relies on from engine im-not-ai 2.5.4 (commit 2b38e63) with the portal patch on top."""
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from engine_runtime import comma_guard, workflow  # noqa: E402
from engine_runtime.lexical_check import lexical_check  # noqa: E402

VENDOR = ROOT / "vendor" / "humanize-engine"
_, checks, _, _ = workflow.modules(VENDOR)


class Headings(unittest.TestCase):
    def codes(self, before, after):
        return [failure.code for failure in checks.check_headings(before, after)]

    def test_removing_heading_decoration_or_a_cliche_tail_keeps_the_heading(self):
        self.assertEqual(self.codes("## 🚀 도입 배경\n\n본문이다.\n", "## 도입 배경\n\n본문이다.\n"), [])
        self.assertEqual(self.codes("## 지역 축제에 대한 고찰\n\n본문이다.\n", "## 지역 축제\n\n본문이다.\n"), [])

    def test_a_lost_or_changed_heading_still_fails(self):
        self.assertEqual(self.codes("## 도입 배경\n\n본문이다.\n", "본문이다.\n"), ["heading_lost"])
        self.assertEqual(self.codes("## 온도 20℃ 기준\n\n본문이다.\n", "## 온도 기준\n\n본문이다.\n"), ["heading_lost"])


class InlineMarkers(unittest.TestCase):
    def markers(self, text):
        return [number for number, _ in checks.extract_inline_markers(text)]

    def test_decimals_and_model_names_are_not_footnotes_but_real_markers_are(self):
        self.assertEqual(self.markers("두 구간이 겹쳤다(겹침 0.2)."), [])      # upstream 98e6c41
        self.assertEqual(self.markers("모델을 바꿨다(기존 GPT-4)."), [])        # portal patch
        self.assertEqual(self.markers("매출이 증가했다.1) 비용은 줄었다2)."), ["1", "2"])


class Commas(unittest.TestCase):
    def test_vendor_keeps_portal_exceptions_next_to_the_word_budget(self):
        vendor = comma_guard.load_vendor()
        before = "정리한 항목은 재고 부채 광고비다. 서류를 검토하고, 보냈다.\n"
        after = "정리한 항목은 재고, 부채, 광고비다. 서류를 꼼꼼히 검토하고, 다시 보고, 보냈다.\n"
        text, report = vendor.strip_injected(before, after)
        self.assertEqual(text, "정리한 항목은 재고, 부채, 광고비다. 서류를 꼼꼼히 검토하고, 다시 보고 보냈다.\n")
        self.assertEqual(report["commas_removed"], 1)


class Lexicon(unittest.TestCase):
    def test_new_entries_reach_the_check_and_name_only_the_flagged_noun(self):
        entries = json.loads((VENDOR / "skills/humanize-korean/references/lexicon.json").read_text(encoding="utf-8"))["entries"]
        self.assertEqual(len(entries), 197)
        result = lexical_check("기술과 제도는 혁신을 굴리는 두 바퀴다.")
        self.assertIn("바퀴", result["block"])
        self.assertEqual(result["replaceableNouns"], ["바퀴"])

    def test_direct_text_leaves_out_entries_its_preservation_check_rejects(self):
        text = "높은 금리가 내수 회복의 발목을 잡았다. 이 방식이 빠른 까닭은 단순하다."
        both, direct = lexical_check(text), lexical_check(text, direct_text=True)
        self.assertIn("발목", both["block"])
        self.assertNotIn("발목", direct["block"])
        self.assertIn("까닭", direct["block"])
        self.assertEqual(lexical_check("기술과 제도는 두 바퀴다.", direct_text=True), {"block": "", "replaceableNouns": []})
        self.assertEqual(workflow.lexical_hints(text, direct_text=True), direct["block"])
        self.assertEqual(workflow.lexical_nouns(text), direct["replaceableNouns"])

    def test_literal_uses_and_plain_dates_are_not_flagged(self):
        for text in ("자전거 바퀴를 갈았다.", "오늘 회의에서 예산을 확정했다."):
            with self.subTest(text=text):
                self.assertEqual(lexical_check(text), {"block": "", "replaceableNouns": []})

    def test_every_entry_together_fits_the_prompt_limit(self):
        # prompt-builder.ts drops a block longer than MAX_LEXICAL_HINTS_CHARS (12,000) without a warning.
        entries = json.loads((VENDOR / "skills/humanize-korean/references/lexicon.json").read_text(encoding="utf-8"))["entries"]
        blocks = sorted((len(lexical_check(entry.get("test_positive") or "")["block"]) for entry in entries), reverse=True)
        self.assertLess(sum(blocks[:15]), 12_000)


if __name__ == "__main__":
    unittest.main()
