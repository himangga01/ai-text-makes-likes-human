"""Compare the arms of an engine trial (SKILL.md). Prints counts; document text only for the arms named with --show.

Usage: python compare.py <folder> [--words words.txt] [--show ARM ...]"""
import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT))
from engine_runtime.sejong import config as C, diagnose as D, protect as P, terms as TM, text as T, verify as VF  # noqa: E402

REPORT_RULES = [rule for rule in D.RULES if rule.startswith("RPT-") and rule != "RPT-STOP"]
STYLE_RULES = [rule for rule in D.RULES if not rule.startswith("RPT-") and D.rule_tier(rule, "report")[1] != "report"]
NUMBER = re.compile(r"\d+(?:[.,:]\d+)*")


def lines(text):
    return [line.strip() for line in text.replace("\r\n", "\n").replace("\xa0", " ").split("\n") if line.strip()]


def hits(text, rules):
    doc = T.segment(text)
    return len(D.raw_hits(doc, P.protected_spans(doc, keep_words=TM.safety_terms()), rules, genre="report"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--words", type=Path)
    parser.add_argument("--show", nargs="*", default=[])
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    words = [w for w in args.words.read_text(encoding="utf-8").split("\n") if w.strip()] if args.words else []
    kept = TM._keep_pattern(tuple(dict.fromkeys([w.strip() for w in words] + list(TM.safety_terms()))))
    flags, totals = C.Flags.from_env({}), {}
    for source_file in sorted(args.folder.glob("*.txt")):
        name = source_file.stem
        source = source_file.read_text(encoding="utf-8")
        before = lines(source)
        results = sorted(args.folder.glob(f"{name}.*.out.json"))
        if not results:
            continue
        print(f"{name}: {len(before)} lines, report wording {hits(source, REPORT_RULES)}, other style {hits(source, STYLE_RULES)}")
        for path in results:
            arm, data = path.name[len(name) + 1:-len(".out.json")], json.loads(path.read_text(encoding="utf-8"))
            if data["error"]:
                print(f"  {arm}: error")
                continue
            output = data["parts"][0]
            after = lines(output)
            if len(before) != len(after):
                print(f"  {arm}: {len(before)} lines became {len(after)}")
                continue
            changed = [(a, b) for a, b in zip(before, after) if a.rstrip(".") != b.rstrip(".")]
            faults, _rate = VF.document_violations(source.replace("\xa0", " "), output, flags=flags, genre="report", report=True)
            row = {"seconds": data["seconds"], "changed": len(changed),
                   "kept words differ": sum(Counter(kept.findall(a)) != Counter(kept.findall(b)) for a, b in changed),
                   "numbers differ": sum(Counter(NUMBER.findall(a)) != Counter(NUMBER.findall(b)) for a, b in changed),
                   "report wording left": hits(output, REPORT_RULES), "other style left": hits(output, STYLE_RULES),
                   "check errors": sum(fault.severity == "hard" for fault in faults)}
            print(f"  {arm}: " + ", ".join(f"{key} {value:.0f}" for key, value in row.items()))
            totals.setdefault(arm, Counter()).update({**row, "texts": 1})
            if arm in args.show:
                for a, b in changed:
                    print(f"    - {a}\n    + {b}")
    for arm, total in totals.items():
        print(f"total {arm}: " + ", ".join(f"{key} {value:.0f}" for key, value in total.items()))


if __name__ == "__main__":
    main()
