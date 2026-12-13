# Investments / Crypto UI safety net

Drives the real Pro tab (`InvestmentsAndCryptoTab`) and the real Simple tab
(`SimpleInvestmentsTab`) against a real `GeneralLedger` on a real SQLCipher file in a
temp folder, with Qt on the offscreen platform. Both halves of both screens (Investments
and Crypto) are covered.

## Run

    pip install pytest          # PyQt6, sqlcipher3 etc. are already your app's requirements
    python -m pytest test/ui -q
    python -m pytest test/ui -q -s -k gap_report      # where Pro and Simple differ today
    python -m pytest test/ui -q -rs                   # any scenario skipped as a declared gap

Run it from the project root. The folder holding `investment_engine.py` is found
automatically by walking up from `test/ui`. If your layout differs, set `COGNI_ROOT` to
that folder.

## Files

| File | Job |
|---|---|
| `conftest.py` | offscreen Qt, project path, temp ledger, message-box and dialog recorders, fails a test if an exception escapes inside a Qt slot, and fails (rather than hangs) on any message box or modal dialog a test didn't prepare for, and turns card animations off so every test sees a settled screen |
| `ui_support.py` | ledger/seed helpers, table reader, stand-in CSV rows |
| `ui_drivers.py` | the only code that knows each shell's layout. Investments and crypto actions run unchanged on both screens. A shell's crypto handlers are chosen by shell (`_crypto_handler_style`), not by guessing from attribute names |
| `test_investments_ui.py` | behaviour scenarios, mostly run on both shells (investments and crypto) |
| `test_ui_parity.py` | declared capability table per shell + classification of every public engine method |
| `test_csv_shared_poster.py` | the same CSV rows through Pro and Simple on two fresh ledgers must leave identical state; pins the one sentence per shell that is allowed to differ |
| `test_valuation_display.py` | pins Pro's market-value wording, tooltips and colours |
| `test_investment_forms.py` | the shared action forms tested directly (outcomes, reset, lot-picking flow, theming), plus what each screen does with a result. Includes every crypto form: validation, outcomes, the reward price confirmation, the lot picker on a crypto sell, and each screen opening each crypto action on the shared form |
| `test_slide_cards.py` | the slide-in card layer on its own (stacking, back, scrim, Esc, resizing, the animation switch and interrupted animations) and Simple's use of it for the Investments half: every action on a card, the More card and what it opens, themes |
| `test_pro_layout.py` | the Pro layout for both halves: the toolbar and what each button opens, the inner tabs and what is on them, dialog behaviour (closes on success, stays open on a refusal), preselecting the selected holding, and the open-lots pane. The crypto half has no scroll wrapper |
| `test_investment_rows.py` | the Qt-free row builders for every table (realized, distributions, holdings, superficial losses, affiliated purchases, and the crypto holdings and realized rows): each variant pinned with fixed text, tooltips and tones |
| `test_investment_pages.py` | the shared pages tested on a real engine with hand-checked numbers, the same views on both screens, and how each screen places and themes them. Includes the crypto holdings, lots and realized pages |
| `test_setup_forms.py` | the setup forms (add holding, holding settings, brokerage account, affiliated purchase, CSV import settings) and the confirm-first rule, with fixed expected values |
| `test_form_parity.py` | every investment action entered on Pro and on Simple must leave the same ledger and the same messages |
| `test_investment_support.py` | the shared Qt-free module: helpers, CSV row routing (with a recording fake engine, no ledger), valuation wording, and that both screens use it instead of private copies |
| `test_crypto_extras.py` | Phase 6 behaviour the shared tests don't pin: how a per-unit cost is shown (4 decimals; a cheap token keeps 8), the transfer rules (a cash fee is refused, a wallet with no holding is refused in plain words, an in-kind fee is a loss of its cost), a reward priced from history (the price's own currency is converted, a missing rate is refused, a typed value never asks), the add-wallet / add-holding edges, and screen behaviour (selection that follows its holding across wallets and when rows reorder, dialogs and cards opening on the selected holding, the Simple More card, the old modal crypto dialogs being gone) |

## Reading a failure in test_ui_parity.py

* "Pro/Simple drifted from the table": a shell gained or lost a capability. Update
  `CAPABILITIES` on purpose.
* "InvestmentEngine/CryptoEngine changed": a public method was added or removed. Classify
  it in the engine map and decide whether either shell needs a screen.

## Habits worth keeping

* Use fixed expected numbers, not "Pro equals Simple": the forms are shared, so both
  screens are wrong together.
* A symbol (or asset) held in two accounts (or wallets) needs the account named in engine
  calls.
* Qt keeps a selected row by index, so test selection with rows that move (see
  `test_pro_selection_follows_its_holding_when_the_rows_reorder`).
* A real ledger already has a "Checking Account"; don't assume the first cash account in a
  combo is the one the test created.

## What this does NOT cover

* How anything looks: colours, spacing, fonts, animations, Windows rendering.
* Your real database, real settings, or the network (price refresh is not exercised).
* The file picker, the column-mapping dialog and the background import thread. CSV tests
  call the poster function each shell hands to the importer.
* Period locks and other ledger features outside the investment paths, apart from the
  wording Simple swaps in for a locked-period refusal.
* Exact wording of messages. A few behaviours differ between shells (e.g. cancelling the
  lot picker is silent on Pro and shows a warning on Simple); the tests assert only that
  nothing was recorded.
