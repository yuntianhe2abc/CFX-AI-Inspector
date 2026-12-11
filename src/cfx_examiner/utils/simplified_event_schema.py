from __future__ import annotations

import json
from pathlib import Path
from typing import Any


PROJECT_ROOT = Path(__file__).resolve().parents[3]
SCHEMA_PATH = PROJECT_ROOT / "data" / "shared" / "simplified_event_schemas.json"


def load_simplified_event_schema_map() -> dict[str, list[str]]:
    if not SCHEMA_PATH.exists():
        return {}
    try:
        data = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    except Exception:
        return {}
    if not isinstance(data, dict):
        return {}
    output: dict[str, list[str]] = {}
    for key, value in data.items():
        if isinstance(value, list):
            output[str(key)] = [str(item) for item in value if str(item).strip()]
    return output


SCHEMA_MAP = load_simplified_event_schema_map()
TEMPORAL_FIELDS = {"time", "timestamp", "TimeStamp"}


def get_event_schema_fields(event_name: str) -> list[str]:
    fields = SCHEMA_MAP.get(str(event_name or "").strip(), [])
    return [field for field in fields if field not in TEMPORAL_FIELDS]


def flatten_structure(data: Any, prefix: str = "") -> dict[str, Any]:
    if isinstance(data, dict):
        result: dict[str, Any] = {}
        for key, value in data.items():
            next_prefix = f"{prefix}.{key}" if prefix else str(key)
            result.update(flatten_structure(value, next_prefix))
        if not data and prefix:
            result[prefix] = {}
        return result

    if isinstance(data, list):
        result: dict[str, Any] = {}
        for index, value in enumerate(data):
            next_prefix = f"{prefix}[{index}]" if prefix else f"[{index}]"
            result.update(flatten_structure(value, next_prefix))
        if not data and prefix:
            result[prefix] = []
        return result

    if not prefix:
        return {"value": data}
    return {prefix: data}


def _extract_from_path(container: dict[str, Any], path: str) -> Any:
    current: Any = container
    for part in path.split("."):
        if not isinstance(current, dict):
            return None
        current = current.get(part)
        if current is None:
            return None
    return current


def _is_nested_object(value: Any) -> bool:
    return isinstance(value, dict)


def apply_event_schema_fields(
    event: dict[str, Any],
    message_body: dict[str, Any],
    payload: dict[str, Any],
    schema_fields: list[str],
) -> None:
    flat_body = flatten_structure(message_body)

    for field in schema_fields:
        if field in {"MessageName", "Version"}:
            value = payload.get(field)
            if value is not None:
                event.setdefault(field, value)
            continue

        if field in TEMPORAL_FIELDS:
            continue

        if field in {"UniqueID", "RequestID", "Source", "Target"}:
            value = payload.get(field)
            if value is not None:
                event.setdefault(field, value)
            continue

        value = _extract_from_path(message_body, field)
        if value is not None:
            if not _is_nested_object(value):
                event.setdefault(field.split(".")[-1], value)
            continue

        if field in message_body:
            value = message_body.get(field)
            if not _is_nested_object(value):
                event.setdefault(field, value)
            continue

        exact_matches = {path: value for path, value in flat_body.items() if path == field}
        if exact_matches:
            path, value = next(iter(exact_matches.items()))
            if not _is_nested_object(value):
                event.setdefault(path.split(".")[-1].split("]")[-1], value)
            continue

        leaf = field.split(".")[-1]
        leaf_matches = [
            (path, value)
            for path, value in flat_body.items()
            if path.split(".")[-1].rstrip("]").split("[")[-1] == leaf
        ]
        if not leaf_matches:
            continue

        preferred = next(
            ((path, value) for path, value in leaf_matches if "[0]" in path),
            leaf_matches[0],
        )
        path, value = preferred
        if not _is_nested_object(value):
            event.setdefault(leaf, value)
