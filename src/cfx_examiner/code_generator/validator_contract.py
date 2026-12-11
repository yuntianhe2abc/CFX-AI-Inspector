from __future__ import annotations

import inspect
from typing import Any


VALIDATE_SIGNATURE = (
    "def validate(events: list[dict[str, Any]], control_type: str | None = None) "
    "-> list[dict[str, Any]]"
)

PASS_CONTRACT = "pass -> []"
FAIL_CONTRACT = (
    'fail -> [{"rule_id": "...", "error": "...", "event": ...}]'
)

REQUIRED_FAILURE_KEYS = ("rule_id", "error")


def is_failure_item(item: Any) -> bool:
    if not isinstance(item, dict):
        return False
    return isinstance(item.get("rule_id"), str) and isinstance(item.get("error"), str)


def classify_validate_result(result: Any) -> str:
    """Classify validate(events) output contract.

    Returns:
    - "pass_list": []
    - "error_list": [{"rule_id": "...", "error": "...", ...}, ...]
    - "invalid": anything else
    """
    if not isinstance(result, list):
        return "invalid"
    if len(result) == 0:
        return "pass_list"
    if all(is_failure_item(item) for item in result):
        return "error_list"
    return "invalid"


CONTRACT_PROMPT_BLOCK = (
    "Validator contract:\n"
    f"- {PASS_CONTRACT}\n"
    f"- {FAIL_CONTRACT}\n"
    "- Boolean lists such as [True, False] are invalid validator results."
)


def invoke_validate(
    validate_fn: Any,
    events: list[dict[str, Any]],
    control_type: str | None = None,
) -> Any:
    """Invoke validate with backward compatibility for 1-arg and 2-arg validators."""
    try:
        param_count = len(inspect.signature(validate_fn).parameters)
    except Exception:
        param_count = 1

    if param_count >= 2:
        return validate_fn(events, control_type)
    return validate_fn(events)
