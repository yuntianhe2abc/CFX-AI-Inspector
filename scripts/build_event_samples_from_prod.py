from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from cfx_examiner.utils.simplified_event_schema import (
    apply_event_schema_fields,
    get_event_schema_fields,
)


PROJECT_ROOT = Path(__file__).resolve().parents[1]
EVENT_DATA_DIR = PROJECT_ROOT / "data" / "event_data"
LM_DATA_DIR = PROJECT_ROOT / "lm-data" / "cfx"
TEST_DATA_DIR = PROJECT_ROOT / "test-data"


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

    message_body = raw_data.get("MessageBody", {})
    if not isinstance(message_body, dict):
        message_body = {}

    event_name = _detect_event_name_from_raw(raw_data)
    if not event_name:
        return None

    event: dict[str, Any] = {
        "event_name": event_name,
        "time": raw_data.get("TimeStamp") or record.get("timestamp"),
        "UniqueID": raw_data.get("UniqueID"),
    }
    apply_event_schema_fields(event, message_body, raw_data, get_event_schema_fields(event_name))
    return event


def _simplify_payload_item(payload_item: dict[str, Any]) -> dict[str, Any] | None:
    payload = payload_item.get("Payload", {})
    if not isinstance(payload, dict):
        return None

    message_body = payload.get("MessageBody", {})
    if not isinstance(message_body, dict):
        message_body = {}

    event_name = _detect_event_name_from_raw(payload)
    if not event_name:
        return None

    event: dict[str, Any] = {
        "event_name": event_name,
        "time": payload.get("TimeStamp") or payload_item.get("time"),
        "UniqueID": payload.get("UniqueID"),
    }
    apply_event_schema_fields(event, message_body, payload, get_event_schema_fields(event_name))
    return event


def _iter_simplified_events() -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []

    for path in sorted(LM_DATA_DIR.glob("*.jsonl")):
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

    for path in sorted(TEST_DATA_DIR.glob("*.json")):
        try:
            obj = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            continue

        payloads = obj.get("payloads", []) if isinstance(obj, dict) else []
        if not isinstance(payloads, list):
            continue

        for payload_item in payloads:
            if not isinstance(payload_item, dict):
                continue
            simplified = _simplify_payload_item(payload_item)
            if simplified:
                events.append(simplified)

    return events


def _sample_signature(sample: dict[str, Any]) -> str:
    return json.dumps(sample, ensure_ascii=False, sort_keys=True)


def _sample_key_set(sample: dict[str, Any]) -> set[str]:
    return set(sample.keys())


def build_samples() -> list[str]:
    target_events = sorted(path.name for path in EVENT_DATA_DIR.iterdir() if path.is_dir())
    simplified_events = _iter_simplified_events()

    samples_by_event: dict[str, list[dict[str, Any]]] = {event: [] for event in target_events}
    signatures_by_event: dict[str, set[str]] = {event: set() for event in target_events}
    covered_keys_by_event: dict[str, set[str]] = {event: set() for event in target_events}

    for simplified in simplified_events:
        event_name = simplified.get("event_name", "")
        if event_name not in samples_by_event:
            continue

        signature = _sample_signature(simplified)
        if signature in signatures_by_event[event_name]:
            continue

        sample_keys = _sample_key_set(simplified)
        adds_new_keys = bool(sample_keys - covered_keys_by_event[event_name])
        current_samples = samples_by_event[event_name]

        if len(current_samples) < 10:
            if adds_new_keys or len(current_samples) < 3:
                current_samples.append(simplified)
                signatures_by_event[event_name].add(signature)
                covered_keys_by_event[event_name].update(sample_keys)
            elif len(current_samples) < 10:
                current_samples.append(simplified)
                signatures_by_event[event_name].add(signature)
        if all(len(samples_by_event[event]) >= 10 for event in target_events):
            break

    written: list[str] = []

    for event_name in target_events:
        samples = samples_by_event.get(event_name, [])
        if not samples:
            continue

        output_path = EVENT_DATA_DIR / event_name / "sample.json"
        output_path.write_text(
            json.dumps(samples[:10], ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        written.append(event_name)

    return written


if __name__ == "__main__":
    result = build_samples()
    print(json.dumps({"written_events": result}, ensure_ascii=False, indent=2))
