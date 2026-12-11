from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path
from typing import Any

from cfx_examiner.utils.paths import (
    EVENT_VALIDATOR_NOT_REVIEWED_DIRNAME,
    EVENT_VALIDATOR_REVIEWED_DIRNAME,
    GENERATED_NOT_REVIEWED_DIR,
    GENERATED_REVIEWED_DIR,
    PROJECT_ROOT,
    VALIDATOR_REGISTRY_PATH,
)

REGISTRY_PATH = VALIDATOR_REGISTRY_PATH


def _normalize_text(text: str) -> str:
    return re.sub(r"\s+", "", str(text or "").strip()).lower()


def _to_repo_relative(path_text: str) -> str:
    path = Path(str(path_text or "")).expanduser()
    try:
        resolved = path.resolve()
    except Exception:
        resolved = path
    try:
        return str(resolved.relative_to(PROJECT_ROOT))
    except Exception:
        return str(path_text or "")


def resolve_registry_script_path(path_text: str) -> Path:
    path = Path(str(path_text or ""))
    if path.is_absolute():
        return path
    return (PROJECT_ROOT / path).resolve()


def detect_review_status(path_text: str) -> str:
    resolved = resolve_registry_script_path(path_text)
    try:
        relative = resolved.relative_to(PROJECT_ROOT)
    except Exception:
        relative = resolved
    relative_text = str(relative).replace("\\", "/")
    reviewed_prefix = str(GENERATED_REVIEWED_DIR.relative_to(PROJECT_ROOT)).replace(
        "\\", "/"
    )
    not_reviewed_prefix = str(
        GENERATED_NOT_REVIEWED_DIR.relative_to(PROJECT_ROOT)
    ).replace("\\", "/")
    if relative_text.startswith(f"{reviewed_prefix}/") or relative_text == reviewed_prefix:
        return "reviewed"
    if relative_text.startswith(f"{not_reviewed_prefix}/") or relative_text == not_reviewed_prefix:
        return "not_reviewed"
    parts = set(relative_text.split("/"))
    if EVENT_VALIDATOR_REVIEWED_DIRNAME in parts:
        return "reviewed"
    if EVENT_VALIDATOR_NOT_REVIEWED_DIRNAME in parts:
        return "not_reviewed"
    return "unknown"


def _parse_updated_at(text: Any) -> datetime:
    try:
        return datetime.fromisoformat(str(text))
    except Exception:
        return datetime.min


def _read_registry() -> list[dict[str, Any]]:
    if not REGISTRY_PATH.exists():
        return []
    try:
        raw = json.loads(REGISTRY_PATH.read_text(encoding="utf-8"))
    except Exception:
        return []
    return raw if isinstance(raw, list) else []


def _write_registry(rows: list[dict[str, Any]]) -> None:
    REGISTRY_PATH.parent.mkdir(parents=True, exist_ok=True)
    REGISTRY_PATH.write_text(
        json.dumps(rows, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def normalize_registry_paths() -> None:
    rows = _read_registry()
    changed = False
    for row in rows:
        current = str(row.get("script_path", ""))
        normalized = _to_repo_relative(current)
        if normalized and normalized != current:
            row["script_path"] = normalized
            changed = True
    if changed:
        _write_registry(rows)


def sync_registry_metadata() -> list[dict[str, Any]]:
    rows = _read_registry()
    changed = False
    synced_rows: list[dict[str, Any]] = []

    for row in rows:
        synced = dict(row)
        current_path = str(synced.get("script_path", ""))
        normalized_path = _to_repo_relative(current_path)
        if normalized_path and normalized_path != current_path:
            synced["script_path"] = normalized_path
            changed = True

        review_status = detect_review_status(str(synced.get("script_path", "")))
        if synced.get("review_status") != review_status:
            synced["review_status"] = review_status
            changed = True

        synced_rows.append(synced)

    if changed:
        _write_registry(synced_rows)
    return synced_rows


def register_validator_script(
    event_name: str,
    rule_id: str,
    rule_text: str,
    script_path: str,
) -> dict[str, Any]:
    rows = _read_registry()
    normalized_event_name = _normalize_text(event_name)
    normalized_rule_text = _normalize_text(rule_text)

    new_row = {
        "event_name": event_name,
        "rule_id": rule_id,
        "rule_text": rule_text,
        "normalized_event_name": normalized_event_name,
        "normalized_rule_text": normalized_rule_text,
        "script_path": _to_repo_relative(script_path),
        "review_status": detect_review_status(script_path),
        "updated_at": datetime.now().isoformat(timespec="seconds"),
    }

    updated = False
    for index, row in enumerate(rows):
        if (
            _normalize_text(row.get("event_name", "")) == normalized_event_name
            and _normalize_text(row.get("rule_id", "")) == _normalize_text(rule_id)
            and _normalize_text(row.get("rule_text", "")) == normalized_rule_text
            and detect_review_status(str(row.get("script_path", "")))
            == new_row["review_status"]
        ):
            rows[index] = new_row
            updated = True
            break

    if not updated:
        rows.append(new_row)

    _write_registry(rows)
    return new_row


def find_validator_script(
    event_name: str,
    rule_text: str,
) -> tuple[str, dict[str, Any] | None]:
    rows = _read_registry()
    normalized_event_name = _normalize_text(event_name)
    normalized_rule_text = _normalize_text(rule_text)

    matches = [
        row
        for row in rows
        if _normalize_text(row.get("event_name", "")) == normalized_event_name
        and _normalize_text(row.get("rule_text", "")) == normalized_rule_text
    ]

    if not matches:
        return "not_found", None

    def _priority(row: dict[str, Any]) -> tuple[int, datetime]:
        review_status = str(row.get("review_status") or "").strip() or detect_review_status(
            str(row.get("script_path", ""))
        )
        rank = {
            "reviewed": 2,
            "not_reviewed": 1,
            "unknown": 0,
        }.get(review_status, 0)
        return (rank, _parse_updated_at(row.get("updated_at")))

    best = max(matches, key=_priority)
    if "review_status" not in best or not best.get("review_status"):
        best = dict(best)
        best["review_status"] = detect_review_status(str(best.get("script_path", "")))
    return "ok", best


def list_validator_scripts_for_event(event_name: str) -> list[dict[str, Any]]:
    normalized_event_name = _normalize_text(event_name)
    rows = sync_registry_metadata()

    matches = [
        dict(row)
        for row in rows
        if _normalize_text(row.get("event_name", "")) == normalized_event_name
    ]
    if not matches:
        return []

    deduped: dict[str, dict[str, Any]] = {}

    def _priority(row: dict[str, Any]) -> tuple[int, datetime]:
        review_status = str(row.get("review_status") or "").strip() or detect_review_status(
            str(row.get("script_path", ""))
        )
        rank = {
            "reviewed": 2,
            "not_reviewed": 1,
            "unknown": 0,
        }.get(review_status, 0)
        return (rank, _parse_updated_at(row.get("updated_at")))

    for row in matches:
        rule_id = str(row.get("rule_id") or "").strip()
        dedupe_key = _normalize_text(rule_id) or _normalize_text(row.get("rule_text", ""))
        existing = deduped.get(dedupe_key)
        if existing is None or _priority(row) > _priority(existing):
            row["review_status"] = str(row.get("review_status") or "").strip() or detect_review_status(
                str(row.get("script_path", ""))
            )
            row["resolved_script_path"] = str(
                resolve_registry_script_path(str(row.get("script_path", "")))
            )
            row["script_exists"] = Path(row["resolved_script_path"]).exists()
            deduped[dedupe_key] = row

    return sorted(
        deduped.values(),
        key=lambda row: (
            _normalize_text(row.get("event_name", "")),
            _normalize_text(row.get("rule_id", "")),
            _normalize_text(row.get("rule_text", "")),
        ),
    )
