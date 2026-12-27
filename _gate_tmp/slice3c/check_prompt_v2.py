"""Read-only check of the v2 SYSTEM_PROMPT text against the owner-authorised wording."""
import sys

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, r"C:\Users\Jeremy\Project\CogniFinance_working")
import model_extract as me

print("PROMPT_VERSION =", repr(me.PROMPT_VERSION))
i = me.SYSTEM_PROMPT.index("Worked example.")
print("---- worked example in SYSTEM_PROMPT ----")
print(me.SYSTEM_PROMPT[i:])
expected = (
    "Worked example. For the lines\n"
    "a: day COFFEE SHOP amount running\n"
    "b: total amount\n"
    "reply:\n"
    '{"date_order": "dmy", "rows": [{"line": "a", "kind": "row", "roles": "DSSAB"}, '
    '{"line": "b", "kind": "total", "roles": "IA"}]}\n'
    "Line a has five words, so its role string has five letters (D + S + S + A + B = DSSAB); "
    "line b has two words, so its role string has two letters (I + A = IA). "
    "A role string never contains spaces."
)
print("---- exact match to authorised text:", me.SYSTEM_PROMPT[i:] == expected)
print("digits in SYSTEM_PROMPT:", any(ch.isdigit() for ch in me.SYSTEM_PROMPT))
print("old spaced roles present:", "D S S A B" in me.SYSTEM_PROMPT or "I A" in me.SYSTEM_PROMPT)
print("SYSTEM_PROMPT length:", len(me.SYSTEM_PROMPT))
