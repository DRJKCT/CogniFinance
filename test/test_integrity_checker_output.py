"""
test_integrity_checker_output.py -- the integrity checkers must report what the
test run actually did.

Two things used to make the report lie: the corruption lines were filtered out of
the output before anyone saw them, and exit code 0 was treated as success even when
no tests ran. These tests pin the interpretation, not the process handling.
"""
import integrity_checker
from integrity_checker import build_pytest_command, evaluate_run


def test_a_corruption_line_is_a_failure_not_noise():
    lines = [
        "collected 4 items",
        "test_x PASSED",
        "hmac check failed on page 3",
        "4 passed in 2.0s",
    ]
    ok, summary = evaluate_run(lines, 0)
    assert not ok
    assert "corrupt" in summary.lower() or "hmac" in summary.lower()


def test_no_tests_ran_is_a_failure_even_with_exit_zero():
    ok, summary = evaluate_run(["no tests ran in 0.01s"], 0)
    assert not ok
    assert "no tests" in summary.lower()


def test_a_reported_failure_is_a_failure():
    ok, summary = evaluate_run(["1 failed, 3 passed in 1.0s"], 1)
    assert not ok
    assert "fail" in summary.lower()


def test_a_clean_pass_is_a_success():
    ok, summary = evaluate_run(["4 passed in 2.0s"], 0)
    assert ok
    assert "passed" in summary.lower()


def test_a_nonzero_exit_without_a_failure_line_is_a_failure():
    ok, summary = evaluate_run(["interrupted"], 2)
    assert not ok


def test_no_output_and_a_crash_is_a_failure():
    ok, summary = evaluate_run([], -1)
    assert not ok


def test_the_deep_checker_uses_the_same_rule_and_can_be_labelled():
    lines = ["6 passed in 3.0s"]
    ok, summary = evaluate_run(lines, 0, label="DEEP ")
    assert ok
    assert summary.startswith("DEEP ")


def test_packaged_integrity_runs_use_the_bundled_test_runner(monkeypatch, tmp_path):
    monkeypatch.setattr(integrity_checker.sys, "frozen", True, raising=False)
    monkeypatch.setattr(integrity_checker.sys, "platform", "win32")
    monkeypatch.setattr(
        integrity_checker.sys, "executable", str(tmp_path / "CogniFinance.exe")
    )
    executable, arguments = build_pytest_command(str(tmp_path / "test"), "weekly")
    assert executable == str(tmp_path / "CogniFinance-test-runner.exe")
    assert arguments == ["--suite", "weekly"]


def test_source_integrity_runs_use_the_active_python(monkeypatch, tmp_path):
    monkeypatch.setattr(integrity_checker.sys, "frozen", False, raising=False)
    executable, arguments = build_pytest_command(str(tmp_path / "test"), "deep")
    assert executable == integrity_checker.sys.executable
    assert arguments[:8] == [
        "-m", "pytest", "-v", "-s", "-p", "no:cacheprovider",
        "-p", "pytest_timeout",
    ]
    assert arguments[8] == str(tmp_path / "test")
    assert all(f"--ignore={tmp_path / 'test' / name}" in arguments
               for name in integrity_checker.WEEKLY_TESTS)
