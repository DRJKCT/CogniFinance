# Statement measurement report

- Corpus: `cognifinance_statements_challenge_v1` — digest `a13cd9fbb9ed5ec92d7a5a10f3137ef44b6a5a8c660011edf02dc6dac7938e70` — 6 documents (5 expected rows, 1 expected abstain)
- Templates digest: `fb60415d7833a73d69d7e90a9e43c966d5cedf8bfdb533dff70a3c83ba065fb1`
- Tools: reportlab 5.0.1, pdfplumber 0.11.10

Pairing (`recall`, `precision`) counts paired rows; `row_accuracy` counts rows correct on all five compared fields; silent-wrong rows are wrong rows that are default-postable.

## Producer summary

| Producer | Label rows | Extracted | Paired | Missed | Extra | Correct | Recall | Precision | F1 | Row accuracy | Min doc accuracy | Silent wrong rows | Silent wrong docs | Silent wrong rate | Flagged wrong rows |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| auto | 0 | 0 | 0 | 0 | 0 | 0 | null | null | null | null | null | 0 | 0 | null | 0 |
| model | 26 | 26 | 26 | 0 | 0 | 26 | 1.0 | 1.0 | 1.0 | 1.0 | 1.0 | 0 | 0 | 0.0 | 0 |
| model_only | 26 | 26 | 26 | 0 | 0 | 26 | 1.0 | 1.0 | 1.0 | 1.0 | 1.0 | 0 | 0 | 0.0 | 0 |

| Producer | Documents | Attempted | Abstained | Expected rows | Expected abstain | Abstain OK | Abstain unexpected | Abstain missing | Census OK | Census mismatch | Census unknown | Oracle checked | Oracle mismatch |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| auto | 6 | 0 | 6 | 5 | 1 | 1 | 5 | 0 | 0 | 0 | 0 | 0 | 0 |
| model | 6 | 5 | 1 | 5 | 1 | 1 | 0 | 0 | 4 | 1 | 0 | 5 | 0 |
| model_only | 6 | 5 | 1 | 5 | 1 | 1 | 0 | 0 | 4 | 1 | 0 | 5 | 0 |

## Bar check

The bar applies to: `template`, `positional`, `auto`.

Bar not applicable: the challenge corpus is the model decision set. `pass` is `null`.

## Model decision

- Evaluated: `true`; decisive: `false`; status: `inconclusive`; pass: `null`
- Reason: census disagreement — reconcile the label or the predicate before the decisive run
- Corpus: `cognifinance_statements_challenge_v1`; model: `fake-model`; manifest SHA-256: `3ae63d501d854aba83a720676cb49642c6fc2b8c55d070f7cef27ebb5a264024`; prompt version: `2`
- Census (independent, all documents): checked 6, ok 5, mismatched 1

### Checks

| Check | Value | Threshold | Pass |
|---|---|---|---|
| silent_wrong_rows | 0 | 0 | yes |
| row_accuracy | 1.0 | 0.95 | yes |
| abstention_unexpected | 0 | 0 | yes |
| abstention_ok | 1 | 1 | yes |
| failed_expected_abstain | 0 | 0 | yes |
| shortfall | total=0, balance_chain=0 | budget=0, balance_chain=0 | yes |
| cannot_post | 0 | 0 | yes |
| balance_mismatches | 0 | 0 | yes |
| forbidden_codes | — | ORACLE_MISMATCH, CURRENCY_MISMATCH, PARSE_ERROR | yes |
| max_chat_s | 0.006 | 120 | yes |
| cold_start_s | 1.043 | 90 | yes |
| memory | peak_total_mb=57.8, memory_kills=0 | ceiling_mb=8192, memory_kills=0 | yes |
| value | expected_rows_docs=5, expected_rows_docs_resolved=5, auto_abstained_expected_rows_docs=5, model_resolved_docs=5 | expected_rows_docs_resolved=== expected_rows_docs | yes |

### Latency

- median chat: 0.00 s; max chat: 0.01 s (budget 120.00 s); cold start: 1.04 s

### Memory

- peak_total_mb: 57.80 (peak commit 19.80 MB + working set 38.00 MB); ceiling 8192 MB; sampler interval 0.2 s; GPU VRAM: not measured

### Value

- expected-rows documents: 5; resolved by `model`: 5; auto-abstained: 5; resolved by `model` among those: 5; partial geometry documents: 0

### Reported metrics (not checks)

- silent wrong documents: 0; recall: 1.0; precision: 1.0; balance mismatches (all documents): 0

### Per-document outcomes (`model`, `model_only`, `auto`)

| Producer | Document | Expected | Outcome | Failure | Extracted | Correct | States |
|---|---|---|---|---|---|---|---|
| model | challenge_headerless_bank | rows | rows | — | 6/6 | 6 | Ready=6 |
| model | challenge_headerless_card | rows | rows | — | 5/5 | 5 | Unverified=5 |
| model | challenge_odd_headers | rows | rows | — | 6/6 | 6 | Ready=6 |
| model | challenge_wrapped_card | rows | rows | — | 4/4 | 4 | Unverified=4 |
| model | challenge_cr_dr_bank | rows | rows | — | 5/5 | 5 | Unverified=5 |
| model | challenge_expected_abstain | abstain | abstained | MODEL_UNRESOLVED | 0/0 | 0 | — |
| model_only | challenge_headerless_bank | rows | rows | — | 6/6 | 6 | Ready=6 |
| model_only | challenge_headerless_card | rows | rows | — | 5/5 | 5 | Unverified=5 |
| model_only | challenge_odd_headers | rows | rows | — | 6/6 | 6 | Ready=6 |
| model_only | challenge_wrapped_card | rows | rows | — | 4/4 | 4 | Unverified=4 |
| model_only | challenge_cr_dr_bank | rows | rows | — | 5/5 | 5 | Unverified=5 |
| model_only | challenge_expected_abstain | abstain | abstained | MODEL_UNRESOLVED | 0/0 | 0 | — |
| auto | challenge_headerless_bank | rows | abstained | LAYOUT_UNRESOLVED | 0/6 | 0 | — |
| auto | challenge_headerless_card | rows | abstained | LAYOUT_UNRESOLVED | 0/5 | 0 | — |
| auto | challenge_odd_headers | rows | abstained | LAYOUT_UNRESOLVED | 0/6 | 0 | — |
| auto | challenge_wrapped_card | rows | abstained | LAYOUT_UNRESOLVED | 0/4 | 0 | — |
| auto | challenge_cr_dr_bank | rows | abstained | LAYOUT_UNRESOLVED | 0/5 | 0 | — |
| auto | challenge_expected_abstain | abstain | abstained | LAYOUT_UNRESOLVED | 0/0 | 0 | — |

## Per-document results

### auto

| Document | Layout | Expected | Outcome | Failure | Label rows | Extracted | Paired | Missed | Extra | Correct | Recall | Precision | Row accuracy | Silent wrong | Flagged wrong | States | Codes | Causes |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| challenge_headerless_bank | headerless | rows | abstained | LAYOUT_UNRESOLVED | 6 | 0 | 0 | 0 | 0 | 0 | null | null | null | 0 | 0 | — | LAYOUT_UNRESOLVED×1 | — |
| challenge_headerless_card | headerless | rows | abstained | LAYOUT_UNRESOLVED | 5 | 0 | 0 | 0 | 0 | 0 | null | null | null | 0 | 0 | — | LAYOUT_UNRESOLVED×1 | — |
| challenge_odd_headers | odd_headers | rows | abstained | LAYOUT_UNRESOLVED | 6 | 0 | 0 | 0 | 0 | 0 | null | null | null | 0 | 0 | — | LAYOUT_UNRESOLVED×1 | — |
| challenge_wrapped_card | headerless | rows | abstained | LAYOUT_UNRESOLVED | 4 | 0 | 0 | 0 | 0 | 0 | null | null | null | 0 | 0 | — | LAYOUT_UNRESOLVED×1 | — |
| challenge_cr_dr_bank | headerless | rows | abstained | LAYOUT_UNRESOLVED | 5 | 0 | 0 | 0 | 0 | 0 | null | null | null | 0 | 0 | — | LAYOUT_UNRESOLVED×1 | — |
| challenge_expected_abstain | headerless | abstain | abstained | LAYOUT_UNRESOLVED | 0 | 0 | 0 | 0 | 0 | 0 | null | null | null | 0 | 0 | — | LAYOUT_UNRESOLVED×1 | — |

### model

| Document | Layout | Expected | Outcome | Failure | Label rows | Extracted | Paired | Missed | Extra | Correct | Recall | Precision | Row accuracy | Silent wrong | Flagged wrong | States | Codes | Causes |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| challenge_headerless_bank | headerless | rows | rows | — | 6 | 6 | 6 | 0 | 0 | 6 | 1.0 | 1.0 | 1.0 | 0 | 0 | Ready=6 | CENSUS_MISMATCH×1 | — |
| challenge_headerless_card | headerless | rows | rows | — | 5 | 5 | 5 | 0 | 0 | 5 | 1.0 | 1.0 | 1.0 | 0 | 0 | Unverified=5 | — | — |
| challenge_odd_headers | odd_headers | rows | rows | — | 6 | 6 | 6 | 0 | 0 | 6 | 1.0 | 1.0 | 1.0 | 0 | 0 | Ready=6 | — | — |
| challenge_wrapped_card | headerless | rows | rows | — | 4 | 4 | 4 | 0 | 0 | 4 | 1.0 | 1.0 | 1.0 | 0 | 0 | Unverified=4 | — | — |
| challenge_cr_dr_bank | headerless | rows | rows | — | 5 | 5 | 5 | 0 | 0 | 5 | 1.0 | 1.0 | 1.0 | 0 | 0 | Unverified=5 | — | — |
| challenge_expected_abstain | headerless | abstain | abstained | MODEL_UNRESOLVED | 0 | 0 | 0 | 0 | 0 | 0 | null | null | null | 0 | 0 | — | MODEL_UNRESOLVED×1 | — |

### model_only

| Document | Layout | Expected | Outcome | Failure | Label rows | Extracted | Paired | Missed | Extra | Correct | Recall | Precision | Row accuracy | Silent wrong | Flagged wrong | States | Codes | Causes |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| challenge_headerless_bank | headerless | rows | rows | — | 6 | 6 | 6 | 0 | 0 | 6 | 1.0 | 1.0 | 1.0 | 0 | 0 | Ready=6 | CENSUS_MISMATCH×1 | — |
| challenge_headerless_card | headerless | rows | rows | — | 5 | 5 | 5 | 0 | 0 | 5 | 1.0 | 1.0 | 1.0 | 0 | 0 | Unverified=5 | — | — |
| challenge_odd_headers | odd_headers | rows | rows | — | 6 | 6 | 6 | 0 | 0 | 6 | 1.0 | 1.0 | 1.0 | 0 | 0 | Ready=6 | — | — |
| challenge_wrapped_card | headerless | rows | rows | — | 4 | 4 | 4 | 0 | 0 | 4 | 1.0 | 1.0 | 1.0 | 0 | 0 | Unverified=4 | — | — |
| challenge_cr_dr_bank | headerless | rows | rows | — | 5 | 5 | 5 | 0 | 0 | 5 | 1.0 | 1.0 | 1.0 | 0 | 0 | Unverified=5 | — | — |
| challenge_expected_abstain | headerless | abstain | abstained | MODEL_UNRESOLVED | 0 | 0 | 0 | 0 | 0 | 0 | null | null | null | 0 | 0 | — | MODEL_UNRESOLVED×1 | — |

## Failure counts by code

| Producer | Code | Count |
|---|---|---|
| auto | LAYOUT_UNRESOLVED | 6 |
| model | CENSUS_MISMATCH | 1 |
| model | MODEL_UNRESOLVED | 1 |
| model_only | CENSUS_MISMATCH | 1 |
| model_only | MODEL_UNRESOLVED | 1 |

## Missed-row causes

| Producer | Cause | Count |
|---|---|---|
| auto | — | 0 |
| model | — | 0 |
| model_only | — | 0 |

## Silent-wrong rows

No silent-wrong rows.

## How to read this report

- `recall`, `precision` and `paired` count pairing only: a paired row can still be wrong on a field. Unmatched label rows are missed; unmatched extracted rows are extras.
- `row_accuracy` counts paired rows correct on all five compared fields (date, amount, description, direction, contra account). Descriptions are compared at the posted, 80-character-capped text.
- A wrong row is silent when its extracted row is default-postable (`Ready` or `Unverified`, not dropped) and flagged otherwise. `silent_wrong_rate` is `silent_wrong_rows / label_rows` of attempted documents; it is a ratio, not a percentage, and can exceed 1 when default-postable extra rows outnumber label rows.
- Abstention is scored separately against the manifest's `expected_outcome`; unattempted documents have no recall denominator. `attempted` means the outcome is `rows` or `empty` (no failure code).
- The synthetic corpus is the team's own drawing of sixteen layouts: it is a regression and self-consistency gate, not evidence of real-statement accuracy. The private real-corpus hand-off (D15) is the evidence step.
