# Independent Review — Local AI Slice 3c (card `t_2cgitpao`)

- **Reviewer:** `rev-slice3` (board actor; independent of implementer `impl-slice3c` and of the lead who prepared the assets and amended the design)
- **Date:** 2026-12-27 (local time, America/Toronto)
- **Card:** `t_2cgitpao`, "Local AI Slice 3c: real-model experiment and kill-criterion decision", implementer `impl-slice3c`, reviewer `rev-slice3`, attempt 1, handoff #219
- **Review claim:** `cl_cfsw5eln`, claimed by `rev-slice3` on `POST /api/tasks/t_2cgitpao/review-claim` (the card was in `review`, claim unheld); re-claimed after the 20-minute lease expired as `cl_psyb54u2` (expires 2026-12-27T16:33:49Z).
- **Verdict: APPROVE** — c1–c6 met; the prompt fix is within the owner-authorised scope; every recorded number checked matches the attached reports; the full test gates and both official v2 challenge runs reproduced; no blocking defect. Four non-blocking observations (L1–L4, Section 8).
- **Board outcome:** approved under actor `rev-slice3` via `approve.ps1`; review handoff **#220** (`verdict: approved`, 7 test records, 11 artifacts); card `t_2cgitpao` is `done` at rev 17 and the claim is released. Evidence string 1,718 chars; summary 847 chars; `APPROVE_EXIT=0` (`review/approve.log`).

All reviewer artifacts are under `_gate_tmp/slice3c/review/`; no product, test, doc, config, weight or `_gate_tmp/slice3c/` evidence file was modified by this review, and no commit was made. The only writes outside the review dir were the board review-claim and, at the end, the board approval record.

---

## 1. Scope and tree integrity

There is no usable git (`.git` contains only `hooks`, no object database/HEAD), so scope was checked independently against **my own end-of-3b-review tree fingerprint**: `_gate_tmp/slice3b/review/tree_fingerprint_after.txt` (493 non-scratch files, taken 2026-12-26 after the approved 3b slice, before any 3c work). I reproduced the same fingerprint logic in `compare_3b_baseline.py` on the current tree and wrote `scope_vs_3b_review.txt`:

```
baseline files: 493 current files: 493
CHANGED vs 3b-review baseline (8):
   Changelog.md
   docs/designs/local_model_extraction.md
   docs/local_model.md
   docs/statement_corpus.md
   model_extract.py
   test/test_model_extract.py
   test/test_statement_challenge.py
   test/test_statement_eval.py
ADDED (0):  REMOVED (0):
```

That is exactly the declared 8-file set: the four product/test files, the two decision-record docs, `Changelog.md`, and the lead-owned design. No other product, test, config or dependency file changed; nothing was added (so no new dependency); nothing removed. The `.gguf` weights and configs live outside the repo.

Current hashes (SHA-256) and sizes of the 8 changed files at review time:

| File | Bytes | SHA-256 |
|---|---|---|
| `model_extract.py` | 38,384 | `5af26002445ff706c802f8be40ba7568d4fd6bbf183290191402ffc834f04a4a` |
| `test/test_model_extract.py` | 75,123 | `134eda79cf9ebdc40a1262efbc51b61a33eec846332db74dbe91c4825dfa8a74` |
| `test/test_statement_eval.py` | 128,048 | `3722258ffd04229b3205fc8f95f1474dfb6c57083ecdcf7cb712c76a678ec798` |
| `test/test_statement_challenge.py` | 65,048 | `fd299620ef1b4a9221a4df7cd30ee88e674589ee4bab80f68c99211953617eb2` |
| `docs/local_model.md` | 49,430 | `cad5fdd7611a9532b555a3687acd6b9c4cc0ec17e315589694de654f5d876af8` |
| `docs/statement_corpus.md` | 32,568 | `b67b6256f13c204466ec995bd5f675d92c9deb13288216ca41413b2c71c0bb9e` |
| `Changelog.md` | 106,602 | `95f4de2e1f196f9a49ccb139f685c84857ae97850d17c2b6e289a61384d32a89` |
| `docs/designs/local_model_extraction.md` | 180,127 | `7954596dd63491a9f7b880d79671ee745162d6f97c683f7c9372e764abbe2ee6` |

The design hash equals the lead-declared `7954596dd63491a9f7b880d79671ee745162d6f97c683f7c9372e764abbe2ee6`; 2,337 lines, clean UTF-8, no BOM, LF. The implementer's `scope_check.txt` (444 baseline files, same 8 changed, root 217 entries before/after, no large model files) agrees with my independent check.

**Encoding:** all 8 changed files decode as strict UTF-8 with no BOM and no mojibake markers (`\u00c3`, `\u00c2`, `\u00e2\u20ac`, U+FFFD); the three edited docs/Changelog and the design are LF (the CRLF in `test/test_model_extract.py`/`Changelog.md` is pre-existing style, not introduced by decoding damage). `model_extract.py`, both test files, and `docs/designs/local_model_extraction.md` show no old "Not yet run in Slice 3a" text; `docs_encoding_check.log` agrees.

**No weights / large additions:** scanning the repo excluding `.venv` and `_gate_tmp` finds no `.gguf/.ggml/.safetensors/.bin/.pt/.pth/.onnx` files; the only >5 MB files are pre-existing toolchain/build artifacts (`rust_crypto/target/...`, `cloc` exe, `docs/index.json`), and the baseline comparison shows nothing added.

**Mtimes / no post-test code changes:** code and test mtimes are 2026-12-27 10:25:26–10:25:40 local (`model_extract.py` 10:25:26; tests 10:25:28–10:25:40). All test runs started after that (10:25:45–10:47:18 implementer; my runs 10:53:47 onward). The docs were written at 10:50:09–10:50:31 local, after the gates and challenge runs (10:47:18–10:48:28), i.e. documentation-only edits after the runs. My pre/post tree snapshot (`tree_before.tsv` / `tree_after.tsv`) confirms no product/test/doc file changed during my review runs; only caches/bytecode were touched. `pytest` cache writes are permission-denied warnings on this machine (same as the implementer's logs).

---

## 2. Prompt worked-example fix (owner-authorised scope)

**Shipped code (`model_extract.py`):**
- Line 75: `PROMPT_VERSION = "2"`.
- `SYSTEM_PROMPT` lines 156–165: worked example reply is `{"date_order": "dmy", "rows": [{"line": "a", "kind": "row", "roles": "DSSAB"}, {"line": "b", "kind": "total", "roles": "IA"}]}` — 5 letters for the 5-word `a: day COFFEE SHOP amount running`, 2 letters for the 2-word `b: total amount`; no spaces; no digits.
- Followed by the clarification: `Line a has five words, so its role string has five letters (D + S + S + A + B = DSSAB); line b has two words, so its role string has two letters (I + A = IA). A role string never contains spaces.`

**Exact diff vs the v1 prompt.** The pre-edit v1 prompt is preserved in `_gate_tmp/slice3c/diag/prompt_system.txt` (mtime 10:15:26, before the 10:25:26 edit). `diff_prompt.py` compares it with the current `model_extract.SYSTEM_PROMPT`; the only differences are the reply line and the appended clarification:

```diff
@@ -17,2 +17,3 @@
 reply:
-{"date_order": "dmy", "rows": [{"line": "a", "kind": "row", "roles": "D S S A B"}, {"line": "b", "kind": "total", "roles": "I A"}]}
+{"date_order": "dmy", "rows": [{"line": "a", "kind": "row", "roles": "DSSAB"}, {"line": "b", "kind": "total", "roles": "IA"}]}
+Line a has five words, so its role string has five letters (D + S + S + A + B = DSSAB); line b has two words, so its role string has two letters (I + A = IA). A role string never contains spaces.
```

Everything else in `SYSTEM_PROMPT` is byte-identical to the captured v1 text. `SYSTEM_PROMPT` and `CORRECTION_HINT` are digit-free; the spaced role strings `D S S A B` / `I A` are gone from the live prompt. The rule sentence ("give a role string with exactly one letter per word of that line"), the contract, `CORRECTION_HINT`, the validator and the kill criterion are not changed by this diff.

**Tests changed (version string only) plus one new test:**
- `test/test_model_extract.py:307` `assert PROMPT_VERSION == "2"` (inside `test_system_prompt_is_digit_free_and_states_the_contract`);
- `test/test_model_extract.py:1102` `assert diagnostics["prompt_version"] == PROMPT_VERSION == "2"`;
- `test/test_model_extract.py:1595` the subprocess import-order probe asserts `model_extract.PROMPT_VERSION == '2'`;
- `test/test_statement_eval.py:2673` pinned `"prompt_version": "2"` in the not-evaluated model block (the only `prompt_version` occurrence in that file);
- `test/test_statement_challenge.py:665` and `:1280` pinned `"prompt_version": "2"` (the only two occurrences in that file).
I read the surrounding ~20 lines of each: the edits are exactly the version-string updates the bump requires; nothing else in those contexts was altered.

**New regression test** `test/test_model_extract.py:309–357`, `TestPromptAndIds.test_system_prompt_worked_example_obeys_the_one_letter_per_word_rule`:
- asserts the two example lines are present and that the reply after `Worked example.` is a JSON object with no digit;
- asserts `"A role string never contains spaces." in SYSTEM_PROMPT`;
- extracts the exact worked-example reply from `SYSTEM_PROMPT` and feeds it to `parse_reply` against same-word-count lines with money-shaped words (`day COFFEE SHOP 20.00 980.00`, `total 980.00`): expects `hint == "dmy"`, `skipped == []`, entries `("a","row","DSSAB")`, `("b","total","IA")`, role lengths `[5, 2]`, no spaces;
- against the literal placeholder words, expects both entries skipped only for `money-shaped`, never a `length` reason.
This is a real regression test of the actual risk (role-length mismatch), not a cosmetic string check. It passes on v2.

**Red-on-v1 evidence:** `_gate_tmp/slice3c/test_worked_example_red_v1.log` shows the same test collecting and failing (`FAILED ... test_system_prompt_worked_example_obeys_the_one_letter_per_word_rule`, `1 failed`), with the assertion message embedding the old prompt text `"roles": "D S S A B" ... "roles": "I A"`. That supports "red on v1, green on v2". It fails at the missing-sentence assertion (`test_model_extract.py:328`) before reaching the parse assertions. I did not re-run a revert-and-retest myself (I must not modify product code); see Section 9.

**Note L2 (non-blocking scope observation).** The owner authorised "one clarifying sentence that a role string has no spaces and exactly one letter per word" (comment #120); the lead's brief describes the fix as the corrected example plus one clarifying sentence `"A role string never contains spaces."`. The shipped clarification is a **two-sentence block**: the letter-count explanation (`Line a has five words, ... (I + A = IA).`) followed by the quoted sentence. It sits inside the worked-example block, restates only the existing one-letter-per-word/no-spaces rule, is quoted faithfully in the docs, and the implementer's `prompt_v2_check.log` expected exactly this block. I treat it as within the worked-example fix rather than further prompt tuning, but the lead/owner should be aware the appended text is two sentences, not one.

---

## 3. Independent test runs (final tree)

Method: `run_review_tests.ps1` under `_gate_tmp/slice3c/review/`, sandbox workaround as 3a/3b (`TMP=TEMP=_gate_tmp/s1tmp`, `PYTHONPATH=_gate_tmp/compat`, `QT_QPA_PLATFORM=offscreen`, `QT_API=pyside6`), interpreter `C:\Users\Jeremy\Project\.venv\Scripts\python.exe`. No product/test/doc file changed during these runs.

| Run | Implementer record | Reviewer result | Exit | Reviewer log |
|---|---|---|---|---|
| `pytest test/test_model_extract.py -q` | 83 passed, 1 warning, 2.30s, exit 0 | **83 passed, 1 warning in 3.02s** | 0 | `review/test_model_extract.log` |
| new test alone (`test/test_model_extract.py::TestPromptAndIds::test_system_prompt_worked_example_obeys_the_one_letter_per_word_rule`) | (included above) | **1 passed, 1 warning in 0.08s** | 0 | `review/new_regression_test.log` |
| model focused, 10 files (`test_model_extract.py`, `test_model_runtime.py`, `test_statement_challenge.py`, `test_auto_row_source.py`, `test_statement_eval.py`, `test_statement_corpus.py`, `test_row_source.py`, `test_worksheet.py`, `test_import_worksheet_dialog.py`, `test_import_manager_pdf_worksheet.py`) | 658 passed, 45 warnings, 323.16s, exit 0 | **658 passed, 45 warnings in 313.38s (0:05:13)** | 0 | `review/focused_model.log` |
| gate 1: `pytest test -q --ignore=test/ui` | 2174 passed, 35 skipped, 381 warnings, 4 subtests passed, 549.78s, exit 0 | **2174 passed, 35 skipped, 381 warnings, 4 subtests passed in 527.14s (0:08:47)** | 0 | `review/gate1.log` |
| gate 2: `pytest test/ui -q` | 569 passed, 3 warnings, 382.49s, exit 0 | **569 passed, 3 warnings in 377.00s (0:06:16)** | 0 | `review/gate2.log` |

Counts match the implementer's records exactly; wall times differ only by normal run-to-run variance. (A first attempt to run the new test alone used a class-less node id and exited 4 with no test collected — reviewer invocation error; the class-qualified node id passed as shown.) The implementer's `status.txt` and my `status.txt`/`rerun_status.txt` record start/end times and exit codes.

---

## 4. Recorded numbers vs the attached reports

Source of truth: `_gate_tmp/slice3c/challenge_4b_v2_report.json` (42,168 bytes) and `challenge_9b_v2_report.json` (35,306 bytes), dumped by `dump_reports.py`/`dump_outcomes.py` to `dump_4b_v2.txt`, `dump_9b_v2.txt`, `outcomes_v2.txt`. Both reports: `corpus.id = cognifinance_statements_challenge_v1`, digest `789d633ac00866b1f8e3141d42bbdc271b30dce50a8e3072c7559bd9f954b9b4`, 6 documents (5 expected rows, 1 expected abstain); `bar.pass = null`, `producers = {}`, reason `"the challenge corpus is the model decision set"`, thresholds the unchanged 16-document set. `schema_version` etc. unchanged.

### 4.1 Model block — every recorded field matches

| Field | 4B v2 report | 9B v2 report | Recorded in docs/card |
|---|---|---|---|
| `model.id` | `qwen3.5-4b-q4_k_m` | `qwen3.5-9b-q4_k_m` | ✓ both docs, card |
| `model.manifest_sha256` | `00fe7986ff5f6b463e62455821146049db6f9313603938a70800d1fb69ef11a4` | `03b74727a860a56338e042c4420bb3f04b2fec5734175f4cb9fa853daf52b7e8` | ✓ |
| `prompt_version` | `"2"` | `"2"` | ✓ |
| `evaluated` / `decisive` / `reason` | `true` / `false` / `null` | `true` / `false` / `null` | ✓ |
| `census` | checked 6 / ok 6 / mismatched 0 | checked 6 / ok 6 / mismatched 0 | ✓ |
| `status` / `pass` | `"fail"` / `false` | `"fail"` / `false` | ✓ |
| `latency.median_chat_s` / `max_chat_s` / `budget_s` | 1.5529 / 2.194 / 120 | `null` / `null` / 120 | ✓ |
| `latency.cold_start_s` | 8.5264 | 9.542 | ✓ |
| `memory.peak_total_mb` | 7168.7 | 9135.3 | ✓ (9B is v2 9135.3, not v1 9136.6) |
| `memory.peak_commit_mb` + `peak_working_set_mb` | 5827.0 + 1341.8 | 7945.7 + 1189.6 | ✓ |
| `memory.memory_kills` | 0 | 2 | ✓ |
| `memory.ceiling_mb` / `interval_s` / `gpu_vram` | 8192 / 0.2 / `"not measured"` | 8192 / 0.2 / `"not measured"` | ✓ |
| `value` | expected_rows_docs 5; expected_rows_docs_resolved 3; auto_abstained_expected_rows_docs 5; model_resolved_docs 3; partial_geometry_docs 0 | 5; 0; 5; 0; 0 | ✓ |
| `reported` | silent_wrong_docs 1; recall 0.529; precision 1.0; balance_mismatches 0 | silent_wrong_docs 0; recall `null`; precision `null`; balance_mismatches 0 | ✓ |

### 4.2 The 13 checks

Order, values, thresholds and pass/fail are exactly as recorded in both docs (and the card summary):

| # | Check | 4B value → pass | 9B value → pass |
|---|---|---|---|
| 1 | `silent_wrong_rows` (==0) | 4 → FAIL | 0 → pass |
| 2 | `row_accuracy` (>=0.95) | 0.294 → FAIL | `null` → FAIL |
| 3 | `abstention_unexpected` (==0) | 2 → FAIL | 5 → FAIL |
| 4 | `abstention_ok` (==1) | 1 → pass | 1 → pass |
| 5 | `failed_expected_abstain` (==0) | 0 → pass | 1 → FAIL |
| 6 | `shortfall` (budget 0; balance_chain 0) | total 17, balance_chain 5 → FAIL | total 26, balance_chain 6 → FAIL |
| 7 | `cannot_post` (==0) | 0 → pass | 0 → pass |
| 8 | `balance_mismatches` (==0) | 0 → pass | 0 → pass |
| 9 | `forbidden_codes` | `["ORACLE_MISMATCH"]` → FAIL | `[]` → pass |
| 10 | `max_chat_s` (<=120) | 2.194 → pass | `null` → pass (vacuous: `max_chat_s is None or max_chat_s <= budget_s`, `statement_eval.py:1345-1347`; no request completed) |
| 11 | `cold_start_s` (<=90) | 8.5264 → pass | 9.542 → pass (hash + killed load; never ready) |
| 12 | `memory` (kills 0, peak <= 8192) | peak 7168.7, kills 0 → pass | peak 9135.3, kills 2 → FAIL |
| 13 | `value` (5/5 resolved) | 3 → FAIL | 0 → FAIL |

Totals **7/13 passed, 6 failed** for each model. I independently counted the `pass` fields in both reports (7 true, 6 false each). The docs' shortfall narrative is also arithmetically right against the code rule (`statement_eval.py:1301-1325`: total = Σ max(0, label_rows − extracted_rows) over expected-rows docs = 4B: 1+5+5+4+2 = 17; balance-chain max = max(bank 1, odd_headers 5) = 5; 9B all 26 rows unextracted, balance-chain 6). The two card documents contribute 5+4 = 9 of the 4B total 17.

### 4.3 Per-document outcomes (v2)

`model` and `model_only` are identical to each other in every field within each model run, as the docs state; `auto` is all six `LAYOUT_UNRESOLVED`, 0 extracted, `abstention_ok` 1 / `abstention_unexpected` 5, for both reports. `dump_outcomes.py` output (`outcomes_v2.txt`) matches both tables and both narrative bullets in `docs/local_model.md:614-684` and the compact row in `docs/statement_corpus.md:444`:

**4B `model`/`model_only`** (summary: 3/6 docs resolved; 17 labels, 9 extracted/paired, 5 correct; recall 0.529, precision 1.0, row accuracy 0.294; 4 silent-wrong rows on 1 doc; 0 flagged; Ready 0 / Unverified 9 / Cannot post 0; failure codes `AMOUNT_SIGN` 4, `DIRECTION_MISMATCH` 4, `MISSED_ROW` 8, `MODEL_UNRESOLVED` 3, `ORACLE_MISMATCH` 2; cause `UNMATCHED_LINES` 8):
- `challenge_headerless_bank`: rows; 5/6 extracted; 1 correct; Unverified=5; `AMOUNT_SIGN`x4, `DIRECTION_MISMATCH`x4, `MISSED_ROW`x1, `ORACLE_MISMATCH`x1; `UNMATCHED_LINES`x1; `lines_skipped` 3; oracle `balance_chain`→`none`; silent_wrong 4; row_acc 0.167. ✓
- `challenge_headerless_card`: abstained `MODEL_UNRESOLVED`; 0/5; none; `MODEL_UNRESOLVED`x1; `lines_skipped` 0. ✓
- `challenge_odd_headers`: rows; **1/6**; 1 correct; Unverified=1; `MISSED_ROW`x5, `ORACLE_MISMATCH`x1; `UNMATCHED_LINES`x5; `lines_skipped` 7; oracle `balance_chain`→`none`. ✓
- `challenge_wrapped_card`: abstained `MODEL_UNRESOLVED`; 0/4; `MODEL_UNRESOLVED`x1; `lines_skipped` 0. ✓
- `challenge_cr_dr_bank`: rows; 3/5; 3 correct; Unverified=3; `MISSED_ROW`x2; `UNMATCHED_LINES`x2; `lines_skipped` 2; oracle `none`→`none`. ✓
- `challenge_expected_abstain`: expected abstain; abstained `MODEL_UNRESOLVED`; 0/0; `MODEL_UNRESOLVED`x1; `lines_skipped` 0. ✓

**9B `model`/`model_only`** (summary: attempted 0, abstained 6, labels 0, extracted 0; failure counts `MODEL_MEMORY` 2, `MODEL_UNAVAILABLE` 4; all state counts 0):
- `challenge_headerless_bank`: abstained `MODEL_MEMORY`, 0/6. ✓
- `challenge_headerless_card`: abstained `MODEL_MEMORY`, 0/5. ✓
- `challenge_odd_headers`: abstained `MODEL_UNAVAILABLE`, 0/6. ✓
- `challenge_wrapped_card`: abstained `MODEL_UNAVAILABLE`, 0/4. ✓
- `challenge_cr_dr_bank`: abstained `MODEL_UNAVAILABLE`, 0/5. ✓
- `challenge_expected_abstain`: abstained `MODEL_UNAVAILABLE`, 0/0. ✓

**Log/traceback claims verified:**
- `challenge_4b_v2_run.log`: `model_extract.py:718` ("no transaction rows were resolved") appears 4 times = the two cards × `model`/`model_only`; `challenge_expected_abstain` chains through `model_extract.py:657` (`infer_sign_rule` → `positional_extract.py:509` `LAYOUT_UNRESOLVED`) and `:659` (`raise ModelFailure(...)`), twice per producer; no `MODEL_OUTPUT`, `MODEL_TIMEOUT`, or `MODEL_MEMORY` failure occurs (the only `MODEL_MEMORY` string matches are `model_memory=dict(memory)` source lines in tracebacks); the model producers' failure counts are `AMOUNT_SIGN=4, DIRECTION_MISMATCH=4, MISSED_ROW=8, MODEL_UNRESOLVED=3, ORACLE_MISMATCH=2`. ✓
- `challenge_9b_v2_run.log`: first two documents per producer fail `MODEL_MEMORY` at `model_runtime.py:1066` (`start`) via `row_source.py:308`; the remaining four fail `MODEL_UNAVAILABLE` at `row_source.py:279`; `model` and `model_only` both report `MODEL_MEMORY=2, MODEL_UNAVAILABLE=4`; no request succeeded. ✓
- `cold_start_s` is computed as `hash_s + startup_s` (`statement_eval.py:1202-1205`), so the 9.542 s 9B figure is hash plus the killed load attempt; `max_chat_s` is `null`; the `max_chat_s` check passes only via the `None` allowance. This is faithfully recorded. ✓
- **Anomalies:** (a) 9B v2 peak is **9135.3 MB**, not v1's 9136.6 — docs record both separately and correctly; (b) official 4B v2 `odd_headers` is **1/6**, not the 5/6 seen in the lead's diagnostic — docs record 1/6; (c) 4B `forbidden_codes` **is** `["ORACLE_MISMATCH"]` (FAIL) and the docs do not omit it; (d) 9B `max_chat_s` vacuous pass is called out in both docs. ✓

### 4.4 v1 historical reports (untouched, correctly labelled)

`challenge_4b_report.json/.md/.log` and `challenge_9b_report.json/.md/.log` all have mtimes 10:12:08–10:13:02 local, before the 10:25:26 prompt edit and before the v2 runs; size/bytes unchanged from the implementer's inventory; both reports carry `prompt_version: "1"`. v1 4B: `model`/`model_only` each 6 × `MODEL_UNRESOLVED`, attempted 0, 0 extracted; 9/13 checks passed (I counted: the four failing checks are `row_accuracy`, `abstention_unexpected`, `shortfall`, `value`); peak 7169.9 MB; status fail. v1 9B: `peak_total_mb` 9136.6 = 7945.7 + 1190.9, kills 2, `cold_start_s` 8.9223, `MODEL_MEMORY` 2 / `MODEL_UNAVAILABLE` 4, never chatted. Both docs label v1 `"v1 — prompt worked-example defect, instrument invalid"` / historical evidence only, and do not present v1 as a model verdict. ✓

### 4.5 9B memory evidence, compliant variants, diagnostic-only run

- Recorded v2: 9135.3 = 7945.7 + 1189.6, kills 2, memory fail, never ready — from the v2 report and log. ✓
- Recorded v1: 9136.6 = 7945.7 + 1190.9, kills 2 — from the v1 report. ✓
- Compliant diagnostic variants (`_gate_tmp/slice3c/diag/variants/report_*.json`; configs/manifests under `C:\Users\Jeremy\AI\local_model\variants\`, read-only): I read each report and each variant manifest/config. All four use the same weights id/sha `03b74727…`/size and revision `3885219b…`, Apache-2.0, `commercial_ok: true`; manifests declare their own `context_tokens` 24576 (24k configs) or 32768 (32k configs), both ≥ 24,096; configs keep `memory_ceiling_mb: 8192` and the `-c` value matches the manifest; all reports are `prompt_version: "1"`, `status: "fail"`, `pass: false`, `decisive: false`, memory check fail with `memory_kills` 2 and `MODEL_MEMORY` 2 / `MODEL_UNAVAILABLE` 4:

  | Variant | report `peak_total_mb` | commit + WS | kills | cold_start_s | docs |
  |---|---|---|---|---|---|
  | mmap / 32768 (`report_mmap_c32k.json`) | 8319.1 | 5499.2 + 2820.8 | 2 | 9.2949 | ✓ 8319.1, 127.1 over, 2, 9.2949 |
  | mmap / 32768 + KV q8_0 (`report_mmap_c32k_kvq8.json`) | 8529.7 | 5499.4 + 3030.3 | 2 | 7.3798 | ✓ |
  | mmap / 24576 (`report_mmap_c24k.json`) | 8662.6 | 5499.8 + 3163.2 | 2 | 9.128 | ✓ |
  | `--load-mode none` / 24576 (`report_none_c24k.json`) | 8840.8 | 7666.4 + 1174.5 | 2 | 7.4371 | ✓ |

  The docs correctly say the variants were run with prompt `"1"` and are **not recorded results**; the best is still 127.1 MB over the 8192 MB ceiling. (The per-component peaks are sampled separately and can differ from `peak_total_mb` by rounding/sampling, e.g. 5499.2+2820.8=8320.0 vs 8319.1; the docs reproduce the report values as-is.)
- Diagnostic-only 12288 MB run: `local_ai_9b_diag.json` (outside repo) sets `memory_ceiling_mb: 12288`, same weights/argv as `local_ai_9b.json`; `_gate_tmp/slice3c/diag/v2_9b_diag.log` shows the 9B loaded and chatted with the corrected example and gives: `cr_dr_bank` 3 rows, `headerless_bank` 5 rows with `hint=mdy` (the bank is dmy), `odd_headers` 5 rows, `headerless_card` 0 rows (6 `MODEL_ROW_INVALID`: role-length mismatch), `wrapped_card` 0 rows (4 role-length + 4 continuation-before-any-row), `expected_abstain` `MODEL_UNRESOLVED`. This matches `docs/local_model.md:714-725` and `docs/statement_corpus.md:459-461`; both docs mark it **diagnostic evidence only, NOT a recorded result**, and do not use it to change the verdict. ✓

**Note L1 (Low, documentation provenance nit, non-blocking).** `docs/local_model.md:716` says the diagnostic-only log was "produced by `diag_prompt_v2.py 9b`". The script loads `local_ai_{tag}.json` and names replies `reply_v2_{tag}_*`; the reply captures for this run are `reply_v2_9b_diag_*`, and `local_ai_9b.json` is the 8192 MB config (mtime 10:07:31, before the diag config), so the actual invocation tag was `9b_diag` (i.e. `diag_prompt_v2.py 9b_diag`, loading `local_ai_9b_diag.json`). The evidence and its diagnostic-only status are correctly recorded; only the argv in the parenthetical is abbreviated wrongly. Worth a one-word correction in a follow-up; it cannot mislead the verdict and is not a recorded-result figure.

**Note L3 (observation on board history, not on the docs).** Owner comment #120 attributes the 4B in-process diagnostic result `odd_headers 5/6 with the REF column in the description` to "corrected example only". The corrected-example-only run (`diag/v2_4b.log`) actually shows `odd_headers` 1 row (7 `MODEL_ROW_INVALID` skips, entry `j`); the 5-row REF-in-description result comes from `diag/v2b_4b.log`, a **different, clearer prompt variant ("v2b")** not used for the official run. The decision record does **not** repeat the 5/6 diagnostic figure: it records the official v2 `odd_headers 1/6`, and cites only the 9B diagnostic, whose log matches. No doc change needed; flagged for accuracy of the board's history.

---

## 5. Independent reruns (reviewer, final tree)

Runner: `run_review_harness.ps1`; logs/reports under `_gate_tmp/slice3c/review/`; `TMP/TEMP` inherited outside the repo; `PYTHONPATH=_gate_tmp/compat`; interpreter as above. `rerun_status.txt`: validate 11:14:45–11:14:46 exit 0; 4B 11:14:46–11:15:20 exit 0; 9B 11:15:20–11:15:48 exit 0.

- **Census pre-screen:** `python statement_eval.py --synthetic-challenge --validate-corpus` → **exit 0**; `Corpus valid: cognifinance_statements_challenge_v1 — 6 documents, digest 789d633ac00866b1f8e3141d42bbdc271b30dce50a8e3072c7559bd9f954b9b4`; one `app=N expected=M ok` line per document; `census 6/6 ok` (`review/rerun_validate_challenge.log`). Matches the implementer's `validate_challenge_v2.log`.
- **4B v2 rerun** (`--synthetic-challenge --producer auto,model,model_only --local-ai-config C:\Users\Jeremy\AI\local_model\local_ai_4b.json --md … --json _gate_tmp/slice3c/review/rerun_4b_v2_report.*`): harness **exit 0**; `evaluated=true, decisive=false, census 6/6, status=fail, pass=false, reason=null`; **7/13 checks passed** with exactly the same failing checks (`silent_wrong_rows` 4, `row_accuracy` 0.294, `abstention_unexpected` 2, `shortfall` 17/5, `forbidden_codes` `["ORACLE_MISMATCH"]`, `value` 3/5); `auto` 6× `LAYOUT_UNRESOLVED`; `model`=`model_only`: 17 labels, 9 extracted, 5 correct, 4 silent-wrong rows, states Unverified 9, failure counts `AMOUNT_SIGN` 4 / `DIRECTION_MISMATCH` 4 / `MISSED_ROW` 8 / `MODEL_UNRESOLVED` 3 / `ORACLE_MISMATCH` 2, cause `UNMATCHED_LINES` 8. `compare_reports.py` (`compare_4b_recorded_vs_rerun.txt`) shows **all deterministic model-block fields, checks, per-document outcomes and producer summaries identical** to `challenge_4b_v2_report.json`; the only differences are measured latency/memory:
  - `max_chat_s` 2.194 → **2.1987** (still pass, ≤120); `median_chat_s` 1.5529 → **1.6001**; `cold_start_s` 8.5264 → **7.3387** (still pass, ≤90);
  - `peak_total_mb` 7168.7 → **7169.2** (+0.5 MB; commit 5827.0 → 5827.8, working set 1341.8 → 1341.6); 0 kills; memory still pass.
  The deterministic selection behaviour (the v2 prompt result) reproduced exactly across a fresh process.
- **9B v2 rerun** (same command with `local_ai_9b.json`): harness **exit 0**; `evaluated=true, decisive=false, census 6/6, status=fail, pass=false, reason=null`; **7/13 checks passed** with the same pass/fail pattern; `model` and `model_only` both `attempted=0, abstained=6, failures MODEL_MEMORY 2 / MODEL_UNAVAILABLE 4`; per-document failure codes identical (bank `MODEL_MEMORY`, card `MODEL_MEMORY`, odd_headers/wrapped_card/cr_dr_bank/expected_abstain `MODEL_UNAVAILABLE`); `auto` 6× `LAYOUT_UNRESOLVED`; `median_chat_s`/`max_chat_s` `null`; `cold_start_s` 9.542 → **9.7023**; memory check **still FAIL**: `peak_total_mb` 9135.3 → **8926.4** (commit 7945.7 → 7798.3, working set 1189.6 → 1128.1), `memory_kills` still 2, still **734.4 MB over** the 8192 MB ceiling. Rerun log reproduces the same traceback sites (`model_runtime.py:1066` ×4, `row_source.py:279` ×8, `row_source.py:308` ×4 across the two producers) and "memory ceiling exceeded while loading the local model". So the decision-relevant result — 9B cannot load under the 8192 MB ceiling and never chats — **reproduces robustly**. The sampled peak differs by ~209 MB (≈2.3%), more than "a few MB": both runs are sampled peaks and the recorded official value 9135.3 MB is the one the docs cite; my rerun does not contradict it and does not change any check outcome.
- **Asset check (read-only):** `verify_assets_review.py` → `assets_check_review.log`: `load_local_model_config` OK and `verify_manifest_and_weights` OK for both; independently recomputed SHA-256 `00fe7986…` (2,740,937,888 bytes) and `03b74727…` (5,680,522,464 bytes) match manifests; `Apache-2.0`, `commercial_ok true`, `context_tokens 32768`; config/weights/manifest paths all outside the repo; no weights inside the repo. **PASS** (exit 0).

---

## 6. Acceptance criteria c1–c6

| Criterion | Result | Evidence |
|---|---|---|
| **c1** assets outside repo; load + verify pass for both Qwen3.5-4B/9B; Apache-2.0 `commercial_ok true`; `context_tokens >= 24096`; no weights in repo; on card | **Met** | Independent `verify_assets_review.py` PASS (both models, SHA/size/licence/context verified, all paths outside repo); handoff #219 and card record assets; no `.gguf`/weight files in repo; `docs/local_model.md:495-509` accurate. |
| **c2** `--validate-corpus` 6/6 ok; real corpus not available → no real run; deferred (D15) with missing composition noted (≥1 no-shipped-template statement, ≥1 scanned) | **Met** | Independent rerun exit 0, 6 docs, digest `789d633a…`, census 6/6 ok; no decisive run/report; `docs/local_model.md:568-570, 746-770` and `docs/statement_corpus.md:446, 458-473` state DEFERRED and both missing composition items. |
| **c3** 4B then 9B challenge runs (non-thinking; `--producer auto,model,model_only --local-ai-config`; reports under `_gate_tmp/slice3c/`); model block and per-document outcomes recorded for both | **Met** | Both v2 reports exist with `prompt_version: "2"`; configs pass `--chat-template-kwargs {"enable_thinking":false}` (`enable_thinking` warning in the lead's smoke server logs confirms it is passed); all model-block fields and per-doc outcomes cross-checked against reports and reproduced by my reruns (Sections 4, 5). |
| **c4** real corpus unavailable → deferred; no real run, no `decisive: true` block; record states what is needed and that model stays off | **Met** | No `decisive: true` in any `_gate_tmp/slice3c/**/*.json`; both v2 reports `decisive: false`; deferred record and required composition in both docs; model stays off. |
| **c5** decision recorded in both docs and on card: challenge feasibility FAIL, real corpus DEFERRED, 4B/9B v2 results, next step; model stays off; no app enablement; only code/test change is the authorised prompt fix + tests; no other code/tests; no commit | **Met** | `docs/local_model.md:485-796`, `docs/statement_corpus.md:408-481`, handoff #219 summary; scope vs 3b-review baseline = exactly 8 declared files; `C:\Users\Jeremy\CogniSuite\SystemState\local_ai.json` absent (app not enabled), harness configs only; no commit (no usable git); prompt diff confined to example + clarification + version bump; version pins read. |
| **c6** no weights or real statement text in repo or reports; challenge reports synthetic under `_gate_tmp/slice3c/`; no commit; every recorded number re-checkable against attached reports | **Met** | No weight files in repo; reports/logs contain no prompt/reply/statement text (0 hits for roles/date_order/COFFEE/REF/reasoning_content); v1 reports/logs mtimes predate the fix and are labelled historical; every number in Sections 4.1–4.5 matched the reports; asset review read-only. |

The implementer's handoff #219 carries 6 acceptance records (all reported met), **7 test records** and **46 artifact records**; I verified all 7 test records against the logs/reruns and all 46 artifact paths exist on disk.

---

## 7. Decision

**APPROVE.** c1–c6 are met. The decision record is complete, internally consistent, honest about what failed and why, and does not overclaim: challenge-corpus feasibility **FAIL for both models** (`decisive: false`), the decisive real-corpus criterion is **not evaluable → DEFERRED** (not a pass; no real corpus on the machine, no `decisive: true` block), the model stays **off** with no app-enablement change, the strict bar/kill criterion and thresholds are unchanged, and recommended next steps (do not enable; prompt/contract redesign for word-count alignment; memory/quantisation review; real-corpus run only after remediation and with a labelled corpus) are present. The v2 prompt fix is within the owner-authorised worked-example scope and is the only product-code change. The anomalies (9B v2 9135.3 vs v1 9136.6; 4B v2 `odd_headers` 1/6 vs the diagnostic's 5/6; 4B `ORACLE_MISMATCH`; 9B `max_chat_s` null vacuous pass and cold start = hash + killed load; diagnostic-only 12288 MB run; compliant variants) are recorded faithfully and clearly labelled. Independent test runs and both official v2 challenge reruns reproduce the recorded results; the only differences are measured latencies/memory peaks, and the 9B memory failure reproduces robustly. Findings L1–L4 are non-blocking documentation/observation nits.

---

## 8. Findings

**Blocking: none.**

Non-blocking observations:
- **L1 (Low, docs provenance nit):** `docs/local_model.md:716` — diagnostic-only 9B run command tag should be `9b_diag`, not `9b` (Section 4.5). Diagnostic-only, non-recorded evidence; evidence file and claims are correct. Suggested one-word correction in a follow-up.
- **L2 (Low, scope wording):** the appended prompt clarification is a two-sentence block (letter-count explanation + `"A role string never contains spaces."`), not the single sentence quoted in the lead's brief (Section 2). It is confined to the worked example, restates the existing rule, is quoted accurately in the docs, and was the exact text the implementer's `prompt_v2_check.log` checked. No further prompt tuning found; no other prompt/validator/contract change found.
- **L3 (Observation):** owner comment #120's "corrected example only" 4B diagnostic `odd_headers 5/6` figure is actually from the v2b prompt variant; the decision record correctly records official v2 `1/6` and does not repeat the diagnostic 5/6. No doc change needed.
- **L4 (Nit):** the row label "`memory.memory_kills`" in `docs/local_model.md:587` is `checks[memory].value.memory_kills` in the report JSON (the `model.memory` object itself has no `memory_kills` key); the recorded values 0/2 are correct and are clearly tied to the memory check. Cosmetic only.

---

## 9. What I could not verify / limitations

- **No usable git / no v1 source copy.** I could not produce a line-level diff of the non-prompt parts of `model_extract.py`, or of the full `test_statement_*.py` files, against their pre-edit versions. Evidence used instead: (i) the captured v1 `SYSTEM_PROMPT` diff is exact and confined to the worked example + clarification; (ii) my independent fingerprint against the 3b-review baseline changes only the 8 declared files, so no other code/test/doc changed; (iii) every `prompt_version` occurrence in the three test files was located and its context read; (iv) the full gates pass. The owner-authorised scope is supported; an adversarial edit hidden inside unchanged-looking regions of `model_extract.py` cannot be ruled out from hashes alone, but no evidence of one exists and the prompt is the only live change demonstrated.
- **Red-on-v1** was verified from the attached log and the captured v1 prompt, not by re-reverting product code (not permitted for the reviewer).
- **Real corpus absence** is accepted from the owner/lead and from the absence of any `decisive: true` report in `_gate_tmp/slice3c/**/*.json` (all reports are `decisive: false`; only recorded v2 reports and diagnostic/variant reports exist). I did not search the machine for private statements.
- **Runtime build string b13732** was not read directly from the binary; `llama-server.exe --help` confirms `-lm/--load-mode` and no `--no-mmap`, and the lead/owner identify the build as b13732 (CUDA 13.5). VRAM is not measured by the harness (`gpu_vram: "not measured"`).
- I did not independently re-run the 9B 12288 MB diagnostic or the four compliant variant runs; I read their reports/manifests/configs/logs (consistent). My live 9B rerun is the official 8192 MB v2 run (Section 5); its sampled peak was 8926.4 MB vs the recorded 9135.3 MB — both far over the ceiling with 2 kills, but the ~209 MB spread means peak memory is not reproducible to "a few MB".
- The 9B memory figure recorded in the docs is the official first run's sampled peak (9135.3 MB); a rerun on the same stack can read lower (8926.4 MB) while still failing. The recorded value should not be read as a deterministic constant.

---

## 10. Artifact index (`_gate_tmp/slice3c/review/`)

- `review_report.md` (this report)
- `status.txt`, `rerun_status.txt` — timestamps/exit codes of my runs; `tree_before.tsv`, `tree_after.tsv` — pre/post tree hashes
- `run_review_tests.ps1`, `run_review_harness.ps1`, `snapshot_tree.py`, `compare_3b_baseline.py`, `scope_vs_3b_review.txt`
- `test_model_extract.log`, `new_regression_test.log`, `focused_model.log`, `gate1.log`, `gate2.log`
- `diff_prompt.py`, `dump_reports.py`, `dump_4b_v2.txt`, `dump_9b_v2.txt`, `dump_outcomes.py`, `outcomes_v2.txt`, `outcomes_v1.txt`, `dump_v1.txt`
- `verify_assets_review.py`, `assets_check_review.log`
- `rerun_validate_challenge.log`, `rerun_4b_v2_report.json/.md`, `rerun_4b_v2_run.log`, `rerun_9b_v2_report.json/.md`, `rerun_9b_v2_run.log`, `rerun_status.txt`
- `compare_reports.py`, `compare_4b_recorded_vs_rerun.txt`, `compare_9b_recorded_vs_rerun.txt`, `tree_after_tests.tsv`
