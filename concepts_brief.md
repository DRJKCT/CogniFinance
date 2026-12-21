# Simple Home: making report information visible without a dashboard

* **Author:** DRJKCT
* **Date:** 2026-12-18
* **Status:** brainstorm complete; no code changed

## Overview

The complaint is that Simple Mode's Home screen feels limited and that report information should
be visible without opening the Reports tab and choosing from its pull-downs. The first proposal
was a 53×7 day-grid timeline; that was rejected as a new visualization. The corrected question is
about **visibility of existing report content**, not a new chart type.

Six review lenses examined that corrected idea. Their finding is that the visibility problem is
real but misattributed: Simple Reports is already a permanent sidebar entry one click from Home,
and its statement half already defaults to January 1 through today. What is actually broken is
Home's own pointer to it — the spending card's `Reports ›` link targets the Pro screen name, so
Simple Mode hides it — and the Reports screen itself shows two different periods side by side
(year-to-date statement, current-month chart) with no label saying so. A new Trends card would
add a second number surface, a sixth card to a full grid, and a multi-month aggregation on the
quick-add path, without fixing those defects.

## Analysis

### The premise, corrected

- Simple Reports' default statement is year-to-date: `report_start_edit` defaults to Jan 1 of the
  current year and the end to today. Reaching it is one sidebar click, with no pull-down touched.
- The chart half defaults to "Current Month". One screen therefore shows a year statement and a
  month chart together, unlabeled. That inconsistency is the likely source of the "limited /
  behind controls" feeling.
- Home's spending card already tries to link to Reports, but its target string is `"Reports"` (a
  Pro screen). `_sync_links` hides links whose target is not in the current sidebar, so in default
  Simple Mode the link is invisible; with advanced screens on it opens Pro Reports while the
  sidebar's "Reports" opens Simple Reports. The accounts card's `"Accounts"` link has the same
  defect.
- No test pins the real link target; the existing test injects a hand-written reachable set.

### Why a Home Trends card is not the answer

1. **It treats distance as the problem.** Reports is one click away; the pointer that would
   connect Home's number to the statement is hidden by a wrong target.
2. **The Home grid is full.** Row 1: spending + accounts; row 2: recent + quick-add + budget. A
   sixth card either adds a row (pushing quick-add, the screen's only write, below the fold at
   the 900 px floor) or narrows an existing card.
3. **There is no reusable report data API.** `ChartFactory` draws and computes inline; the
   statement builders are period-shaped. A Home series would be a new aggregation beside the
   existing Home/Money/chart netting paths, which already disagree about void handling.
4. **The chart factory is not mini-ready.** It drops months with no activity (so February can
   sit next to December), defaults to `datetime.now()` rather than Home's injected clock, and
   `Sparkline` cannot represent signed two-series data (it clamps negatives and has no zero
   baseline).
5. **Cost lands on the wrong path.** Home already refreshes twice per quick-add and on every
   data change; a 12-month series means 12 full transaction-list copies unless a single-pass
   series is built, and a matplotlib canvas would be destroyed and rebuilt on every refresh.
6. **Phase and duplication.** The project is feature-complete and tightening; a second number
   surface must not drift from Reports, and the Simple contract requires the same number, not a
   restatement.

### The smallest changes that actually improve visibility

1. **Repoint the two links.** `"Reports"` → `"Simple Reports"` and `"Accounts"` → `"Simple
   Money"`. One literal each. Add a red-first test that every Home link target is reachable in
   default Simple Mode (using `shell_config.is_reachable`).
2. **Make Reports' two halves agree.** Default the chart timeframe to Current Year so the
   statement and the chart describe the same period.
3. **Add one muted line inside the existing spending card.** Year-to-date spend plus the same
   period last year, from the existing statement comparison; no new widget, no new money
   renderer.
4. **Collapse the double refresh.** `_after_quick_add` should not call `refresh()` and then
   trigger `_refresh_all_data` back into `refresh()`.

If a year *visual* is still wanted after those, the only defensible version is a single-series
signed mini-chart fed by one 12-slot series built in `home_data` (zeros included, window from the
injected `now`, base currency), painted by one small QPainter widget created once and updated via
`set_data`. That is a separate, later slice; the series contract lands first.

## Goals vs. Non-Goals

### In scope

- Make the existing report information easy to reach from Home.
- Fix the hidden/mistargeted links and the inconsistent default periods in Reports.
- Add engine-owned year-to-date context to the existing spending card.
- Remove the duplicate refresh on quick-add.

### Out of scope

- A 53×7 day grid, heatmap, day panel, or any new Home card.
- A second report engine, a second number surface, or a new dashboard.
- Matplotlib on the Home refresh path; any new interactive painted widget.
- Story engine, animation, LLM, network calls, schema changes, new screens.
- Day-level editing or voiding from Home.

## Alternatives Weighed

| Alternative | Verdict |
|---|---|
| 53×7 year grid with month bars and day panel | Rejected: contradictory scope, additive density, ambiguous empty cells, duplicates Reports and Money, fourth netting path. |
| Compact "Trends" card on Home (new chart) | Rejected for now: second number surface, no reusable data API, refresh cost, layout displacement; revisit only after the link/period/summary fixes and with a shared series owner. |
| Reuse `Sparkline` for a year trend | Rejected as-is: unsigned, scale-free, clamps negatives; a new signed painter would be needed. |
| Fix the links, unify the Reports period, add one summary line | Chosen: smallest changes that deliver the visibility goal with no new surface. |
| Year view stays in Simple Reports | Chosen for trend and year questions; discovery is the sidebar plus a working Home link. |
| Day detail stays in Money | Chosen: Money already groups by day and owns edit/void/lock/history. |

## Key Decisions & Staging for Next Steps

- Do not add a Home Trends card or lattice in this phase.
- Ship the link fixes with a reachability contract test first.
- Align the Simple Reports chart default with its statement default (Current Year).
- Add the YTD/same-period-last-year line to the existing spending card.
- Collapse the double refresh.
- If a visual is later justified: one Qt-free series builder in `home_data` (12 fixed slots,
  injected clock, base currency), one small signed painter created once, and a tie-out test
  against the statement totals. Do not reuse `ChartFactory` widget plumbing from Home.
- Readiness dissent, recorded: the painted card is shippable in roughly 250–350 lines across
  three files (`home_data.py` +60, `simple_home_tab.py` +90, a new test module +120) after the
  link fix. Conditions from that lens: one `get_transactions` pass bucketing Revenue `cr-dr`
  and Expense `dr-cr` (not 12 report calls), a **new** signed two-series painter (Sparkline is
  unsigned and clamps negatives), zero-activity months rendered as zero slots, window from the
  injected `now`, future-dated rows excluded, base-currency labels via `_base_money`, colours
  read from `self._theme` on every refresh, and no cached ledger-derived objects (the tour's
  practice-ledger swap asserts none remain). Mandatory tests: month buckets tie to the ledger's
  report, January shows one slot, empty ledger shows a sentence not a glyph, gap months are
  zero slots with period text, the link target is `"Simple Reports"` and reachable, and a dark
  mode refresh changes the glyph colours.
- Do not reuse `ChartFactory` for Home: it draws its own title/legend/rotated ticks, needs a
  seven-key theme dict, drops empty months, and would put a matplotlib canvas draw on every
  refresh. `graphs.py` changes are out of scope.


## Second iteration: hybrid Budget card + timeline (2026-12-18)

Analysed concept: replace the standalone Budget card with a wider hybrid — current-month budget
status on top, a 12-month budget-vs-actual strip below, using the free stretch row.

### What holds up

- The **top half** is the right content and already exists; it answers "where do I stand".
- Relocating the card to a full-width row is structurally cleaner than squeezing 12 bars into its
  current 3-of-12 slot, and it uses the free `rowStretch(3, 1)` space without pushing quick-add.
- Past **assignments** do persist: `sql_budget_ledger` is an append-only event log with a month
  index, so a single batched read (`get_all_budgets`) can supply the budgeted side cheaply.

### Why the hybrid as described is not worth building now

1. **Three "budget" meanings and two "actual" meanings.** The current card shows `available`
   (assigned + carried-in), `left_to_assign` is income minus assignments, and a strip's
   "budgeted" would be net assignment — different quantities. "Spent" is linked-envelope
   spending only, while the spending card shows all expense accounts, so the two numbers on one
   screen would disagree without a reconciliation line.
2. **The history is recomputed, not recorded.** Envelope name, linked account, rollover policy
   and active flag are current-state only. Archiving an envelope, changing its link, or changing
   the policy silently rewrites past months. A "history" strip cannot promise stability.
3. **Cold start and empty states.** Months before budgeting existed, months with no assignment,
   untracked envelopes, and the partial current month each need a different rendering; a new
   user's strip would be mostly empty or falsely "overspent".
4. **Cost.** Building the series by calling `budget_summary.summarize` twelve times multiplies
   the most expensive read on Home: roughly 3–3E SQLCipher connections per month and
   `E × (M+1) + 1` full transaction passes, times twelve, on a refresh path that runs twice per
   quick-add. A correct version needs a new batched series owner and a call-count budget.
5. **Layout and interaction.** Twelve labelled bars do not fit the 3-column card; a full-width
   relocation changes the grid (Add transaction widens, stretch moves to a new row). A past
   column cannot link to Plans at that month (Plans opens at today), and the existing link tests
   do not pin Home targets.
6. **Phase and duplication.** This is a new data surface on the landing screen in a
   feature-complete/tightening phase, duplicating a current-month figure and creating the only
   budget-history surface, with its link pointing at a single-month screen.

### If it is ever built, the non-negotiable contract

- New Qt-free `budget_series` owner built on one `get_all_budgets` read plus one actuals pass;
  never a loop over `summarize`. Ledger supplies facts, the series module defines the month
  window and named columns, `home_data` reshapes, the widget only paints.
- One named budget column (`funds` = assigned + carried-in) used by **both** halves, and
  "actual" = the ledger `expense_total`, so the strip and the spending card cannot disagree.
- Explicit ordered month list from the injected clock (current + previous 11, no future), with
  `is_current` and `through_day` on the partial month; no wall-clock reads.
- Per-month state (`no_plan`, `untracked`, `no_data`, `over`, `under`), one scope sentence, and
  an empty state that suppresses the strip below a history threshold.
- Base-currency `Decimal` in data; formatting at the widget via the ledger base currency; theme
  colours read on every refresh.
- Relocate the card to row 3 spanning 12 columns, widen Add transaction to 6, move the stretch to
  row 4; keep the `budget_card` attribute and the "N of M envelopes" scope line for the tour.
- Degraded path: if the series raises, keep the current-month card and hide the strip; log window
  and envelope count. Mandatory tests: tie-out against the engine, window across a year
  boundary, unbudgeted month, empty ledger, JPY formatting, dark mode, quick-add refresh,
  raising engine, and a call-count performance assertion.
- Honest effort: 2–3 days done properly; the naive twelve-summary version is fast to write and
  freezes the UI.

### Recommendation

Do not build the hybrid as described. Do the small fixes first: repoint the two links, collapse
the double refresh, and use the free space to show more of the existing envelope list (the
current limit is four). If a pace signal is wanted, add one funded-total field to
`budget_summary` with a tie-out test and show one muted line. If a budget history is still
wanted after that, build it under the contract above, on Plans or Reports first, not as a Home
dashboard.

## Third iteration: three-layer financial summary (2026-12-18)

Analysed concept: replace Simple Home's summary with a big-number snapshot (net worth, cash
available, left to spend, versus last month), one primary graph (3-6 month trend or money-in/out
bars), and a 3-5 item milestone/upcoming timeline.

### Verdict

Decline the three-layer redesign. It is a dashboard with the word removed: layer 1 already ships
(the spending hero number, account balances, envelope remainders), layer 2 ships in embryo (the
existing per-day Sparkline), and layer 3 has no data owner at all.

### Why

1. **Three of the four proposed figures have no engine call.** Net worth exists only as a chart
   routine that includes accounts Home deliberately excludes and drops empty months; cash
   available exists only as per-account rows with no total; "versus last month" has no prior
   field or comparison call; "left to spend" is not `left_to_assign` and collides with two
   existing "left" labels.
2. **The graph has no legal data owner.** `ChartFactory` computes its own series from live
   transactions (a second/third netting path) and defaults to the wall clock; reusing it would
   drift from the spending card, and no fixed-slot series exists.
3. **The timeline cannot be true.** Income recurrence is not detected, statement balances have
   no due date, and confirmed recurring patterns are expense-only, manually promoted, go stale
   after a missed charge, and live behind a Pro screen marked "not simplified". Rendering drafts
   would promote what the engine deliberately refuses to promote.
4. **Three layers answer three different questions.** Position, trend and causality are peers,
   not a hierarchy; the user must do the synthesis the design claims to remove, and the
   five-second read is one number plus one state sentence.
5. **Layout and phase.** The free space is below the fold at the 900 px floor; a full-width
   3-band stack pushes Quick Add (the only write) below the fold. The project is
   feature-complete and tightening, and the previous iteration's cheap fixes have still not
   shipped.
6. **Duplication and loss.** It duplicates spending/accounts/recent and loses the netting
   tooltip, top categories, per-account native currency and owed states, and Recent activity.

### Smallest version that actually answers the question

1. Repoint `"Reports"` → `"Simple Reports"` and `"Accounts"` → `"Simple Money"`, with a
   red-first reachability test for every Home link target.
2. Default the Simple Reports chart to Current Year so it matches its own statement.
3. Add one muted YTD/same-period-last-year line inside the existing spending card.
4. Collapse the double refresh (guarded, so the direct and shell triggers both remain for their
   different situations).
5. If a trend visual is still wanted: widen the existing Sparkline to 3-6 month-end points
   (one new field on `SpendingCard`, window from the injected clock, zero slots, one tie-out
   test) — no new card, painter, layout or tour change.

Build the milestone/upcoming timeline only after a scheduled-payment model exists in the ledger
(a data-model project, not a Home card).

## What shipped (2026-12-18)

Card `t_j6vx7zm9` was approved through the board workflow with a separate reviewer:

- Home's spending card links to **Simple Reports** and the accounts card to **Simple Money**, with
  a red-first test asserting every registered Home link target is reachable in default Simple
  Mode.
- Simple Reports' chart default is **Current Year**, matching its year-to-date statement.
- The existing spending card gained one muted **year-to-date / same-period-last-year** line,
  tied out against `monthly_income_expense_report` on a real ledger with a refund and a void.
- The **double refresh** is guarded: a quick-add refreshes Home once, while the direct refresh
  still serves standalone use and an external `data_modified` still refreshes.

Final gates after the change: **1173 non-UI passed / 35 skipped**, **568 UI passed**, exit 0.
Board: 67/67 cards done, nothing in review.

Not built, and recorded as deliberately out of scope: the 53×7 lattice, the hybrid
Budget/timeline card, and the three-layer summary with a net-worth hero or milestone timeline.
The optional next step, if the Home year view still feels thin, is to widen the existing
Sparkline to 3–6 month-end points using one new defaulted field on `SpendingCard` — no new card,
painter, layout or tour change.

### Open questions

1. Is "how was last month?" or "how is this year going?" the question Home should answer better?
2. Should the existing spending card gain a month switcher (reusing the Plans stepper), or is the
   YTD line plus working links enough?
3. Is a day-scoped Money view acceptable as the place to inspect a single day?
