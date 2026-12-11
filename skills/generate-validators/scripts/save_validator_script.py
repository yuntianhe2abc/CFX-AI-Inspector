from __future__ import annotations

import re
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
EVENT_DATA_DIR = ROOT.parents[1] / "data" / "event_data"


def _norm(text: str) -> str:
    text = re.sub(r"[^a-zA-Z0-9]+", "_", text.strip())
    text = re.sub(r"_+", "_", text)
    return text.strip("_")
def save_validator_script(
    event_name: str,
    rule_id: str,
    script_text: str,
) -> Path:
    out_dir = EVENT_DATA_DIR / event_name / "validators" / "not_reviewed"
    out_dir.mkdir(parents=True, exist_ok=True)
    filename = f"{_norm(rule_id)}_validator.py"
    path = out_dir / filename
    path.write_text(script_text, encoding="utf-8")
    return path
