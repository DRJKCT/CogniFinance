# Stage 5 — Initial Zoom Out

**Target:** `docs/designs/simple_review_queue.md` (full file, 1–480)
**Standard applied:** the persona's own zoom-out standard. No
`resources/document_standards/zoom-out-standard.md` ships in this package, so the
review audited against the persona's vectors (context sufficiency, root-problem
focus, YAGNI, reuse, anti-weeds, dead-ends) plus the project's recorded
direction: `concepts_brief_local_ai.md`, `AGENTS.md`,
`docs/briefs/03-architecture-verdict.md`, and the code the design says it will
reuse.

**Verdict: do not build as drafted.** The problem is real and the write-up is
disciplined, but the design takes a borrowed accounting state as its foundation,
duplicates an existing data module, contradicts an in-code decision it never
cites, and its plan would turn three currently-green tests red while claiming the
opposite. There is a strictly smaller shape that keeps the visible destination
and drops most of the risk.

---

## Blocker 1 — "Review" is defined as `reconciled`, a decision this codebase already refused in writing

**Scope:** L18–23, L192–205, L268–277 (Alternative C), L55–56 (Goals).

**Evidence.**

- Design (L195–196): "**Mark reviewed:** `ledger.mark_reconciled(tx_id, True)`.
  The row leaves the queue on success. No period lock is created; the screen
  does not call the reconciliation finish path."
- Design (L275–277) justifies it as: "the existing `reconciled` flag already
  expresses 'a human has confirmed this row'."
- `reconcile_tab.py:79–84` records the opposite decision, verbatim: "What Simple
  Mode does NOT do is replace the workflow with a quick mark-as-reconciled. The
  period lock is a storage-level guarantee… A shortcut that skipped the
  statement balance would freeze a period that never tied out, with no
  diagnostic available later."
- `reconciled` is an accounting fact, not a UI fact: `ledger.py:5721`
  `cleared_balance_as_of`, the Pro difference calculation, and "N transaction(s)
  in this period are still unreconciled and will be locked as-is"
  (`reconcile_tab.py:600–616`) all read it. Marking rows reviewed from Simple
  silently sets the Pro cleared balance and zeroes the Pro reconciliation
  difference with no statement balance compared.
- The action also fires two side effects the design never mentions: merchant-
  pattern draft promotion and recurring-charge detection refresh
  (`ledger.py:2917–2945`).
- The write path has a known defect: `docs/briefs/bug_sweep_2026-12-16.md:42` —
  "`mark_reconciled` sets `tx.reconciled` before the UPDATE/commit; a failed
  write leaves the UI showing a cleared balance the database does not hold." The
  design turns that single-row toggle into a bulk operation.

**Required change:** either (a) reopen the state question honestly — the
design's own Alternative C said "Review and reconciliation stay distinct
concepts", which is what the reconcile-tab record and the brief's "closed set of
row states in plain words" both imply — or (b) keep the flag and write down, in
this document and for an owner decision, that Simple "reviewed" now means
"cleared against a statement that was never seen", plus how merchant-learning
and recurring side effects are disclosed. The cheapest honest slice: ship the
queue **read-only plus Edit and Void** (both are plain ledger calls) and defer
"mark reviewed" until review state is a real state.

## Blocker 2 — The count invariant is false by construction; a void from the queue makes the card and screen disagree

**Scope:** L53–54, L187–190, L194–199, L312–321, L374–382, L112–117 (CUJ 4),
L398–399 (test plan).

**Evidence.**

- Goal (L53–54): "A visible count of transactions waiting for review, matching
  `ledger.get_unreconciled_transactions()`."
- Data contract (L189–190): "`ReviewData` carries `total` and `rows`, so the
  header and card count come from one computation and cannot disagree."
- Plan §6 (L380–381): "`refresh()` updates the count from
  `len(ledger.get_unreconciled_transactions())`." — a second computation.
- Plan §1 (L316–317): the builder "filters out voided rows and reversal rows."
- `ledger.py:2949–2951`: `get_unreconciled_transactions()` is
  `[t for t in self.transactions if not t.reconciled]` — it includes voided
  originals and reversal rows.
- `ledger.py:4923–4934`: voiding inserts the reversal with `reconciled = 0` and
  flips the original to `is_voided = 1` while leaving it unreconciled;
  `ledger.py:2900–2904` refuses to reconcile either. So a queue-side void is
  CUJ 4's "row leaves the queue" — and the Money count goes up by two,
  permanently, because nothing can ever reconcile those two rows.
- The test plan codifies the contradiction: L398–399 asserts "total equals
  `len(get_unreconciled_transactions())` minus voided/reversal rows". That is
  the design's own invariant, broken on purpose, in a test.

**Required change:** one builder computing both the card count and the queue
total; define the semantics of voided/reversal rows in one place; make CUJ 4
assert that the count decreases after a void, not just that the row disappears.

## Blocker 3 — The plan turns three green tests red, and its stated justification for the registry edit is wrong

**Scope:** L162–165, L350–356, L414–420, L61–62, L429–434.

**Evidence.**

- Design §4 (L352–356): "Add `"Simple Review": (STATUS_SIMPLIFIED, "")` to
  `TAB_MODE_REGISTRY`. This satisfies the contract test that every screen in
  `ALL_SCREENS` has a status."
  - The contract test checks `SIDEBAR_TABS` — the 17 Pro tabs, not
    `ALL_SCREENS` (`test_simple_mode_contract.py:16–38`).
  - It has a second test, `test_no_extra_registry_entries`, that forbids entries
    outside those 17. The proposed edit fails it. Nine Simple-only screens
    already exist and none is registered.
  - `ui_main.py:1021–1027` states the rule outright: `for name in
    shell_config.PRO_TABS:  # Simple-only screens have no Pro behaviour to
    declare`.
- Design §3 (L346–347) inserts `SidebarEntry("Review", "Simple Review")` after
  Money. `test_shell_config.py:130–133` pins
  `labels[:7] == ["Home", "Money", "Plans", "Reports", "Investments", "Taxes",
  "Mobile Sync"]`. That assertion fails.
- Design §5 (L372) adds the tab to "the tab-refresh map used by
  `_refresh_current_tab`". `ui_main.py:1995–2021` builds that dict with eager
  attribute access; `test_settings_cross_mode.py:98–114` calls it against a
  `SimpleNamespace` fake whose attribute list (L98–105) has no
  `tab_simple_review`, so it raises `AttributeError`. That test is in Gate 1.

**Required change:** drop the `TAB_MODE_REGISTRY` edit (nothing to declare for a
Simple-only screen) and name the two existing tests the sidebar change edits,
plus the third that needs the new attribute. A design that claims "both gates
stay green" must enumerate the gate-relevant tests it touches.

## Major 4 — Right problem area, wrong level: the queue reviews the whole ledger, and the recorded review shape is different

**Scope:** L27–41 (Problem), L49–58 (Goals), L221–223 (Layout/columns).

**Evidence.**

- Design (L51–52): "A queue listing every unreconciled transaction, newest
  first" — including rows the user just typed into Simple's quick-add.
- Recorded shape (`concepts_brief_local_ai.md:69–74`): "At 300–500 rows,
  per-row confirmation is not review. The realistic shape is a batch verdict
  (`500 rows read, 487 reconcile, 13 need you`), a mandatory line census …, a
  closed set of row states in plain words, and an exception list sorted by
  money."
- Volume reality: `DEFAULT_SIMPLE_MODE` is off (`simple_mode.py:73`) and
  `reconciled` is only ever set by someone running the Pro reconciliation
  session, which Simple hides behind "Show advanced screens". A Simple user who
  has never reconciled therefore opens this screen to their entire transaction
  history, sorted by date, one checkbox per row.
- The design has the vocabulary for a batch verdict (`ReviewData.total`) but
  uses it only as a header line; there is no "what was read / what needs you"
  split and no way to say "these 487 are fine" other than clicking 487
  checkboxes.
- Phase context (`AGENTS.md:2`): "Feature work is considered complete; the
  current phase is tightening". Nothing in the design addresses that.

**Required change:** state the volume assumption and worst case explicitly, and
scope the queue (imported/scanned rows only, or "since you last checked"), or
adopt the batch-verdict + census shape now.

## Major 5 — `review_data.py` re-implements `money_data.py`, and the copy misses two fields the design needs

**Scope:** L128–156, L173–190, L306–322, L393–401.

**Evidence.** The existing module does the same job with the same inputs:
`money_data.py:140–163` `build_money_data(...)` already takes
`get_transactions`, drops `is_voided` / `reverses_tx_id` rows and counts them as
`hidden`, sorts `(date, id)` newest-first, derives `category` via
`home_data.category_label`, `account` via `account_label`, `amount` via the
injected `amount_fn`, plus `reconciled`, `locked` and `edit_kind`.
`simple_money_tab.py:44–96` `TxRow` already renders exactly the row the design
specifies. The queue is that list minus a filter.

Worse, the copy drops the two fields the design's action paths depend on:
`TxRowData.locked` and `TxRowData.edit_kind`. `ReviewRow` has neither, so the
edit path cannot choose an editor.

**Required change:** add one parameter to `build_money_data` (e.g.
`unreconciled_only: bool`) and reuse `TxRowData` + `TxRow` + the existing
card/theme helpers. Keep a thin `SimpleReviewTab` if a dedicated destination is
wanted.

## Major 6 — The queue is a dead end for the future it claims to unlock

**Scope:** L22–23, L70–72, L470–477.

**Evidence.** Design (L22–23): "It is the verification surface that any future
import improvement, including a local model, must feed before it can be
trusted." Design (L476–477): "Feed import and model proposals into the same
queue as unreviewed staged rows, once the pre-write staging seam exists." The
brief's prerequisite is pre-write: "Every importer posts row by row inside its
worker; the review dialog opens only after the rows are durable. There is no
staged artifact…" and "No schema change; staging is in-memory for the duration
of one review."

This design's interface is post-write by construction: `ReviewRow.tx_id`,
`ledger.get_unreconciled_transactions()`, `mark_reconciled`. A staged row has no
`tx_id` and no `reconciled` flag. The brief's product correction also names the
row model to reuse: "It should reuse the existing reconciliation matcher and row
model rather than inventing a second review engine." This design instead
re-derives "mobile/imported/manual" from an id prefix and declares "the queue …
does not use the reconciliation matcher".

**Required change:** either drop the "prerequisite for the model" claim and
describe this as a UX destination over posted rows, or shape the row/state
contract so a staged (id-less) row can sit in the same list later.

## Major 7 — Locked rows are a permanent residue, and the promised failure paths cannot be implemented as specified

**Scope:** L192–208, L119–124, L446–447.

**Evidence.** `period_lock.py:78–85` + `ledger.py:2905`: `mark_reconciled` calls
`assert_tx_unlocked`, which raises `PeriodLockedError` for a row in a locked
period; `void_transaction` refuses via `period_lock_violation`
(`ledger.py:4908–4911`). A Pro reconciliation finish locks the period and warns
that unreconciled rows inside it "will be locked as-is" (`reconcile_tab.py:600–616`).
Those rows sit in the Simple queue forever, unmarkable and unvoidable, and the
only "Reopen Last Period" control is in the Pro reconciliation tab.

The design says failures are shown "in words", but `mark_reconciled` returns a
bare `bool` and raises on not-found/locked (`ledger.py:2883–2947`), unlike
`void_transaction` / `edit_transaction` which return `(ok, msg)`. The design
lists no `ledger.py` change, so per-row reporting needs invented text or a
ledger change.

**Required change:** document locked-row behaviour (exclude + explain, or route
to the Pro reopen), use `try/except PeriodLockedError` rather than "returns
False", and state where error strings come from.

## Nit 8 — Speculative fields and parameters, and two definitions of one dataclass

**Scope:** L173–190 vs L306–322; L312–315.

`reconciled` (always false), `direction` (duplicates sign styling), `source` (no
consumer in the layout or actions), `counts_by_account` (appears in one section
only), and `now_fn` (no period or age logic) are speculative. There are two
inconsistent shapes for `ReviewData`/`ReviewRow` inside one plan.

**Required change:** one definition, trimmed to fields with readers.

## Nit 9 — Two coverage claims about existing tests are not true

- `test/ui/test_app_smoke.py` "already builds and refreshes every screen,
  including the new one": its `EXPECTED_TABS` is a hard-coded tuple of 25
  attribute names that will not contain the new tab. Either add
  `tab_simple_review` to that tuple or state that coverage rests on
  `_refresh_current_tab` alone.
- The file list omits the fifth name-keyed registry a new screen touches:
  `tour_practice.LEDGER_ATTRS`. One sentence saying the review tab is not
  visited by any tour (and why that is safe) closes it.

## Nit 10 — Rejected alternatives are argued at the wrong strength, and "no blocking questions" is not earned

- Alternative B is dismissed as "a second list inside it would compete for the
  same space". The realistic minimal version is a filter on the existing list
  (`build_money_data(..., unreconciled_only=True)` + the count in the footer it
  already renders) — one file, no new screen, no new module. The rejection
  argues against a strawman.
- Alternative A is rejected on an unquantified claim without engaging the
  recorded direction that asks for exactly that shape.
- "None blocking. Resolved during drafting" is not true while the meaning of
  `reconciled` and the queue's scope are open questions the document asserts
  rather than settles.

---

## Reuse ledger

| Proposed as new | Already exists | Verdict |
|---|---|---|
| `review_data.py` + `ReviewRow`/`ReviewData` | `money_data.py:38–163` (`TxRowData`, `build_money_data`, voided-row filter, sort, account/category labels, `locked`, `edit_kind`) | Reuse; add one filter parameter |
| Row widget ("checkable frame") | `simple_money_tab.py:44–96` `TxRow` | Reuse; add checkbox |
| Account list for the filter | `home_data.everyday_accounts` (`simple_money_tab.py:243`) | Reuse |
| Source hint `android_` prefix rule | `reconciliation_matcher.py:235`, `desktop_sync_server.py:289` | Reuse or drop |
| "Review state" | `reconciled` flag — contested meaning | Do not borrow (Blocker 1) |
| Edit dialog | `money_edit_dialog.py` `MoneyEditDialog` + `full_editor_fn` (`simple_money_tab.py:300`) | Reuse (already planned) |
| Void with audit | `ledger.py:4865` | Reuse (already planned) |

---

## Simpler shape available

1. **Scope the slice to no-write:** Review = the unreconciled rows (filtered to
   imported/scanned, or "since last look"), with Edit and Void only. That
   removes Blocker 1, Major 7's mark path, the bulk-failure surface, and the
   "reviewed ≡ cleared" semantic overreach in one cut.
2. **Reuse the list machinery:** one `unreconciled_only` parameter on
   `build_money_data`, `TxRow` with a checkbox, the existing card/theme/scroll
   helpers. Deletes `review_data.py`, its test file, and the duplicate fields.
3. **Then decide, explicitly and with the owner, whether "reviewed" is a state
   at all.** If yes, it is Alternative C and a schema decision.
4. Keep the sidebar entry and the Money card; those are the genuinely new,
   genuinely useful parts and they cost two files.

---

**Limitations.** No test or app run was performed (read-only). The three
gate-break findings are derived by reading the assertions and the shell's eager
attribute access, not observed. The Simple Money UI tests and theme helpers were
not audited in detail. `docs/briefs/README.md` corrections may bear on the
`reconciled`-meaning question; the sweep and verdict briefs were read, not all
eight files end to end.
