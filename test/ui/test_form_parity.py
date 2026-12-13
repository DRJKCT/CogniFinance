"""
test_form_parity.py -- the same actions, entered on Pro and on Simple, must
leave the same ledger and say the same things.

Both screens now host the same forms, so this is the check that hosting them
differently (inline boxes vs dialogs) changes nothing that is stored or
reported. It covers every action, several accounts and all three cost-basis
methods, plus the cases that must be refused or cancelled.
"""
import ui_support as S
from ui_drivers import FACTORIES

JAN, FEB, MAR = "2026-01-05", "2026-02-05", "2026-03-05"


def _seed(gl):
    S.seed_investment_accounts(gl, "TFSA")
    S.seed_holding(gl, "AAPL", account="Default", method="FIFO")
    S.seed_holding(gl, "AAPL", account="TFSA", method="ACB")
    S.seed_holding(gl, "XYZ", account="Default", method="SPECIFIC")


def _script(sh):
    """Every action, with a few that must not succeed. Returns what each said."""
    out = []
    add = lambda label, outcome: out.append((label, outcome.ok, outcome.problems))
    add("buy AAPL default", sh.buy("AAPL", JAN, 10, 10, fees=1))
    add("buy AAPL tfsa", sh.buy("AAPL", JAN, 5, 12, account="TFSA"))
    add("buy XYZ lot 1", sh.buy("XYZ", JAN, 10, 5))
    add("buy XYZ lot 2", sh.buy("XYZ", FEB, 10, 8))
    add("buy bad number", sh.buy("AAPL", FEB, "abc", 10))
    add("sell fifo", sh.sell("AAPL", MAR, 3, 15, fees="0.5"))
    add("sell acb", sh.sell("AAPL", MAR, 2, 20, account="TFSA"))
    add("sell specific", sh.sell("XYZ", MAR, 4, 9, lots={FEB: 4}))
    add("sell specific, backed out", sh.sell("XYZ", MAR, 2, 9, lots={}))
    add("sell too many", sh.sell("AAPL", MAR, 99, 15))
    add("income dividend", sh.income("AAPL", MAR, "5.50", withholding="0.50"))
    add("income interest", sh.income("AAPL", MAR, "1.10", dist_type="interest", account="TFSA"))
    add("income roc", sh.income("AAPL", "2026-03-10", 2, dist_type="return_of_capital"))   # after the sales: the engine requires it
    add("income no amount", sh.income("AAPL", MAR, ""))
    add("drip", sh.drip("AAPL", MAR, 3, "0.25", dist_type="dividend_eligible", withholding="0.30"))
    add("split", sh.split("AAPL", "2026-03-20", 2, 1))
    add("split bad ratio", sh.split("AAPL", "2026-03-21", 2, "x"))
    add("undo", sh.undo("AAPL", account="TFSA"))
    return out


def test_every_action_leaves_the_same_ledger_and_the_same_messages_on_both_shells(tmp_path, ui_env):
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    gl_a, gl_b = S.make_ledger(tmp_path / "a"), S.make_ledger(tmp_path / "b")
    _seed(gl_a)
    _seed(gl_b)
    pro = FACTORIES["pro"](gl_a, ui_env)
    simple = FACTORIES["simple"](gl_b, ui_env)
    said_pro, said_simple = _script(pro), _script(simple)
    assert said_pro == said_simple
    assert [ok for _l, ok, _p in said_pro].count(False) == 4        # a bad number, too many units, no amount, a bad ratio
    assert S.ledger_state(gl_a) == S.ledger_state(gl_b)
    # one signal per action that recorded something; none for refusals or for backing out of the lot picker
    assert pro.data_modified_count == simple.data_modified_count == 13


def test_the_two_screens_read_the_same_after_the_same_actions(tmp_path, ui_env):
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    gl_a, gl_b = S.make_ledger(tmp_path / "a"), S.make_ledger(tmp_path / "b")
    _seed(gl_a)
    _seed(gl_b)
    pro, simple = FACTORIES["pro"](gl_a, ui_env), FACTORIES["simple"](gl_b, ui_env)
    _script(pro)
    _script(simple)
    pick = lambda rows: sorted((r["symbol"], r["account"], r["qty_held"], r["cost_basis"]) for r in rows)
    assert pick(pro.holdings_rows()) == pick(simple.holdings_rows())
    key = lambda rows: sorted((r["symbol"], r["realized_gain"]) for r in rows)
    assert key(pro.realized_rows()) == key(simple.realized_rows())


def _setup_script(sh):
    """The setup actions Simple gained (add holding, method, price currency), entered the same way on both."""
    out = []
    add = lambda label, o: out.append((label, o.ok, o.problems, [i.split(":")[0] for i in o.infos]))
    add("add holding", sh.add_holding("MSFT", method="ACB", price_currency="USD"))
    add("add duplicate", sh.add_holding("MSFT"))
    add("add no symbol", sh.add_holding(""))
    add("buy", sh.buy("MSFT", JAN, 4, 100))
    add("buy again", sh.buy("MSFT", FEB, 6, 120))
    add("method to FIFO", sh.change_method("MSFT", "FIFO"))
    add("method unchanged", sh.change_method("MSFT", "FIFO"))
    add("currency", sh.set_price_currency("MSFT", "eur"))
    add("currency bad", sh.set_price_currency("MSFT", "dollars"))
    add("currency cleared", sh.set_price_currency("MSFT", ""))
    return out


def test_the_setup_actions_leave_the_same_ledger_and_say_the_same_things_on_both_shells(tmp_path, ui_env):
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    gl_a, gl_b = S.make_ledger(tmp_path / "a"), S.make_ledger(tmp_path / "b")
    pro, simple = FACTORIES["pro"](gl_a, ui_env), FACTORIES["simple"](gl_b, ui_env)
    said_pro = _setup_script(pro)
    said_simple = _setup_script(simple)
    simple.tab.cards.clear()                                             # a refusal leaves its card open
    # the shells differ in WHERE a success is acknowledged (Simple says "Recorded"/"Saved"), not in what happened
    strip = lambda said: [(label, ok, problems) for label, ok, problems, _infos in said]
    assert strip(said_pro) == strip(said_simple)
    assert [ok for _l, ok, _p, _i in said_pro].count(False) == 3         # a duplicate, no symbol, a bad currency
    assert said_pro[6][3] == said_simple[6][3] == ["No change"]          # "already uses FIFO" is information, not an error
    assert S.ledger_state(gl_a) == S.ledger_state(gl_b)
