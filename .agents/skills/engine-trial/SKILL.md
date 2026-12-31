---
name: engine-trial
description: Try a change of the rewriting engine on copies of real documents and compare it with other settings or with both engines in a row. Use before merging an engine or rule change, when asked whether a change helps on real texts, or for "실제 문서로 시험", "엔진 비교", "10개로 비교".
---

# Engine trial on real texts

Unit tests show that a rule works on written examples. This trial shows what it does to real documents: what changes, what
stays, and whether a word, number or statutory term is lost.

## Rules

- Read the documents only. Copy them to a scratch folder outside the repository, convert the copies, delete the copies
  afterwards. This repository is public: no document text, company or person name goes into a file, commit or log here.
- Ask which model provider may see the texts. Some owners allow only one.
- Start the portal of the branch on a spare port (`PORT=7899 node dist/server.js` after `npm run build`), never on 7882.
  Stop it after the trial. A portal runs three jobs at a time; `convert.mjs` waits when the queue is full.

## Steps

1. **Search without a model first.** Run the changed rules over every text you may read and look at samples per rule
   (`engine_runtime/sejong/diagnose.py raw_hits`). Wrong hits show here in seconds: on 11,437 lines this found nouns read as
   verbs (평가 묶음) and a duty read as wordiness (업무를 수행하다).
2. **Copy about ten texts** of different kinds as `t01.txt` … into the scratch folder.
3. **Convert** each text once per arm. An arm is a name and the tool arguments of `humanize_text`:

   ```bash
   node .agents/skills/engine-trial/scripts/convert.mjs <folder> t01 A 7899 '{"engine":"claude","strength":"strong","documentType":"report"}'
   ```

   For both engines in a row, convert without rules (arm `L`), then convert that result with the rules:
   add the source arm as the last argument: `… t01 B 7899 '{…}' L`.
4. **Compare:** `python .agents/skills/engine-trial/scripts/compare.py <folder> [--words words.txt] [--show A]`. It prints,
   per text and arm: seconds, changed lines, lines whose kept words or numbers differ, report wording left, and the errors
   of the engine's own whole-document check. `words.txt` holds one word a line that must not change.
5. **Read every changed line** (`--show`). Counts do not tell whether a new word fits; a person decides that.
6. Record counts, not text, in `docs/service-analysis.md`.

## Known limits

- Non-breaking spaces become plain spaces in the portal, so the check may report a protected span that did not change.
- One run per arm: the model's answers differ from run to run. A difference of one or two lines is no finding.
