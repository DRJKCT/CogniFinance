# Statement measurement report

- Corpus: `overcap_fixture_v1` — digest `2061a63e6c4a94f63f4d0e1f750afc2e6802a01f82c4ea94ebfd6524aa6d349b` — 1 documents (1 expected rows, 0 expected abstain)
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
| auto | 1 | 0 | 1 | 1 | 0 | 0 | 1 | 0 | 0 | 0 | 0 | 0 | 0 |
| model | 1 | 0 | 1 | 1 | 0 | 0 | 1 | 0 | 0 | 0 | 0 | 0 | 0 |

## Bar check

The bar applies to: `template`, `positional`, `auto`.

| Producer | Check | Value | Threshold | Pass |
|---|---|---|---|---|
| auto | silent_wrong_rows | 0 | 0 | yes |
| auto | silent_wrong_docs | 0 | 0 | yes |
| auto | row_accuracy_min_doc |  | 0.95 | no |
| auto | recall |  | 0.98 | no |
| auto | precision |  | 0.98 | no |
| auto | abstention_unexpected | 1 | 0 | no |
| auto | abstention_missing | 0 | 0 | yes |
| auto | abstention_ok | 0 | expected_abstain_docs | yes |
| auto | state_counts | Ready=0, Unverified=0, Needs a check=0, Cannot post=0, Already imported=0, Possible match=0 | Ready=376, Unverified=18, Cannot post=3 | no |
| auto | forbidden_codes | — | CENSUS_MISMATCH, ORACLE_MISMATCH, CURRENCY_MISMATCH, PARSE_ERROR | yes |

Overall bar pass: `false`.

## Model decision

- Evaluated: `true`; decisive: `false`; status: `fail`; pass: `false`
- Corpus: `overcap_fixture_v1`; model: `fake-model`; manifest SHA-256: `3ae63d501d854aba83a720676cb49642c6fc2b8c55d070f7cef27ebb5a264024`; prompt version: `2`
- Census (independent, all documents): checked 1, ok 1, mismatched 0

### Checks

| Check | Value | Threshold | Pass |
|---|---|---|---|
| silent_wrong_rows | 0 | 0 | yes |
| row_accuracy | null | 0.95 | no |
| abstention_unexpected | 1 | 0 | no |
| abstention_ok | 0 | 0 | yes |
| failed_expected_abstain | 0 | 0 | yes |
| shortfall | total=155, balance_chain=0 | budget=3, balance_chain=0 | no |
| cannot_post | 0 | 0 | yes |
| balance_mismatches | 0 | 0 | yes |
| forbidden_codes | — | ORACLE_MISMATCH, CURRENCY_MISMATCH, PARSE_ERROR | yes |
| max_chat_s | null | 300 | yes |
| cold_start_s | 0.0 | 90 | yes |
| memory | peak_total_mb=null, memory_kills=0 | ceiling_mb=8192, memory_kills=0 | yes |
| value | expected_rows_docs=1, expected_rows_docs_resolved=0, auto_abstained_expected_rows_docs=1, model_resolved_docs=0 | expected_rows_docs_resolved=== expected_rows_docs | no |

### Latency

- median chat: null s; max chat: null s (budget 300.00 s); cold start: 0.00 s

### Memory

- peak_total_mb: null (peak commit null MB + working set null MB); ceiling 8192 MB; sampler interval 0.2 s; GPU VRAM: not measured

### Value

- expected-rows documents: 1; resolved by `model`: 0; auto-abstained: 1; resolved by `model` among those: 0; partial geometry documents: 0

### Reported metrics (not checks)

- silent wrong documents: 0; recall: null; precision: null; balance mismatches (all documents): 0

### Per-document outcomes (`model`, `model_only`, `auto`)

| Producer | Document | Expected | Outcome | Failure | Extracted | Correct | States |
|---|---|---|---|---|---|---|---|
| model | overcap_rows | rows | abstained | MODEL_UNRESOLVED | 0/155 | 0 | — |
| auto | overcap_rows | rows | abstained | LAYOUT_UNRESOLVED | 0/155 | 0 | — |

## Per-document results

### auto

| Document | Layout | Expected | Outcome | Failure | Label rows | Extracted | Paired | Missed | Extra | Correct | Recall | Precision | Row accuracy | Silent wrong | Flagged wrong | States | Codes | Causes |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| overcap_rows | headerless | rows | abstained | LAYOUT_UNRESOLVED | 155 | 0 | 0 | 0 | 0 | 0 | null | null | null | 0 | 0 | — | LAYOUT_UNRESOLVED×1 | — |

### model

| Document | Layout | Expected | Outcome | Failure | Label rows | Extracted | Paired | Missed | Extra | Correct | Recall | Precision | Row accuracy | Silent wrong | Flagged wrong | States | Codes | Causes |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| overcap_rows | headerless | rows | abstained | MODEL_UNRESOLVED | 155 | 0 | 0 | 0 | 0 | 0 | null | null | null | 0 | 0 | — | MODEL_UNRESOLVED×1 | — |

## Failure counts by code

| Producer | Code | Count |
|---|---|---|
| auto | LAYOUT_UNRESOLVED | 1 |
| model | MODEL_UNRESOLVED | 1 |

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
