"""The shipped-template manifest must describe exactly what the app ships.

``shipped_manifest.py`` is a build artifact (see build_shipped_manifest.py):
its keys must be exactly the stems of the ``.json`` files in
``tax_templates/shipped``, and each file's hash must match. Otherwise
tax_parser labels an untouched shipped file ``shipped_modified -- reinstall``
and, when two files describe the same jurisdiction, offers it twice.
"""
import hashlib
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from shipped_manifest import SHIPPED_TEMPLATE_MANIFEST
from tax_parser import TaxTemplateLoader

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SHIPPED_DIR = os.path.join(REPO_ROOT, "tax_templates", "shipped")


def _shipped_files():
    """Stem -> path for every .json file in the shipped template directory."""
    return {
        fname[:-5]: os.path.join(SHIPPED_DIR, fname)
        for fname in sorted(os.listdir(SHIPPED_DIR))
        if fname.endswith(".json")
    }


def _sha256(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def _real_loader(tmp_path):
    """The loader wired exactly as the app wires it, against the repo's templates."""
    return TaxTemplateLoader(
        SHIPPED_DIR,
        str(tmp_path / "user"),
        shipped_manifest=SHIPPED_TEMPLATE_MANIFEST,
    )


def test_manifest_stems_equal_shipped_file_stems():
    assert set(SHIPPED_TEMPLATE_MANIFEST) == set(_shipped_files())


def test_every_shipped_template_matches_its_manifest_hash():
    mismatched = sorted(
        stem
        for stem, path in _shipped_files().items()
        if SHIPPED_TEMPLATE_MANIFEST.get(stem) != _sha256(path)
    )
    assert mismatched == []


def test_no_shipped_template_is_classified_as_modified(tmp_path):
    listing = _real_loader(tmp_path).list_available_templates()
    assert listing["skipped"] == []
    modified = sorted(
        entry["template_id"]
        for entry in listing["accepted"]
        if entry["tier"].tier != "shipped"
    )
    assert modified == []


def test_british_columbia_is_offered_once_as_the_2026_template(tmp_path):
    accepted = _real_loader(tmp_path).list_available_templates()["accepted"]
    british_columbia = [
        entry
        for entry in accepted
        if "british columbia" in (entry.get("display_name") or "").lower()
    ]
    assert [entry["template_id"] for entry in british_columbia] == [
        "canada_british_columbia"
    ]
    assert british_columbia[0]["tax_year"] == 2026
