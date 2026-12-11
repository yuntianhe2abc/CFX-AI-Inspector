from __future__ import annotations
import re
from typing import Any
from cfx_examiner.utils.constant import (
    STAGE1_FILE,
    STAGE1_SHEET_NAME,
    STAGE2_FILE,
    STAGE2_SHEET_NAME,
)
import os
from openpyxl import Workbook, load_workbook


def split_multiline_cell(value: Any) -> list[str]:
    if value is None:
        return []

    text = str(value).strip()
    if not text:
        return []

    parts = re.split(r"[\n,，;；]+", text)
    return [p.strip() for p in parts if p.strip()]


def row_to_stage_research(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "event_name": row.get("event_name", ""),
        "event_summary": row.get("event_summary", ""),
        "related_events": split_multiline_cell(row.get("related_events")),
        "important_fields": split_multiline_cell(row.get("important_fields")),
        "flow_relations": split_multiline_cell(row.get("flow_relations")),
        "document_content": split_multiline_cell(row.get("document_content")),
        "open_questions": split_multiline_cell(row.get("open_questions")),
    }


def normalize_list(value: Any) -> str:
    if not value:
        return ""
    return "\n".join(str(item) for item in value)


def normalize_bullets(value: Any) -> str:
    if not value:
        return ""
    return "\n\n".join(str(item) for item in value)


def init_excel(
    file_path: str,
    sheet_name: str,
    headers: list[str],
) -> None:
    if os.path.exists(file_path):
        return

    wb = Workbook()
    ws = wb.active
    ws.title = sheet_name
    ws.append(headers)
    wb.save(file_path)
    wb.close()


def ensure_sheet_headers(ws, headers: list[str]) -> None:
    for index, header in enumerate(headers, start=1):
        ws.cell(row=1, column=index, value=header)


def load_excel_rows_by_event(
    file_path: str,
    sheet_name: str,
) -> dict[str, dict[str, Any]]:
    wb = load_workbook(file_path, data_only=True)

    if sheet_name not in wb.sheetnames:
        raise ValueError(f"Sheet not found: {sheet_name}")

    ws = wb[sheet_name]
    headers = [str(cell.value or "").strip() for cell in ws[1]]

    rows_by_event: dict[str, dict[str, Any]] = {}

    for row in ws.iter_rows(min_row=2, values_only=True):
        row_data = {
            headers[index]: row[index] if index < len(row) else ""
            for index in range(len(headers))
        }

        event_name = str(row_data.get("event_name") or "").strip()

        if not event_name:
            continue
        rows_by_event[event_name] = row_data

    wb.close()
    return rows_by_event


def load_stage1_rows(
    file_path: str = STAGE1_FILE,
    sheet_name: str = STAGE1_SHEET_NAME,
) -> dict[str, dict[str, Any]]:
    return load_excel_rows_by_event(file_path, sheet_name)


def load_stage2_rows(
    file_path: str = STAGE2_FILE,
    sheet_name: str = STAGE2_SHEET_NAME,
) -> dict[str, dict[str, Any]]:
    return load_excel_rows_by_event(file_path, sheet_name)


def append_row_and_save(
    file_path: str,
    sheet_name: str,
    headers: list[str],
    row: dict[str, Any],
) -> None:
    if not os.path.exists(file_path):
        init_excel(file_path, sheet_name, headers)

    wb = load_workbook(file_path)

    if sheet_name in wb.sheetnames:
        ws = wb[sheet_name]
    else:
        ws = wb.active
        ws.title = sheet_name
    ensure_sheet_headers(ws, headers)

    ws.append([row.get(header, "") for header in headers])

    wb.save(file_path)
    wb.close()


def build_research_row(
    *,
    event_name: str,
    result: Any,
) -> dict[str, Any]:
    return {
        "event_name": event_name,
        "event_summary": getattr(result, "event_summary", "") or "",
        "related_events": normalize_list(getattr(result, "related_events", [])),
        "important_fields": normalize_list(getattr(result, "important_fields", [])),
        "flow_relations": normalize_bullets(getattr(result, "flow_relations", [])),
        "document_content": normalize_bullets(getattr(result, "document_content", [])),
        "open_questions": normalize_bullets(getattr(result, "open_questions", [])),
    }


def build_research_error_row(
    *,
    event_name: str,
    error: Exception,
) -> dict[str, Any]:
    return {
        "event_name": event_name,
        "event_summary": "",
        "related_events": "",
        "important_fields": "",
        "flow_relations": f"ERROR: {str(error)}",
        "document_content": "",
        "open_questions": "",
    }
