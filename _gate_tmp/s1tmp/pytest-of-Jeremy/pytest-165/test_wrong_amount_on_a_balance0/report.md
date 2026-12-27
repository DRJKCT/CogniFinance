# Statement measurement report

- Corpus: `cognifinance_statements_challenge_v1` — digest `cec3087d78bd44280a55a7eb07c0d467824f9d60eba97807d5f3715458017bc2` — 1 documents (1 expected rows, 0 expected abstain)
- Templates digest: `fb60415d7833a73d69d7e90a9e43c966d5cedf8bfdb533dff70a3c83ba065fb1`
- Tools: reportlab 5.0.1, pdfplumber 0.11.10

Pairing (`recall`, `precision`) counts paired rows; `row_accuracy` counts rows correct on all five compared fields; silent-wrong rows are wrong rows that are default-postable.

## Producer summary

| Producer | Label rows | Extracted | Paired | Missed | Extra | Correct | Recall | Precision | F1 | Row accuracy | Min doc accuracy | Silent wrong rows | Silent wrong docs | Silent wrong rate | Flagged wrong rows |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| auto | 0 | 0 | 0 | 0 | 0 | 0 | null | null | null | null | null | 0 | 0 | null | 0 |
| model | 6 | 6 | 6 | 0 | 0 | 0 | 1.0 | 1.0 | 1.0 | 0.0 | 0.0 | 1 | 1 | 0.167 | 5 |

| Producer | Documents | Attempted | Abstained | Expected rows | Expected abstain | Abstain OK | Abstain unexpected | Abstain missing | Census OK | Census mismatch | Census unknown | Oracle checked | Oracle mismatch |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| auto | 1 | 0 | 1 | 1 | 0 | 0 | 1 | 0 | 0 | 0 | 0 | 0 | 0 |
| model | 1 | 1 | 0 | 1 | 0 | 0 | 0 | 0 | 1 | 0 | 0 | 1 | 0 |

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
| silent_wrong_rows | 1 | 0 | no |
| row_accuracy | 0.0 | 0.95 | no |
| abstention_unexpected | 0 | 0 | yes |
| abstention_ok | 0 | 0 | yes |
| failed_expected_abstain | 0 | 0 | yes |
| shortfall | total=0, balance_chain=0 | budget=0, balance_chain=0 | yes |
| cannot_post | 0 | 0 | yes |
| balance_mismatches | 5 | 0 | no |
| forbidden_codes | — | ORACLE_MISMATCH, CURRENCY_MISMATCH, PARSE_ERROR | yes |
| max_chat_s | 0.003 | 120 | yes |
| cold_start_s | 1.034 | 90 | yes |
| memory | peak_total_mb=57.4, memory_kills=0 | ceiling_mb=8192, memory_kills=0 | yes |
| value | expected_rows_docs=1, expected_rows_docs_resolved=1, auto_abstained_expected_rows_docs=1, model_resolved_docs=1 | expected_rows_docs_resolved=== expected_rows_docs | yes |

### Latency

- median chat: 0.00 s; max chat: 0.00 s (budget 120.00 s); cold start: 1.03 s

### Memory

- peak_total_mb: 57.40 (peak commit 19.50 MB + working set 37.90 MB); ceiling 8192 MB; sampler interval 0.2 s; GPU VRAM: not measured

### Value

- expected-rows documents: 1; resolved by `model`: 1; auto-abstained: 1; resolved by `model` among those: 1; partial geometry documents: 0

### Reported metrics (not checks)

- silent wrong documents: 1; recall: 1.0; precision: 1.0; balance mismatches (all documents): 5

### Per-document outcomes (`model`, `model_only`, `auto`)

| Producer | Document | Expected | Outcome | Failure | Extracted | Correct | States |
|---|---|---|---|---|---|---|---|
| model | challenge_headerless_bank | rows | rows | — | 6/6 | 0 | Ready=1, Needs a check=5 |
| auto | challenge_headerless_bank | rows | abstained | LAYOUT_UNRESOLVED | 0/6 | 0 | — |

## Per-document results

### auto

| Document | Layout | Expected | Outcome | Failure | Label rows | Extracted | Paired | Missed | Extra | Correct | Recall | Precision | Row accuracy | Silent wrong | Flagged wrong | States | Codes | Causes |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| challenge_headerless_bank | headerless | rows | abstained | LAYOUT_UNRESOLVED | 6 | 0 | 0 | 0 | 0 | 0 | null | null | null | 0 | 0 | — | LAYOUT_UNRESOLVED×1 | — |

### model

| Document | Layout | Expected | Outcome | Failure | Label rows | Extracted | Paired | Missed | Extra | Correct | Recall | Precision | Row accuracy | Silent wrong | Flagged wrong | States | Codes | Causes |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| challenge_headerless_bank | headerless | rows | rows | — | 6 | 6 | 6 | 0 | 0 | 0 | 1.0 | 1.0 | 0.0 | 1 | 5 | Ready=1, Needs a check=5 | AMOUNT_MISMATCH×6, DIRECTION_MISMATCH×3 | — |

## Failure counts by code

| Producer | Code | Count |
|---|---|---|
| auto | LAYOUT_UNRESOLVED | 1 |
| model | AMOUNT_MISMATCH | 6 |
| model | DIRECTION_MISMATCH | 3 |

## Missed-row causes

| Producer | Cause | Count |
|---|---|---|
| auto | — | 0 |
| model | — | 0 |

## Silent-wrong rows

### model

| Document | Label index | Extracted index | Codes | State |
|---|---|---|---|---|
| challenge_headerless_bank | 0 | 0 | AMOUNT_MISMATCH | Ready |

## How to read this report

- `recall`, `precision` and `paired` count pairing only: a paired row can still be wrong on a field. Unmatched label rows are missed; unmatched extracted rows are extras.
- `row_accuracy` counts paired rows correct on all five compared fields (date, amount, description, direction, contra account). Descriptions are compared at the posted, 80-character-capped text.
- A wrong row is silent when its extracted row is default-postable (`Ready` or `Unverified`, not dropped) and flagged otherwise. `silent_wrong_rate` is `silent_wrong_rows / label_rows` of attempted documents; it is a ratio, not a percentage, and can exceed 1 when default-postable extra rows outnumber label rows.
- Abstention is scored separately against the manifest's `expected_outcome`; unattempted documents have no recall denominator. `attempted` means the outcome is `rows` or `empty` (no failure code).
- The synthetic corpus is the team's own drawing of sixteen layouts: it is a regression and self-consistency gate, not evidence of real-statement accuracy. The private real-corpus hand-off (D15) is the evidence step.
