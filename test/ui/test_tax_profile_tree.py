"""
test_tax_profile_tree.py -- the tax profile editor's tree must show every mapped
account, including the subtracted ones ({"account": ..., "sign": -1}), and must
store the account name in the row's data as well as its text.
"""
from types import SimpleNamespace

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QTreeWidget

from tax_profile_dialog import ProfileEditDialog


def test_the_tree_shows_plain_and_subtracted_accounts(qapp):
    dialog = ProfileEditDialog.__new__(ProfileEditDialog)   # only the tree code under test
    dialog.tree = QTreeWidget()
    dialog.ts = SimpleNamespace(all_buckets={"Income": {}})
    dialog.category_map = {
        "Income": ["Checking Account", {"account": "Groceries", "sign": -1}],
    }
    dialog._bucket_label = lambda name: name

    dialog._populate()

    bucket = dialog.tree.topLevelItem(0)
    assert bucket.childCount() == 2

    plain = bucket.child(0)
    assert plain.text(0) == "Checking Account"
    assert plain.data(0, Qt.ItemDataRole.UserRole) == ("account", "Income", "Checking Account")

    subtracted = bucket.child(1)
    assert subtracted.text(0) == "\u2212 Groceries"
    assert subtracted.data(0, Qt.ItemDataRole.UserRole) == ("account", "Income", "Groceries")
