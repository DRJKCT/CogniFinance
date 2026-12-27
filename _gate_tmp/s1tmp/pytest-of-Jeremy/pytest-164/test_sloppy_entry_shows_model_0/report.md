# Statement measurement report

- Corpus: `cognifinance_statements_challenge_v1` — digest `789d633ac00866b1f8e3141d42bbdc271b30dce50a8e3072c7559bd9f954b9b4` — 6 documents (5 expected rows, 1 expected abstain)
- Templates digest: `fb60415d7833a73d69d7e90a9e43c966d5cedf8bfdb533dff70a3c83ba065fb1`
- Tools: reportlab 5.0.1, pdfplumber 0.11.10

Pairing (`recall`, `precision`) counts paired rows; `row_accuracy` counts rows correct on all five compared fields; silent-wrong rows are wrong rows that are default-postable.

## Producer summary

| Producer | Label rows | Extracted | Paired | Missed | Extra | Correct | Recall | Precision | F1 | Row accuracy | Min doc accuracy | Silent wrong rows | Silent wrong docs | Silent wrong rate | Flagged wrong rows |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| auto | 0 | 0 | 0 | 0 | 0 | 0 | null | null | null | null | null | 0 | 0 | null | 0 |
| model | 26 | 21 | 21 | 5 | 0 | 19 | 0.808 | 1.0 | 0.894 | 0.731 | 0.667 | 0 | 0 | 0.0 | 2 |
| model_only | 26 | 21 | 21 | 5 | 0 | 19 | 0.808 | 1.0 | 0.894 | 0.731 | 0.667 | 0 | 0 | 0.0 | 2 |

| Producer | Documents | Attempted | Abstained | Expected rows | Expected abstain | Abstain OK | Abstain unexpected | Abstain missing | Census OK | Census mismatch | Census unknown | Oracle checked | Oracle mismatch |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| auto | 6 | 0 | 6 | 5 | 1 | 1 | 5 | 0 | 0 | 0 | 0 | 0 | 0 |
| model | 6 | 5 | 1 | 5 | 1 | 1 | 0 | 0 | 5 | 0 | 0 | 5 | 0 |
| model_only | 6 | 5 | 1 | 5 | 1 | 1 | 0 | 0 | 5 | 0 | 0 | 5 | 0 |

## Bar check

The bar applies to: `template`, `positional`, `auto`.

Bar not applicable: the challenge corpus is the model decision set. `pass` is `null`.

## Model decision

- Evaluated: `true`; decisive: `false`; status: `fail`; pass: `false`
- Corpus: `cognifinance_statements_challenge_v1`; model: `fake-model`; manifest SHA-256: `3ae63d501d854aba83a720676cb49642c6fc2b8c55d070f7cef27ebb5a264024`; prompt version: `2`
- Census (independent, all documents): checked 6, ok 6, mismatched 0

### Checks

| Check | Value | Threshold | Pass |
|---|---|---|---|
| silent_wrong_rows | 0 | 0 | yes |
| row_accuracy | 0.731 | 0.95 | no |
| abstention_unexpected | 0 | 0 | yes |
| abstention_ok | 1 | 1 | yes |
| failed_expected_abstain | 0 | 0 | yes |
| shortfall | total=5, balance_chain=1 | budget=0, balance_chain=0 | no |
| cannot_post | 0 | 0 | yes |
| balance_mismatches | 2 | 0 | no |
| forbidden_codes | — | ORACLE_MISMATCH, CURRENCY_MISMATCH, PARSE_ERROR | yes |
| max_chat_s | 0.006 | 120 | yes |
| cold_start_s | 1.032 | 90 | yes |
| memory | peak_total_mb=58.2, memory_kills=0 | ceiling_mb=8192, memory_kills=0 | yes |
| value | expected_rows_docs=5, expected_rows_docs_resolved=5, auto_abstained_expected_rows_docs=5, model_resolved_docs=5 | expected_rows_docs_resolved=== expected_rows_docs | yes |

### Latency

- median chat: 0.00 s; max chat: 0.01 s (budget 120.00 s); cold start: 1.03 s

### Memory

- peak_total_mb: 58.20 (peak commit 20.10 MB + working set 38.10 MB); ceiling 8192 MB; sampler interval 0.2 s; GPU VRAM: not measured

### Value

- expected-rows documents: 5; resolved by `model`: 5; auto-abstained: 5; resolved by `model` among those: 5; partial geometry documents: 0

### Reported metrics (not checks)

- silent wrong documents: 0; recall: 0.808; precision: 1.0; balance mismatches (all documents): 2

### Per-document outcomes (`model`, `model_only`, `auto`)

| Producer | Document | Expected | Outcome | Failure | Extracted | Correct | States |
|---|---|---|---|---|---|---|---|
| model | challenge_headerless_bank | rows | rows | — | 5/6 | 4 | Ready=4, Needs a check=1 |
| model | challenge_headerless_card | rows | rows | — | 4/5 | 4 | Unverified=4 |
| model | challenge_odd_headers | rows | rows | — | 5/6 | 4 | Ready=4, Needs a check=1 |
| model | challenge_wrapped_card | rows | rows | — | 3/4 | 3 | Unverified=3 |
| model | challenge_cr_dr_bank | rows | rows | — | 4/5 | 4 | Unverified=4 |
| model | challenge_expected_abstain | abstain | abstained | MODEL_UNRESOLVED | 0/0 | 0 | — |
| model_only | challenge_headerless_bank | rows | rows | — | 5/6 | 4 | Ready=4, Needs a check=1 |
| model_only | challenge_headerless_card | rows | rows | — | 4/5 | 4 | Unverified=4 |
| model_only | challenge_odd_headers | rows | rows | — | 5/6 | 4 | Ready=4, Needs a check=1 |
| model_only | challenge_wrapped_card | rows | rows | — | 3/4 | 3 | Unverified=3 |
| model_only | challenge_cr_dr_bank | rows | rows | — | 4/5 | 4 | Unverified=4 |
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
| challenge_headerless_bank | headerless | rows | rows | — | 6 | 5 | 5 | 1 | 0 | 4 | 0.833 | 1.0 | 0.667 | 0 | 1 | Ready=4, Needs a check=1 | AMOUNT_SIGN×1, DIRECTION_MISMATCH×1, MISSED_ROW×1 | UNMATCHED_LINES×1 |
| challenge_headerless_card | headerless | rows | rows | — | 5 | 4 | 4 | 1 | 0 | 4 | 0.8 | 1.0 | 0.8 | 0 | 0 | Unverified=4 | MISSED_ROW×1 | UNMATCHED_LINES×1 |
| challenge_odd_headers | odd_headers | rows | rows | — | 6 | 5 | 5 | 1 | 0 | 4 | 0.833 | 1.0 | 0.667 | 0 | 1 | Ready=4, Needs a check=1 | AMOUNT_SIGN×1, DIRECTION_MISMATCH×1, MISSED_ROW×1 | UNMATCHED_LINES×1 |
| challenge_wrapped_card | headerless | rows | rows | — | 4 | 3 | 3 | 1 | 0 | 3 | 0.75 | 1.0 | 0.75 | 0 | 0 | Unverified=3 | MISSED_ROW×1 | UNMATCHED_LINES×1 |
| challenge_cr_dr_bank | headerless | rows | rows | — | 5 | 4 | 4 | 1 | 0 | 4 | 0.8 | 1.0 | 0.8 | 0 | 0 | Unverified=4 | MISSED_ROW×1 | UNMATCHED_LINES×1 |
| challenge_expected_abstain | headerless | abstain | abstained | MODEL_UNRESOLVED | 0 | 0 | 0 | 0 | 0 | 0 | null | null | null | 0 | 0 | — | MODEL_UNRESOLVED×1 | — |

### model_only

| Document | Layout | Expected | Outcome | Failure | Label rows | Extracted | Paired | Missed | Extra | Correct | Recall | Precision | Row accuracy | Silent wrong | Flagged wrong | States | Codes | Causes |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| challenge_headerless_bank | headerless | rows | rows | — | 6 | 5 | 5 | 1 | 0 | 4 | 0.833 | 1.0 | 0.667 | 0 | 1 | Ready=4, Needs a check=1 | AMOUNT_SIGN×1, DIRECTION_MISMATCH×1, MISSED_ROW×1 | UNMATCHED_LINES×1 |
| challenge_headerless_card | headerless | rows | rows | — | 5 | 4 | 4 | 1 | 0 | 4 | 0.8 | 1.0 | 0.8 | 0 | 0 | Unverified=4 | MISSED_ROW×1 | UNMATCHED_LINES×1 |
| challenge_odd_headers | odd_headers | rows | rows | — | 6 | 5 | 5 | 1 | 0 | 4 | 0.833 | 1.0 | 0.667 | 0 | 1 | Ready=4, Needs a check=1 | AMOUNT_SIGN×1, DIRECTION_MISMATCH×1, MISSED_ROW×1 | UNMATCHED_LINES×1 |
| challenge_wrapped_card | headerless | rows | rows | — | 4 | 3 | 3 | 1 | 0 | 3 | 0.75 | 1.0 | 0.75 | 0 | 0 | Unverified=3 | MISSED_ROW×1 | UNMATCHED_LINES×1 |
| challenge_cr_dr_bank | headerless | rows | rows | — | 5 | 4 | 4 | 1 | 0 | 4 | 0.8 | 1.0 | 0.8 | 0 | 0 | Unverified=4 | MISSED_ROW×1 | UNMATCHED_LINES×1 |
| challenge_expected_abstain | headerless | abstain | abstained | MODEL_UNRESOLVED | 0 | 0 | 0 | 0 | 0 | 0 | null | null | null | 0 | 0 | — | MODEL_UNRESOLVED×1 | — |

## Failure counts by code

| Producer | Code | Count |
|---|---|---|
| auto | LAYOUT_UNRESOLVED | 6 |
| model | AMOUNT_SIGN | 2 |
| model | DIRECTION_MISMATCH | 2 |
| model | MISSED_ROW | 5 |
| model | MODEL_UNRESOLVED | 1 |
| model_only | AMOUNT_SIGN | 2 |
| model_only | DIRECTION_MISMATCH | 2 |
| model_only | MISSED_ROW | 5 |
| model_only | MODEL_UNRESOLVED | 1 |

## Missed-row causes

| Producer | Cause | Count |
|---|---|---|
| auto | — | 0 |
| model | UNMATCHED_LINES | 5 |
| model_only | UNMATCHED_LINES | 5 |

## Silent-wrong rows

No silent-wrong rows.

## How to read this report

- `recall`, `precision` and `paired` count pairing only: a paired row can still be wrong on a field. Unmatched label rows are missed; unmatched extracted rows are extras.
- `row_accuracy` counts paired rows correct on all five compared fields (date, amount, description, direction, contra account). Descriptions are compared at the posted, 80-character-capped text.
- A wrong row is silent when its extracted row is default-postable (`Ready` or `Unverified`, not dropped) and flagged otherwise. `silent_wrong_rate` is `silent_wrong_rows / label_rows` of attempted documents; it is a ratio, not a percentage, and can exceed 1 when default-postable extra rows outnumber label rows.
- Abstention is scored separately against the manifest's `expected_outcome`; unattempted documents have no recall denominator. `attempted` means the outcome is `rows` or `empty` (no failure code).
- The synthetic corpus is the team's own drawing of sixteen layouts: it is a regression and self-consistency gate, not evidence of real-statement accuracy. The private real-corpus hand-off (D15) is the evidence step.
