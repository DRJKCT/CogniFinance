# Stage 7 — Critic Review (Consolidated)

**Target:** `docs/designs/simple_review_queue.md`, feature half (lines 1–303)
**Reviewers:** design critic, structural, style
**Standards:** `feature-spec-standard` is not shipped in this package; reviewers
applied their persona criteria plus the project's recorded direction and code.

**Verdict: the problem statement is accurate and the alternatives are
well-formed, but the chosen shape fails its own goals.** The queue cannot empty
because of voided rows, “reviewed” silently means the ledger's cleared flag,
marking a phone-scan row breaks the mobile-to-bank merge, first open lists the
whole ledger history, and the registration plan turns two green tests red while
claiming they stay green.

---

## Blockers

### B1 — The queue includes rows no action can remove, and Void makes it grow

**Reviewers:** design, structural, style.

The design defines the queue as “every unreconciled transaction” and pins its
count to `ledger.get_unreconciled_transactions()`. That method is a raw flag
filter:

```python
def get_unreconciled_transactions(self) -> List[Transaction]:
    with _state_guard(self):
        return [t for t in self.transactions if not t.reconciled]
```

`void_transaction` inserts the reversal with `reconciled = 0` and marks the
original `is_voided = 1`; both remain in `self.transactions`. `mark_reconciled`
refuses both (returns False with only a log line), `void_transaction` refuses
both, and `edit_transaction` refuses both. So CUJ 4 (“the row leaves the queue”)
is false twice: the voided original stays, and the reversal is added. Each
correction permanently adds two unresolvable rows, reproducing exactly the
“queue that cannot empty” failure used to reject Alternative D.

`money_data` already excludes the closed pair and counts it as `hidden`; the
test corpus states the rule as a contract. The design ignores both.

**Required change:** define an explicit eligibility predicate (exclude
`is_voided` and `reverses_tx_id`, count them), expose it as one ledger query used
by the screen, the Money card, Overview and the tests; replace the
`get_unreconciled_transactions()` tie-out with tests that void a row and assert
the queue shrinks and stays empty; state the post-void count change in CUJ 4.

### B2 — “Reviewed” is defined as `reconciled`, a different claim with a hidden fan-out

**Reviewers:** design, structural, style.

The design asserts the flag “already expresses 'a human has confirmed this
row'” and that reusing it means “no change to Pro Mode”. The ledger's own
docstring says the opposite: the flag is the cleared-balance basis, and the
Reconciliation tab records a written decision against a quick mark-as-reconciled
shortcut.

Marking from Simple:

- changes Pro's “cleared so far” figure, the reconciliation difference and the
  error search;
- removes the row from the matcher's candidate pool;
- promotes merchant drafts and refreshes recurring evidence;
- changes the Overview/report unreconciled count;
- makes the row non-editable and non-voidable, and the recovery (“Reopen Last
  Period”) lives on the hidden Reconciliation tab.

`simple_mode.py` also says a silent fan-out is a bug, not a simplification.

**Required change:** either state “mark reviewed means mark cleared”, disclose
the fan-out before it happens, cite and argue against the prior in-code
decision, and add an Unmark action; or take the state decision to the owner as a
real `reviewed` state (a schema decision) instead of asserting it.

### B3 — Marking a phone-scan row breaks the mobile-to-bank merge

**Reviewer:** design.

CUJ 1 puts a phone scan in the queue and marks it reviewed. Mobile rows are
exactly the rows the merge path needs unreconciled: the merge edits the pending
mobile row, then reconciles the result. `edit_transaction` refuses reconciled
rows, so “Simple user reviews the phone row, then imports the bank statement”
produces a guaranteed merge failure. The bank line was consumed by the suggested
match, so it is not posted, and the failure appears only in the post-import
summary, with a remedy that Simple Mode cannot reach.

**Required change:** exclude `android_` rows from markable review until they are
merged (a distinct “waiting for its bank line” state), or make the merge path
tolerate a reconciled pending row; add a test for review-then-import.

### B4 — The future import/model claim is not supported by the row contract

**Reviewers:** design, structural.

The design says it is “the verification surface that any future import
improvement, including a local model, must feed before it can be trusted” and
“the destination for rows”. But `ReviewRow` is keyed on a post-write `tx_id` and
carries no run id, producer identity, validation state, reason or source span.
The governing brief requires a pre-write surface with a line census and closed
row states, and explicitly asks to reuse the reconciliation matcher rather than
invent a second review engine — which this design declines without arguing.

**Required change:** either narrow the claim to a post-write cleanup queue and
name the pre-write worksheet as a separate future surface, or extend the row
contract now with producer/run id, validation state, reason and a non-ledger row
reference; record any override of the brief with the owner.

### B5 — The registration plan fails green tests and the gates claim is false

**Reviewers:** structural, design, style.

- `simple_mode.py` registration fails `test_no_extra_registry_entries`: the
  registry is for the 17 Pro tabs only, and no Simple-only screen is registered.
- Inserting the sidebar entry after Money fails
  `test_simple_main_destinations_come_first`, which pins the first seven labels
  (`Home, Money, Plans, Reports, Investments, Taxes, Mobile Sync`).
- `_refresh_current_tab` builds its map with eager attribute access; the fake in
  `test_settings_cross_mode.py` has no `tab_simple_review`, so that test breaks.
- `test/ui/test_app_smoke.py` has a hard-coded tab tuple that the design says
  needs no change; the new tab would simply not be covered.

**Required change:** drop the registry edit, pin the exact sidebar slot (after
Mobile Sync), enumerate every existing test whose expectations move, and replace
“both gates stay green” with the expected change set.

### B6 — First open lists the whole ledger history; no baseline, scope or cap

**Reviewers:** design, structural.

Simple Mode is not the default and nothing in the product marks rows reviewed
today, so every existing Simple user's first open shows their lifetime
transaction count, newest first, with per-row confirmation and no page limit.
The upstream brief already said per-row confirmation at this volume is not
review. The design has no baseline, date scope, “mark all shown”, or batch
verdict.

**Required change:** define the baseline (rows since the last review/import, or
per-import runs), cap the rendered list using the existing Money pattern
(`limit` + “Showing X of Y” + show-more), show a batch verdict with counts by
source, and test a seeded 500-row queue.

### B7 — Period-locked rows are unhandled and every action on them is refused

**Reviewers:** design, structural.

`ReviewRow` omits `locked`, which `money_data.TxRowData` already carries. For a
locked row, `mark_reconciled` raises `PeriodLockedError` instead of returning
False; `void_transaction` and `edit_transaction` return lock messages. All three
actions are refused permanently, and the recovery (“Reopen Last Period”) is on
the hidden Reconciliation tab. As specified, the bulk loop would raise on the
first locked row instead of reporting it.

**Required change:** carry `locked`, disable the actions with the reason, define
the lock state and recovery path (or exclude locked rows with a count), and
catch `PeriodLockedError` in the batch.

---

## Majors

- **M1 — A second row model duplicates `money_data`** and drops `locked`,
  `edit_kind` and `is_split`, which the actions need. `account`, `category`,
  `direction`, `amount_display` and `now_fn` are underspecified or dead. Reuse
  `TxRowData` and the existing helpers instead.
- **M2 — Three counts of “waiting for review”** (Overview/report, `ReviewData`,
  Money card) with no single owner; once voided rows are excluded they will
  disagree. Name one owner and one query.
- **M3 — Bulk mark runs a full recurring scan per row** on the UI thread, because
  every `mark_reconciled(True)` triggers recurring detection. Needs a batched
  ledger entry point or one deferred post-batch refresh, with progress and a
  measured test.
- **M4 — The loading/error states are theatre.** `get_unreconciled_transactions`
  is an in-memory read that cannot fail, while the real refusals (voided,
  locked) are not representable: `mark_reconciled` returns False with no message
  and raises for locks. Define a per-row outcome type (ok / refused-with-reason /
  raised).
- **M5 — `source` is a third copy of string sniffing.** `android_` already
  exists in two modules; `rejected::` ids will read as “imported”. Expose
  producer identity from its owner or drop the field.
- **M6 — Row reasons and provenance are missing.** The brief requires counts,
  reasons, a closed set of row states and a “cannot validate” state; the row has
  none of them. A three-value source hint is not provenance.
- **M7 — No Unmark and no bulk disclosure.** A select-all bulk mark with no
  reverse inside Simple and no before/after count violates the Simple Mode
  fan-out rule and leaves misfires with no recovery.
- **M8 — The reconciliation control list is stated three times**, and the
  alternatives attribute “Rejected by author” six times without a link or a
  technical trade-off; “audit-friendly” is a slogan in place of a property.
- **M9 — No Risks & Limits section.** The real failure modes — voided rows,
  bool-only refusals, period locks, count drift — are not listed with
  mitigations.

## Nits (consolidated)

- Terminology drift: “reviewed” vs “unreconciled”, four names for the Money
  card, three for the amount helper, three empty-state strings, two sort
  tiebreaks, “ledger” vs `self.gl`.
- `reconciled` field is always false (“kept for type clarity”) and the two
  halves disagree on its presence.
- “With no silent failures” and “cannot disagree / cannot go stale” are absolute
  claims the stated implementation contradicts.
- `cogni_vault`, “hash-chained history” and “window floor” are undefined for a
  fresh reader.
- Mixed bullet/label styles; CUJ acronym defined nowhere.
- The import-complete message still points users to the hidden Transactions tab;
  if this screen is the destination, that message should be rewired.

## What survives

The Problem section is accurate and evidenced; the rejection of a schema change
and hard delete is sound; reusing `MoneyEditDialog` with its `full_editor_fn`
seam is correct; and the Alternatives table is genuinely considered. A
re-scoped post-write queue is defensible once the eligibility predicate, the
`reconciled` semantics, the mobile-merge interaction, the registration tests and
the backlog behaviour are settled.

---

**Reviewer limitations:** no tests or app runs were performed (read-only); the
gate-break findings are derived by reading assertions and the shell's eager
attribute access; the Simple Money UI tests and theme helpers were not audited in
detail.
