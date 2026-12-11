from __future__ import annotations

import json
import re
from pathlib import Path

from openpyxl import load_workbook


PROJECT_ROOT = Path(__file__).resolve().parents[1]
STAGE2_XLSX = PROJECT_ROOT / "data" / "excel" / "cfx_stage2_event_research.xlsx"
OUTPUT_PATH = PROJECT_ROOT / "data" / "shared" / "simplified_event_schemas.json"
SHEET_NAME = "cfx_stage2_event_research"


def _normalize_field_token(token: str) -> str:
    text = str(token or "").strip()
    if not text:
        return ""
    text = text.replace("MessageBody.", "").replace("Envelope.", "")
    text = re.sub(r"\s*[（(][^()（）]*[)）]\s*$", "", text).strip()
    match = re.match(r"^[A-Za-z0-9_.\[\]]+", text)
    if not match:
        return ""
    return match.group(0)


def _extract_fields(raw_text: str) -> list[str]:
    fields: list[str] = []
    seen: set[str] = set()

    for raw_line in str(raw_text or "").splitlines():
        line = raw_line.strip()
        if not line:
            continue

        token = line.split(" - ", 1)[0].strip()
        token = _normalize_field_token(token)
        if token and token not in seen:
            fields.append(token)
            seen.add(token)

        if token == "Stage" and "StageSequence" in line:
            for extra in ("StageSequence", "StageName", "StageType"):
                if extra not in seen:
                    fields.append(extra)
                    seen.add(extra)

    return fields


def build_schema_file() -> dict[str, list[str]]:
    wb = load_workbook(STAGE2_XLSX, data_only=True)
    try:
        ws = wb[SHEET_NAME]
        headers = [str(cell.value or "").strip() for cell in next(ws.iter_rows(min_row=1, max_row=1))]
        index_map = {header: idx for idx, header in enumerate(headers)}

        schema_map: dict[str, list[str]] = {}
        for row in ws.iter_rows(min_row=2, values_only=True):
            event_name = str(row[index_map["event_name"]] or "").strip()
            if not event_name:
                continue
            important_fields = str(row[index_map["important_fields"]] or "")
            schema_map[event_name] = _extract_fields(important_fields)
    finally:
        wb.close()

    OUTPUT_PATH.write_text(
        json.dumps(schema_map, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return schema_map


if __name__ == "__main__":
    schema = build_schema_file()
    print(json.dumps({"events": len(schema)}, ensure_ascii=False, indent=2))
