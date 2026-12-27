import subprocess
import sys
from pathlib import Path
counter = Path(sys.argv[1])
fake = sys.argv[2]
rest = sys.argv[3:]
first = not counter.exists()
counter.write_text('1' if first else str(int(counter.read_text()) + 1), encoding='utf-8')
mode = 'slow' if first else 'normal'
raise SystemExit(subprocess.call([sys.executable, fake, *rest, '--mode', mode]))
