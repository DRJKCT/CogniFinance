# Statement measurement report

- Corpus: `cognifinance_statements_synthetic_v1` — digest `36c40f7e8409e44e04c6e49f35ff7953e6a8357688167c41e178c2c2fc4fcf12` — 16 documents (14 expected rows, 2 expected abstain)
- Templates digest: `fb60415d7833a73d69d7e90a9e43c966d5cedf8bfdb533dff70a3c83ba065fb1`
- Tools: reportlab 5.0.1, pdfplumber 0.11.10

Pairing (`recall`, `precision`) counts paired rows; `row_accuracy` counts rows correct on all five compared fields; silent-wrong rows are wrong rows that are default-postable.

## Producer summary

| Producer | Label rows | Extracted | Paired | Missed | Extra | Correct | Recall | Precision | F1 | Row accuracy | Min doc accuracy | Silent wrong rows | Silent wrong docs | Silent wrong rate | Flagged wrong rows |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| auto | 397 | 397 | 397 | 0 | 0 | 397 | 1.0 | 1.0 | 1.0 | 1.0 | 1.0 | 0 | 0 | 0.0 | 0 |
| deterministic | 18 | 15 | 15 | 3 | 0 | 13 | 0.833 | 1.0 | 0.909 | 0.722 | 0.0 | 2 | 2 | 0.111 | 0 |
| model | 400 | 400 | 400 | 0 | 0 | 398 | 1.0 | 1.0 | 1.0 | 0.995 | 0.333 | 2 | 1 | 0.005 | 0 |
| positional | 397 | 397 | 397 | 0 | 0 | 397 | 1.0 | 1.0 | 1.0 | 1.0 | 1.0 | 0 | 0 | 0.0 | 0 |
| template | 397 | 397 | 397 | 0 | 0 | 397 | 1.0 | 1.0 | 1.0 | 1.0 | 1.0 | 0 | 0 | 0.0 | 0 |

| Producer | Documents | Attempted | Abstained | Expected rows | Expected abstain | Abstain OK | Abstain unexpected | Abstain missing | Census OK | Census mismatch | Census unknown | Oracle checked | Oracle mismatch |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| auto | 16 | 14 | 2 | 14 | 2 | 2 | 0 | 0 | 13 | 0 | 1 | 14 | 0 |
| deterministic | 16 | 6 | 10 | 14 | 2 | 2 | 8 | 0 | 2 | 0 | 4 | 5 | 1 |
| model | 16 | 15 | 1 | 14 | 2 | 1 | 0 | 1 | 14 | 0 | 1 | 15 | 0 |
| positional | 16 | 14 | 2 | 14 | 2 | 2 | 0 | 0 | 14 | 0 | 0 | 14 | 0 |
| template | 16 | 14 | 2 | 14 | 2 | 2 | 0 | 0 | 14 | 0 | 0 | 14 | 0 |

## Bar check

The bar applies to: `template`, `positional`, `auto`.

| Producer | Check | Value | Threshold | Pass |
|---|---|---|---|---|
| auto | silent_wrong_rows | 0 | 0 | yes |
| auto | silent_wrong_docs | 0 | 0 | yes |
| auto | row_accuracy_min_doc | 1.0 | 0.95 | yes |
| auto | recall | 1.0 | 0.98 | yes |
| auto | precision | 1.0 | 0.98 | yes |
| auto | abstention_unexpected | 0 | 0 | yes |
| auto | abstention_missing | 0 | 0 | yes |
| auto | abstention_ok | 2 | expected_abstain_docs | yes |
| auto | state_counts | Ready=376, Unverified=18, Needs a check=0, Cannot post=3, Already imported=0, Possible match=0 | Ready=376, Unverified=18, Cannot post=3 | yes |
| auto | forbidden_codes | — | CENSUS_MISMATCH, ORACLE_MISMATCH, CURRENCY_MISMATCH, PARSE_ERROR | yes |
| positional | silent_wrong_rows | 0 | 0 | yes |
| positional | silent_wrong_docs | 0 | 0 | yes |
| positional | row_accuracy_min_doc | 1.0 | 0.95 | yes |
| positional | recall | 1.0 | 0.98 | yes |
| positional | precision | 1.0 | 0.98 | yes |
| positional | abstention_unexpected | 0 | 0 | yes |
| positional | abstention_missing | 0 | 0 | yes |
| positional | abstention_ok | 2 | expected_abstain_docs | yes |
| positional | state_counts | Ready=376, Unverified=18, Needs a check=0, Cannot post=3, Already imported=0, Possible match=0 | Ready=376, Unverified=18, Cannot post=3 | yes |
| positional | forbidden_codes | — | CENSUS_MISMATCH, ORACLE_MISMATCH, CURRENCY_MISMATCH, PARSE_ERROR | yes |
| template | silent_wrong_rows | 0 | 0 | yes |
| template | silent_wrong_docs | 0 | 0 | yes |
| template | row_accuracy_min_doc | 1.0 | 0.95 | yes |
| template | recall | 1.0 | 0.98 | yes |
| template | precision | 1.0 | 0.98 | yes |
| template | abstention_unexpected | 0 | 0 | yes |
| template | abstention_missing | 0 | 0 | yes |
| template | abstention_ok | 2 | expected_abstain_docs | yes |
| template | state_counts | Ready=376, Unverified=18, Needs a check=0, Cannot post=3, Already imported=0, Possible match=0 | Ready=376, Unverified=18, Cannot post=3 | yes |
| template | forbidden_codes | — | CENSUS_MISMATCH, ORACLE_MISMATCH, CURRENCY_MISMATCH, PARSE_ERROR | yes |

Overall bar pass: `true`.

## Model decision

- Evaluated: `false`; decisive: `false`; status: `not_evaluated`; pass: `null`
- Reason: the 16-document corpus is the geometry bar corpus; the model decision is not evaluated
- Corpus: `cognifinance_statements_synthetic_v1`; model: `fake-model`; manifest SHA-256: `3ae63d501d854aba83a720676cb49642c6fc2b8c55d070f7cef27ebb5a264024`; prompt version: `2`
- Census (independent, all documents): checked 16, ok 16, mismatched 0

### Checks

| Check | Value | Threshold | Pass |
|---|---|---|---|
| silent_wrong_rows | 2 | 0 | no |
| row_accuracy | 0.995 | 0.95 | yes |
| abstention_unexpected | 0 | 0 | yes |
| abstention_ok | 1 | 2 | no |
| failed_expected_abstain | 0 | 0 | yes |
| shortfall | total=0, balance_chain=0 | budget=7, balance_chain=0 | yes |
| cannot_post | 3 | 0 | no |
| balance_mismatches | 0 | 0 | yes |
| forbidden_codes | — | ORACLE_MISMATCH, CURRENCY_MISMATCH, PARSE_ERROR | yes |
| max_chat_s | null | 300 | yes |
| cold_start_s | 1.025 | 90 | yes |
| memory | peak_total_mb=58.1, memory_kills=0 | ceiling_mb=8192, memory_kills=0 | yes |
| value | expected_rows_docs=14, expected_rows_docs_resolved=14, auto_abstained_expected_rows_docs=0, model_resolved_docs=0 | expected_rows_docs_resolved=== expected_rows_docs | yes |

### Latency

- median chat: null s; max chat: null s (budget 300.00 s); cold start: 1.03 s

### Memory

- peak_total_mb: 58.10 (peak commit 20.00 MB + working set 38.10 MB); ceiling 8192 MB; sampler interval 0.2 s; GPU VRAM: not measured

### Value

- expected-rows documents: 14; resolved by `model`: 14; auto-abstained: 0; resolved by `model` among those: 0; partial geometry documents: 0

### Reported metrics (not checks)

- silent wrong documents: 1; recall: 1.0; precision: 1.0; balance mismatches (all documents): 0

### Per-document outcomes (`model`, `model_only`, `auto`)

| Producer | Document | Expected | Outcome | Failure | Extracted | Correct | States |
|---|---|---|---|---|---|---|---|
| model | cibc_credit_clean | rows | rows | — | 3/3 | 3 | Unverified=3 |
| model | cibc_credit_wrapped | rows | rows | — | 3/3 | 3 | Unverified=3 |
| model | tangerine_bank_clean | rows | rows | — | 3/3 | 3 | Ready=3 |
| model | tangerine_bank_wrapped | rows | rows | — | 3/3 | 3 | Ready=3 |
| model | tangerine_credit_total | rows | rows | — | 3/3 | 3 | Unverified=3 |
| model | generic_bank_columns | rows | rows | — | 4/4 | 4 | Ready=4 |
| model | generic_bank_multipage | rows | rows | — | 8/8 | 8 | Ready=8 |
| model | generic_bank_large | rows | rows | — | 350/350 | 350 | Ready=350 |
| model | generic_bank_jitter | rows | rows | — | 4/4 | 4 | Ready=4 |
| model | european_comma_bank | rows | rows | — | 4/4 | 4 | Ready=4 |
| model | cr_dr_bank | rows | rows | — | 3/3 | 3 | Unverified=3 |
| model | generic_credit_card_columns | rows | rows | — | 3/3 | 3 | Unverified=3 |
| model | generic_credit_card_mismatch | rows | rows | — | 3/3 | 3 | Cannot post=3 |
| model | generic_credit_card_cibc_payee | rows | rows | — | 3/3 | 3 | Unverified=3 |
| model | headerless_ambiguous | abstain | rows | — | 3/3 | 1 | Unverified=3 |
| model | scanned_empty | abstain | abstained | NO_TEXT_LAYER | 0/0 | 0 | — |
| auto | cibc_credit_clean | rows | rows | — | 3/3 | 3 | Unverified=3 |
| auto | cibc_credit_wrapped | rows | rows | — | 3/3 | 3 | Unverified=3 |
| auto | tangerine_bank_clean | rows | rows | — | 3/3 | 3 | Ready=3 |
| auto | tangerine_bank_wrapped | rows | rows | — | 3/3 | 3 | Ready=3 |
| auto | tangerine_credit_total | rows | rows | — | 3/3 | 3 | Unverified=3 |
| auto | generic_bank_columns | rows | rows | — | 4/4 | 4 | Ready=4 |
| auto | generic_bank_multipage | rows | rows | — | 8/8 | 8 | Ready=8 |
| auto | generic_bank_large | rows | rows | — | 350/350 | 350 | Ready=350 |
| auto | generic_bank_jitter | rows | rows | — | 4/4 | 4 | Ready=4 |
| auto | european_comma_bank | rows | rows | — | 4/4 | 4 | Ready=4 |
| auto | cr_dr_bank | rows | rows | — | 3/3 | 3 | Unverified=3 |
| auto | generic_credit_card_columns | rows | rows | — | 3/3 | 3 | Unverified=3 |
| auto | generic_credit_card_mismatch | rows | rows | — | 3/3 | 3 | Cannot post=3 |
| auto | generic_credit_card_cibc_payee | rows | rows | — | 3/3 | 3 | Unverified=3 |
| auto | headerless_ambiguous | abstain | abstained | LAYOUT_UNRESOLVED | 0/3 | 0 | — |
| auto | scanned_empty | abstain | abstained | NO_TEXT_LAYER | 0/0 | 0 | — |

## Per-document results

### auto

| Document | Layout | Expected | Outcome | Failure | Label rows | Extracted | Paired | Missed | Extra | Correct | Recall | Precision | Row accuracy | Silent wrong | Flagged wrong | States | Codes | Causes |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| cibc_credit_clean | cibc_credit_card | rows | rows | — | 3 | 3 | 3 | 0 | 0 | 3 | 1.0 | 1.0 | 1.0 | 0 | 0 | Unverified=3 | — | — |
| cibc_credit_wrapped | cibc_credit_card | rows | rows | — | 3 | 3 | 3 | 0 | 0 | 3 | 1.0 | 1.0 | 1.0 | 0 | 0 | Unverified=3 | — | — |
| tangerine_bank_clean | tangerine_bank | rows | rows | — | 3 | 3 | 3 | 0 | 0 | 3 | 1.0 | 1.0 | 1.0 | 0 | 0 | Ready=3 | — | — |
| tangerine_bank_wrapped | tangerine_bank | rows | rows | — | 3 | 3 | 3 | 0 | 0 | 3 | 1.0 | 1.0 | 1.0 | 0 | 0 | Ready=3 | — | — |
| tangerine_credit_total | tangerine_credit_card | rows | rows | — | 3 | 3 | 3 | 0 | 0 | 3 | 1.0 | 1.0 | 1.0 | 0 | 0 | Unverified=3 | — | — |
| generic_bank_columns | generic_bank_columns | rows | rows | — | 4 | 4 | 4 | 0 | 0 | 4 | 1.0 | 1.0 | 1.0 | 0 | 0 | Ready=4 | — | — |
| generic_bank_multipage | generic_bank_columns | rows | rows | — | 8 | 8 | 8 | 0 | 0 | 8 | 1.0 | 1.0 | 1.0 | 0 | 0 | Ready=8 | — | — |
| generic_bank_large | generic_bank_columns | rows | rows | — | 350 | 350 | 350 | 0 | 0 | 350 | 1.0 | 1.0 | 1.0 | 0 | 0 | Ready=350 | — | — |
| generic_bank_jitter | generic_bank_columns | rows | rows | — | 4 | 4 | 4 | 0 | 0 | 4 | 1.0 | 1.0 | 1.0 | 0 | 0 | Ready=4 | — | — |
| european_comma_bank | european_comma_bank | rows | rows | — | 4 | 4 | 4 | 0 | 0 | 4 | 1.0 | 1.0 | 1.0 | 0 | 0 | Ready=4 | — | — |
| cr_dr_bank | cr_dr_bank | rows | rows | — | 3 | 3 | 3 | 0 | 0 | 3 | 1.0 | 1.0 | 1.0 | 0 | 0 | Unverified=3 | — | — |
| generic_credit_card_columns | generic_credit_card_columns | rows | rows | — | 3 | 3 | 3 | 0 | 0 | 3 | 1.0 | 1.0 | 1.0 | 0 | 0 | Unverified=3 | — | — |
| generic_credit_card_mismatch | generic_credit_card_columns | rows | rows | — | 3 | 3 | 3 | 0 | 0 | 3 | 1.0 | 1.0 | 1.0 | 0 | 0 | Cannot post=3 | — | — |
| generic_credit_card_cibc_payee | generic_credit_card_columns | rows | rows | — | 3 | 3 | 3 | 0 | 0 | 3 | 1.0 | 1.0 | 1.0 | 0 | 0 | Unverified=3 | — | — |
| headerless_ambiguous | headerless | abstain | abstained | LAYOUT_UNRESOLVED | 3 | 0 | 0 | 0 | 0 | 0 | null | null | null | 0 | 0 | — | LAYOUT_UNRESOLVED×1 | — |
| scanned_empty | scanned | abstain | abstained | NO_TEXT_LAYER | 0 | 0 | 0 | 0 | 0 | 0 | null | null | null | 0 | 0 | — | NO_TEXT_LAYER×1 | — |

### deterministic

| Document | Layout | Expected | Outcome | Failure | Label rows | Extracted | Paired | Missed | Extra | Correct | Recall | Precision | Row accuracy | Silent wrong | Flagged wrong | States | Codes | Causes |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| cibc_credit_clean | cibc_credit_card | rows | rows | — | 3 | 3 | 3 | 0 | 0 | 3 | 1.0 | 1.0 | 1.0 | 0 | 0 | Unverified=3 | — | — |
| cibc_credit_wrapped | cibc_credit_card | rows | rows | — | 3 | 3 | 3 | 0 | 0 | 2 | 1.0 | 1.0 | 0.667 | 1 | 0 | Unverified=3 | DESCRIPTION_TRUNCATED×1 | — |
| tangerine_bank_clean | tangerine_bank | rows | rows | — | 3 | 3 | 3 | 0 | 0 | 3 | 1.0 | 1.0 | 1.0 | 0 | 0 | Ready=3 | — | — |
| tangerine_bank_wrapped | tangerine_bank | rows | rows | — | 3 | 3 | 3 | 0 | 0 | 2 | 1.0 | 1.0 | 0.667 | 1 | 0 | Ready=3 | DESCRIPTION_TRUNCATED×1 | — |
| tangerine_credit_total | tangerine_credit_card | rows | rows | — | 3 | 3 | 3 | 0 | 0 | 3 | 1.0 | 1.0 | 1.0 | 0 | 0 | Unverified=3 | ORACLE_MISMATCH×1 | — |
| generic_bank_columns | generic_bank_columns | rows | abstained | UNSUPPORTED_FORMAT | 4 | 0 | 0 | 0 | 0 | 0 | null | null | null | 0 | 0 | — | UNSUPPORTED_FORMAT×1 | — |
| generic_bank_multipage | generic_bank_columns | rows | abstained | UNSUPPORTED_FORMAT | 8 | 0 | 0 | 0 | 0 | 0 | null | null | null | 0 | 0 | — | UNSUPPORTED_FORMAT×1 | — |
| generic_bank_large | generic_bank_columns | rows | abstained | UNSUPPORTED_FORMAT | 350 | 0 | 0 | 0 | 0 | 0 | null | null | null | 0 | 0 | — | UNSUPPORTED_FORMAT×1 | — |
| generic_bank_jitter | generic_bank_columns | rows | abstained | UNSUPPORTED_FORMAT | 4 | 0 | 0 | 0 | 0 | 0 | null | null | null | 0 | 0 | — | UNSUPPORTED_FORMAT×1 | — |
| european_comma_bank | european_comma_bank | rows | abstained | UNSUPPORTED_FORMAT | 4 | 0 | 0 | 0 | 0 | 0 | null | null | null | 0 | 0 | — | UNSUPPORTED_FORMAT×1 | — |
| cr_dr_bank | cr_dr_bank | rows | abstained | UNSUPPORTED_FORMAT | 3 | 0 | 0 | 0 | 0 | 0 | null | null | null | 0 | 0 | — | UNSUPPORTED_FORMAT×1 | — |
| generic_credit_card_columns | generic_credit_card_columns | rows | abstained | UNSUPPORTED_FORMAT | 3 | 0 | 0 | 0 | 0 | 0 | null | null | null | 0 | 0 | — | UNSUPPORTED_FORMAT×1 | — |
| generic_credit_card_mismatch | generic_credit_card_columns | rows | abstained | UNSUPPORTED_FORMAT | 3 | 0 | 0 | 0 | 0 | 0 | null | null | null | 0 | 0 | — | UNSUPPORTED_FORMAT×1 | — |
| generic_credit_card_cibc_payee | generic_credit_card_columns | rows | empty | — | 3 | 0 | 0 | 3 | 0 | 0 | 0.0 | null | 0.0 | 0 | 0 | — | MISSED_ROW×3 | UNMATCHED_LINES×3 |
| headerless_ambiguous | headerless | abstain | abstained | UNSUPPORTED_FORMAT | 3 | 0 | 0 | 0 | 0 | 0 | null | null | null | 0 | 0 | — | UNSUPPORTED_FORMAT×1 | — |
| scanned_empty | scanned | abstain | abstained | UNSUPPORTED_FORMAT | 0 | 0 | 0 | 0 | 0 | 0 | null | null | null | 0 | 0 | — | UNSUPPORTED_FORMAT×1 | — |

### model

| Document | Layout | Expected | Outcome | Failure | Label rows | Extracted | Paired | Missed | Extra | Correct | Recall | Precision | Row accuracy | Silent wrong | Flagged wrong | States | Codes | Causes |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| cibc_credit_clean | cibc_credit_card | rows | rows | — | 3 | 3 | 3 | 0 | 0 | 3 | 1.0 | 1.0 | 1.0 | 0 | 0 | Unverified=3 | — | — |
| cibc_credit_wrapped | cibc_credit_card | rows | rows | — | 3 | 3 | 3 | 0 | 0 | 3 | 1.0 | 1.0 | 1.0 | 0 | 0 | Unverified=3 | — | — |
| tangerine_bank_clean | tangerine_bank | rows | rows | — | 3 | 3 | 3 | 0 | 0 | 3 | 1.0 | 1.0 | 1.0 | 0 | 0 | Ready=3 | — | — |
| tangerine_bank_wrapped | tangerine_bank | rows | rows | — | 3 | 3 | 3 | 0 | 0 | 3 | 1.0 | 1.0 | 1.0 | 0 | 0 | Ready=3 | — | — |
| tangerine_credit_total | tangerine_credit_card | rows | rows | — | 3 | 3 | 3 | 0 | 0 | 3 | 1.0 | 1.0 | 1.0 | 0 | 0 | Unverified=3 | — | — |
| generic_bank_columns | generic_bank_columns | rows | rows | — | 4 | 4 | 4 | 0 | 0 | 4 | 1.0 | 1.0 | 1.0 | 0 | 0 | Ready=4 | — | — |
| generic_bank_multipage | generic_bank_columns | rows | rows | — | 8 | 8 | 8 | 0 | 0 | 8 | 1.0 | 1.0 | 1.0 | 0 | 0 | Ready=8 | — | — |
| generic_bank_large | generic_bank_columns | rows | rows | — | 350 | 350 | 350 | 0 | 0 | 350 | 1.0 | 1.0 | 1.0 | 0 | 0 | Ready=350 | — | — |
| generic_bank_jitter | generic_bank_columns | rows | rows | — | 4 | 4 | 4 | 0 | 0 | 4 | 1.0 | 1.0 | 1.0 | 0 | 0 | Ready=4 | — | — |
| european_comma_bank | european_comma_bank | rows | rows | — | 4 | 4 | 4 | 0 | 0 | 4 | 1.0 | 1.0 | 1.0 | 0 | 0 | Ready=4 | — | — |
| cr_dr_bank | cr_dr_bank | rows | rows | — | 3 | 3 | 3 | 0 | 0 | 3 | 1.0 | 1.0 | 1.0 | 0 | 0 | Unverified=3 | — | — |
| generic_credit_card_columns | generic_credit_card_columns | rows | rows | — | 3 | 3 | 3 | 0 | 0 | 3 | 1.0 | 1.0 | 1.0 | 0 | 0 | Unverified=3 | — | — |
| generic_credit_card_mismatch | generic_credit_card_columns | rows | rows | — | 3 | 3 | 3 | 0 | 0 | 3 | 1.0 | 1.0 | 1.0 | 0 | 0 | Cannot post=3 | — | — |
| generic_credit_card_cibc_payee | generic_credit_card_columns | rows | rows | — | 3 | 3 | 3 | 0 | 0 | 3 | 1.0 | 1.0 | 1.0 | 0 | 0 | Unverified=3 | — | — |
| headerless_ambiguous | headerless | abstain | rows | — | 3 | 3 | 3 | 0 | 0 | 1 | 1.0 | 1.0 | 0.333 | 2 | 0 | Unverified=3 | AMOUNT_SIGN×2, DIRECTION_MISMATCH×2 | — |
| scanned_empty | scanned | abstain | abstained | NO_TEXT_LAYER | 0 | 0 | 0 | 0 | 0 | 0 | null | null | null | 0 | 0 | — | NO_TEXT_LAYER×1 | — |

### positional

| Document | Layout | Expected | Outcome | Failure | Label rows | Extracted | Paired | Missed | Extra | Correct | Recall | Precision | Row accuracy | Silent wrong | Flagged wrong | States | Codes | Causes |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| cibc_credit_clean | cibc_credit_card | rows | rows | — | 3 | 3 | 3 | 0 | 0 | 3 | 1.0 | 1.0 | 1.0 | 0 | 0 | Unverified=3 | — | — |
| cibc_credit_wrapped | cibc_credit_card | rows | rows | — | 3 | 3 | 3 | 0 | 0 | 3 | 1.0 | 1.0 | 1.0 | 0 | 0 | Unverified=3 | — | — |
| tangerine_bank_clean | tangerine_bank | rows | rows | — | 3 | 3 | 3 | 0 | 0 | 3 | 1.0 | 1.0 | 1.0 | 0 | 0 | Ready=3 | — | — |
| tangerine_bank_wrapped | tangerine_bank | rows | rows | — | 3 | 3 | 3 | 0 | 0 | 3 | 1.0 | 1.0 | 1.0 | 0 | 0 | Ready=3 | — | — |
| tangerine_credit_total | tangerine_credit_card | rows | rows | — | 3 | 3 | 3 | 0 | 0 | 3 | 1.0 | 1.0 | 1.0 | 0 | 0 | Unverified=3 | — | — |
| generic_bank_columns | generic_bank_columns | rows | rows | — | 4 | 4 | 4 | 0 | 0 | 4 | 1.0 | 1.0 | 1.0 | 0 | 0 | Ready=4 | — | — |
| generic_bank_multipage | generic_bank_columns | rows | rows | — | 8 | 8 | 8 | 0 | 0 | 8 | 1.0 | 1.0 | 1.0 | 0 | 0 | Ready=8 | — | — |
| generic_bank_large | generic_bank_columns | rows | rows | — | 350 | 350 | 350 | 0 | 0 | 350 | 1.0 | 1.0 | 1.0 | 0 | 0 | Ready=350 | — | — |
| generic_bank_jitter | generic_bank_columns | rows | rows | — | 4 | 4 | 4 | 0 | 0 | 4 | 1.0 | 1.0 | 1.0 | 0 | 0 | Ready=4 | — | — |
| european_comma_bank | european_comma_bank | rows | rows | — | 4 | 4 | 4 | 0 | 0 | 4 | 1.0 | 1.0 | 1.0 | 0 | 0 | Ready=4 | — | — |
| cr_dr_bank | cr_dr_bank | rows | rows | — | 3 | 3 | 3 | 0 | 0 | 3 | 1.0 | 1.0 | 1.0 | 0 | 0 | Unverified=3 | — | — |
| generic_credit_card_columns | generic_credit_card_columns | rows | rows | — | 3 | 3 | 3 | 0 | 0 | 3 | 1.0 | 1.0 | 1.0 | 0 | 0 | Unverified=3 | — | — |
| generic_credit_card_mismatch | generic_credit_card_columns | rows | rows | — | 3 | 3 | 3 | 0 | 0 | 3 | 1.0 | 1.0 | 1.0 | 0 | 0 | Cannot post=3 | — | — |
| generic_credit_card_cibc_payee | generic_credit_card_columns | rows | rows | — | 3 | 3 | 3 | 0 | 0 | 3 | 1.0 | 1.0 | 1.0 | 0 | 0 | Unverified=3 | — | — |
| headerless_ambiguous | headerless | abstain | abstained | LAYOUT_UNRESOLVED | 3 | 0 | 0 | 0 | 0 | 0 | null | null | null | 0 | 0 | — | LAYOUT_UNRESOLVED×1 | — |
| scanned_empty | scanned | abstain | abstained | NO_TEXT_LAYER | 0 | 0 | 0 | 0 | 0 | 0 | null | null | null | 0 | 0 | — | NO_TEXT_LAYER×1 | — |

### template

| Document | Layout | Expected | Outcome | Failure | Label rows | Extracted | Paired | Missed | Extra | Correct | Recall | Precision | Row accuracy | Silent wrong | Flagged wrong | States | Codes | Causes |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| cibc_credit_clean | cibc_credit_card | rows | rows | — | 3 | 3 | 3 | 0 | 0 | 3 | 1.0 | 1.0 | 1.0 | 0 | 0 | Unverified=3 | — | — |
| cibc_credit_wrapped | cibc_credit_card | rows | rows | — | 3 | 3 | 3 | 0 | 0 | 3 | 1.0 | 1.0 | 1.0 | 0 | 0 | Unverified=3 | — | — |
| tangerine_bank_clean | tangerine_bank | rows | rows | — | 3 | 3 | 3 | 0 | 0 | 3 | 1.0 | 1.0 | 1.0 | 0 | 0 | Ready=3 | — | — |
| tangerine_bank_wrapped | tangerine_bank | rows | rows | — | 3 | 3 | 3 | 0 | 0 | 3 | 1.0 | 1.0 | 1.0 | 0 | 0 | Ready=3 | — | — |
| tangerine_credit_total | tangerine_credit_card | rows | rows | — | 3 | 3 | 3 | 0 | 0 | 3 | 1.0 | 1.0 | 1.0 | 0 | 0 | Unverified=3 | — | — |
| generic_bank_columns | generic_bank_columns | rows | rows | — | 4 | 4 | 4 | 0 | 0 | 4 | 1.0 | 1.0 | 1.0 | 0 | 0 | Ready=4 | — | — |
| generic_bank_multipage | generic_bank_columns | rows | rows | — | 8 | 8 | 8 | 0 | 0 | 8 | 1.0 | 1.0 | 1.0 | 0 | 0 | Ready=8 | — | — |
| generic_bank_large | generic_bank_columns | rows | rows | — | 350 | 350 | 350 | 0 | 0 | 350 | 1.0 | 1.0 | 1.0 | 0 | 0 | Ready=350 | — | — |
| generic_bank_jitter | generic_bank_columns | rows | rows | — | 4 | 4 | 4 | 0 | 0 | 4 | 1.0 | 1.0 | 1.0 | 0 | 0 | Ready=4 | — | — |
| european_comma_bank | european_comma_bank | rows | rows | — | 4 | 4 | 4 | 0 | 0 | 4 | 1.0 | 1.0 | 1.0 | 0 | 0 | Ready=4 | — | — |
| cr_dr_bank | cr_dr_bank | rows | rows | — | 3 | 3 | 3 | 0 | 0 | 3 | 1.0 | 1.0 | 1.0 | 0 | 0 | Unverified=3 | — | — |
| generic_credit_card_columns | generic_credit_card_columns | rows | rows | — | 3 | 3 | 3 | 0 | 0 | 3 | 1.0 | 1.0 | 1.0 | 0 | 0 | Unverified=3 | — | — |
| generic_credit_card_mismatch | generic_credit_card_columns | rows | rows | — | 3 | 3 | 3 | 0 | 0 | 3 | 1.0 | 1.0 | 1.0 | 0 | 0 | Cannot post=3 | — | — |
| generic_credit_card_cibc_payee | generic_credit_card_columns | rows | rows | — | 3 | 3 | 3 | 0 | 0 | 3 | 1.0 | 1.0 | 1.0 | 0 | 0 | Unverified=3 | — | — |
| headerless_ambiguous | headerless | abstain | abstained | LAYOUT_UNRESOLVED | 3 | 0 | 0 | 0 | 0 | 0 | null | null | null | 0 | 0 | — | LAYOUT_UNRESOLVED×1 | — |
| scanned_empty | scanned | abstain | abstained | NO_TEXT_LAYER | 0 | 0 | 0 | 0 | 0 | 0 | null | null | null | 0 | 0 | — | NO_TEXT_LAYER×1 | — |

## Failure counts by code

| Producer | Code | Count |
|---|---|---|
| auto | LAYOUT_UNRESOLVED | 1 |
| auto | NO_TEXT_LAYER | 1 |
| deterministic | DESCRIPTION_TRUNCATED | 2 |
| deterministic | MISSED_ROW | 3 |
| deterministic | ORACLE_MISMATCH | 1 |
| deterministic | UNSUPPORTED_FORMAT | 10 |
| model | AMOUNT_SIGN | 2 |
| model | DIRECTION_MISMATCH | 2 |
| model | NO_TEXT_LAYER | 1 |
| positional | LAYOUT_UNRESOLVED | 1 |
| positional | NO_TEXT_LAYER | 1 |
| template | LAYOUT_UNRESOLVED | 1 |
| template | NO_TEXT_LAYER | 1 |

## Missed-row causes

| Producer | Cause | Count |
|---|---|---|
| auto | — | 0 |
| deterministic | UNMATCHED_LINES | 3 |
| model | — | 0 |
| positional | — | 0 |
| template | — | 0 |

## Silent-wrong rows

### deterministic

| Document | Label index | Extracted index | Codes | State |
|---|---|---|---|---|
| cibc_credit_wrapped | 1 | 1 | DESCRIPTION_TRUNCATED | Unverified |
| tangerine_bank_wrapped | 1 | 1 | DESCRIPTION_TRUNCATED | Ready |

### model

| Document | Label index | Extracted index | Codes | State |
|---|---|---|---|---|
| headerless_ambiguous | 0 | 0 | AMOUNT_SIGN, DIRECTION_MISMATCH | Unverified |
| headerless_ambiguous | 1 | 1 | AMOUNT_SIGN, DIRECTION_MISMATCH | Unverified |

## How to read this report

- `recall`, `precision` and `paired` count pairing only: a paired row can still be wrong on a field. Unmatched label rows are missed; unmatched extracted rows are extras.
- `row_accuracy` counts paired rows correct on all five compared fields (date, amount, description, direction, contra account). Descriptions are compared at the posted, 80-character-capped text.
- A wrong row is silent when its extracted row is default-postable (`Ready` or `Unverified`, not dropped) and flagged otherwise. `silent_wrong_rate` is `silent_wrong_rows / label_rows` of attempted documents; it is a ratio, not a percentage, and can exceed 1 when default-postable extra rows outnumber label rows.
- Abstention is scored separately against the manifest's `expected_outcome`; unattempted documents have no recall denominator. `attempted` means the outcome is `rows` or `empty` (no failure code).
- The synthetic corpus is the team's own drawing of sixteen layouts: it is a regression and self-consistency gate, not evidence of real-statement accuracy. The private real-corpus hand-off (D15) is the evidence step.
