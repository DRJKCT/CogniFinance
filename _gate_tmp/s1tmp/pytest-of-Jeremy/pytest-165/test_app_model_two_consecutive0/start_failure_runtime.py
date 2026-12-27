import sys
from pathlib import Path
Path(sys.argv[1]).open('a', encoding='utf-8').write('spawn\n')
raise SystemExit(3)
