"""Re-mix the narration onto the last recording without re-recording: .venv/bin/python video/remux.py"""
import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("record", ROOT / "video" / "record.py")
record = importlib.util.module_from_spec(spec)
spec.loader.exec_module(record)
c = json.loads((ROOT / "runs/video/cues.json").read_text())
record.mux(ROOT / "runs/video/raw_demo.webm", c["cues"], ROOT / "runs/video/trueten_demo.mp4", c["trim"])
