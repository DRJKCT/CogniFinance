import os
import pathlib
import sys

root = pathlib.Path("_gate_tmp/modes")
root.mkdir(exist_ok=True)

results = []

p777 = root / "p777"
try:
    p777.mkdir(mode=0o777, exist_ok=True)
    results.append(("mkdir 0777", "created", os.listdir(p777)))
except Exception as e:
    results.append(("mkdir 0777", "error", repr(e)))

p700 = root / "p700"
try:
    p700.mkdir(mode=0o700, exist_ok=True)
    results.append(("mkdir 0700", "created", os.listdir(p700)))
except Exception as e:
    results.append(("mkdir 0700", "error", repr(e)))

m777 = root / "m777"
try:
    os.mkdir(m777, 0o777)
    results.append(("os.mkdir 0777", "created", os.listdir(m777)))
except Exception as e:
    results.append(("os.mkdir 0777", "error", repr(e)))

m700 = root / "m700"
try:
    os.mkdir(m700, 0o700)
    results.append(("os.mkdir 0700", "created", os.listdir(m700)))
except Exception as e:
    results.append(("os.mkdir 0700", "error", repr(e)))

for row in results:
    print(row)
print("python", sys.version)
