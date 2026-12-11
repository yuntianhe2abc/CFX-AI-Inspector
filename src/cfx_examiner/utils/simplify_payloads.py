import argparse
import json
import re
import zipfile
from pathlib import Path
from typing import Any
import xml.etree.ElementTree as ET

from cfx_examiner.utils.paths import EXCEL_PATH


EVENT_COL = "event_name"
RELATED_COL = "related_events"
FIELDS_COL = "important_fields"
SHEET_XML_PATH = "xl/worksheets/sheet1.xml"
SHARED_STRINGS_XML_PATH = "xl/sharedStrings.xml"
XML_NS = {"a": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
DEFAULT_EXCEL_PATH = EXCEL_PATH


def normalize_event_name(name: str | None) -> str:
    if not name:
        return ""
    return str(name).split(".")[-1].strip()


def split_multiline_cell(value: Any) -> list[str]:
    if value is None:
        return []

    text = str(value).strip()
    if not text:
        return []

    parts = re.split(r"[\r\n,;]+", text)
    return [normalize_event_name(part) for part in parts if normalize_event_name(part)]


def split_field_lines(value: Any) -> list[str]:
    if value is None:
        return []

    text = str(value).strip()
    if not text:
        return []

    return [part.strip() for part in re.split(r"[\r\n]+", text) if part.strip()]


def column_index_from_ref(cell_ref: str) -> int:
    letters = "".join(ch for ch in cell_ref if ch.isalpha())
    index = 0
    for ch in letters:
        index = index * 26 + ord(ch.upper()) - ord("A") + 1
    return index - 1


def load_shared_strings(workbook_path: Path) -> list[str]:
    with zipfile.ZipFile(workbook_path) as archive:
        if SHARED_STRINGS_XML_PATH not in archive.namelist():
            return []

        root = ET.fromstring(archive.read(SHARED_STRINGS_XML_PATH))
        values: list[str] = []
        for item in root.findall("a:si", XML_NS):
            parts = [node.text or "" for node in item.findall(".//a:t", XML_NS)]
            values.append("".join(parts))
        return values


def iter_sheet_rows(workbook_path: Path) -> list[list[str]]:
    shared_strings = load_shared_strings(workbook_path)

    with zipfile.ZipFile(workbook_path) as archive:
        root = ET.fromstring(archive.read(SHEET_XML_PATH))

    rows: list[list[str]] = []
    for row in root.findall(".//a:sheetData/a:row", XML_NS):
        values_by_index: dict[int, str] = {}
        max_index = -1

        for cell in row.findall("a:c", XML_NS):
            cell_ref = cell.attrib.get("r", "")
            col_index = column_index_from_ref(cell_ref)
            max_index = max(max_index, col_index)

            value_node = cell.find("a:v", XML_NS)
            value = value_node.text if value_node is not None else ""

            if cell.attrib.get("t") == "s" and value:
                value = shared_strings[int(value)]

            values_by_index[col_index] = value

        if max_index < 0:
            rows.append([])
            continue

        row_values = [values_by_index.get(i, "") for i in range(max_index + 1)]
        rows.append(row_values)

    return rows


def load_event_context(workbook_path: Path) -> dict[str, dict[str, Any]]:
    rows = iter_sheet_rows(workbook_path)
    if not rows:
        raise ValueError(f"No rows found in workbook: {workbook_path}")

    headers = [str(value).strip() for value in rows[0]]
    index_map = {header: idx for idx, header in enumerate(headers)}

    missing = [col for col in [EVENT_COL, RELATED_COL, FIELDS_COL] if col not in index_map]
    if missing:
        raise ValueError(f"Missing required columns in workbook: {missing}")

    context: dict[str, dict[str, Any]] = {}
    for row in rows[1:]:
        event_name = normalize_event_name(row[index_map[EVENT_COL]] if len(row) > index_map[EVENT_COL] else "")
        if not event_name:
            continue

        related_value = row[index_map[RELATED_COL]] if len(row) > index_map[RELATED_COL] else ""
        fields_value = row[index_map[FIELDS_COL]] if len(row) > index_map[FIELDS_COL] else ""

        context[event_name] = {
            "event_name": event_name,
            "related_events": split_multiline_cell(related_value),
            "important_fields": split_field_lines(fields_value),
        }

    return context


def flatten_dict(data: Any, prefix: str = "") -> dict[str, Any]:
    if isinstance(data, dict):
        result: dict[str, Any] = {}
        for key, value in data.items():
            next_prefix = f"{prefix}.{key}" if prefix else str(key)
            result.update(flatten_dict(value, next_prefix))
        if not data and prefix:
            result[prefix] = {}
        return result

    if isinstance(data, list):
        result: dict[str, Any] = {}
        for idx, value in enumerate(data):
            next_prefix = f"{prefix}[{idx}]" if prefix else f"[{idx}]"
            result.update(flatten_dict(value, next_prefix))
        if not data and prefix:
            result[prefix] = []
        return result

    if not prefix:
        return {"value": data}

    return {prefix: data}


def match_field_paths(flattened: dict[str, Any], important_fields: list[str]) -> dict[str, Any]:
    if not important_fields:
        return {}

    exact_names = {field.casefold() for field in important_fields}
    leaf_names = {field.split(".")[-1].casefold() for field in important_fields}
    matched: dict[str, Any] = {}

    for path, value in flattened.items():
        normalized_path = path.casefold()
        leaf_name = re.split(r"[.\[]", path)[-1].rstrip("]").casefold()
        if normalized_path in exact_names or leaf_name in leaf_names:
            matched[path] = value

    return matched


def detect_event_name(payload_item: dict[str, Any]) -> str:
    scenario_name = normalize_event_name(payload_item.get("scenario"))
    if scenario_name:
        return scenario_name

    payload = payload_item.get("Payload", {})
    message_name = normalize_event_name(payload.get("MessageName"))
    if message_name:
        return message_name

    message_body = payload.get("MessageBody", {})
    message_type = message_body.get("$type", "")
    if message_type:
        return normalize_event_name(str(message_type).split(",")[0])

    return ""


def simplify_payload_item(
    payload_item: dict[str, Any],
    important_fields: list[str],
) -> dict[str, Any]:
    payload = payload_item.get("Payload", {})
    message_body = payload.get("MessageBody", {})
    flattened_body = flatten_dict(message_body)

    return {
        "action": payload_item.get("action"),
        "scenario": detect_event_name(payload_item),
        "message_name": payload.get("MessageName"),
        "source": payload.get("Source"),
        "target": payload.get("Target"),
        "request_id": payload.get("RequestID"),
        "unique_id": payload.get("UniqueID"),
        "important_fields": important_fields,
        "key_fields": match_field_paths(flattened_body, important_fields),
    }


def simplify_payloads_for_event(
    input_json_path: Path,
    event_name: str,
    excel_path: Path,
) -> list[dict[str, Any]]:
    context = load_event_context(excel_path)
    normalized_event_name = normalize_event_name(event_name)

    if normalized_event_name not in context:
        available = ", ".join(sorted(context))
        raise ValueError(
            f"Event '{event_name}' not found in workbook. Available events: {available}"
        )

    current_context = context[normalized_event_name]
    allowed_events = {normalized_event_name, *current_context["related_events"]}

    data = json.loads(input_json_path.read_text(encoding="utf-8"))
    payloads = data.get("payloads", [])
    if not isinstance(payloads, list):
        raise ValueError(f"Input JSON payloads must be a list: {input_json_path}")

    simplified: list[dict[str, Any]] = []
    for payload_item in payloads:
        if not isinstance(payload_item, dict):
            continue

        payload_event = detect_event_name(payload_item)
        if payload_event not in allowed_events:
            continue

        important_fields = context.get(payload_event, current_context)["important_fields"]
        simplified.append(simplify_payload_item(payload_item, important_fields))

    return simplified


def build_default_output_path(input_json_path: Path, event_name: str) -> Path:
    safe_event_name = normalize_event_name(event_name) or "event"
    return input_json_path.with_name(f"{input_json_path.stem}_{safe_event_name}_simplified.json")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Simplify a large CFX JSON payload list by keeping only the target event, "
            "its related events, and the important fields defined in Excel."
        )
    )
    parser.add_argument("input_json", type=Path, help="Path to the large input JSON file.")
    parser.add_argument("event_name", help="Target CFX event name, such as StationStateChanged.")
    parser.add_argument(
        "-x",
        "--excel",
        type=Path,
        default=DEFAULT_EXCEL_PATH,
        help=f"Path to cfx_raw_flow_evidence.xlsx. Default: {DEFAULT_EXCEL_PATH}",
    )
    parser.add_argument(
        "-o",
        "--output",
        type=Path,
        help="Output JSON path. Defaults to <input>_<event>_simplified.json",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    output_path = args.output or build_default_output_path(args.input_json, args.event_name)

    simplified = simplify_payloads_for_event(
        input_json_path=args.input_json,
        event_name=args.event_name,
        excel_path=args.excel,
    )

    output_path.write_text(
        json.dumps(simplified, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(f"simplified {len(simplified)} payloads -> {output_path}")


if __name__ == "__main__":
    main()
