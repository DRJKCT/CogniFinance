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
| positional | 397 | 397 | 397 | 0 | 0 | 397 | 1.0 | 1.0 | 1.0 | 1.0 | 1.0 | 0 | 0 | 0.0 | 0 |
| template | 397 | 397 | 397 | 0 | 0 | 397 | 1.0 | 1.0 | 1.0 | 1.0 | 1.0 | 0 | 0 | 0.0 | 0 |

| Producer | Documents | Attempted | Abstained | Expected rows | Expected abstain | Abstain OK | Abstain unexpected | Abstain missing | Census OK | Census mismatch | Census unknown | Oracle checked | Oracle mismatch |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| auto | 16 | 14 | 2 | 14 | 2 | 2 | 0 | 0 | 13 | 0 | 1 | 14 | 0 |
| deterministic | 16 | 6 | 10 | 14 | 2 | 2 | 8 | 0 | 2 | 0 | 4 | 5 | 1 |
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
- Reason: model producer not run
- Corpus: `cognifinance_statements_synthetic_v1`; model: `None`; manifest SHA-256: `None`; prompt version: `2`
- Census (independent, all documents): checked 16, ok 16, mismatched 0

### Latency

- median chat: null s; max chat: null s (budget 300.00 s); cold start: null s

### Memory

- peak_total_mb: null (peak commit null MB + working set null MB); ceiling 8192 MB; sampler interval 0.2 s; GPU VRAM: not measured

### Value

- expected-rows documents: 14; resolved by `model`: 0; auto-abstained: 0; resolved by `model` among those: 0; partial geometry documents: 0

### Reported metrics (not checks)

- silent wrong documents: 0; recall: null; precision: null; balance mismatches (all documents): 0

### Per-document outcomes (`model`, `model_only`, `auto`)

| Producer | Document | Expected | Outcome | Failure | Extracted | Correct | States |
|---|---|---|---|---|---|---|---|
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
| positional | LAYOUT_UNRESOLVED | 1 |
| positional | NO_TEXT_LAYER | 1 |
| template | LAYOUT_UNRESOLVED | 1 |
| template | NO_TEXT_LAYER | 1 |

## Missed-row causes

| Producer | Cause | Count |
|---|---|---|
| auto | — | 0 |
| deterministic | UNMATCHED_LINES | 3 |
| positional | — | 0 |
| template | — | 0 |

## Silent-wrong rows

### deterministic

| Document | Label index | Extracted index | Codes | State |
|---|---|---|---|---|
| cibc_credit_wrapped | 1 | 1 | DESCRIPTION_TRUNCATED | Unverified |
| tangerine_bank_wrapped | 1 | 1 | DESCRIPTION_TRUNCATED | Ready |

## How to read this report

- `recall`, `precision` and `paired` count pairing only: a paired row can still be wrong on a field. Unmatched label rows are missed; unmatched extracted rows are extras.
- `row_accuracy` counts paired rows correct on all five compared fields (date, amount, description, direction, contra account). Descriptions are compared at the posted, 80-character-capped text.
- A wrong row is silent when its extracted row is default-postable (`Ready` or `Unverified`, not dropped) and flagged otherwise. `silent_wrong_rate` is `silent_wrong_rows / label_rows` of attempted documents; it is a ratio, not a percentage, and can exceed 1 when default-postable extra rows outnumber label rows.
- Abstention is scored separately against the manifest's `expected_outcome`; unattempted documents have no recall denominator. `attempted` means the outcome is `rows` or `empty` (no failure code).
- The synthetic corpus is the team's own drawing of sixteen layouts: it is a regression and self-consistency gate, not evidence of real-statement accuracy. The private real-corpus hand-off (D15) is the evidence step.
