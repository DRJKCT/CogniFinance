# Local Model Extraction — Follow-up Plan: word-position-tag selection encoding

**Status:** Draft follow-up plan for owner / EGM review — **not implemented**; no
product code, test or design change is made by this document.
**Date:** 2026-12-27
**Parent design:** `docs/designs/local_model_extraction.md` (finalised after EGM
Stages 5–9; amended 2026-12-27 for the 3c weights and the prompt worked-example
fix; SHA-256 `7954596d…be2ee6`).
**Basis:** the closed Slice 3 result — challenge-corpus feasibility **FAIL** for
Qwen3.5-4B and Qwen3.5-9B, real corpus **DEFERRED**, the model stays off — and a
lead diagnostic probe of an alternative reply encoding on the synthetic
challenge corpus (scratch scripts/logs under `_gate_tmp/slice3c/diag/`).

## 1. Why a follow-up, and what to keep

Slice 3's recorded `model` block (prompt `"2"`, challenge corpus, `decisive:
false`): 4B failed on accuracy (`silent_wrong_rows` 4, `row_accuracy` 0.294,
`abstention_unexpected` 2, `shortfall` 17, `ORACLE_MISMATCH`, `value` 3/5) with
memory fine (7,168.7 MB); 9B never became ready — `peak_total_mb` 9,135.3 MB >
8,192 (2 kills), and a diagnostic-only ceiling run showed the same alignment
failure as the 4B. The v1 run had already exposed and fixed a prompt defect
(the worked example showed spaced roles `D S S A B` / `I A` against the
one-letter-per-word rule → `PROMPT_VERSION "2"`).

The binding problem is the **reply encoding**: asking a 4–9B model for a role
string with exactly one letter per word makes it either imitate an example or
emit a fixed pattern (`DSSAB`) regardless of the line's word count. Everything
downstream — validating entries, deriving the description span, CR/DR adjacency,
sign rules, balance chain, oracle, census, worksheet, ids — is model-agnostic
and worked when given valid selections (in the probe the balance chain
reconciled and signed rows correctly).

So the follow-up changes **only the selection encoding and its prompt**; the
app still parses every value, the digit-free invariant stays, and the kill
criterion, thresholds, corpus and real-corpus decision rule stay unchanged.

## 2. Probe: word-position tags (encoding B)

**Idea.** Print a letter tag before every word of each line and let the model
*copy tags* (not count letters):

```text
e: [a] 03/11/2025 [b] COFFEE [c] SHOP [d] 20.00 [e] 980.00
```

Reply (letters only, no digits):

```json
{"date_order":"dmy","rows":[
  {"line":"e","kind":"row","date":"a","amount":"d","balance":"e"},
  {"line":"j","kind":"row","date":"a","amount":"c","balance":""},
  {"line":"c","kind":"cont"},
  {"line":"d","kind":"opening","amount":"c"}]}
```

The app maps tags to word positions, builds the same `D/A/B/S/I` role string the
existing resolver consumes (description = words strictly between the date and
the amount; CR/DR adjacency, A-run/B-run rules, sign rules, oracle and census
unchanged), and runs the existing structural validation. `cont` lines carry no
tags; `opening`/`closing`/`total` carry only `amount`.

**Probe setup (lead scratch, not recorded results).** Synthetic challenge
corpus; Qwen3.5-4B with `local_ai_4b.json` (8,192 MB ceiling); Qwen3.5-9B with
`local_ai_9b_diag.json` (diagnostic-only ceiling 12,288 MB — quality only);
llama.cpp b13732, non-thinking mode (`enable_thinking:false`), temperature 0,
`response_format json_object`. One untuned first-pass prompt (~2.0k chars, three
examples). Script `_gate_tmp/slice3c/diag/diag_encoding_b.py`; logs
`_gate_tmp/slice3c/diag/encb/encb_4b.log`, `encb_9b_diag.log`; raw replies
`reply_encb_<tag>_<doc>.txt`.

**Probe result (estimates computed from the probe — NOT harness-scored):**

| Challenge document (label rows) | Qwen3.5-4B, encoding B | Qwen3.5-9B, encoding B (diagnostic ceiling) |
|---|---|---|
| `challenge_headerless_bank` (6) | 5/6 rows, **all correct**, balance chain ok (signed −20/−45/+30/−15/−25); row `j` (4 words) invalid — model used 5-word tags | 5/6 rows, all correct, chain ok; same skipped row |
| `challenge_headerless_card` (5) | **5/5 correct** (dates, descriptions, amounts) | **5/5 correct** (+ one harmless extra validation line) |
| `challenge_odd_headers` (6) | 0/6 — tags garbled (date/amount tags wrong); only opening/closing valid → `MODEL_UNRESOLVED` | **6/6 correct**, `REF…` column inside the description, chain ok |
| `challenge_wrapped_card` (4) | 0/4 — amount tag put on the description word of 3-word rows → dropped | **4/4 correct**, continuation lines joined (`AMAZON ORDER 5678`) |
| `challenge_cr_dr_bank` (5) | 3/5 (5-word DR rows ok; 4-word CR rows: tag pointed at `CR`) | 2/5 (5-word rows: tag pointed at the `DR` marker; 4-word rows at `CR`) |
| `challenge_expected_abstain` | `rows: []` → `MODEL_UNRESOLVED` (correct abstain) | same |
| Expected-rows documents resolved | 3/5 | **5/5** |
| Extracted rows / correct rows | 13 / 13 | 22 / 22 |
| Silent-wrong rows (probe) | 0 | 0 |
| Shortfall (probe) | 13 | 4 |
| `row_accuracy` (probe) | 0.50 | 0.846 |
| `ORACLE_MISMATCH` (probe) | 1 (odd-headers abstained; expected `balance_chain`) | 0 |

**Interpretation.** Encoding B removes the word-count alignment failure wherever
the model copies the right tag: the 9B produced **22/22 correct rows over all
five expected-rows documents** with zero silent-wrong rows, under a first-pass
prompt; the 4B produced 13/13 correct rows over 3/5 documents. The remaining
errors are a small, enumerable set of **tag-confusion classes**:

1. **CR/DR markers** — the model copies the tag of the trailing/leading `CR` or
   `DR` word instead of the money-shaped word next to it (`cr_dr_bank`: both
   models; the 9B also on 5-word rows, the 4B on 4-word rows).
2. **Wrong word-count assumption** — a tag one position beyond the line (row `j`
   of `headerless_bank`, a 4-word line among 5-word lines) → invalid tag/drop.
3. **4B only:** odd-headers tags garbled; 3-word wrapped-card rows get the
   description word as amount.

**Caveats.** Probe estimates only (not the harness `model` block; latency was not
collected; 9B under a diagnostic ceiling; one run each; prompt untuned; the
challenge dates are single tokens — multi-word dates are untested). They justify
the experiment, not a verdict.

## 3. Proposed contract change (for design review — not approved)

**D1/D2/D5 revision (PROMPT_VERSION `"3"`), keeping the digit-free invariant and
app-owned parsing:**

- **Rendering.** Each candidate line is shown as `<id>: [a] word [b] word …`
  (`a`–`z` = position within that line). A line with more than 26 words cannot
  be tagged and is not selectable (abstain/shortfall; real statement lines are
  far shorter — record as a limit).
- **Reply.** `{"date_order": "dmy"|"mdy"|"ymd", "rows": [ … ]}` where a `row`
  entry is `{"line","kind":"row","date": tag|[tags],"amount": tag,"balance":
  tag|""}` (balance may be omitted/empty when the line has none; a multi-word
  date is a list of contiguous tags, e.g. `["a","b","c"]`). A `cont` entry is
  `{"line","kind":"cont"}`. An `opening`/`closing`/`total` entry is
  `{"line","kind","amount": tag}`. Still letters and JSON only — **any digit
  rejects the whole reply** (one retry, then `MODEL_OUTPUT`), unchanged.
- **Validation & resolution.** Tag must be a single `a`–`z` letter inside the
  line's word count; date tags contiguous and before the amount; amount tag on
  a money-shaped word; balance tag (if any) on a money-shaped word; kinds and
  first-wins validation lines as today. The parser maps tags → the same role
  strings (`D/A/B/S/I`) and calls the existing `resolve_selection` unchanged;
  description span, CR/DR adjacency words, sign rules, balance chain, oracle,
  census and worksheet stay as they are. Per-entry structural problems remain
  `MODEL_ROW_INVALID` drops; the six `MODEL_*` codes/messages are unchanged.
- **Prompt.** Worked examples covering: a 5-word bank row with balance; a 4-word
  bank row; a 3-word card row without balance; a wrapped card row plus its
  `cont` line; a 6-word odd-headers row (reference column inside the
  description); CR/DR rows with the marker as a separate word (the amount tag is
  the money-shaped word next to the marker, **never** the `CR`/`DR` word); an
  `opening`/`closing`/`total` line. Explicit notes: the tag is the word's
  position **within its line** (not the line id); count each line's words before
  choosing tags; a role tag list never contains spaces. Examples must use
  generic placeholder words, never challenge-corpus lines.
- **Code impact (when implemented).** `model_extract.py`: new rendering, new
  prompt, `PROMPT_VERSION = "3"`, a tagged-reply parser that produces role
  entries for `resolve_selection`; tests (prompt examples valid, tag parsing and
  rejection cases, CR/DR and multi-word date cases, end-to-end rows); fake
  runtime emits tagged replies; `docs/local_model.md`; design amended in D1/D2/
  D5/Component 2 and Review Record. Harness, runtime, worksheet, fingerprint,
  census, bar and criterion unchanged.

**Alternatives:**

| Option | Evidence | Verdict |
|---|---|---|
| A. Keep the per-word role string, add word-count hints / more examples (v2b diagnostic) | 4B improved on odd-headers (5/6) and bank (5/6) but still 0 rows on both cards and CR/DR 3/5; it remains a letter-counting task | Not preferred — alignment-bound |
| **B. Word-position tags (this plan)** | 9B: 5/5 docs with rows, 22/22 rows correct, 0 silent-wrong; 4B: 3/5 docs, 13/13 correct rows | **Preferred** |
| C. Reply with line ids + kinds only; app locates date/amount/balance by token shape | Simplest for the model, but cannot tell amount from balance on two-money-token rows, nor CR/DR markers | Rejected |
| D. Two-step requests (lines/kinds first, tags second) | Doubles calls and latency; more failure surfaces | Not preferred |

## 4. Memory ceiling / quantisation for 7–9B (owner decision needed)

Measured with the harness (`peak_total_mb` = sampled peak commit + working set,
0.2 s sampler, `--load-mode none` unless stated; GPU reported as RTX 5060
Laptop 8,123 MiB VRAM, ~7 GB free; 31.4 GB RAM):

| Configuration | Peak total | Verdict |
|---|---|---|
| 4B Q4_K_M, `-c 32768 --load-mode none` | 7,168.7 MB (0 kills) | fits 8,192 (≈1 GB headroom) |
| 9B Q4_K_M, `-c 32768 --load-mode none` (recorded) | 9,135.3 MB (2 kills) | over |
| 9B Q4_K_M, mmap / 32k | 8,319.1 MB (2 kills) | over by 127 MB — best compliant variant |
| 9B Q4_K_M, mmap / 32k + KV q8 | 8,529.7 MB | over |
| 9B Q4_K_M, mmap / 24k | 8,662.6 MB | over |
| 9B Q4_K_M, none / 24k | 8,840.8 MB | over |
| 9B Q4_K_M, diagnostic-only ceiling 12,288 (none/32k) | loaded and chatted | quality only, not recorded |

Options (no change is made here):

- **A. Raise `memory_ceiling_mb` to 12,288 MB** (or tier it by model class) for
  the 7–9B experiment — the 8,192 MB figure was set before measurement and the
  machine has 31.4 GB RAM; the Job Object limit and sampler both follow the
  config value; the criterion's memory check compares against the same ceiling.
  Requires amending G3/D9/D13/R11 and the config/manifest records; the 4B keeps
  its measured 7.17 GB.
- **B. Keep 8,192 MB and use a smaller 9B quant** (e.g. Q3_K_M ≈ 4.3 GB — a
  different artefact/quality point) or a 7B-class model that fits.
- **C. 4B-class only** — it fits today, but the probe shows the 4B is the weaker
  selector; and its 7.17 GB peak leaves little headroom.
- Recommended input to the decision: **A for the 9B experiment**, B as fallback;
  separately, investigate why the 4B shows ~5.8 GB commit for 2.55 GB of weights
  (CUDA host/pinned buffers) — reducing that would widen headroom for every
  model. The ceiling choice is the owner's; 3d may run the 9B only under the
  diagnostic ceiling (clearly labelled non-recorded) until decided.

## 5. Real-corpus run (the decisive test) — definition

- **Hand-off (owner, Slice 2 D15).** ≥20 labelled real statements outside the
  repo per `docs/statement_corpus.md`; labels: truth rows, oracle, expected
  outcome, `expected_candidates`; must include ≥1 statement from a bank/layout
  with no shipped template (`expected_outcome: "rows"`) and ≥1 scanned statement
  (`expected_outcome: "abstain"`, 0 rows).
- **Commands.** `--corpus <dir> --validate-corpus` (schema then census; exit 0;
  reconcile an exit-2 census disagreement before the run); `--corpus <dir>
  --producer auto` pre-screen; `--corpus <dir> --producer
  deterministic,template,positional,auto,model,model_only --local-ai-config <cfg>
  --md <outside>/report.md --json <outside>/report.json`. Reports outside the
  repo; `bar` reported as-is (16-document thresholds, not gated for the model
  decision); `model` block `decisive: true`.
- **Criterion.** The same 13 checks and thresholds as D13 (no softening, no
  post-hoc changes): `silent_wrong_rows` 0; `row_accuracy` ≥ 0.95;
  `abstention_unexpected` 0; `abstention_ok == expected_abstain_docs`;
  `failed_expected_abstain` 0; shortfall ≤ `floor(0.02 × L)` and 0 on
  balance-chain documents; `cannot_post` 0; `balance_mismatches` 0 on
  balance-chain documents; no `ORACLE_MISMATCH`/`CURRENCY_MISMATCH`/`PARSE_ERROR`;
  `max_chat_s` ≤ 300 s (≤100 rows / 3 pages); `cold_start_s` ≤ 90 s;
  `peak_total_mb` ≤ the approved ceiling with no `MODEL_MEMORY` kill; `value`:
  `auto_abstained_expected_rows_docs` ≥ 1 and `model_resolved_docs` ≥ 1. The
  real-corpus `value`/`auto` fields are evaluated on the run that includes
  `auto`.
- **Decision.** Record in `docs/local_model.md` and `docs/statement_corpus.md`:
  pass → enable in a later separate change; fail → keep off or remove; corpus
  unavailable → deferred (as today). The model stays off by default throughout.

## 6. Suggested staging (cards — 3d not started)

- **3d — encoding experiment and contract proposal (this follow-up card; no
  product-code merge).** Prompt lab for encoding B (prompt `"3"`), scored on the
  synthetic challenge corpus for 4B and 9B (9B under an owner-approved ceiling or
  diagnostic-only, labelled); deliverable: prompt text, scored results per
  variant/model, the design-amendment proposal (D1/D2/D5, prompt, parser plan,
  tests), the memory decision brief, and the real-corpus run definition above.
  Reviewer + owner/EGM gate before any product change.
- **3e — implementation (only after the 3d proposal is accepted).**
  `model_extract.py` prompt/render/parser + `PROMPT_VERSION "3"`, fake runtime,
  tests, guide and design amendment; gates; review.
- **3f — real-model experiment and decision.** Challenge feasibility first, then
  the decisive real-corpus run when the labelled corpus exists; decision record.
- **Owner inputs before 3f:** the memory-ceiling decision (4) and the labelled
  real corpus (5).

**Draft acceptance for 3d** (to be set on the card): experiments confined to
scratch (`_gate_tmp/slice3d/`); no product/test/doc/design merges; prompt v3
with the examples above and generic words only; at most three prompt rounds
after v3, every variant reported; scored per the 13-check equivalents with
per-document outcomes for 4B and 9B (labelled diagnostic where applicable);
contract proposal, memory brief and real-corpus definition written; reviewer can
re-run the lab scripts.

## 7. Evidence index

- Slice 3 outcome: `slice3_delivery_report.md` (Delivery status update,
  2026-12-27); `docs/local_model.md` Decision record (lines 485–796);
  `docs/statement_corpus.md` Model decision record (lines 408–481);
  `_gate_tmp/slice3c/challenge_4b_v2_report.json`, `challenge_9b_v2_report.json`;
  `_gate_tmp/slice3c/review/review_report.md`; `_gate_tmp/slice3c/diag/variants/`.
- Encoding-B probe (lead scratch, non-recorded): `_gate_tmp/slice3c/diag/
  diag_encoding_b.py`, `diag/encb/encb_4b.log`, `encb_9b_diag.log`,
  `reply_encb_<tag>_<doc>.txt`; prompt-lab prompt text is inside the script.
- Memory variants: `_gate_tmp/slice3c/diag/variants/report_*.json`;
  `C:\Users\Jeremy\AI\local_model\variants\`; `local_ai_9b_diag.json`.
