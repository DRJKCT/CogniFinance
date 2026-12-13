"""
test_code_shape_guards.py -- two cheap structural guards.

Both defects they catch have actually happened in this tree, and both are invisible
to every other test:

  * a method defined twice in one class (the second silently wins), and
  * one table created by two different CREATE TABLE statements (whichever runs
    first wins, and a NOT NULL declared by the other is never enforced).

Only application modules are scanned; test helpers and the legacy folder are not
the product.
"""
import ast
import glob
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

_CREATE_RE = re.compile(
    r"CREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?[`\"\[]?([A-Za-z_][A-Za-z0-9_]*)",
    re.IGNORECASE,
)


def application_modules():
    return sorted(glob.glob(os.path.join(ROOT, "*.py")))


def test_no_class_defines_the_same_method_twice():
    duplicates = []

    for path in application_modules():
        with open(path, encoding="utf-8", errors="replace") as handle:
            tree = ast.parse(handle.read())

        for node in ast.walk(tree):
            if not isinstance(node, ast.ClassDef):
                continue
            first_line = {}
            for item in node.body:
                if not isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    continue
                if item.name in first_line:
                    duplicates.append(
                        f"{os.path.basename(path)}:{item.lineno} "
                        f"{node.name}.{item.name} duplicates line {first_line[item.name]}"
                    )
                else:
                    first_line[item.name] = item.lineno

    assert duplicates == [], "A method is defined twice in one class:\n" + "\n".join(duplicates)


def _docstring_constants(tree):
    """The string nodes that are docstrings, not SQL."""
    found = set()
    for node in ast.walk(tree):
        if not isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        body = getattr(node, "body", [])
        if body and isinstance(body[0], ast.Expr):
            value = body[0].value
            if isinstance(value, ast.Constant) and isinstance(value.value, str):
                found.add(id(value))
    return found


def test_each_table_is_created_in_exactly_one_place():
    creations = {}

    for path in application_modules():
        with open(path, encoding="utf-8", errors="replace") as handle:
            source = handle.read()
        tree = ast.parse(source)
        docstrings = _docstring_constants(tree)

        for node in ast.walk(tree):
            if not isinstance(node, ast.Constant) or not isinstance(node.value, str):
                continue
            if id(node) in docstrings:
                continue
            for match in _CREATE_RE.finditer(node.value):
                table = match.group(1).lower()
                creations.setdefault(table, []).append(
                    f"{os.path.basename(path)}:{node.lineno}")

    duplicated = {table: places for table, places in creations.items() if len(places) > 1}

    detail = "\n".join(f"{table}: {', '.join(places)}" for table, places in sorted(duplicated.items()))
    assert duplicated == {}, "A table is created in more than one place:\n" + detail
