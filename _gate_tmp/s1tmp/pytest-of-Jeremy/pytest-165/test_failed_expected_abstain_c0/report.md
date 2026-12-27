# Statement measurement report

- Corpus: `cognifinance_statements_challenge_v1` — digest `be5a37a1fcb0cec08fd5f79d87bf7010bfa40393b4c1df883caf3c92ad0c2d3f` — 1 documents (0 expected rows, 1 expected abstain)
- Templates digest: `fb60415d7833a73d69d7e90a9e43c966d5cedf8bfdb533dff70a3c83ba065fb1`
- Tools: reportlab 5.0.1, pdfplumber 0.11.10

Pairing (`recall`, `precision`) counts paired rows; `row_accuracy` counts rows correct on all five compared fields; silent-wrong rows are wrong rows that are default-postable.

## Producer summary

| Producer | Label rows | Extracted | Paired | Missed | Extra | Correct | Recall | Precision | F1 | Row accuracy | Min doc accuracy | Silent wrong rows | Silent wrong docs | Silent wrong rate | Flagged wrong rows |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| auto | 0 | 0 | 0 | 0 | 0 | 0 | null | null | null | null | null | 0 | 0 | null | 0 |
| model | 0 | 0 | 0 | 0 | 0 | 0 | null | null | null | null | null | 0 | 0 | null | 0 |

| Producer | Documents | Attempted | Abstained | Expected rows | Expected abstain | Abstain OK | Abstain unexpected | Abstain missing | Census OK | Census mismatch | Census unknown | Oracle checked | Oracle mismatch |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| auto | 1 | 0 | 1 | 0 | 1 | 1 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| model | 1 | 0 | 1 | 0 | 1 | 1 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |

## Bar check

The bar applies to: `template`, `positional`, `auto`.

Bar not applicable: the challenge corpus is the model decision set. `pass` is `null`.

## Model decision

- Evaluated: `true`; decisive: `false`; status: `fail`; pass: `false`
- Corpus: `cognifinance_statements_challenge_v1`; model: `fake-model`; manifest SHA-256: `3ae63d501d854aba83a720676cb49642c6fc2b8c55d070f7cef27ebb5a264024`; prompt version: `2`
- Census (independent, all documents): checked 1, ok 1, mismatched 0

### Checks

| Check | Value | Threshold | Pass |
|---|---|---|---|
| silent_wrong_rows | 0 | 0 | yes |
| row_accuracy | null | 0.95 | no |
| abstention_unexpected | 0 | 0 | yes |
| abstention_ok | 1 | 1 | yes |
| failed_expected_abstain | 1 | 0 | no |
| shortfall | total=0, balance_chain=0 | budget=0, balance_chain=0 | yes |
| cannot_post | 0 | 0 | yes |
| balance_mismatches | 0 | 0 | yes |
| forbidden_codes | — | ORACLE_MISMATCH, CURRENCY_MISMATCH, PARSE_ERROR | yes |
| max_chat_s | null | 120 | yes |
| cold_start_s | 1.027 | 90 | yes |
| memory | peak_total_mb=58.2, memory_kills=0 | ceiling_mb=8192, memory_kills=0 | yes |
| value | expected_rows_docs=0, expected_rows_docs_resolved=0, auto_abstained_expected_rows_docs=0, model_resolved_docs=0 | expected_rows_docs_resolved=== expected_rows_docs | yes |

### Latency

- median chat: null s; max chat: null s (budget 120.00 s); cold start: 1.03 s

### Memory

- peak_total_mb: 58.20 (peak commit 20.00 MB + working set 38.20 MB); ceiling 8192 MB; sampler interval 0.2 s; GPU VRAM: not measured

### Value

- expected-rows documents: 0; resolved by `model`: 0; auto-abstained: 0; resolved by `model` among those: 0; partial geometry documents: 0

### Reported metrics (not checks)

- silent wrong documents: 0; recall: null; precision: null; balance mismatches (all documents): 0

### Per-document outcomes (`model`, `model_only`, `auto`)

| Producer | Document | Expected | Outcome | Failure | Extracted | Correct | States |
|---|---|---|---|---|---|---|---|
| model | challenge_expected_abstain | abstain | abstained | MODEL_UNAVAILABLE | 0/0 | 0 | — |
| auto | challenge_expected_abstain | abstain | abstained | LAYOUT_UNRESOLVED | 0/0 | 0 | — |

## Per-document results

### auto

| Document | Layout | Expected | Outcome | Failure | Label rows | Extracted | Paired | Missed | Extra | Correct | Recall | Precision | Row accuracy | Silent wrong | Flagged wrong | States | Codes | Causes |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| challenge_expected_abstain | headerless | abstain | abstained | LAYOUT_UNRESOLVED | 0 | 0 | 0 | 0 | 0 | 0 | null | null | null | 0 | 0 | — | LAYOUT_UNRESOLVED×1 | — |

### model

| Document | Layout | Expected | Outcome | Failure | Label rows | Extracted | Paired | Missed | Extra | Correct | Recall | Precision | Row accuracy | Silent wrong | Flagged wrong | States | Codes | Causes |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| challenge_expected_abstain | headerless | abstain | abstained | MODEL_UNAVAILABLE | 0 | 0 | 0 | 0 | 0 | 0 | null | null | null | 0 | 0 | — | MODEL_UNAVAILABLE×1 | — |

## Failure counts by code

| Producer | Code | Count |
|---|---|---|
| auto | LAYOUT_UNRESOLVED | 1 |
| model | MODEL_UNAVAILABLE | 1 |

## Missed-row causes

| Producer | Cause | Count |
|---|---|---|
| auto | — | 0 |
| model | — | 0 |

## Silent-wrong rows

No silent-wrong rows.

## How to read this report

- `recall`, `precision` and `paired` count pairing only: a paired row can still be wrong on a field. Unmatched label rows are missed; unmatched extracted rows are extras.
- `row_accuracy` counts paired rows correct on all five compared fields (date, amount, description, direction, contra account). Descriptions are compared at the posted, 80-character-capped text.
- A wrong row is silent when its extracted row is default-postable (`Ready` or `Unverified`, not dropped) and flagged otherwise. `silent_wrong_rate` is `silent_wrong_rows / label_rows` of attempted documents; it is a ratio, not a percentage, and can exceed 1 when default-postable extra rows outnumber label rows.
- Abstention is scored separately against the manifest's `expected_outcome`; unattempted documents have no recall denominator. `attempted` means the outcome is `rows` or `empty` (no failure code).
- The synthetic corpus is the team's own drawing of sixteen layouts: it is a regression and self-consistency gate, not evidence of real-statement accuracy. The private real-corpus hand-off (D15) is the evidence step.
