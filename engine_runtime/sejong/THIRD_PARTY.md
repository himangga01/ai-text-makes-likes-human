# Third-party notices for engine_runtime/sejong

Super Sejong Engine v2 is product-owned code. A few of its pieces are ports of the vendored 윤문 엔진
(`vendor/humanize-engine`, label 2.3.2, commit 9747f036cdc28a1a8aea4dc71fef1f7846eb96f7, from
https://github.com/himangga01/im-not-ai_fork, with the portal's local patch
`scripts/patches/humanize-engine-portal.patch`). The vendor code is MIT-licensed; its notice is
reproduced below and must stay with these files after `vendor/` is removed (DESIGN.md 4.1, WP-18).
No vendor module is imported at run time.

The vendor moved to label 2.4.7 (commit c07df14d9f68da482ff5183591808a7d132d4a71) on 2026-11-22. The ported pieces were
checked against it and not re-synced: upstream left `sanitize_text.py`, `strip_injected_commas.py` and
`reassemble_chunks.py` unchanged, changed only the register checks of `checks.py` (not ported) and refactored
`strip_summary_block` without changing its result, and changed `prepare_monolith_input.py` outside the ported
footnote and manifest code.

Label 2.4.8 (commit e9793d75a584169108906ee5f7332b27898efef4, vendored 2026-11-25) changed only rule documents
(`ai-tell-taxonomy.md`, `quick-rules.md`, `rewriting-playbook.md`); the ported pieces are unaffected.

Commit 382d899021b4fa0d46b84d184292519a2969eeec (label still 2.4.8, vendored 2026-12-05) changed `checks.py` footnote
handling (superscript and bracket markers decide which `N)` lines are definitions; the k-th marker of a number is
anchored against the k-th in the output) and moved the comma stripper's quote spans to the whole text. The v2 ports
in `floor.py` and `commas.py` were not re-synced to these changes.

Label 2.5.4 (commit 2b38e63cbb48ac23d2909bce6d8206e214f90b20, vendored 2026-12-24) changed `checks.py` headings
(emoji, decoration and a genre cliché tail are ignored when headings are compared) and inline footnote markers
(a decimal such as "0.2)" is not one), and the comma stripper now keeps a writer's comma after an unchanged word.
The v2 ports were not re-synced: `commas.py` already keeps the writer's commas, and `floor.py` keeps the stricter
heading comparison.

## Ported pieces

| v2 file | What was ported | Vendor source |
|---|---|---|
| `text.py` | `sanitize()`: zero-width, BOM, bidi and tag removal, special-space and line-break normalisation, recomposition of decomposed Hangul only (byte-for-byte the same behaviour, pinned by `tests/skills/test_sejong_text.py`) | `scripts/sanitize_text.py` |
| `floor.py` | quotation, heading, footnote and number checks: `check_quotes`, `check_headings`, `check_footnotes`, `extract_quotes`, `_is_protected_quote`, `_number_values`, `dropped_numbers`, `strip_summary_block` (failure code names unchanged) | `scripts/checks.py` |
| `commas.py` | the connective-ending comma regexes, the noun-list exception and the quotation exception of the comma stripper (the removal rule itself is new: count and position against the source sentence) | `scripts/strip_injected_commas.py` |
| `chunk.py` | footnote-block detection (`find_footnote_block_start`), the manifest v1 fields, lossless code-point spans with SHA-256, and the whitespace re-attachment of reassembly | `scripts/prepare_monolith_input.py`, `scripts/reassemble_chunks.py` |

Everything else in this directory (plan, apply, repair, verify, decide, check, the aligner, the voice,
meaning, CTA, flow, clarity and norm families, the diagnostics and their data files) is original to this
project or ported from the project's own research prototypes under `docs/research/super-sejong/v2/`.

## MIT License (vendor)

```
MIT License

Copyright (c) 2026 epoko77-ai

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```
