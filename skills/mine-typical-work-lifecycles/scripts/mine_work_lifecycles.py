from __future__ import annotations

import argparse
import json
import re
import zipfile
from collections import defaultdict
from pathlib import Path
from typing import Any
import xml.etree.ElementTree as ET


PROJECT_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_INPUT_DIR = PROJECT_ROOT / "lm-data" / "cfx"
DEFAULT_STAGE2_PATH = PROJECT_ROOT / "cfx_stage2_event_research.xlsx"
DEFAULT_OUTPUT_PATH = PROJECT_ROOT / "output" / "typical_work_lifecycles.json"
TARGET_EVENTS = {
    "UnitsArrived",
    "WorkStarted",
    "WorkStageStarted",
    "WorkStagePaused",
    "WorkStageResumed",
    "WorkCompleted",
    "UnitsDeparted",
    "WorkStageCompleted",
}
SHEET_XML_PATH = "xl/worksheets/sheet1.xml"
SHARED_STRINGS_XML_PATH = "xl/sharedStrings.xml"
XML_NS = {"a": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}


def normalize_event_name(name: Any) -> str:
    if not name:
        return ""
    return str(name).split(".")[-1].strip()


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
            value = ""
            if cell.attrib.get("t") == "inlineStr":
                text_nodes = cell.findall(".//a:t", XML_NS)
                value = "".join(node.text or "" for node in text_nodes)
            else:
                value_node = cell.find("a:v", XML_NS)
                value = value_node.text if value_node is not None else ""
                if cell.attrib.get("t") == "s" and value:
                    value = shared_strings[int(value)]
            values_by_index[col_index] = value
        if max_index < 0:
            rows.append([])
            continue
        rows.append([values_by_index.get(i, "") for i in range(max_index + 1)])
    return rows


def split_multiline_cell(value: Any) -> list[str]:
    if value is None:
        return []
    text = str(value).strip()
    if not text:
        return []
    parts = re.split(r"[\r\n,，;；]+", text)
    return [part.strip() for part in parts if part.strip()]


def load_stage2_context(workbook_path: Path) -> dict[str, dict[str, Any]]:
    rows = iter_sheet_rows(workbook_path)
    headers = rows[0]
    idx = {header: i for i, header in enumerate(headers)}
    context: dict[str, dict[str, Any]] = {}
    for row in rows[1:]:
        event_name = normalize_event_name(row[idx["event_name"]] if len(row) > idx["event_name"] else "")
        if not event_name:
            continue
        context[event_name] = {
            "related_events": [
                normalize_event_name(item)
                for item in split_multiline_cell(row[idx.get("related_events", -1)] if idx.get("related_events", -1) >= 0 and len(row) > idx.get("related_events", -1) else "")
                if normalize_event_name(item)
            ],
            "important_fields": split_multiline_cell(row[idx.get("important_fields", -1)] if idx.get("important_fields", -1) >= 0 and len(row) > idx.get("important_fields", -1) else ""),
            "flow_relations": str(row[idx.get("flow_relations", -1)] if idx.get("flow_relations", -1) >= 0 and len(row) > idx.get("flow_relations", -1) else "").strip(),
        }
    return context


def iter_target_events(input_dir: Path) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    seq = 0
    for jsonl_path in sorted(input_dir.glob("*.jsonl")):
        with jsonl_path.open("r", encoding="utf-8") as handle:
            for raw_line in handle:
                obj = json.loads(raw_line)
                raw = ((obj.get("data") or {}).get("Data") or {}).get("RawData") or {}
                meta = ((obj.get("data") or {}).get("Data") or {}).get("Meta") or {}
                body = raw.get("MessageBody") or {}
                event_name = normalize_event_name(raw.get("MessageName") or body.get("$type"))
                if event_name not in TARGET_EVENTS:
                    continue
                seq += 1
                units = body.get("Units") if isinstance(body.get("Units"), list) else []
                first_unit = units[0] if units else {}
                stage = body.get("Stage") if isinstance(body.get("Stage"), dict) else {}
                records.append(
                    {
                        "seq": seq,
                        "event_name": event_name,
                        "time": raw.get("TimeStamp"),
                        "source": raw.get("Source") or meta.get("Source") or "UNKNOWN",
                        "deviceId": meta.get("DeviceID"),
                        "TransactionID": body.get("TransactionID"),
                        "PrimaryIdentifier": body.get("PrimaryIdentifier"),
                        "Lane": body.get("Lane"),
                        "UnitIdentifier": first_unit.get("UnitIdentifier"),
                        "Status": first_unit.get("Status"),
                        "StageSequence": stage.get("StageSequence"),
                        "StageName": stage.get("StageName"),
                        "StageType": stage.get("StageType"),
                        "PauseReason": body.get("PauseReason"),
                        "Result": body.get("Result"),
                        "UniqueID": raw.get("UniqueID"),
                    }
                )
    return records


def compact_event(record: dict[str, Any]) -> dict[str, Any]:
    keep_order = [
        "event_name",
        "time",
        "TransactionID",
        "PrimaryIdentifier",
        "Lane",
        "UnitIdentifier",
        "Status",
        "StageSequence",
        "StageName",
        "StageType",
        "PauseReason",
        "Result",
        "UniqueID",
    ]
    result: dict[str, Any] = {}
    for key in keep_order:
        value = record.get(key)
        if value not in (None, ""):
            result[key] = value
    return result


def mine_flows(
    records: list[dict[str, Any]],
    include_paused: bool,
    limit: int,
) -> list[dict[str, Any]]:
    by_source: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for record in records:
        by_source[record["source"]].append(record)

    normal: list[tuple[str, str, list[dict[str, Any]]]] = []
    paused: list[tuple[str, str, list[dict[str, Any]]]] = []

    for source, items in by_source.items():
        by_tx: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for item in items:
            tx = item.get("TransactionID")
            if tx:
                by_tx[tx].append(item)

        for tx, seqs in by_tx.items():
            names = [item["event_name"] for item in seqs]
            if not {"WorkStarted", "WorkStageStarted", "WorkCompleted"}.issubset(names):
                continue

            ws = min(i for i, item in enumerate(seqs) if item["event_name"] == "WorkStarted")
            wc_candidates = [
                i for i, item in enumerate(seqs)
                if item["event_name"] == "WorkCompleted" and i >= ws
            ]
            if not wc_candidates:
                continue
            wc = wc_candidates[0]
            core = seqs[ws:wc + 1]

            before = [item for item in items if item["seq"] < core[0]["seq"] and item["event_name"] == "UnitsArrived"]
            after = [item for item in items if item["seq"] > core[-1]["seq"] and item["event_name"] == "UnitsDeparted"]
            if not before or not after:
                continue

            flow = [before[-1], *core, after[0]]
            flow_names = [item["event_name"] for item in flow]

            has_pause = "WorkStagePaused" in flow_names and "WorkStageResumed" in flow_names
            if has_pause:
                paused.append((source, tx, flow))
            elif flow_names == [
                "UnitsArrived",
                "WorkStarted",
                "WorkStageStarted",
                "WorkCompleted",
                "UnitsDeparted",
            ]:
                normal.append((source, tx, flow))

    output: list[dict[str, Any]] = []

    for source, tx, flow in normal:
        output.append(
            {
                "label": f"normal_flow_{flow[0]['deviceId']}_{flow[0].get('UnitIdentifier')}",
                "flow_kind": "work_normal",
                "deviceId": flow[0]["deviceId"],
                "source": source,
                "transactionId": tx,
                "events": [compact_event(item) for item in flow],
            }
        )
        if len(output) >= limit:
            return output

    if include_paused:
        for source, tx, flow in paused:
            output.append(
                {
                    "label": f"pause_resume_flow_{flow[0]['deviceId']}_{flow[1].get('TransactionID')}",
                    "flow_kind": "work_pause_resume",
                    "deviceId": flow[0]["deviceId"],
                    "source": source,
                    "transactionId": tx,
                    "events": [compact_event(item) for item in flow],
                }
            )
            if len(output) >= limit:
                return output

    return output


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Mine a few representative real work lifecycle flows.")
    parser.add_argument("--input-dir", type=Path, default=DEFAULT_INPUT_DIR)
    parser.add_argument("--stage2-path", type=Path, default=DEFAULT_STAGE2_PATH)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT_PATH)
    parser.add_argument("--limit", type=int, default=3)
    parser.add_argument("--include-paused", action="store_true")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    _ = load_stage2_context(args.stage2_path)
    records = iter_target_events(args.input_dir)
    flows = mine_flows(records, include_paused=args.include_paused, limit=args.limit)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(flows, ensure_ascii=False, indent=2), encoding="utf-8")
    print(args.output)


if __name__ == "__main__":
    main()
