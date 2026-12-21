# Stage 6 — Comprehension Report

**Target:** `docs/designs/simple_review_queue.md`, lines 1–480 (read alone, no
other files).

---

## 1. Paraphrase of Feature Specification (L1–L303)

**What this proposes (plain-English reading):**
CogniFinance ships two views of one ledger, Pro and Simple. Simple Mode currently
has no place where a non-accountant can confirm transactions that arrived from an
import or a phone scan, because the only surface for that (Reconciliation) is
hidden behind "Show advanced screens" and is built around statement sessions. So
this design adds a new **Simple-only "Review" screen**: a queue of transactions
that are not yet marked reviewed, newest-first, one row each showing date,
description, account/category and a signed amount, plus a visible count of what
is waiting. Each row offers three actions — mark reviewed (sets the ledger's
existing `reconciled` flag, no period lock), edit (reuses the Simple Money edit
dialog), and void (confirmed, via `ledger.void_transaction`, so the audit
reversal is preserved). Checkboxes allow selecting several rows and "Mark
reviewed" once, with per-row failure reporting. The screen must have explicit
empty, loading and error states; it must be reachable from the Simple sidebar
without advanced screens and also from a count card in Simple Money; and it must
add no schema, no persistence, no statement/difference/period-lock logic, no Pro
changes, no new reconciliation engine, and no automatic review. Success is
defined as: both test gates green, Qt-free tests for the data builder, UI tests
for the screen, no Pro reconciliation test changes, and the screen being the
eventual destination for future import/model output.

**How the existing system works, per this document:**
There is one ledger with two presentations (Pro and Simple). Simple Mode today
has a Money screen (a filterable browsing list with import buttons and an edit
dialog), Plans, Simple Taxes, Simple Home, a Mobile Sync screen for "held" phone
transactions, and a Reconciliation screen that already has a Simple column
layout but is only reachable with advanced screens on. The ledger exposes the
calls this design needs: `get_unreconciled_transactions()`,
`mark_reconciled(tx_id, bool)`, an edit path, and `void_transaction(tx_id)`; it
also has a reconciliation matcher, a "finish reconciliation" period-lock path,
import/scan ingest that posts rows immediately, and a hash-chained audit
history. Navigation/shell is registry-driven: a list of Simple-only screens,
sidebar groups with `SidebarEntry` objects, an ordered `tab_names`/stack index, a
per-screen mode-status registry, and `ui_main.py` which constructs each tab and
wires `data_modified` to a global refresh. Tests are split into a Qt-free gate
and a UI gate.

*Every section could be paraphrased, so no Blocker arises from unparaphrasable
prose. The Blockers below arise because the two halves specify incompatible
things.*

---

## 2. Paraphrase of Detailed Implementation Plan (L304–L480)

Twelve file-level work items plus verification and non-functional notes:

1. **New `review_data.py`**, Qt-free, no ledger writes: frozen dataclasses
   `ReviewRow` (8 fields: tx_id, date, description, account, category,
   amount_display, direction, source) and `ReviewData` (total, rows,
   counts_by_account), and
   `build_review_data(ledger, amount_fn, now_fn=None) -> ReviewData`. It reads
   `ledger.get_unreconciled_transactions()`, drops voided and reversal rows,
   derives account from the transaction lines and category from "the other
   posting lines", takes the amount from `amount_fn`, sorts newest first then by
   descending id, and infers `source` as mobile (imported id starts with
   `android_`), imported (any imported id), else manual. Explicitly no formatting
   and no statement logic.
2. **New `simple_review_tab.py`**: a `QWidget` with a `data_modified` signal,
   constructor `(ledger, amount_fn=None, now_fn=None, parent=None)`; title+count
   line, account filter combo ("All accounts"), toolbar with Mark reviewed /
   Edit / Void, scrollable checkable rows (double-click = edit), footer note.
   `refresh()` rebuilds from `build_review_data` and shows empty or error+retry;
   `set_dark_mode` re-themes and refreshes; `set_simple_mode` is a deliberate
   no-op so the shell's generic loop works; actions call
   `ledger.mark_reconciled`, `MoneyEditDialog` or `ledger.void_transaction`,
   emit `data_modified` and refresh on success, show the ledger message and keep
   the row on failure.
3. **`shell_config.py`**: append `"Simple Review"` to `SIMPLE_ONLY_SCREENS`; add
   `SidebarEntry("Review", "Simple Review")` to `_SIMPLE_MAIN` between
   `Simple Money` and `Plans`; leave `PRO_TABS`/`ADVANCED_TARGETS` alone.
4. **`simple_mode.py`**: add `"Simple Review": (STATUS_SIMPLIFIED, "")` to
   `TAB_MODE_REGISTRY` so the "every screen in `ALL_SCREENS` has a status"
   contract test passes.
5. **`ui_main.py`**: import the tab, add `"Simple Review"` last in `tab_names`
   (after `"Simple Taxes"`), construct
   `self.tab_simple_review = SimpleReviewTab(self.gl)`, add to the stack, to the
   theme loop and the Simple-mode loop, connect `data_modified` →
   `_refresh_all_data` and `tab_simple_money.review_requested` →
   `_navigate_to_target`, and include it in `_refresh_all_data`'s Simple block
   and the `_refresh_current_tab` map.
6. **`simple_money_tab.py`**: add a `review_requested` signal plus a compact
   "Review" card under the import card with a count label
   (`"N transaction(s) need your review"` or "the empty sentence") and a Review
   button; `refresh()` recomputes the count from
   `len(ledger.get_unreconciled_transactions())`.
7. **`Changelog.md`**: new `[Unreleased]` section above `[0.9.73]`, no
   `APP_VERSION` bump, new modules keep the `For CogniFinance ver 0.9.73`
   header.
8–11. **Tests**: new Qt-free `test/test_review_data.py` (total, ordering, source
   hints, account/category labels, empty ledger, amount helper parity); new
   offscreen `test/test_simple_review_tab.py` (render, single mark, bulk mark,
   patched edit dialog, patched void confirmation, external refresh, empty state,
   dark mode); modified `test/test_shell_config.py` (memberships and entry
   lookup); modified Simple Money test file (card count, signal, empty
   sentence).
12. **`test/ui/test_app_smoke.py`**: no change; fix the tab rather than the
   smoke test if it fails.

Then: verification = app starts, focused pytest run, Gate 1
`pytest test --ignore=test/ui`, Gate 2 `pytest test/ui`, manual 900×600 checks,
rollback by reverting touched files (purely additive). Non-functional: no new
storage/network/model, no new DB reads, no feature flag. Resources link to the
brainstorm brief and `AGENTS.md`; future work lists a Simple Home count, mobile
held rows, and feeding model proposals into the same queue.

---

## 3. Findings

### Blockers

**B1 — The edit path is specified two incompatible ways, and the constructor
cannot support either consistently.**
Evidence: "It receives an edit callback from the shell so it reuses the Simple
money editor instead of a second dialog." (L160–161); "Constructor takes
`(ledger, amount_fn=None, now_fn=None, parent=None)`" (L328–330); "**Edit:**
open the existing `MoneyEditDialog` (or the full editor callback when the row is
not editable in Simple)" (L200–201); "Actions call `ledger.mark_reconciled`,
`MoneyEditDialog`, or `ledger.void_transaction`" (L337–338).

An implementer cannot tell whether the tab receives an injected edit callback
(feature half) or instantiates `MoneyEditDialog` itself (implementation half);
the declared constructor has no callback parameter at all. The parenthetical
"full editor callback" is a third unnamed path, and "the row is not editable in
Simple" is never defined. Required: name the single edit mechanism, give the
exact constructor signature and callback type, and define or remove the "not
editable in Simple" predicate.

**B2 — `SimpleReviewTab.navigate_requested` is wired in one half and does not
exist in the other.**
Evidence: "connect its `data_modified` and `navigate_requested` signals."
(L167–168) versus "`class SimpleReviewTab(QWidget)` with `data_modified`
signal." (L327–328) and "Connect `tab_simple_review.data_modified` to
`_refresh_all_data`." (L369). Nothing declares `navigate_requested`, no
destination is specified, and no test covers it. Required: declare the signal,
its emission points and wiring, or delete the sentence.

**B3 — "The count" has three different definitions, guaranteed to disagree.**
Evidence: "A visible count of transactions waiting for review, matching
`ledger.get_unreconciled_transactions()`." (L53–54); "`ReviewData` carries
`total` and `rows`, so the header and card count come from one computation and
cannot disagree." (L189–190); "It reads `ledger.get_unreconciled_transactions()`,
filters out voided rows and reversal rows" (L315–317); "`refresh()` updates the
count from `len(ledger.get_unreconciled_transactions())`" (L380–382); "total
equals `len(get_unreconciled_transactions())` minus voided/reversal rows"
(L397–398). Required: one authoritative count expression, and the card and
header both consume `ReviewData.total` (or amend the Goal).

**B4 — Nothing defines how a row is identified as voided or a reversal, yet the
queue's correctness depends on it.**
Evidence: "filters out voided rows and reversal rows" (L315–317);
"`ledger.void_transaction` runs, the row leaves the queue, and the audit trail
keeps the reversal." (L116–117); "total equals
`len(get_unreconciled_transactions())` minus voided/reversal rows" (L397–398).
The document never says what a void looks like in the ledger. Required: name the
ledger attribute/accessor that marks voided rows and reversal rows, and state
whether the original is excluded by a flag or by pairing with a reversal.

### Majors

**M1 — The two halves define different `ReviewData` / `ReviewRow` shapes.**
"`ReviewData(total: int, rows: list[ReviewRow])`" (L149–150) and the 9-field
`ReviewRow` (L150–151) versus "`ReviewData` carries `total`, `rows`, and
`counts_by_account`" (L313–314) and the 8-field list at L312–313 that omits
`reconciled`. Required: one authoritative field list, `counts_by_account`'s shape
and consumer, and a decision on `reconciled`.

**M2 — `now_fn` is passed everywhere and used nowhere.**
Evidence: L134, L315; dates are "shown as-is" (L180), and no test mentions it.
Required: state its purpose and observable effect, or remove it.

**M3 — The "shared money helper" behind `amount_fn` is never named, and its
default is unspecified.**
Evidence: L152–153, L184, L328–330, L401. Required: name the function and its
signature, and define the `None` fallback.

**M4 — Source derivation depends on an undefined transaction attribute, with
ambiguous "exists" semantics.**
Evidence: L320–321 and L153–155. Required: the attribute's owner, type and exact
truthiness test, plus what a mobile scan writes today.

**M5 — Which account and which category a row gets from a multi-line posting is
not defined.**
Evidence: L182–183 and L317–318. "reconciled/everyday account" is used with a
slash and defined nowhere. Required: the selection algorithm and formatting for
zero, one and many candidate lines, and a definition of "everyday account".

**M6 — Marking rows reviewed in Simple silently changes Pro reconciliation
state, contradicting "no change to Pro Mode".**
Evidence: L60, L194–196, L271–272. Required: an explicit statement of the
observable effects of `mark_reconciled` on balances, reports and Pro
Reconciliation, and an acknowledgement that "no change to Pro Mode" means "no
Pro code change" rather than "no change in Pro's data view".

**M7 — Goals demand a loading state that no file implements.**
Evidence: L59 versus L159 and L334–335. Required: drop "loading" or specify the
state, trigger, text and test.

**M8 — Whether the header count is the total or the filtered subset is
ambiguous.**
Evidence: L53–54, L157–158, L330–331. Required: define the header count
semantics and whether the card count is filter-independent.

**M9 — Two different navigation-registry functions are named, with unexplained
boolean parameters.**
Evidence: L237 versus L418–419. Required: name the actual public function(s) with
argument meanings, and confirm whether both assertions are needed.

**M10 — The mode-registry tuple format is unexplained.**
Evidence: L353–355. `STATUS_SIMPLIFIED` is never defined, the empty second
element is unexplained, and `ALL_SCREENS` is introduced here for the first time.
Required: document the tuple fields and whether `ALL_SCREENS` derives from the
Simple-only list.

**M11 — Signal payloads and the navigation function's calling convention are
unspecified.**
Evidence: L370 and L169–171. `_navigate_to_target` takes an argument; the signal
is connected directly. Required: state each signal's emitted payload type and how
the connection satisfies the handler's arity.

**M12 — Bulk failure reporting has no specified surface.**
Evidence: L123–124 and L198–199. Required: specify the failure presentation
(modal summary, inline markers, banner) and its test.

**M13 — Toolbar actions with multi-row selection are undefined.**
Evidence: L331–334 with L108. Required: selection cardinality rules for Edit and
Void, and behavior with zero or many selections.

### Nits

- **N1** Sort tiebreaker disagrees: "then by id" (L153) versus "then by
  descending id" (L319).
- **N2** Empty-state strings are quoted inconsistently; the card's "empty
  sentence" is undefined and "N transaction(s)" has no pluralization rule.
- **N3** `ledger` is constructed from an undefined abbreviation (`self.gl`).
- **N4** `cogni_vault` is undefined for a fresh reader.
- **N5** "hash-chained history" is load-bearing justification but never defined
  or linked.
- **N6** One test target is hedged ("if present"), and the focused command runs
  an untouched file.
- **N7** Sidebar position, stack position and `tab_names` position differ
  without a sentence confirming name-based navigation.
- **N8** The no-op `set_simple_mode` versus a test that asserts the call is
  unclear.
- **N9** Truncation location contradicts "no formatting"; the widget should
  ellipsize and the builder pass the full string.
- **N10** `direction` and `amount_display` look redundant.
- **N11** `source` has no described consumer.
- **N12** "Open Questions: None blocking" sits above unresolved contracts.
- **N13** `mark_reconciled`'s signature, return value, failure behavior and
  boolean meaning are under-specified.

---

## Cross-check summary

| Area | Status |
|---|---|
| Intent and scope | Self-contained and clear; alternatives justified. |
| Data contract | Contradicted between halves (M1–M5, N9, N10); count invariant broken (B3). |
| Widget contract | Unbuildable as written (B1, B2, M11, M13); states incomplete (M7). |
| Navigation wiring | Function names and arguments unverified (M9, M10, N7, N8). |
| Ledger semantics | Void/reversal detection and reconciled side effects undefined (B4, M6, N13). |
| Tests | Adequate in shape, circular on the amount helper (M3), hedged on a filename (N6), silent on contradicted fields. |

**Verdict:** the feature half is a well-argued, self-contained specification; the
implementation half is a plausibly scoped file plan that quietly re-decides
several of the feature half's contracts. B1–B4 must be settled in the document
before implementation, because they change constructor signatures, the count
invariant and the ledger accessors the tests must exercise.
