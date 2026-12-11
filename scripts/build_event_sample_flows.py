from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from openpyxl import load_workbook

from cfx_examiner.utils.constant import (
    EVENT_RELATED_EVENTS_MAP,
    HUMAN_REVIEWED_RULES,
    HUMAN_REVIEWED_RULES_SHEET,
)
from cfx_examiner.utils.simplified_event_schema import (
    apply_event_schema_fields,
    get_event_schema_fields,
)


PROJECT_ROOT = Path(__file__).resolve().parents[1]
EVENT_DATA_DIR = PROJECT_ROOT / "data" / "event_data"
LM_DATA_DIR = PROJECT_ROOT / "lm-data" / "cfx"
TEST_DATA_DIR = PROJECT_ROOT / "test-data"
OLD_CONTEXT_DIR = PROJECT_ROOT / "old" / "compress_events" / "event_data"
WINDOW_RADIUS = 6
MAX_CANDIDATES_PER_EVENT = 12


def _normalize_event_name(name: Any) -> str:
    text = str(name or "").strip()
    if not text:
        return ""
    return text.split(".")[-1].strip()


def _detect_event_name_from_raw(raw_data: dict[str, Any]) -> str:
    message_name = _normalize_event_name(raw_data.get("MessageName"))
    if message_name:
        return message_name

    message_body = raw_data.get("MessageBody", {})
    if isinstance(message_body, dict):
        message_type = str(message_body.get("$type") or "").strip()
        if message_type:
            return _normalize_event_name(message_type.split(",")[0])

    return ""


def _simplify_raw_record(record: dict[str, Any]) -> dict[str, Any] | None:
    data = record.get("data", {})
    if not isinstance(data, dict):
        return None

    nested = data.get("Data", {})
    if not isinstance(nested, dict):
        return None

    raw_data = nested.get("RawData", {})
    if not isinstance(raw_data, dict):
        return None

    return _simplify_payload(raw_data, record.get("timestamp"))


def _simplify_payload_item(payload_item: dict[str, Any]) -> dict[str, Any] | None:
    payload = payload_item.get("Payload", {})
    if not isinstance(payload, dict):
        return None
    return _simplify_payload(payload, payload_item.get("time"))


def _simplify_payload(payload: dict[str, Any], fallback_time: Any) -> dict[str, Any] | None:
    message_body = payload.get("MessageBody", {})
    if not isinstance(message_body, dict):
        message_body = {}

    event_name = _detect_event_name_from_raw(payload)
    if not event_name:
        return None

    event: dict[str, Any] = {
        "event_name": event_name,
        "time": payload.get("TimeStamp") or fallback_time,
        "UniqueID": payload.get("UniqueID"),
    }
    apply_event_schema_fields(event, message_body, payload, get_event_schema_fields(event_name))
    return event


def _iter_event_streams() -> list[tuple[str, list[dict[str, Any]]]]:
    streams: list[tuple[str, list[dict[str, Any]]]] = []

    for path in sorted(LM_DATA_DIR.glob("*.jsonl")):
        events: list[dict[str, Any]] = []
        with path.open("r", encoding="utf-8") as handle:
            for line in handle:
                line = line.strip()
                if not line:
                    continue
                try:
                    record = json.loads(line)
                except json.JSONDecodeError:
                    continue
                simplified = _simplify_raw_record(record)
                if simplified:
                    events.append(simplified)
        if events:
            streams.append((path.name, events))

    for path in sorted(TEST_DATA_DIR.glob("*.json")):
        try:
            obj = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            continue

        payloads = obj.get("payloads", []) if isinstance(obj, dict) else []
        if not isinstance(payloads, list):
            continue

        events: list[dict[str, Any]] = []
        for payload_item in payloads:
            if not isinstance(payload_item, dict):
                continue
            simplified = _simplify_payload_item(payload_item)
            if simplified:
                events.append(simplified)
        if events:
            streams.append((path.name, events))

    return streams


def _load_reviewed_events() -> list[str]:
    wb = load_workbook(HUMAN_REVIEWED_RULES, data_only=True)
    try:
        ws = wb[HUMAN_REVIEWED_RULES_SHEET]
        current_event = ""
        events: list[str] = []
        seen: set[str] = set()

        for row in ws.iter_rows(values_only=True):
            event_cell = str(row[0] or "").strip() if len(row) > 0 else ""
            rule_cell = str(row[2] or "").strip() if len(row) > 2 else ""
            if event_cell:
                current_event = event_cell
            if current_event and rule_cell and current_event not in seen:
                events.append(current_event)
                seen.add(current_event)
        return events
    finally:
        wb.close()


def _load_related_events(event_name: str) -> list[str]:
    context_path = OLD_CONTEXT_DIR / event_name / "context.json"
    if context_path.exists():
        try:
            obj = json.loads(context_path.read_text(encoding="utf-8"))
            related = obj.get("related_events", [])
            if isinstance(related, list):
                return [_normalize_event_name(item) for item in related if _normalize_event_name(item)]
        except Exception:
            pass

    related = EVENT_RELATED_EVENTS_MAP.get(event_name, [])
    return [_normalize_event_name(item) for item in related if _normalize_event_name(item)]


def _candidate_signature(events: list[dict[str, Any]]) -> str:
    return "|".join(str(event.get("event_name", "")) for event in events)


def _build_candidates(
    event_name: str,
    related_events: list[str],
    streams: list[tuple[str, list[dict[str, Any]]]],
) -> list[dict[str, Any]]:
    candidates: list[dict[str, Any]] = []
    allowed = {event_name, *related_events}

    for source_file, events in streams:
        for index, event in enumerate(events):
            if event.get("event_name") != event_name:
                continue

            start = max(0, index - WINDOW_RADIUS)
            end = min(len(events), index + WINDOW_RADIUS + 1)
            window_events = events[start:end]
            relevant_count = sum(1 for item in window_events if item.get("event_name") in allowed)
            related_hits = len({item.get("event_name") for item in window_events if item.get("event_name") in set(related_events)})
            signature = _candidate_signature(window_events)
            candidates.append(
                {
                    "candidate_id": f"{event_name}_{len(candidates) + 1}",
                    "source_file": source_file,
                    "anchor_index": index,
                    "signature": signature,
                    "score": relevant_count * 10 + related_hits,
                    "event_names": [str(item.get("event_name", "")) for item in window_events],
                    "events": window_events,
                }
            )

    deduped: list[dict[str, Any]] = []
    seen_signatures: set[str] = set()
    for candidate in sorted(candidates, key=lambda item: item["score"], reverse=True):
        signature = candidate["signature"]
        if signature in seen_signatures:
            continue
        deduped.append(candidate)
        seen_signatures.add(signature)
        if len(deduped) >= MAX_CANDIDATES_PER_EVENT:
            break
    return deduped


def _select_flows_with_llm(
    event_name: str,
    related_events: list[str],
    candidates: list[dict[str, Any]],
) -> dict[str, Any] | None:
    if not candidates:
        return None
    del event_name, related_events
    return candidates[0]


def build_sample_flows() -> list[str]:
    reviewed_events = _load_reviewed_events()
    streams = _iter_event_streams()
    written: list[str] = []

    for event_name in reviewed_events:
        related_events = _load_related_events(event_name)
        candidates = _build_candidates(event_name, related_events, streams)
        selected = _select_flows_with_llm(event_name, related_events, candidates)
        if not selected:
            continue

        output_path = EVENT_DATA_DIR / event_name / "sample_flow.json"
        output_path.write_text(
            json.dumps(selected.get("events", []), ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        written.append(event_name)

    return written


if __name__ == "__main__":
    result = build_sample_flows()
    print(json.dumps({"written_events": result}, ensure_ascii=False, indent=2))
