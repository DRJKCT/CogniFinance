# Stage 8 — Intermediate Zoom Out (post-Stage 7 resolution)

**Target:** `docs/designs/simple_review_queue.md`, 1–474 (full revised file)
**Standard applied:** the persona's own vectors, plus the project record
(`AGENTS.md`: feature work complete, tightening phase) and the code the design
reuses. Read-only; no test or app run.

**Verdict: the revision is materially better and four of the eight fixes land
cleanly, but two headline claims are still not closed and the screen's copy now
contradicts its own predicate.** Most remaining blockers are cheap: one call
contract and one ledger entry point.

---

## 1. Did the revisions answer the earlier findings?

| Stage 7 fix | Status | Evidence |
|---|---|---|
| B1 eligibility predicate, voided pairs excluded | Answered. One predicate named; CUJ 5 asserts the queue shrinks. | L83–86, L131–137; `ledger.py:2900–2904, 4923–4934` |
| B2 reviewed = cleared, disclosed, Undo | Partly. Overload accepted and prior decision cited, but disclosure is narrower than the fan-out and Undo is session-only. | L24–29 vs `ledger.py:2917–2945, 4913–4914, 5041–5042` |
| B3 pending mobile rows excluded | Answered in behaviour, duplicated in code: `android_` is copied a third time. | L182–185, L361; `desktop_sync_server.py:289` |
| B4 post-write reframe | Answered honestly. | L11–22, L66–79, L94–95, L346–348 |
| B5 drop registry entry, enumerate tests | Mostly answered; one named test file does not exist. | L211–223, L239–254, L384–400 |
| B6 cap the first-run list | Cosmetic: the cap bounds rendering, not the work, and the copy claims imports while the predicate does not. | L58–60, L116–122, L52, L113–114 |
| B7 locked rows excluded and counted | Partly: the count function is a second predicate, and mark refusals still have no message. | L146–152, L206–207, L365–366 |

## 2. Findings

### Blocker 1 — The page and the count can still come from different filters

**Scope:** L160–163, L177–186, L225–237, L369–382.

The design calls `build_money_data(..., reviewable_only=True, limit=50)` without
stating `period`, `today` or `amount_fn`. `build_money_data` defaults to
`period="this_month"`, and its `MoneyData.total` is the count *after* the
period/account/search filters. With the default, the screen renders this month's
eligible rows while `count_reviewable` counts all of them: a footer like
"Showing 1 of 213", and a Money card that disagrees with the footer. That is the
count defect Stage 5 called Blocker 2, re-entered through the cap.

**Required change:** pin the call
`build_money_data(ledger, now_fn().date(), amount_fn, period="all",
account=..., limit=page)` and state that the footer's Y is `count_reviewable`,
or delete `count_reviewable` and let `MoneyData.total` be the single owner.

### Blocker 2 — The write path cannot supply the per-row outcome contract, and bulk multiplies a known defect and a full scan ×50

**Scope:** L191–207, L309–317, L332–333, L358–367.

`mark_reconciled` returns a bare `bool`, and a voided/reversal row returns False
with only a log line — there is no "ledger's message" to show. It also sets the
in-memory flag before the UPDATE/COMMIT, the known defect recorded in the bug
sweep, so a 50-row bulk can leave the UI showing cleared balances the database
does not hold 50 times. Each success also runs a full recurring-candidate scan
on the UI thread; a 50-row page means 50 full scans.

**Required change:** add one ledger entry point
`mark_reconciled_many(ids, value) -> List[Outcome]` that loops, commits once,
sets in-memory flags after the commit, runs merchant confirmation and the
recurring refresh once, and returns per-row refusal text. It is smaller than the
invented outcome plumbing and removes the ×50 scan and the write-order defect at
the same time.

### Major 3 — Undo is session-only, and the row it unmarks is invisible afterwards

**Scope:** L24–29, L139–144, L191–196, L319–324.

A reviewed row leaves the queue and is then refused by `void_transaction` and
`edit_transaction`; after restart, the only unmark is the Pro Reconciliation
toggle behind advanced screens. The disclosure says marking removes the row from
Pro's list but never says it also removes it from Simple's own edit and void.

**Required change:** state the post-restart recovery path and Undo's
preconditions and failure (a period locked since the mark raises; a void from
elsewhere returns False). Optionally keep this session's marked rows in a
collapsed "Reviewed (N) — unmark" strip.

### Major 4 — The copy says "imported"; the predicate says "everything unreconciled"

**Scope:** L17–22, L49–53, L102–114, L118–122.

There is no import condition in the predicate. `reconciled` is only set by the
Pro session Simple hides, so a never-reconciled Simple user gets every row they
ever typed, described as "imported transactions". The cap makes each page cheap;
it does not make the pile smaller or the label true.

**Required change:** choose one: add `imported_id is not None` to the predicate
(the rows that actually need verification, and it restores the copy's truth), or
keep the queue whole and change every string to "transactions"; state the worst
case in one sentence.

### Major 5 — `count_locked_unreviewed` is a second predicate and will over-report

**Scope:** L52–53, L146–152, L234, L363–366.

A voided pair or a merged mobile row can sit in a locked period, so unless the
locked count re-applies every other exclusion, the notice counts rows excluded
for being voided and calls them "in a locked period". The section also states
the predicate two ways: `is_reviewable(tx)` and `is_reviewable(tx, ledger)`.

**Required change:** one pass, one predicate:
`review_counts(ledger) -> (reviewable, locked)` applying every exclusion except
the lock term for the locked figure; fix the signature everywhere.

### Major 6 — "Mark all shown" is a fourth action with no owner

**Scope:** L56–60, L118–122, L191–199, L239–254, L369–382.

The text says "three actions" then adds a fourth; the Actions section defines
bulk-by-selection, the toolbar has no control for it, and no test covers it. An
implementer must invent its home, disclosure, filter interaction and outcome
reporting — at Blocker 2's cost, repeatable per page.

**Required change:** drop it and let select-all plus Mark reviewed be the same
feature, or promote it to a first-class action with a toolbar home, disclosure,
cap interaction and a test.

### Major 7 — `review_requested` carries nothing into `_navigate_to_target(target)`

**Scope:** L219–221, L405–406, §4 L397–398.

`review_requested = pyqtSignal()` emits no arguments; `_navigate_to_target`
takes a target string. Connecting them raises `TypeError` at emit time, and the
test only asserts the signal fired, so the defect passes the suite.

**Required change:** `pyqtSignal(str)` emitting `"Simple Review"` (or a lambda),
plus a test that clicking Review changes the current stack index.

### Major 8 — The verification command names a test file that does not exist

**Scope:** L454–458, L464–467.

There is no `test/test_simple_money_tab.py`; pytest exits 4 on a nonexistent
path, so the focused command fails before running anything.

**Required change:** create the file (and say so in §12) or point the command at
the real files.

### Nits

- `android_` is a third copy; import the constant from its owner.
- Merchant-learning fan-out (confirming merchant drafts) is still undisclosed.
- The account filter and the one-count claim still interact undefined.
- Day grouping vs a column list, and whether the row widget is the existing
  `TxRow`, are unspecified.
- The `getattr` guard is untestable if the fake gains the attribute; leave the
  fake unchanged so the guard is under test.
- "no Pre Mode code change" (typo for Pro); Undo's precondition sentence is
  unparseable.

## 3. What was lost since Stage 7

1. The brief's batch-verdict shape (`500 read, 487 reconcile, 13 need you`).
2. Post-restart recovery.
3. Merchant-learning disclosure.
4. The `tour_practice.LEDGER_ATTRS` sentence.
5. A single owner for the count.

## 4. Simpler shape available

1. `period="all"`, `limit=50`, one `count_reviewable` (or `MoneyData.total`) — no
   second count function, no filter, no `count_locked_unreviewed`.
2. One ledger entry point `mark_reconciled_many` — replaces the outcome
   plumbing, the ×50 scan and the write-order defect.
3. Three actions, not four: mark (selected), edit, void; Undo as a control.
4. Predicate scoped to `imported_id is not None` if the screen verifies imports,
   which also shrinks the backlog without inventing a baseline.

**Limitations:** no test or app run. The signal `TypeError` and the scan cost are
derived from the signatures and call chain, not observed. Tour-practice and
Simple Money theme helpers were read only where the design touches them.
