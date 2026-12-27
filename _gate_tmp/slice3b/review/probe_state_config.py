"""Reviewer scratch: with COGNIFINANCE_BASE_DIR pointing at a base dir whose
SystemState holds a valid local_ai.json, show that the default factory and the
default PdfWorksheetThread WOULD pick up the real config when the autouse
isolation fixture is not active."""
import os
import sys
from pathlib import Path

sys.path.insert(0, r"C:\Users\Jeremy\Project\CogniFinance_working")
import config  # noqa: E402

print("COGNIFINANCE_BASE_DIR:", os.environ.get("COGNIFINANCE_BASE_DIR"))
print("STATE_DIR:", config.STATE_DIR)
print("LOCAL_AI_CONFIG_PATH:", config.LOCAL_AI_CONFIG_PATH)
assert config.LOCAL_AI_CONFIG_PATH == config.STATE_DIR / "local_ai.json"
assert config.LOCAL_AI_CONFIG_PATH.is_file(), "state config was not created"
from row_source import ModelRowSource, build_model_row_source  # noqa: E402
source = build_model_row_source()
print("build_model_row_source() ->", type(source).__name__)
assert isinstance(source, ModelRowSource)
source.close()
from PySide6.QtWidgets import QApplication  # noqa: E402
app = QApplication.instance() or QApplication([])
import pdf_import  # noqa: E402
thread = pdf_import.PdfWorksheetThread([], None)
model_source = thread.row_source._model_source
print("default PdfWorksheetThread model source ->", type(model_source).__name__)
assert isinstance(model_source, ModelRowSource)
print("PROBE OK: real STATE_DIR config would be picked up without the fixture")
