# Slice 3b — CUJ / acceptance map to tests

Card `t_q93ntajp`; implementer `impl-slice3b`; reviewer `rev-slice3`
(all new tests are in `test/test_auto_row_source.py`; the conftest isolation
fixture is in `test/conftest.py`; product wiring is `pdf_import.py`).

Run the tests with the gate environment (`TMP/TEMP=_gate_tmp/s1tmp`,
`PYTHONPATH=_gate_tmp/compat`, `QT_QPA_PLATFORM=offscreen`, `QT_API=pyside6`).
All fake weights/manifest/config live under `tmp_path` while
`config.PROJECT_ROOT` is monkeypatched to `tmp_path/<name>/fake_project`
(the same seam convention as `test_statement_challenge._fake_env`); the fake
runtime is `test/fake_model_runtime.py` launched with the venv Python.

## Thread wiring, stage messages, cancel/close (item 13; c1/c2/c5)

| Contract | Test |
|---|---|
| No config -> default thread is exactly the 2b-2 `AutoRowSource` (no model source); `build_model_row_source()` -> `None` | `test_thread_default_row_source_has_no_model_source_without_a_config` |
| With a config the default thread builds `ModelRowSource` via `build_model_row_source(cancel=..., notify=...)`; cancel reads the thread flag | `test_thread_default_row_source_builds_the_model_source_when_a_config_is_present` |
| Stage messages on the existing `progress_signal` at the pinned points, frozen at the per-file fraction (50 % on the second file): Checking (parse), Reading (extract_with_model), Loading (start) | `test_thread_stage_messages_arrive_on_the_existing_signal_at_the_pinned_points` |
| Second model file reuses the child; only Reading is emitted (no Checking/Loading) | `test_thread_stage_messages_reuse_the_child_for_a_second_model_file` |
| Cancel during `Reading <file> with the local model…`: child killed in ~0.25 s (< 0.6 s bound), `MODEL_CANCELLED` one message, zero rows, run stops before the next file, nothing posted, no orphan | `test_thread_cancel_during_a_model_read_kills_the_child_within_the_poll_and_stops_the_run` |
| `run()` finally closes the row source: child killed, runtime reset, no orphan | `test_thread_run_end_closes_the_model_source_and_kills_the_live_child` |
| `run()` finally closes an injected row source after a normal run and when `prepare_worksheet` raises | `test_thread_run_finally_closes_an_injected_row_source` |
| `build_model_row_source().close()` kills a live child and resets the runtime (idempotent) | `test_build_model_row_source_close_kills_a_live_child` |
| Clean / scanned / template files never spawn a child even with a configured model source | `test_thread_clean_and_scanned_files_never_spawn_a_child` |
| Autouse conftest fixture points `config.LOCAL_AI_CONFIG_PATH` at a non-existent temp file; a real `STATE_DIR/local_ai.json` cannot change the default thread | `test_conftest_isolates_the_default_local_ai_config_path_from_state_dir` |

## CUJ 4–11 app path (item 14; c3)

| CUJ / contract | Test |
|---|---|
| CUJ 4 headerless bank -> model rows, `Ready` with balance chain, coverage/census, posted lines | `test_app_model_headerless_bank_reads_ready_rows_with_a_balance_chain_cuj4` |
| CUJ 4 odd headers (When/Narrative/Ref/Money/Running) -> model rows, ref in description | `test_app_model_odd_header_layout_resolves_model_rows_cuj4` |
| CUJ 4 wrapped card -> joined descriptions, `Unverified`, posted lines | `test_app_model_wrapped_card_joins_descriptions_and_stays_unverified` |
| CUJ 4 cr_dr bank -> signed amounts kept, `Unverified`, posted lines | `test_app_model_cr_dr_bank_keeps_signed_amounts_and_unverified_states` |
| CUJ 4 expected-abstain letter -> one `MODEL_UNRESOLVED` file error, zero rows, nothing postable; child asked and closed | `test_app_model_expected_abstain_letter_is_model_unresolved_with_zero_rows` |
| CUJ 4 over-cap document -> `MODEL_UNRESOLVED` before Reading/prompt/request, zero rows, no child, no chat | `test_app_model_overcap_document_is_model_unresolved_before_any_request` |
| CUJ 5 / CUJ 9 clean + scanned + template -> never spawn; states/producers/coverage/census unchanged | `test_thread_clean_and_scanned_files_never_spawn_a_child`, `test_app_path_16_document_regression_with_the_model_enabled` |
| CUJ 6 unavailable (missing runtime command) -> one `MODEL_UNAVAILABLE` message, zero rows, nothing posted, no child | `test_app_model_missing_runtime_gives_one_unavailable_message_zero_rows_nothing_posted` |
| CUJ 6 / D4 two consecutive start failures -> later model-needing file gets `MODEL_UNAVAILABLE` with no spawn attempt; pre-model-resolvable files import and post normally | `test_app_model_two_consecutive_start_failures_disable_the_model_for_later_files` |
| CUJ 7 cancel -> see thread-wiring table | `test_thread_cancel_during_a_model_read_kills_the_child_within_the_poll_and_stops_the_run` |
| CUJ 8 timeout -> one `MODEL_TIMEOUT` message, zero rows, nothing posted, no orphan | `test_app_model_timeout_gives_one_message_zero_rows_nothing_posted` |
| CUJ 8 memory ceiling -> one `MODEL_MEMORY` message, zero rows, nothing posted, no orphan | `test_app_model_memory_ceiling_gives_one_message_zero_rows_nothing_posted` |
| CUJ 8 next file after a timeout -> fresh child on a fresh port; the second file resolves and posts (first file contributes nothing) | `test_app_model_next_file_after_a_timeout_gets_a_fresh_child` |
| CUJ 10 mixed run: model (bank + card, one child) + deterministic + `NO_TEXT_LAYER` + template; per-file producers/states/coverage/census; one posting path | `test_app_model_mixed_run_uses_per_file_producers_and_posts_only_resolved_rows_cuj10` |
| CUJ 11 re-import -> `Already imported`, same ids, nothing re-posted | `test_app_model_reimport_is_already_imported_cuj11` |
| CUJ 11 / D7 two profiles with the same D/A words (S -> I inside the description span) -> same descriptions and id set under the unchanged fingerprint formula | `test_app_model_two_profiles_with_the_same_date_and_amount_words_share_ids` |

## 16-document app-path regression (item 15; c4)

`test_app_path_16_document_regression_with_the_model_enabled` drives all 16
synthetic PDFs through the default `PdfWorksheetThread` with the fake runtime
configured (per-document ledger in the document's currency, as the 2b-2
app-default tests do):

- 14 auto-resolved documents: same producer (`deterministic` for
  `cibc_credit_clean`/`tangerine_bank_clean`, `template:<id>` for the other 12),
  oracle, rows and states as the harness `auto` producer — **397 rows, Ready
  376 / Unverified 18 / Cannot post 3**.
- `scanned_empty`: `NO_TEXT_LAYER`, zero rows, no child.
- `headerless_ambiguous`: reported as model rows — 3 rows, `Unverified` x3,
  producer `model`, oracle `none` (the harness `model` producer reports the
  same 3 rows with 2 silent-wrong `AMOUNT_SIGN`/`DIRECTION_MISMATCH`; not gated
  on the 16-document corpus).
- Exactly one child and one chat event (`lines == 4`) for the whole run; the
  child is dead after the run (no orphan).

## 16-document harness regression (3a harness side unchanged)

`_gate_tmp/slice3b/validate_16.log`, `_gate_tmp/slice3b/regression_run.log`,
`_gate_tmp/slice3b/regression_report.json`, `_gate_tmp/slice3b/harness_summary.txt`:
`--synthetic --validate-corpus` exit 0 with `census 16/16 ok`;
`--synthetic --producer deterministic,template,positional,auto,model
--local-ai-config <fake cfg>` exit 0 with a four-key `bar` and `bar.pass=true`,
`model.evaluated=false`, `decisive=false`, `status=not_evaluated`, `pass=null`,
census 16/16, auto 14 attempted / 397 rows / Ready 376 / Unverified 18 / Cannot
post 3, deterministic baseline unchanged (6 attempted, 18 label, 15 extracted,
13 correct, 2 silent-wrong, `ORACLE_MISMATCH=1`, Ready 6 / Unverified 9), and
model rows identical to auto for the 14 auto-resolved documents.
