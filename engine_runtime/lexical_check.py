"""The vendor lexical layer's check for one source text, as the portal and the skill Gateway use it.

Returns the `[어휘 점검]` block (vendor `lexical_layer.render_hint_block`; for direct text without the entries in
`DIRECT_TEXT_REJECTED`) and the nouns the
direct-text concept guard may let the rewrite replace (`replaceableNouns`). Without them the guard rejects
the very edit the block asks for: "세 가지 렌즈로" → "세 가지 관점에서" drops the source noun 렌즈, and a
dropped source noun is a concept violation (src/engine/direct-text-fidelity.ts). Owner decision 2026-11-22:
allow only that noun, nothing around it.

A noun is replaceable when a lexicon entry shown in the block matched it in the source as one whole Hangul
word (a phrase match such as "미묘한 접근" names no replaceable noun, so 접근 stays protected), outside
direct quotations, and the entry asks for the change: every 'change' (바꿈 우선) entry, and a 'conditional'
entry only when the source uses it at least twice, the repetition its own guidance names as the reason to
change it.

    python engine_runtime/lexical_check.py --input chunk.txt --vendor-root vendor/humanize-engine [--genre essay] [--direct-text]

prints {"block": ..., "replaceableNouns": [...]} and exits 0, or exits 1 when the layer cannot run.
"""
from __future__ import annotations

import argparse
import importlib
import json
from pathlib import Path
import re
import sys

DEFAULT_VENDOR = Path(__file__).resolve().parent.parent / "vendor" / "humanize-engine"
WORD = re.compile(r"[가-힣]{2,}")
# A conditional entry is changed when it is repeated (its "[조건부]" guidance); one use is left alone.
CONDITIONAL_MIN_USES = 2
# Entries of engine 2.5.x whose own example edit the direct-text preservation check rejects (it drops a noun, a
# modality or a sentence: "발목을 잡았다" → "회복되지 않았다"). One rejected sentence costs the whole first attempt, so on
# direct text the block does not ask for them; TXT/MD files, which that check does not cover, still get them.
# tests/integration/lexical-direct-text.test.ts compares this set with the check itself.
DIRECT_TEXT_REJECTED = frozenset((
    "ISS-001", "ISS-002", "ISS-004", "ISS-007", "ISS-008", "ISS-011", "WEB-001", "WEB-008", "WEB-014",
    "WEB-021", "WEB-022", "WEB-023", "WEB-027", "WEB-029", "WEB-030", "WEB-032", "WEB-036", "WEB-037",
    "WEB-038", "WEB-039", "WEB-040", "WEB-041", "WEB-042", "WEB-048", "WEB-062", "WEB-066", "WEB-070",
    "WEB-076", "WEB-078", "WEB-099", "WEB-105", "WEB-108", "WEB-109", "WEB-111", "WEB-112", "WEB-130",
    "WEB-131", "WEB-132", "WEB-134",
))


def _layer(vendor: Path):
    scripts = Path(vendor).resolve() / "scripts"
    if not (scripts / "lexical_layer.py").is_file():
        raise ValueError("Humanize lexical layer is missing")
    if str(scripts) not in sys.path:
        sys.path.insert(0, str(scripts))
    return importlib.import_module("lexical_layer")


def lexical_check(text: str, vendor: Path = DEFAULT_VENDOR, genre: str = "essay", direct_text: bool = False) -> dict:
    layer = _layer(vendor)
    hits = layer.find_hits(text, genre)
    if direct_text:
        hits = [hit for hit in hits if hit["id"] not in DIRECT_TEXT_REJECTED]
    shown = hits[: layer.MAX_HINTS]
    eligible = {hit["id"] for hit in shown
                if hit["tier"] == "change" or (hit["tier"] == "conditional" and hit["count"] >= CONDITIONAL_MIN_USES)}
    quotes = layer.quote_spans(text)
    nouns: set[str] = set()
    for entry in layer.load_lexicon()["entries"]:
        if entry["id"] not in eligible:
            continue
        for match in layer._outside_quotes(layer._matches(entry, text, detect=True), quotes):
            surface = text[match.start():match.end()]
            if WORD.fullmatch(surface):
                nouns.add(surface)
    return {"block": layer.render_hint_block(hits), "replaceableNouns": sorted(nouns)}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--input", required=True)
    parser.add_argument("--vendor-root", default=str(DEFAULT_VENDOR))
    parser.add_argument("--genre", default="essay")
    parser.add_argument("--direct-text", action="store_true", help="leave out the entries direct text cannot apply")
    args = parser.parse_args(argv)
    try:
        with open(args.input, encoding="utf-8", newline="") as file:
            text = file.read()
        result = lexical_check(text, Path(args.vendor_root), args.genre, args.direct_text)
    except Exception:  # noqa: BLE001 — the caller counts the failure; no source text is printed
        print("[lexical-check] failed", file=sys.stderr)
        return 1
    sys.stdout.write(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
