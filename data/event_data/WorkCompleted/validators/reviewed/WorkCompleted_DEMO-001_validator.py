"""Demo rule for a simplified CFX work lifecycle."""

from typing import Any


def validate(
    events: list[dict[str, Any]], control_type: str | None = None
) -> list[dict[str, Any]]:
    started: set[str] = set()
    findings: list[dict[str, Any]] = []

    for event in events:
        transaction_id = event.get("TransactionID")
        if not isinstance(transaction_id, str) or not transaction_id:
            continue

        match event.get("event_name"):
            case "WorkStarted":
                started.add(transaction_id)
            case "WorkCompleted" if transaction_id not in started:
                findings.append({
                    "rule_id": "DEMO-001",
                    "error": "WorkCompleted has no preceding WorkStarted for this transaction.",
                    "event": event,
                })

    return findings
