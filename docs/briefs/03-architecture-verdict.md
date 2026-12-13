# Brief 3 — Is the architecture sound?

**Date:** 2026-12-12
**Question:** is the structure sound, and where does it leak?

---

## Verdict

**Not unsound. Unowned.**

Three concepts have a real, enforced single owner, and those parts are better than
most codebases of this size. About eight concepts have no owner at all, and every
gap is bridged the same way: a runtime fallback, a hand-synced registry, or a
comment promising that two modules agree. The problem is not that the design is
wrong. It is that nobody decides where a concept lives, so each one accretes a
second implementation and a fallback until the codebase cannot answer a question
about itself.

That is a fixable condition, and the tree already contains the pattern for fixing
it. This brief names which parts to leave alone, which three concepts to take
ownership of first, and why rewriting `ledger.py` is not on the list.

---

## 1. Who owns what

| Concept | Owner today | Verdict |
|---|---|---|
| Transactions and their hash chain | `GeneralLedger.record_transaction` / `_persist_transaction` (`ledger.py:1520`, `:1727`) | **Real.** Every writer goes through it, including the investment engine, which tags itself with `surface="investment"` instead of writing rows. |
| Accounts and their event chain | `create_account`, `resolve_account_name`, `set_account_label`, `_append_account_event` (`ledger.py:1061`, `:1164`, `:1119`, `:382`) | **Real.** Its own table, its own verifier, its own tests. |
| Notifications | `notification_center.py`, constructed once at `ui_main.py:690` | **Real, and the cleanest module in the tree.** |
| Price | `price_history.py` + `price_fetch.py` + `portfolio_valuation.py`, each opening its own connection and creating its own table | **Vacant.** No single "what is this worth" API. |
| Tax | Ledger (3591–3830), `tax_profile.py`, `tax_parser.py`, `tax_calculator.py`, `investment_tax_feed.py`, `superficial_loss.py` | **Vacant.** The arithmetic lives in the ledger; the profile lives in a second module that also creates the same table with different DDL (`tax_profile.py:78` against `ledger.py:790`). |
| Schema | Three mechanisms in one function: `CREATE TABLE IF NOT EXISTS` (573–816), ad-hoc `PRAGMA table_info` + `ALTER TABLE` (818–856), then `run_migrations` (861–867) | **Vacant.** Version numbers no longer describe the schema; version 1 is "whatever the ad-hoc layer left on this install". Five modules create tables with no versioning at all. |
| Money as text | `currency.format_money` — one owner since 2026-12-12; `ui_main`, `tax_format`, `simple_theme` and `_fmt_native` delegate to it | **Owned.** |
| The database connection | One owner since 2026-12-12: `ledger.open_ledger_connection(db_path, dek_hex)`. `GeneralLedger._connect` and `AuditLogReader` both delegate to it, and audit.py's drifted copy is deleted. | **Owned.** The remaining cost is cosmetic: ~90 call sites outside the ledger still go through the private `_connect` name; making the method public and repointing them is stage-3 work. |
| Screen registration | Five hand-synchronised, string-keyed lists (see §4) | **Vacant.** |

The single sentence that matters: `AGENTS.md` calls the ledger "the single source
of truth for all financial data". It is the source of truth for transactions and
accounts. It is not the owner of its own schema, its own connection, or the money
it displays.

---

## 2. What is correctly duplicated

Two implementations of one concept is a criticism only when it is accidental.

**Keep: the two presentations.** Simple Mode does not re-implement the investment
screens. `simple_investments_tab.py` imports the same forms, pages and engine and
only restyles the container; `simple_sync_tab.py` mounts Pro's `SyncTab`
directly; and a parity test drives every action on both presentations and asserts
the resulting ledger is identical (`test/ui/test_form_parity.py`). The policy is
written down in `simple_mode.py:12–47`. This is the best-executed decision in the
codebase and it should be the model for the rest, not the target of a cleanup.

**Keep: separate merchant and recurring tables** (`ledger.py:703–712`). The
comment states exactly why they cannot be merged — different uniqueness rules,
different confidence denominators.

**Delete, do not keep:**
- Four money formatters (§1).
- `medical_expenses_total`, twice in one class (`ledger.py:3603`, `:3730`), with
  different maths; the second silently wins.
- Two conversions of the same ledger transaction in
  `reconciliation_matcher.py` (`:94–98` sums debits, `:182–184` takes the larger
  side). One is wrong for any multi-line transaction.
- Two copies of the same SQL insert in `_persist_transaction`
  (`ledger.py:1735–1745`, `:1750–1760`). A retry path, not a design.
- `audit.py`'s copy of the connection opener, which has already lost the
  `sqlite_master` probe and the "Invalid passphrase" translation.

---

## 3. Fallbacks: three different things being treated as one problem

### (a) Fallbacks hiding a defect — fix these

| Finding | Where | What it hides |
|---|---|---|
| Two DDLs for `tax_profile`, one declaring `NOT NULL` | `ledger.py:790`, `tax_profile.py:78` — **fixed 2026-12-12**: only the ledger creates it now | `IF NOT EXISTS` turns a schema conflict into a silent no-op; the module that declares the constraint cannot enforce it. A guard test now fails on any table created twice. |
| A divergent second amount formatter, justified as a fallback for an import that cannot fail | `simple_home_tab.py:45–63` against `ui_helpers.py:194` | Net vs gross, opposite sign. It can only run when the program is already broken, and then Home shows different numbers with the wrong sign. |
| `rebind_ledger`'s `setattr` failure swallowed | `ui_helpers.py:422` | A missed rebind means a screen keeps writing to the real ledger during the practice tour. Silent. |
| Integrity checkers filtering corruption lines | `integrity_checker.py:58`, `deep_integrity_checker.py:62` | A passing audit over a damaged database. |
| `getattr(self, "_active_transaction_conn", None)` | `ledger.py:950` | Guards an attribute guaranteed by `__init__` (`ledger.py:535`). Teaches readers that it might be missing. |

### (b) Dead residue — delete opportunistically

The ten `getattr(..., "account_display_label", None)` shims. The method exists
(`ledger.py:1160`), the migration that guarantees it is mandatory (`ledger.py:861`),
and no test anywhere passes a fake ledger — the only `SimpleNamespace` in the UI
tests is a CSV row. All ten branches are unreachable, and every one of them is a
place a real defect can hide.

### (c) Fallbacks doing their job — keep

`schema_migrations`' backup-before-migrate (`schema_migrations.py:114–128`);
`PeriodLockedError` subclassing `ValueError` "so existing handlers still catch it"
(`period_lock.py:29`); logger-and-degrade in `refresh_recurring_candidates`
(`ledger.py:3119`). Those are fallbacks with a stated reason, which is the
difference.

---

## 4. What makes the next feature expensive

Adding one screen today means editing five files that are keyed on **string
equality of a name**:

1. `ui_main.py:777` — import, construct, place. Placement is by literal integer,
   with comments reading `# index 17`, `# index 18` … `# index 24`. Inserting a
   Pro tab in the middle renumbers every Simple screen.
2. `shell_config.py:27–36` — `PRO_TABS` / `SIMPLE_ONLY_SCREENS`, which encodes the
   same ordering as prose.
3. `simple_mode.py:94` — `TAB_MODE_REGISTRY`, whose docstring says the key must
   match `ui_main.BudgetApp.tab_names` exactly.
4. `tour_practice.py:42–66` — `LEDGER_ATTRS`, where you declare whether your class
   calls the ledger `self.ledger` or `self.gl` (some screens use both). Injection
   is by attribute *name*, and `rebind_ledger` walks the Qt tree looking for those
   two names.
5. Styling, if the screen has a Simple variant.

Four of the five are keyed on names, two say so in comments, and the only thing
keeping them in step is one contract test and human care. That is the real reason
"a second view of the ledger" (multi-book, a mobile mirror, per-window state)
would be expensive: every new screen is a fresh chance to silently point at the
wrong object, and the failure is swallowed at `ui_helpers.py:422`.

`index.json` does not help here. It is a generated call-site dump that is already
four days stale, and by construction it cannot see the coupling that matters —
modules calling `gl._connect()` without ever importing `ledger`.

---

## 5. Ranked: what pays for itself

**Tier 1 — a week or less, each one repays immediately**

1. **One money formatter — DONE 2026-12-12.** It now lives in `currency.py` and the
   four former call sites delegate to it (brief 4, step 5). It fixed a wrong-number
   class of bug across eight screens and removed the possibility of two screens
   disagreeing about the same value.
2. **Delete the dead branches.** Ten shims, `_default_amount_fn`/`_fallback_amount`,
   `main.py:65`, the `tax_manager` import, the unused file-encryption functions in
   `crypto_utils.py`. Zero design, about an hour, and each removal straightens a
   reader's path.
3. **Make the connection factory public and singular.** Promote `_connect` to a
   real handle, delete `audit.py`'s copy, and have the investment, crypto, tax and
   price modules take it instead of calling the private method. Roughly 130 call
   sites outside the ledger gain one policy point for pragmas, timeouts and
   read-only mode, and the ledger stops leaking its private surface.
4. **Two twenty-line AST tests:** "no method name defined twice in one class" and
   "no table created with two DDL statements". Both defects in §3(a) would have
   failed on day one, and both are cheap to write.
5. **Fix `AGENTS.md`.** It names a dead module as a key component and calls the
   ledger the source of truth without qualification. It is the first file every
   future reader — and every future agent — opens.

**Tier 2 — pays back in a month**

6. **Collapse the five screen registries into one.** Highest-value structural
   change in the codebase; schedule it after the gate is trustworthy (brief 4).
7. **Split `ledger.py` along seams that already exist.** The template is in the
   tree: `period_lock.py` is 127 lines, pure Python, no Qt, no SQL, with the host
   contract written in its docstring. It was applied to the smallest concern only.
   Cheap extractions, in order: the hash chain → `tx_history.py`; merchant memory
   (2568–3050) → `merchant_memory.py`; tax aggregation (3591–3830) →
   `tax_reports.py`; FX (3852–4067) → `fx.py`. Recurring is already half-extracted
   into `recurring_engine.py`, which proves the pattern works here.

**Tier 3 — do last, or never**

Packaging; deleting `rust_crypto/`; deleting `ADR and Housekeeping/*_legacy.py`
(they will be copied by a naive reader, so this is worth doing); regenerating
`index.json`.

---

## 6. The verdict on rewriting

Do not rewrite `ledger.py`, and do not treat "5,219 lines" as the problem. The
class has three real owners' worth of behaviour and one god-object's worth of
scope, but it is tested, its transaction path is correct, and its size is a
consequence of owning nine concepts properly rather than nine concepts badly.
The fix is to take three concepts *out* — the connection, the history chain and
the tax aggregation — using `period_lock.py` as the shape. That is a month of
work with a safety net, not a rewrite.

The one exception: if `ledger.py` ever needs a second writer (another process, a
mobile mirror, a background importer), do the connection extraction first. That
is the seam that makes a second writer possible at all.

---

## Decisions this brief needs from you

1. Which seam first: the money formatter (user-visible correctness) or the
   connection handle (structural, unblocks everything later)?
2. Is the private-`_connect` call from nine modules acceptable to leave, or is
   that the first thing to fix?
3. Do you want the two AST guard tests, or is one linter rule enough?
