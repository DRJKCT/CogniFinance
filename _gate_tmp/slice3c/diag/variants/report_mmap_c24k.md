# Statement measurement report

- Corpus: `cognifinance_statements_challenge_v1` — digest `789d633ac00866b1f8e3141d42bbdc271b30dce50a8e3072c7559bd9f954b9b4` — 6 documents (5 expected rows, 1 expected abstain)
- Templates digest: `fb60415d7833a73d69d7e90a9e43c966d5cedf8bfdb533dff70a3c83ba065fb1`
- Tools: reportlab 5.0.1, pdfplumber 0.11.10

Pairing (`recall`, `precision`) counts paired rows; `row_accuracy` counts rows correct on all five compared fields; silent-wrong rows are wrong rows that are default-postable.

## Producer summary

| Producer | Label rows | Extracted | Paired | Missed | Extra | Correct | Recall | Precision | F1 | Row accuracy | Min doc accuracy | Silent wrong rows | Silent wrong docs | Silent wrong rate | Flagged wrong rows |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| auto | 0 | 0 | 0 | 0 | 0 | 0 | null | null | null | null | null | 0 | 0 | null | 0 |
| model | 0 | 0 | 0 | 0 | 0 | 0 | null | null | null | null | null | 0 | 0 | null | 0 |
| model_only | 0 | 0 | 0 | 0 | 0 | 0 | null | null | null | null | null | 0 | 0 | null | 0 |

| Producer | Documents | Attempted | Abstained | Expected rows | Expected abstain | Abstain OK | Abstain unexpected | Abstain missing | Census OK | Census mismatch | Census unknown | Oracle checked | Oracle mismatch |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| auto | 6 | 0 | 6 | 5 | 1 | 1 | 5 | 0 | 0 | 0 | 0 | 0 | 0 |
| model | 6 | 0 | 6 | 5 | 1 | 1 | 5 | 0 | 0 | 0 | 0 | 0 | 0 |
| model_only | 6 | 0 | 6 | 5 | 1 | 1 | 5 | 0 | 0 | 0 | 0 | 0 | 0 |

## Bar check

The bar applies to: `template`, `positional`, `auto`.

Bar not applicable: the challenge corpus is the model decision set. `pass` is `null`.

## Model decision

- Evaluated: `true`; decisive: `false`; status: `fail`; pass: `false`
- Corpus: `cognifinance_statements_challenge_v1`; model: `qwen3.5-9b-q4_k_m`; manifest SHA-256: `03b74727a860a56338e042c4420bb3f04b2fec5734175f4cb9fa853daf52b7e8`; prompt version: `1`
- Census (independent, all documents): checked 6, ok 6, mismatched 0

### Checks

| Check | Value | Threshold | Pass |
|---|---|---|---|
| silent_wrong_rows | 0 | 0 | yes |
| row_accuracy | null | 0.95 | no |
| abstention_unexpected | 5 | 0 | no |
| abstention_ok | 1 | 1 | yes |
| failed_expected_abstain | 1 | 0 | no |
| shortfall | total=26, balance_chain=6 | budget=0, balance_chain=0 | no |
| cannot_post | 0 | 0 | yes |
| balance_mismatches | 0 | 0 | yes |
| forbidden_codes | — | ORACLE_MISMATCH, CURRENCY_MISMATCH, PARSE_ERROR | yes |
| max_chat_s | null | 120 | yes |
| cold_start_s | 9.128 | 90 | yes |
| memory | peak_total_mb=8662.6, memory_kills=2 | ceiling_mb=8192, memory_kills=0 | no |
| value | expected_rows_docs=5, expected_rows_docs_resolved=0, auto_abstained_expected_rows_docs=5, model_resolved_docs=0 | expected_rows_docs_resolved=== expected_rows_docs | no |

### Latency

- median chat: null s; max chat: null s (budget 120.00 s); cold start: 9.13 s

### Memory

- peak_total_mb: 8662.60 (peak commit 5499.80 MB + working set 3163.20 MB); ceiling 8192 MB; sampler interval 0.2 s; GPU VRAM: not measured

### Value

- expected-rows documents: 5; resolved by `model`: 0; auto-abstained: 5; resolved by `model` among those: 0; partial geometry documents: 0

### Reported metrics (not checks)

- silent wrong documents: 0; recall: null; precision: null; balance mismatches (all documents): 0

### Per-document outcomes (`model`, `model_only`, `auto`)

| Producer | Document | Expected | Outcome | Failure | Extracted | Correct | States |
|---|---|---|---|---|---|---|---|
| model | challenge_headerless_bank | rows | abstained | MODEL_MEMORY | 0/6 | 0 | — |
| model | challenge_headerless_card | rows | abstained | MODEL_MEMORY | 0/5 | 0 | — |
| model | challenge_odd_headers | rows | abstained | MODEL_UNAVAILABLE | 0/6 | 0 | — |
| model | challenge_wrapped_card | rows | abstained | MODEL_UNAVAILABLE | 0/4 | 0 | — |
| model | challenge_cr_dr_bank | rows | abstained | MODEL_UNAVAILABLE | 0/5 | 0 | — |
| model | challenge_expected_abstain | abstain | abstained | MODEL_UNAVAILABLE | 0/0 | 0 | — |
| model_only | challenge_headerless_bank | rows | abstained | MODEL_MEMORY | 0/6 | 0 | — |
| model_only | challenge_headerless_card | rows | abstained | MODEL_MEMORY | 0/5 | 0 | — |
| model_only | challenge_odd_headers | rows | abstained | MODEL_UNAVAILABLE | 0/6 | 0 | — |
| model_only | challenge_wrapped_card | rows | abstained | MODEL_UNAVAILABLE | 0/4 | 0 | — |
| model_only | challenge_cr_dr_bank | rows | abstained | MODEL_UNAVAILABLE | 0/5 | 0 | — |
| model_only | challenge_expected_abstain | abstain | abstained | MODEL_UNAVAILABLE | 0/0 | 0 | — |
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
| challenge_headerless_bank | headerless | rows | abstained | MODEL_MEMORY | 6 | 0 | 0 | 0 | 0 | 0 | null | null | null | 0 | 0 | — | MODEL_MEMORY×1 | — |
| challenge_headerless_card | headerless | rows | abstained | MODEL_MEMORY | 5 | 0 | 0 | 0 | 0 | 0 | null | null | null | 0 | 0 | — | MODEL_MEMORY×1 | — |
| challenge_odd_headers | odd_headers | rows | abstained | MODEL_UNAVAILABLE | 6 | 0 | 0 | 0 | 0 | 0 | null | null | null | 0 | 0 | — | MODEL_UNAVAILABLE×1 | — |
| challenge_wrapped_card | headerless | rows | abstained | MODEL_UNAVAILABLE | 4 | 0 | 0 | 0 | 0 | 0 | null | null | null | 0 | 0 | — | MODEL_UNAVAILABLE×1 | — |
| challenge_cr_dr_bank | headerless | rows | abstained | MODEL_UNAVAILABLE | 5 | 0 | 0 | 0 | 0 | 0 | null | null | null | 0 | 0 | — | MODEL_UNAVAILABLE×1 | — |
| challenge_expected_abstain | headerless | abstain | abstained | MODEL_UNAVAILABLE | 0 | 0 | 0 | 0 | 0 | 0 | null | null | null | 0 | 0 | — | MODEL_UNAVAILABLE×1 | — |

### model_only

| Document | Layout | Expected | Outcome | Failure | Label rows | Extracted | Paired | Missed | Extra | Correct | Recall | Precision | Row accuracy | Silent wrong | Flagged wrong | States | Codes | Causes |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| challenge_headerless_bank | headerless | rows | abstained | MODEL_MEMORY | 6 | 0 | 0 | 0 | 0 | 0 | null | null | null | 0 | 0 | — | MODEL_MEMORY×1 | — |
| challenge_headerless_card | headerless | rows | abstained | MODEL_MEMORY | 5 | 0 | 0 | 0 | 0 | 0 | null | null | null | 0 | 0 | — | MODEL_MEMORY×1 | — |
| challenge_odd_headers | odd_headers | rows | abstained | MODEL_UNAVAILABLE | 6 | 0 | 0 | 0 | 0 | 0 | null | null | null | 0 | 0 | — | MODEL_UNAVAILABLE×1 | — |
| challenge_wrapped_card | headerless | rows | abstained | MODEL_UNAVAILABLE | 4 | 0 | 0 | 0 | 0 | 0 | null | null | null | 0 | 0 | — | MODEL_UNAVAILABLE×1 | — |
| challenge_cr_dr_bank | headerless | rows | abstained | MODEL_UNAVAILABLE | 5 | 0 | 0 | 0 | 0 | 0 | null | null | null | 0 | 0 | — | MODEL_UNAVAILABLE×1 | — |
| challenge_expected_abstain | headerless | abstain | abstained | MODEL_UNAVAILABLE | 0 | 0 | 0 | 0 | 0 | 0 | null | null | null | 0 | 0 | — | MODEL_UNAVAILABLE×1 | — |

## Failure counts by code

| Producer | Code | Count |
|---|---|---|
| auto | LAYOUT_UNRESOLVED | 6 |
| model | MODEL_MEMORY | 2 |
| model | MODEL_UNAVAILABLE | 4 |
| model_only | MODEL_MEMORY | 2 |
| model_only | MODEL_UNAVAILABLE | 4 |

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
