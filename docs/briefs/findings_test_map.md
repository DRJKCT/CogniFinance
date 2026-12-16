# Findings-to-test map (P2-3)

Status: current tree, 2026-12-16. Board card: `t_vlcy1o8a` — "P2-3: committed findings-to-test map"
(`cognifinance-bug-remediation`). Reviewer: `rev-p2`. Refreshed after P2-4 and the P3 backlog cards
landed; all 45 board cards are now done.

Why this file exists: the 17 original slice findings (`#1`–`#17`) existed only in test docstrings and
board history, so "one regression test per finding" could not be audited from the tree. This file is
the committed map. Every finding has at least one dedicated test; none is unmapped.

## How this map was built

- **Finding descriptions** — the 17 slice cards on the `cognifinance-bug-remediation` board (their
  descriptions plus the implementation comments and handoff records on each card). There is no
  findings list file in the tree.
- **Production files changed** — each card's implementation comment names the files it edited; every
  entry below was cross-checked against the tree (the named symbol/change is present in that file).
  The checkout's local `.git/` contains only `hooks/` (no HEAD or objects), so a local diff cannot be
  used to prove file-level changes; the user maintains the project's commit history manually on GitHub.
  Change evidence here is the card record. When a commit range is available, re-verify the
  production-file column against it.
- **Tests** — the `Slice N #n` docstring marker (search `test/` for `Slice [0-9]`) plus the card
  comments; test names were read from the test modules. A test that lives in a module quarantined by
  `test/conftest.py` is **not** counted as gate coverage here.
- **Quarantine** — `test/conftest.py:14-19` excludes `test_dialogs.py`, `test_home_tab.py`,
  `test_posters.py`, `test_imports.py`; those modules are never collected by either gate command.

## The 17 findings

| # | Finding | Production file(s) changed | Dedicated test(s) |
|---|---------|----------------------------|-------------------|
| 1 | OFX liability payment/refund direction: CreditCard statements recognized as liability; PAYMENT / refund / charge branches on TRNTYPE; dead `start_balance` delta check removed; soft warning compares the native balance to the statement ending balance. | `ofx_import.py` | `test/test_ofx_liability_direction.py`: `test_parser_exposes_lowercase_type_strings`, `test_payment_refund_and_purchase_legs`, `test_directdebit_and_unknown_are_flagged`, `test_thread_reports_review_and_balance_warning`, `test_matching_statement_balance_has_no_warning` (5); residual c5: `test/test_ofx_clearing_review_text.py`: `test_ofx_review_explains_the_clearing_account` |
| 2 | Duplicate-match reconciliation id: `edit_transaction` returns `(ok, msg, new_tx_id)`; the merge reconciles the returned row instead of re-looking-up `imported_id`; the bank_to_bank duplicate lookup ignores voided rows. | `ledger.py`, `import_manager.py`, `add_edit_tab.py`, `money_edit_dialog.py`, `simple_money_tab.py` | `test/test_edit_merge_reconcile.py`: `test_edit_transaction_returns_the_replacement_id`, `test_merge_reconciles_the_replacement_not_an_unrelated_row` |
| 3 | Backup failure propagation: manual and auto backup honor `create_encrypted_backup`'s `(ok, msg)`, return failure without resetting backup health, notify, and skip the prune loop so older backups survive. | `backup_manager.py`, `ui_main.py` | `test/test_backup_failure.py`: `test_manual_backup_returns_failure_and_keeps_health`, `test_manual_backup_success_resets_health`, `test_failed_auto_backup_notifies_and_keeps_old_files`, `test_successful_auto_backup_prunes_old_files` (4) |
| 4 | Passphrase whitespace: never strip at creation; unlock tries the exact passphrase then the stripped candidate; one lockout attempt across candidates; the winning variant is stored/emitted; `default_verify` no longer strips. | `crypto_envelope.py`, `main.py`, `lock_screen.py` | `test/ui/test_passphrase_whitespace.py`: `test_exact_spaced_passphrase_unlocks`, `test_stripped_fallback_unlocks_and_stores_the_working_variant`, `test_lock_screen_attempts_a_whitespace_only_passphrase`, `test_lock_screen_emits_the_candidate_that_worked`, `test_unlocking_never_removes_the_real_lockout_file`, `test_both_candidates_failing_counts_one_attempt` (6) |
| 5 | SimpleSync live status and QR: real `sync_qr_pixmap` attribute, `sync_state_changed` after every poll/stop/timeout and from `on_sync_completed`, `data_synced` on a committed batch; the Simple tab refreshes from the state signal. | `sync_tab.py`, `simple_sync_tab.py` | `test/ui/test_sync_state_signal.py`: `test_stop_emits_state_changed`, `test_simple_tab_copies_the_qr_pixmap`, `test_a_sync_status_update_reaches_the_visible_simple_screen` (3) |
| 6 | Simple Mode signed amounts: Simple Home/Money default to `ui_helpers.get_signed_display_amount` (red-first), while the Pro table, phone payload and duplicate matcher keep the unsigned reader. | `ui_helpers.py`, `simple_home_tab.py`, `simple_money_tab.py` | `test/test_simple_signed_amount.py`: `test_simple_home_default_renders_expense_negative`, `test_simple_money_default_amount_is_signed`; `test/test_simple_home_rendering.py`: `test_simple_home_renders_native_and_base_amounts` (renders the changed surface) |
| 7 | First-run schema without a hidden BudgetApp: `bootstrap.initialize_database` creates the ledger plus the InvestmentEngine / CryptoEngine / network_call_log / price_fetch / price_history tables; main's first-run path calls it. | `bootstrap.py`, `main.py` | `test/test_first_run_bootstrap.py`: `test_bootstrap_creates_ledger_and_engine_tables` |
| 8 | Window geometry path: geometry and theme writes route through `ui_config.update_ui_config` (atomic, preserves other keys such as `ledger_locked`); reads use `config.UI_CONFIG_PATH` with the legacy BudgetData fallback. | `ui_main.py`, `main.py`, `ui_config.py` | `test/test_window_geometry.py`: `test_save_uses_the_atomic_writer_and_preserves_other_keys`, `test_load_prefers_the_system_state_path`, `test_load_falls_back_to_the_legacy_budget_file` (3) |
| 9 | Chart netting and net-worth seeding: expense = `dr-cr`, revenue = `cr-dr`; donut/top-N skip zero/negative slices; the income/expense trend nets both sides; net worth is seeded from transactions before `start_date`. | `graphs.py` | `test/test_charts_netting.py`: `test_expense_netting_counts_refunds_and_voids`, `test_breakdown_and_top_skip_non_positive_categories`, `test_net_worth_starts_from_the_opening_balance`, `test_income_series_nets_a_revenue_debit` (4) |
| 10 | Reconciliation find-errors cents and sign: Qt-free `reconciliation_errors` module with integer-cents modulo and normalized contribution sign; `ReconcileTab` delegates and its fallback message uses the same cents test. | `reconciliation_errors.py`, `reconcile_tab.py` | `test/test_reconciliation_errors.py`: `test_cent_transposition_on_an_inflow`, `test_cents_only_transposition`, `test_outflow_transposition_keeps_the_sign`, `test_half_dollar_sign_reversal_is_found`, `test_fallback_pattern_uses_cents` (5) |
| 11 | Reconciliation PDF escaping and signed balances: descriptions and account name are `html.escape`d; uncleared uses signed account impacts; the cleared line shows `ledger.cleared_balance_as_of`; `_money` renders negative amounts. | `report_engine.py` | `test/test_reconciliation_pdf.py`: `test_pdf_escapes_text_and_uses_the_cleared_balance` |
| 12 | Import pipeline fixes: PDF stable statement-fingerprint `imported_id` (SHA-256 of file + date/description/amount/occurrence), existing id skipped before posting; `rejected_by_ledger` surfaced in the summary; suggested matches read `category_account`; checking-Account casing fixed; PDF merchant learning staged. | `pdf_import.py`, `import_manager.py`, `ofx_import.py` | `test/test_pdf_import_ids.py`: `test_two_statements_do_not_collide_and_reimport_is_skipped`; `test/test_pdf_import_rejections.py`: `test_pdf_import_rejects_rows_with_reasons` (rejected channel); P1-2 PDF residual: `test/test_pdf_merge_dedup.py`: `test_pdf_merge_records_fingerprint_id_and_reimport_adds_no_rows`; residual c2: `test/test_pdf_rejection_detail.py`: `test_pdf_review_detail_lists_rejections_with_reasons` |
| 13 | Simple settings reconcile toggle: `show_reconcile` emitted, collected and persisted, shared with the Pro checkbox, sidebar re-applied, saved value restored on startup. | `simple_settings_tab.py`, `settings_tab.py`, `ui_main.py` | `test/ui/test_simple_settings_reconcile.py`: `test_toggle_emits_and_is_collected`, `test_saved_value_is_loaded` (2); behaviour: `test/ui/test_settings_reconcile_behavior.py`: `test_the_real_simple_toggle_hides_the_sidebar_entry_immediately`, `test_the_saved_toggle_still_hides_the_entry_after_a_restart` |
| 14 | Tax tab map, currency, path, errors: both tax exports load the saved profile section, format with the loaded set's currency, resolve `config.TAX_TEMPLATES_DIR`, and surface template-load errors. Residual c2 fix passes only the `category_map` value (card `t_3kuwgxqf`). | `tax_tab.py`, `simple_tax_tab.py` | `test/test_tax_tab_config.py`: `test_simple_tax_formats_with_the_loaded_currency`, `test_the_configured_template_dirs_load_a_real_template`; residual c2: `test/test_tax_report_export.py`: `test_export_hands_the_ledger_only_the_category_map`, `test_export_writes_the_workbook_with_a_saved_map` |
| 15 | Crypto and investment atomic writes: ledger-owned thread batch context (`batch()`, `require_batch_connection`, `last_posted_id`); post, lot, realized and undo rows share one connection; forced failures roll the post back. | `ledger.py`, `crypto_engine.py`, `investment_engine.py` | `test/test_ledger_batch_identity.py`: `test_normal_post_exposes_its_id`, `test_batch_post_exposes_its_id_before_commit`, `test_commit_from_another_thread_is_rejected`, `test_require_batch_connection_guards_owner`, `test_batch_context_commits_and_rolls_back` (5); `test/test_engine_atomicity.py`: `test_buy_posts_and_records_the_lot`, `test_lot_failure_rolls_back_the_buy`/`_sell`/`_transfer`/`_reward`, `test_undo_restore_failure_rolls_back_the_reversal`, `test_sell_preserves_acquiring_tx_on_remaining_lots`, `test_transfer_preserves_acquiring_tx_on_both_sides` (8); `test/test_investment_atomicity.py`: buy/sell/undo forced-failure tests, `test_distribution_failure_rolls_back`, `test_reinvestment_failure_rolls_back`, `test_return_of_capital_failure_rolls_back`, `test_superficial_loss_lot_failure_rolls_back_the_ledger`, `test_superficial_loss_apply_posts_and_raises_cost_basis_together`, `test_split_failure_leaves_lots_untouched` (10) |
| 16 | Sync server hardening: one atomic fingerprint write; negative `Content-Length` rejected before read; `expected_fingerprint` enforced before re-pinning; handshake/peer/cursor read under the state lock; in-batch duplicate ids (identical accepted once, differing content → 409). | `desktop_sync_server.py`, `protocol.py`, `sync_tab.py` (status poll moved off the GUI thread) | `test/test_sync_hardening.py`: `test_income_inference_uses_a_valid_account_type`, `test_fingerprint_is_published_through_one_secure_write`, `test_sync_context_declares_one_unknown_account_hook`, `test_batch_dedupes_identical_and_rejects_differing_ids` (4) |
| 17 | Balance-sheet header rows: `is_section_header` rows leave amount and compare cells empty in the balance-sheet HTML and both XLSX writers (income XLSX gets the same fix). | `html_renderers.py`, `report_builders.py` | `test/test_report_section_headers.py`: `test_html_header_row_has_no_zero_amount`, `test_xlsx_header_row_has_no_zero_amount` (2) |

## Changed modules with NO dedicated test

Definition used here: **no collected test module imports the module or tests its behaviour directly.**
Being constructed indirectly by the UI smoke shell (`test/ui/test_app_smoke.py` builds `ui_main`'s
screen tree) does not count. After the P3 backlog card (`t_p7vxo2i5`) landed, only one changed module
remains without a collected dedicated test:

| Module | Change it carries | Evidence there is no dedicated test |
|--------|-------------------|--------------------------------------|
| `money_edit_dialog.py` | #2 3-tuple `edit_transaction` call site | The only reference is `test/test_dialogs.py:108`, and that module is quarantined (`test/conftest.py:14-19`), so it is never collected. |

The previously listed `add_edit_tab.py`, `budgets_tab.py`, `recurring_tab.py`, `reconcile_tab.py`,
`notification_center.py` and `notification_widgets.py` now all have dedicated tests in
`test/test_p3_low_severity_backlog.py`; `reconcile_tab.py` is also exercised directly by
`test/test_ofx_creditline_and_reconcile_sign.py`.

### Candidate modules checked and found to have coverage

The P2-3 brief listed `notification_center.py`, `notification_widgets.py`, `reconcile_tab.py`,
`budgets_tab.py`, `recurring_tab.py`, `add_edit_tab.py`, `ui_config.py` and
`deep_integrity_checker.py` as possible gaps. The first six are confirmed untested (above). The last
two were checked and **do** have direct tests, so they are not listed as gaps:

- `ui_config.py` — `test/test_window_geometry.py:13-42` (atomic save preserves other keys, path
  precedence, legacy fallback through `ui_config.update_ui_config`), `test/ui/test_theme_preview.py:194-201`
  (theme preference round-trips through the path-aware writer), plus the persistence helpers used by
  `test/test_auto_lock.py` and `test/test_settings_cross_mode.py`.
- `deep_integrity_checker.py` — `test/test_p0_dek_cleanup.py` imports `DeepIntegrityChecker` and covers
  the DEK-temp-file cleanup paths (3 tests); `test/test_integrity_checker_output.py:test_the_deep_checker_uses_the_same_rule_and_can_be_labelled`
  covers the output rule. Caveat: the low-backlog "DEK out of the child environment" edit specifically
  has no dedicated test.

Both previously partially covered modules are now covered end-to-end: `simple_tax_tab.py` has the
guarded `investment_tax_feed` test and the currency/map export tests, and `csv_transaction_import.py`
has dedicated tests for non-finite input, the negative-broker-total unit price and the re-read warning
in `test/test_p3_low_severity_backlog.py`.

## Known limitations (not unmapped findings)

- **#2** — the card record notes the merge test was written after the contract change, so no red run
  was captured for it; it fails against the old re-lookup logic by construction.
- **#1, #5, #12, #13, #14, #15** — their residual tests landed with `t_5omljegi`, `t_9fgrsniy`,
  `t_0fpj9ogy`, `t_3kuwgxqf` and `t_wuf2lgrl` and are cited in the table above.
- **PDF rejection detail** — the test drives the real `_on_pdf_finished` handler with a producer-shaped
  review dict; the producer side is covered separately by `test/test_pdf_import_rejections.py` through
  the real PDF import thread.

The P0/P1/P2 remediation findings (`P0-1`…`P2-5`) are a separate, later list and are not numbered
`#1`–`#17`; their tests are cited above only where they extend a slice finding.

## Verification note — how each referenced test path was checked

Run from the project root on 2026-12-16 (PowerShell, `Test-Path`), covering every test path in this
document plus `test/conftest.py`:

```powershell
$paths = @(
  'test/test_ofx_liability_direction.py','test/test_edit_merge_reconcile.py',
  'test/test_backup_failure.py','test/ui/test_passphrase_whitespace.py',
  'test/ui/test_sync_state_signal.py','test/test_simple_signed_amount.py',
  'test/test_simple_home_rendering.py','test/test_first_run_bootstrap.py',
  'test/test_window_geometry.py','test/test_charts_netting.py',
  'test/test_reconciliation_errors.py','test/test_reconciliation_pdf.py',
  'test/test_pdf_import_ids.py','test/test_pdf_import_rejections.py',
  'test/test_pdf_merge_dedup.py','test/ui/test_simple_settings_reconcile.py',
  'test/test_tax_tab_config.py','test/test_tax_report_export.py',
  'test/test_engine_atomicity.py','test/test_investment_atomicity.py',
  'test/test_ledger_batch_identity.py','test/test_sync_hardening.py',
  'test/test_report_section_headers.py','test/test_auto_lock.py',
  'test/test_settings_cross_mode.py','test/ui/test_app_smoke.py',
  'test/ui/test_theme_preview.py','test/test_p0_dek_cleanup.py',
  'test/test_integrity_checker_output.py','test/test_dialogs.py',
  'test/test_price_history_dates.py','test/test_csv_non_finite.py',
  'test/test_gate_integrity.py','test/conftest.py',
  'test/test_p3_low_severity_backlog.py','test/ui/test_settings_reconcile_behavior.py',
  'test/test_p3_local_hardening.py','test/test_ofx_clearing_review_text.py',
  'test/test_ofx_investment_rejection.py','test/test_ofx_creditline_and_reconcile_sign.py',
  'test/test_import_identity_hardening.py','test/test_merchant_learning_line_index.py',
  'test/test_pdf_rejection_detail.py'
)
foreach ($p in $paths) { if (Test-Path $p) { "OK      $p" } else { "MISSING $p" } }
```

Result: **43 checked, 43 present, 0 missing.** The docstring-marker search
(`grep 'Slice [0-9]|finding #' test/`) returned **23 marker files**: the 17 findings (with #15
carrying three marked files — `test_engine_atomicity.py`, `test_investment_atomicity.py`,
`test_ledger_batch_identity.py` — and #6 two), plus later cards that carry the same slice markers
(`test_p0_dek_cleanup.py`, `test_p3_low_severity_backlog.py`,
`test/ui/test_settings_reconcile_behavior.py`, `test/test_ofx_creditline_and_reconcile_sign.py`).
Every marked file is listed in the table above. The referenced test names were read from the files
themselves (`grep '^def test_'`).

## Limits and upkeep

- File-level "changed" evidence comes from the board record, not a diff (no usable `.git` here). If a
  later commit range is available, re-verify the production-file column against it.
- If a finding's regression test moves, is renamed, or the module quarantine list changes, update this
  file in the same change; `test/test_gate_integrity.py` and `test/conftest.py:14-19` are the other
  ratchets that keep test coverage auditable.
