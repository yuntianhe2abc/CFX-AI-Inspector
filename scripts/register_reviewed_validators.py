from __future__ import annotations

import json
import sys
from pathlib import Path

from openpyxl import load_workbook

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = PROJECT_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from cfx_examiner.code_generator.validator_registry import (
    register_validator_script,
    resolve_registry_script_path,
    sync_registry_metadata,
)
from cfx_examiner.utils.constant import HUMAN_REVIEWED_RULES, HUMAN_REVIEWED_RULES_SHEET
from cfx_examiner.utils.paths import GENERATED_REVIEWED_DIR


SCRIPT_GENERATED_HEADER = "Script generated"
# Recognize older workbooks while writing English headings for new columns.
LEGACY_HEADERS = {
    "\u6d88\u606f\u4e3b\u9898": "Event topic",
    "\u6821\u9a8c\u903b\u8f91": "Validation rule",
    "\u811a\u672c\u5df2\u751f\u6210": SCRIPT_GENERATED_HEADER,
}
EXTRA_HEADERS = [
    "script_path",
    "registry_status",
    "review_status",
    "script_exists",
    SCRIPT_GENERATED_HEADER,
]


def _normalize_text(text: object) -> str:
    return "".join(str(text or "").strip().lower().split())


def _ensure_headers(ws) -> dict[str, int]:
    header_map: dict[str, int] = {}
    for index, cell in enumerate(ws[1], start=1):
        header = str(cell.value or "").strip()
        if header:
            header_map[LEGACY_HEADERS.get(header, header)] = index

    required_headers = ["Event topic", "Rule_id", "Validation rule", *EXTRA_HEADERS]
    next_column = len(ws[1]) + 1
    for header in required_headers:
        if header not in header_map:
            ws.cell(row=1, column=next_column, value=header)
            header_map[header] = next_column
            next_column += 1
    return header_map


def _build_registry_indexes() -> tuple[dict[tuple[str, str], dict], dict[tuple[str, str], dict]]:
    rows = sync_registry_metadata()
    by_event_and_rule_text: dict[tuple[str, str], dict] = {}
    by_event_and_rule_id: dict[tuple[str, str], dict] = {}
    for row in rows:
        event_key = _normalize_text(row.get("event_name", ""))
        rule_text_key = _normalize_text(row.get("rule_text", ""))
        rule_id_key = _normalize_text(row.get("rule_id", ""))
        if event_key and rule_text_key:
            by_event_and_rule_text[(event_key, rule_text_key)] = row
        if event_key and rule_id_key:
            by_event_and_rule_id[(event_key, rule_id_key)] = row
    return by_event_and_rule_text, by_event_and_rule_id


def _parse_rule_number(event_name: str, rule_id: object) -> int | None:
    rule_text = str(rule_id or "").strip()
    expected_prefix = f"{event_name}_R"
    if not rule_text.startswith(expected_prefix):
        return None
    suffix = rule_text[len(expected_prefix) :].strip()
    if not suffix.isdigit():
        return None
    return int(suffix)


def _build_event_rule_counters(ws, headers: dict[str, int]) -> dict[str, set[int]]:
    counters: dict[str, set[int]] = {}
    current_event_name = ""
    for row_idx in range(2, ws.max_row + 1):
        event_name = str(ws.cell(row=row_idx, column=headers["Event topic"]).value or "").strip()
        rule_id = str(ws.cell(row=row_idx, column=headers["Rule_id"]).value or "").strip()
        if event_name:
            current_event_name = event_name
        event_name = current_event_name
        if not event_name or not rule_id:
            continue
        number = _parse_rule_number(event_name, rule_id)
        if number is None:
            continue
        counters.setdefault(event_name, set()).add(number)
    return counters


def _next_rule_id(event_name: str, used_numbers: dict[str, set[int]]) -> str:
    numbers = used_numbers.setdefault(event_name, set())
    next_number = 1
    while next_number in numbers:
        next_number += 1
    numbers.add(next_number)
    return f"{event_name}_R{next_number}"


def _register_from_disk_if_possible(
    *,
    event_name: str,
    rule_id: str,
    rule_text: str,
) -> dict | None:
    if not rule_id:
        return None

    script_path = GENERATED_REVIEWED_DIR / f"{rule_id}_validator.py"
    if not script_path.exists():
        return None

    return register_validator_script(
        event_name=event_name,
        rule_id=rule_id,
        rule_text=rule_text,
        script_path=str(script_path),
    )


def main() -> None:
    workbook_path = Path(HUMAN_REVIEWED_RULES)
    wb = load_workbook(workbook_path)
    if HUMAN_REVIEWED_RULES_SHEET not in wb.sheetnames:
        raise ValueError(f"Sheet not found: {HUMAN_REVIEWED_RULES_SHEET}")

    ws = wb[HUMAN_REVIEWED_RULES_SHEET]
    headers = _ensure_headers(ws)
    by_rule_text, by_rule_id = _build_registry_indexes()
    used_rule_numbers = _build_event_rule_counters(ws, headers)

    current_event_name = ""
    matched_count = 0
    registered_count = 0
    unmatched_count = 0
    missing_script_count = 0
    assigned_rule_id_count = 0

    for row_idx in range(2, ws.max_row + 1):
        event_name = str(ws.cell(row=row_idx, column=headers["Event topic"]).value or "").strip()
        rule_id = str(ws.cell(row=row_idx, column=headers["Rule_id"]).value or "").strip()
        rule_text = str(ws.cell(row=row_idx, column=headers["Validation rule"]).value or "").strip()

        if event_name:
            current_event_name = event_name
        event_name = current_event_name

        if not event_name or not rule_text:
            continue

        event_key = _normalize_text(event_name)
        rule_text_key = _normalize_text(rule_text)
        rule_id_key = _normalize_text(rule_id)

        record = by_rule_text.get((event_key, rule_text_key))
        if record is None and rule_id_key:
            record = by_rule_id.get((event_key, rule_id_key))

        if record is None and rule_id:
            record = _register_from_disk_if_possible(
                event_name=event_name,
                rule_id=rule_id,
                rule_text=rule_text,
            )
            if record is not None:
                registered_count += 1
                by_rule_text[(event_key, rule_text_key)] = record
                by_rule_id[(_normalize_text(event_name), _normalize_text(rule_id))] = record

        final_rule_id = rule_id
        if record is not None:
            final_rule_id = str(record.get("rule_id", "")).strip()
        elif not final_rule_id:
            final_rule_id = _next_rule_id(event_name, used_rule_numbers)
            assigned_rule_id_count += 1

        if final_rule_id:
            ws.cell(row=row_idx, column=headers["Rule_id"], value=final_rule_id)

        if record is None:
            unmatched_count += 1
            script_exists = bool(
                final_rule_id and (GENERATED_REVIEWED_DIR / f"{final_rule_id}_validator.py").exists()
            )
            ws.cell(row=row_idx, column=headers["script_path"], value="")
            ws.cell(row=row_idx, column=headers["registry_status"], value="not_registered")
            ws.cell(row=row_idx, column=headers["review_status"], value="")
            ws.cell(row=row_idx, column=headers["script_exists"], value=str(script_exists))
            ws.cell(
                row=row_idx,
                column=headers[SCRIPT_GENERATED_HEADER],
                value="Yes" if script_exists else "No",
            )
            continue

        matched_count += 1
        resolved_script_path = resolve_registry_script_path(str(record.get("script_path", "")))
        script_exists = resolved_script_path.exists()
        if not script_exists:
            missing_script_count += 1

        ws.cell(row=row_idx, column=headers["script_path"], value=str(record.get("script_path", "")))
        ws.cell(
            row=row_idx,
            column=headers["registry_status"],
            value="matched" if script_exists else "script_missing_on_disk",
        )
        ws.cell(
            row=row_idx,
            column=headers["review_status"],
            value=str(record.get("review_status", "")),
        )
        ws.cell(row=row_idx, column=headers["script_exists"], value=str(script_exists))
        ws.cell(
            row=row_idx,
            column=headers[SCRIPT_GENERATED_HEADER],
            value="Yes" if script_exists else "No",
        )

    wb.save(workbook_path)
    wb.close()

    registry_rows = sync_registry_metadata()
    reviewed_scripts_on_disk = sorted(path.name for path in GENERATED_REVIEWED_DIR.glob("*_validator.py"))
    registry_reviewed_scripts = sorted(
        Path(str(row.get("script_path", ""))).name
        for row in registry_rows
        if str(row.get("review_status", "")).strip() == "reviewed"
    )
    orphan_disk_scripts = sorted(set(reviewed_scripts_on_disk) - set(registry_reviewed_scripts))
    registry_missing_on_disk = sorted(set(registry_reviewed_scripts) - set(reviewed_scripts_on_disk))

    print(
        json.dumps(
            {
                "workbook": str(workbook_path),
                "sheet": HUMAN_REVIEWED_RULES_SHEET,
                "matched_count": matched_count,
                "registered_count": registered_count,
                "unmatched_count": unmatched_count,
                "missing_script_count": missing_script_count,
                "assigned_rule_id_count": assigned_rule_id_count,
                "orphan_disk_scripts": orphan_disk_scripts,
                "registry_missing_on_disk": registry_missing_on_disk,
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
