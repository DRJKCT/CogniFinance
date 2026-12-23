#!/usr/bin/env python3
"""Console entry point for integrity pytest suites in frozen builds."""
from __future__ import annotations

import argparse
import os
from pathlib import Path
import sys

from integrity_checker import WEEKLY_TESTS


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--suite", choices=("weekly", "deep"))
    parser.add_argument("--self-check", action="store_true")
    args = parser.parse_args()

    import pytest
    import pytest_timeout  # noqa: F401

    test_dir = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[2])) / "test"
    if args.self_check:
        missing = [name for name in WEEKLY_TESTS if not (test_dir / name).is_file()]
        if missing:
            raise SystemExit(f"integrity test runner is missing test files: {', '.join(missing)}")
        print(f"pytest {pytest.__version__}; bundled {len(list(test_dir.rglob('test_*.py')))} test files")
        return 0

    if args.suite is None:
        parser.error("--suite is required unless --self-check is used")

    os.chdir(test_dir.parent)
    pytest_args = [
        "-v", "-s", "-p", "no:cacheprovider", "-p", "pytest_timeout",
    ]
    if args.suite == "weekly":
        pytest_args.extend(str(test_dir / name) for name in WEEKLY_TESTS)
    else:
        pytest_args.append(str(test_dir))
        pytest_args.extend(
            f"--ignore={test_dir / name}" for name in WEEKLY_TESTS
        )
    pytest_args.extend(["--timeout=120", "--timeout-method=thread"])
    return int(pytest.main(pytest_args))


if __name__ == "__main__":
    sys.exit(main())
