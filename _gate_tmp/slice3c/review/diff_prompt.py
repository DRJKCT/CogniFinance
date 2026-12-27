import sys, difflib, hashlib
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, r"C:\Users\Jeremy\Project\CogniFinance_working")
import model_extract as me
v1 = open(r"C:\Users\Jeremy\Project\CogniFinance_working\_gate_tmp\slice3c\diag\prompt_system.txt", encoding="utf-8").read()
v2 = me.SYSTEM_PROMPT
print("v1 len", len(v1), "v2 len", len(v2))
print("v2 starts with v1 text (v1 stripped of trailing newline):", v2.startswith(v1.rstrip("\n")))
for line in difflib.unified_diff(v1.rstrip("\n").split("\n"), v2.split("\n"), "v1(captured diag/prompt_system.txt)", "v2(model_extract.SYSTEM_PROMPT)", lineterm="", n=1):
    print(line)
print("--- checks on v2 ---")
print("digits in SYSTEM_PROMPT:", any(ch.isdigit() for ch in v2))
print("digits in CORRECTION_HINT:", any(ch.isdigit() for ch in me.CORRECTION_HINT))
print("spaced roles present:", "D S S A B" in v2 or "I A" in v2)
print("PROMPT_VERSION:", repr(me.PROMPT_VERSION))
print("sha256(SYSTEM_PROMPT v2):", hashlib.sha256(v2.encode()).hexdigest())
print("sha256(SYSTEM_PROMPT v1 captured):", hashlib.sha256(v1.rstrip("\n").encode()).hexdigest())
