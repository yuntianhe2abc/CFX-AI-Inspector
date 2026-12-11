from __future__ import annotations

import json
import time
from typing import Any
from pydantic import BaseModel, Field
from loguru import logger

from cfx_examiner.code_generator.validator_orchestrator_agent import (
    DEFAULT_AGENT_RECURSION_LIMIT,
    invoke_validator_generation_agent,
)
from cfx_examiner.code_generator.validator_contract import classify_validate_result
from cfx_examiner.code_generator.validator_contract import invoke_validate
from cfx_examiner.code_generator.validator_generation_adapter import (
    load_validator_module,
)
from cfx_examiner.code_generator.gitlab_sync import (
    sync_generated_validator_to_gitlab,
)
from cfx_examiner.code_generator.validator_registry import (
    detect_review_status,
    list_validator_scripts_for_event,
    register_validator_script,
    resolve_registry_script_path,
)
from cfx_examiner.utils.llm_util import LLM_CONFIGURED, llm
from cfx_examiner.utils.structure_llm_output import generate_with_structured_output
from cfx_examiner.utils.simplified_event_schema import (
    apply_event_schema_fields,
    get_event_schema_fields,
)


class ViolationLocatorResult(BaseModel):
    locator_text: str = ""


MAX_LOCATOR_VIOLATIONS = 10
MAX_FAILURE_DETAILS_IN_RESPONSE = 10
MAX_LLM_SUMMARY_VIOLATIONS = 20
MAX_GROUPED_EVENT_IDS_IN_RESPONSE = 20


def _detect_event_name(payload_item: dict[str, Any]) -> str:
    scenario = str(payload_item.get("scenario") or "").strip()
    if scenario:
        return scenario.split(".")[-1].strip()

    payload = payload_item.get("Payload", {})
    if isinstance(payload, dict):
        message_name = str(payload.get("MessageName") or "").strip()
        if message_name:
            return message_name.split(".")[-1].strip()

        message_body = payload.get("MessageBody", {})
        if isinstance(message_body, dict):
            message_type = str(message_body.get("$type") or "").strip()
            if message_type:
                return message_type.split(",")[0].split(".")[-1].strip()

    return ""


def _detect_device_type(control_type: Any) -> str:
    normalized = str(control_type or "").strip().lower()
    if normalized == "pc_base":
        return "pc"
    if normalized == "plc_base":
        return "plc"
    return "unknown"


def _infer_control_type(device_id: Any) -> str | None:
    normalized = str(device_id or "").strip().lower()
    if not normalized:
        return None
    if normalized.startswith("plc."):
        return "plc_base"
    if normalized.startswith("pc.") or normalized.startswith("cfx."):
        return "pc_base"
    return None


def _extract_flow_meta(raw_flow: dict[str, Any]) -> dict[str, Any]:
    meta: dict[str, Any] = {}
    if "deviceId" in raw_flow:
        meta["deviceId"] = raw_flow.get("deviceId")

    control_type = raw_flow.get("control_type")
    if not control_type:
        control_type = _infer_control_type(raw_flow.get("deviceId"))
    if control_type:
        meta["control_type"] = control_type

    meta["device_type"] = _detect_device_type(meta.get("control_type"))
    return meta


def _normalize_payload_event(
    payload_item: dict[str, Any],
    flow_meta: dict[str, Any],
) -> dict[str, Any]:
    payload = payload_item.get("Payload", {})
    if not isinstance(payload, dict):
        payload = {}

    message_body = payload.get("MessageBody", {})
    if not isinstance(message_body, dict):
        message_body = {}

    event = {
        "event_name": _detect_event_name(payload_item),
        "message_name": payload.get("MessageName"),
        "source": payload.get("Source"),
        "target": payload.get("Target"),
        "request_id": payload.get("RequestID"),
        "unique_id": payload.get("UniqueID"),
    }
    schema_fields = get_event_schema_fields(event["event_name"])
    apply_event_schema_fields(event, message_body, payload, schema_fields)

    for key, value in flow_meta.items():
        event.setdefault(key, value)

    event["_flow_meta"] = flow_meta
    return event


def _coerce_raw_payloads(raw_flow: dict[str, Any]) -> list[dict[str, Any]]:
    payloads = raw_flow.get("payloads", [])
    if not isinstance(payloads, list):
        return []

    flow_meta = _extract_flow_meta(raw_flow)
    return [
        _normalize_payload_event(payload_item, flow_meta)
        for payload_item in payloads
        if isinstance(payload_item, dict)
    ]


def generate_validator_script(
    event_name: str,
    rule_id: str,
    rule_text: str,
    *,
    control_type: str | None = None,
    thread_id: str | None = None,
    enable_logs: bool = True,
    recursion_limit: int | None = DEFAULT_AGENT_RECURSION_LIMIT,
) -> dict[str, Any]:
    result = invoke_validator_generation_agent(
        event_name=event_name,
        rule_id=rule_id,
        rule_text=rule_text,
        control_type=control_type,
        thread_id=thread_id,
        enable_logs=enable_logs,
        recursion_limit=recursion_limit,
    )
    payload = result.model_dump()

    if payload.get("script_path"):
        register_validator_script(
            event_name=event_name,
            rule_id=rule_id,
            rule_text=rule_text,
            script_path=payload["script_path"],
        )

    success = bool(payload.get("success"))
    cannot_generate = bool(payload.get("cannot_generate"))
    refusal_reason = str(payload.get("refusal_reason") or "").strip()
    script_path = payload.get("script_path", "")
    test_all_passed = bool(payload.get("test_all_passed"))

    if cannot_generate:
        status = "cannot_generate"
        message = (
            f"Unable to generate a reliable script: {refusal_reason}"
            if refusal_reason
            else "Unable to generate a reliable script. Provide a clearer rule or more context."
        )
    elif success:
        status = "generated"
        message = "The script was generated and passed the automated tests."
    elif script_path:
        status = "generated_with_issues"
        message = "The script was generated, but some automated tests failed. Human review is recommended."
    else:
        status = "generation_failed"
        message = "Script generation failed."

    script_text = payload.get("script_text", "")
    script_lines = script_text.splitlines()

    sync_note = ""
    if script_path:
        try:
            synced, sync_message = sync_generated_validator_to_gitlab(
                script_path=script_path,
                rule_id=rule_id,
                event_name=event_name,
            )
            if sync_message:
                sync_note = sync_message
        except Exception as exc:
            sync_note = f"GitLab sync failed: {exc}"

    if sync_note:
        message = f"{message} {sync_note}"

    return {
        "ok": success,
        "status": status,
        "message": message,
        "event_name": event_name,
        "rule_id": rule_id,
        "rule_text": rule_text,
        "script": {
            "format": "python",
            "filename": f"{rule_id}_validator.py",
            "content": script_text,
            "lines": script_lines,
            "line_count": len(script_lines),
        },
        "test_all_passed": test_all_passed,
        "confidence": payload.get("confidence", 0.0),
        "require_review": True,
        "cannot_generate": cannot_generate,
        "refusal_reason": refusal_reason,
    }


def _coerce_events(flow_data: Any) -> list[dict[str, Any]]:
    # Accept both simplified events and raw CFX envelopes at the API boundary.
    if isinstance(flow_data, list):
        return [event for event in flow_data if isinstance(event, dict)]
    if isinstance(flow_data, dict):
        payload_events = _coerce_raw_payloads(flow_data)
        if payload_events:
            return payload_events
        events = flow_data.get("events", [])
        if isinstance(events, list):
            return [event for event in events if isinstance(event, dict)]
    return []


def _extract_failure_detail(validation_result: Any) -> str:
    if not isinstance(validation_result, list) or not validation_result:
        return "Validation failed. Review the affected messages and key fields."

    first_error = validation_result[0]
    if not isinstance(first_error, dict):
        return "Validation failed. Review the affected messages and key fields."

    error_text = str(first_error.get("error") or "").strip()
    event = first_error.get("event")
    if not isinstance(event, dict):
        return error_text or "Validation failed. Review the affected messages and key fields."

    details: list[str] = []
    for key in (
        "TransactionID",
        "StageSequence",
        "StageName",
        "StageType",
        "FaultOccurrenceId",
        "UnitIdentifier",
        "CarrierIdentifier",
    ):
        value = event.get(key)
        if value not in (None, ""):
            details.append(f"{key}={value}")

    if details and error_text:
        details_text = "，".join(details)
        if details_text not in error_text:
            return f"{error_text}（{details_text}）"

    if error_text:
        return error_text

    if details:
        return "；".join(details)

    return "Validation failed. Review the affected messages and key fields."


def _build_validation_user_message(
    *,
    event_name: str,
    rule_id: str,
    rule_text: str,
    status: str,
    flow_meta: dict[str, Any],
    validation_result: Any,
    review_status: str = "reviewed",
) -> str:
    review_hint = (
        "This validator is awaiting human review. Treat the result as preliminary."
        if review_status != "reviewed"
        else ""
    )
    device_id = flow_meta.get("deviceId") or "Unknown device"
    device_type = flow_meta.get("device_type") or "unknown"
    if status == "pass":
        suffix = f" {review_hint}" if review_hint else ""
        return (
            f"Device: {device_id} ({device_type})\n"
            f"Rule: {rule_text}\n"
            "Result: Passed\n"
            f"Details: The matching messages satisfy the rule's sequence requirements. {suffix}".rstrip()
        )

    if status == "fail":
        fail_detail = _extract_failure_detail(validation_result)
        suffix = f" {review_hint}" if review_hint else ""
        return (
            f"Device: {device_id} ({device_type})\n"
            f"Rule: {rule_id or rule_text}\n"
            "Result: Failed\n"
            f"Details: {fail_detail} {suffix}".rstrip()
        )

    suffix = f" {review_hint}" if review_hint else ""
    return (
        f"Device: {device_id} ({device_type})\n"
        f"Rule: {rule_id or rule_text}\n"
        "Result: Failed\n"
        f"Details: Review the affected messages and key fields. {suffix}".rstrip()
    )


def _validate_single_rule(
    *,
    record: dict[str, Any],
    events: list[dict[str, Any]],
    flow_meta: dict[str, Any],
) -> dict[str, Any]:
    script_path = resolve_registry_script_path(str(record["script_path"]))
    review_status = str(
        record.get("review_status") or ""
    ).strip() or detect_review_status(str(record.get("script_path", "")))
    rule_id = str(record.get("rule_id", "")).strip()
    rule_text = str(record.get("rule_text", "")).strip()

    if not script_path.exists():
        return {
            "ok": False,
            "status": "script_missing_on_disk",
            "message": f"{rule_id or rule_text}: The registry entry exists, but the script file is missing.",
            "rule_id": rule_id,
            "rule_text": rule_text,
            "review_status": review_status,
            "script_path": str(script_path),
        }

    module = load_validator_module(script_path)
    # Keep device metadata separate from the ordered events passed to rules.
    result = invoke_validate(module.validate, events, flow_meta.get("control_type"))
    result_kind = classify_validate_result(result)

    if result_kind == "invalid":
        user_message = _build_validation_user_message(
            event_name=str(record.get("event_name", "")),
            rule_id=rule_id,
            rule_text=rule_text,
            status="invalid_validator_result",
            flow_meta=flow_meta,
            validation_result=result,
            review_status=review_status,
        )
        return {
            "ok": False,
            "status": "invalid_validator_result",
            "message": user_message,
            "rule_id": rule_id,
            "rule_text": rule_text,
            "review_status": review_status,
            "script_path": str(script_path),
            "validation_result": result,
        }

    if result_kind == "error_list":
        user_message = _build_validation_user_message(
            event_name=str(record.get("event_name", "")),
            rule_id=rule_id,
            rule_text=rule_text,
            status="fail",
            flow_meta=flow_meta,
            validation_result=result,
            review_status=review_status,
        )
        return {
            "ok": True,
            "status": "fail",
            "message": user_message,
            "rule_id": rule_id,
            "rule_text": rule_text,
            "review_status": review_status,
            "script_path": str(script_path),
            "validation_result": result,
        }

    user_message = _build_validation_user_message(
        event_name=str(record.get("event_name", "")),
        rule_id=rule_id,
        rule_text=rule_text,
        status="pass",
        flow_meta=flow_meta,
        validation_result=result,
        review_status=review_status,
    )
    return {
        "ok": True,
        "status": "pass",
        "message": user_message,
        "rule_id": rule_id,
        "rule_text": rule_text,
        "review_status": review_status,
        "script_path": str(script_path),
        "validation_result": result,
    }


def _validate_event_records(
    *,
    event_name: str,
    records: list[dict[str, Any]],
    events: list[dict[str, Any]],
    flow_meta: dict[str, Any],
) -> dict[str, Any]:
    results = [
        _validate_single_rule(record=record, events=events, flow_meta=flow_meta)
        for record in records
    ]
    missing_results = [
        item for item in results if item["status"] == "script_missing_on_disk"
    ]
    invalid_results = [
        item for item in results if item["status"] == "invalid_validator_result"
    ]
    failed_results = [item for item in results if item["status"] == "fail"]
    passed_results = [item for item in results if item["status"] == "pass"]

    if failed_results:
        overall_status = "fail"
        ok = True
        message = f"{event_name}: {len(failed_results)} of {len(results)} rules failed."
    elif invalid_results:
        overall_status = "invalid_validator_result"
        ok = False
        message = f"{event_name}: {len(invalid_results)} validators returned invalid results."
    elif missing_results:
        overall_status = "partial_scripts_missing"
        ok = False
        message = f"{event_name}: {len(missing_results)} of {len(results)} registered scripts are missing."
    else:
        overall_status = "pass"
        ok = True
        message = f"{event_name}: All {len(results)} rules passed."

    return {
        "ok": ok,
        "status": overall_status,
        "message": message,
        "messages": [item["message"] for item in results],
        "event_name": event_name,
        "summary": {
            "total_rules": len(results),
            "passed_rules": len(passed_results),
            "failed_rules": len(failed_results),
            "invalid_rules": len(invalid_results),
            "missing_scripts": len(missing_results),
        },
        "results": results,
    }


def validate_event_flow(
    event_name: str,
    flow_data: Any,
) -> dict[str, Any]:
    records = list_validator_scripts_for_event(event_name)
    if not records:
        return {
            "ok": False,
            "status": "script_not_generated",
            "message": f"No validator scripts are available for {event_name}.",
            "event_name": event_name,
            "results": [],
        }

    events = _coerce_events(flow_data)
    if not events:
        message = "flow_data must include a nonempty, ordered event list."
        return {
            "ok": False,
            "status": "invalid_event_flow",
            "message": message,
        }

    flow_meta = {}
    if isinstance(flow_data, dict):
        flow_meta = _extract_flow_meta(flow_data)

    return _validate_event_records(
        event_name=event_name,
        records=records,
        events=events,
        flow_meta=flow_meta,
    )


def _distinct_event_names(events: list[dict[str, Any]]) -> list[str]:
    ordered: list[str] = []
    seen: set[str] = set()
    for event in events:
        event_name = str(event.get("event_name") or "").strip()
        if not event_name or event_name in seen:
            continue
        seen.add(event_name)
        ordered.append(event_name)
    return ordered


def _normalize_selection(items: list[str] | None) -> list[str]:
    if not items:
        return []
    ordered: list[str] = []
    seen: set[str] = set()
    for item in items:
        normalized = str(item or "").strip()
        if not normalized:
            continue
        lowered = normalized.lower()
        if lowered in seen:
            continue
        seen.add(lowered)
        ordered.append(normalized)
    return ordered


def _filter_records_by_rule_ids(
    records: list[dict[str, Any]],
    selected_rule_ids: list[str],
) -> list[dict[str, Any]]:
    if not selected_rule_ids:
        return records
    allowed_rule_ids = {item.lower() for item in selected_rule_ids}
    return [
        record
        for record in records
        if str(record.get("rule_id") or "").strip().lower() in allowed_rule_ids
    ]


def _collect_all_violations(
    event_results: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    violations: list[dict[str, Any]] = []
    for event_result in event_results:
        event_name = str(event_result.get("event_name") or "").strip()
        for rule_result in event_result.get("results", []):
            status = str(rule_result.get("status") or "").strip()
            base_item = {
                "event_name": event_name,
                "rule_id": rule_result.get("rule_id"),
                "rule_text": rule_result.get("rule_text"),
                "status": status,
                "message": rule_result.get("message"),
            }
            if status == "fail":
                validation_result = rule_result.get("validation_result")
                if isinstance(validation_result, list) and validation_result:
                    for item in validation_result:
                        if isinstance(item, dict):
                            violations.append(base_item | {"violation": item})
                        else:
                            violations.append(
                                base_item | {"violation": {"error": str(item)}}
                            )
                else:
                    violations.append(base_item)
            elif status in {"invalid_validator_result", "script_missing_on_disk"}:
                violations.append(base_item)
    return violations


def _extract_event_identifier(event: dict[str, Any]) -> str:
    for key in (
        "unique_id",
        "UniqueID",
        "TransactionID",
        "FaultOccurrenceId",
        "UnitIdentifier",
    ):
        value = event.get(key)
        if value not in (None, ""):
            return str(value)
    return ""


def _compact_event_for_locator(event: dict[str, Any]) -> dict[str, Any]:
    compact: dict[str, Any] = {}
    for key, value in event.items():
        if key == "_flow_meta":
            continue
        if isinstance(value, (dict, list)):
            continue
        if value in (None, ""):
            continue
        compact[key] = value
    return compact


def _find_event_index(
    events: list[dict[str, Any]], target_event: dict[str, Any]
) -> int:
    for index, event in enumerate(events):
        if event is target_event:
            return index

    target_event_id = _extract_event_identifier(target_event)
    if target_event_id:
        for index, event in enumerate(events):
            if _extract_event_identifier(event) == target_event_id:
                return index

    return -1


def _generate_violation_locator_text(
    *,
    rule_id: str,
    rule_text: str,
    error: str,
    event: dict[str, Any] | None,
    events: list[dict[str, Any]],
) -> str:
    if not LLM_CONFIGURED or not isinstance(event, dict):
        return ""

    event_index = _find_event_index(events, event)
    if event_index < 0:
        return ""

    start = max(0, event_index - 2)
    end = min(len(events), event_index + 3)
    window = []
    for idx in range(start, end):
        item = _compact_event_for_locator(events[idx])
        item["_index"] = idx
        window.append(item)

    prompt = (
        "You locate violations in manufacturing event flows.\n"
        "Use the rule, error, and nearby events to write one actionable diagnostic sentence.\n"
        "Requirements:\n"
        "1. Return the diagnostic sentence only.\n"
        "2. Identify relevant messages, IDs, or sequence relationships.\n"
        "3. Return an empty string if the window adds no actionable detail.\n\n"
        f"rule_id: {rule_id}\n"
        f"rule_text: {rule_text}\n"
        f"error: {error}\n"
        f"current_event_index: {event_index}\n"
        f"window: {json.dumps(window, ensure_ascii=False)}"
    )
    result = generate_with_structured_output(
        prompt=prompt,
        output_model=ViolationLocatorResult,
    )
    if result.success and result.data:
        locator_text = str(result.data.locator_text or "").strip()
        return locator_text
    return ""


def _build_failure_details(
    violations: list[dict[str, Any]],
    events: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    details: list[dict[str, Any]] = []
    enable_locator = len(violations) <= MAX_LOCATOR_VIOLATIONS
    for item in violations:
        violation = item.get("violation")
        event = violation.get("event") if isinstance(violation, dict) else None
        error = ""
        if isinstance(violation, dict):
            error = str(violation.get("error") or "").strip()
        if not error:
            error = str(item.get("message") or "").strip()

        event_id = ""
        locator_text = ""
        if enable_locator and isinstance(event, dict):
            event_id = _extract_event_identifier(event)
            locator_text = _generate_violation_locator_text(
                rule_id=str(item.get("rule_id") or "").strip(),
                rule_text=str(item.get("rule_text") or "").strip(),
                error=error,
                event=event,
                events=events,
            )
        elif isinstance(event, dict):
            event_id = _extract_event_identifier(event)

        details.append(
            {
                "event_name": item.get("event_name"),
                "rule_id": item.get("rule_id"),
                "rule_text": item.get("rule_text"),
                "event_id": event_id,
                "error": error,
                "locator_text": locator_text,
            }
        )
    return details


def _build_failure_text(failure_details: list[dict[str, Any]]) -> str:
    if not failure_details:
        return ""
    lines: list[str] = []
    for item in failure_details:
        event_id = str(item.get("event_id") or "").strip() or "unknown"
        error = str(item.get("error") or "").strip() or "Rule violation"
        locator_text = str(item.get("locator_text") or "").strip()
        if locator_text:
            lines.append(
                f"- {item.get('event_name')}/{item.get('rule_id')} | event_id={event_id} | {error} | Detail: {locator_text}"
            )
        else:
            lines.append(
                f"- {item.get('event_name')}/{item.get('rule_id')} | event_id={event_id} | {error}"
            )
    return "\n".join(lines)


def _group_failure_details(
    failure_details: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    grouped: dict[tuple[str, str, str], dict[str, Any]] = {}
    order: list[tuple[str, str, str]] = []

    for item in failure_details:
        event_name = str(item.get("event_name") or "").strip()
        rule_id = str(item.get("rule_id") or "").strip()
        error = str(item.get("error") or "").strip() or "Rule violation"
        key = (event_name, rule_id, error)

        if key not in grouped:
            grouped[key] = {
                "event_name": event_name,
                "rule_id": rule_id,
                "error": error,
                "event_ids": [],
                "count": 0,
            }
            order.append(key)

        grouped[key]["count"] += 1
        event_id = str(item.get("event_id") or "").strip()
        if event_id and event_id not in grouped[key]["event_ids"]:
            grouped[key]["event_ids"].append(event_id)

    return [grouped[key] for key in order]


def _build_grouped_failure_lines(
    grouped_failures: list[dict[str, Any]],
    *,
    limit: int = MAX_FAILURE_DETAILS_IN_RESPONSE,
) -> list[str]:
    lines: list[str] = []
    for index, item in enumerate(grouped_failures[:limit], start=1):
        visible_event_ids = item["event_ids"][:MAX_GROUPED_EVENT_IDS_IN_RESPONSE]
        event_ids_text = "、".join(visible_event_ids) if visible_event_ids else "unknown"
        if len(item["event_ids"]) > len(visible_event_ids):
            event_ids_text += f" ({len(item['event_ids'])} event IDs total)"
        lines.append(
            f"{index}. event_name: {item['event_name']}, rule_id: {item['rule_id']}, "
            f"Occurrences: {item['count']}, error: {item['error']}, event IDs: {event_ids_text}"
        )
    return lines


def _summarize_all_event_validation(
    *,
    flow_meta: dict[str, Any],
    triggered_event_names: list[str],
    event_results: list[dict[str, Any]],
    violations: list[dict[str, Any]],
) -> str:
    if not violations:
        return "All matching rules passed."

    if not LLM_CONFIGURED or len(violations) > MAX_LLM_SUMMARY_VIOLATIONS:
        lines = [f"The flow has {len(violations)} rule violations."]
        for item in violations[:MAX_FAILURE_DETAILS_IN_RESPONSE]:
            violation = item.get("violation")
            error = ""
            if isinstance(violation, dict):
                error = str(violation.get("error") or "").strip()
            if not error:
                error = str(item.get("message") or "").strip()
            lines.append(
                f"- {item.get('event_name')}/{item.get('rule_id')}: {error or 'Rule violation'}"
            )
        remaining = len(violations) - MAX_FAILURE_DETAILS_IN_RESPONSE
        if remaining > 0:
            lines.append(f"- See the detailed results for the remaining {remaining} violations.")
        return "\n".join(lines)

    payload = {
        "device": {
            "deviceId": flow_meta.get("deviceId"),
            "device_type": flow_meta.get("device_type"),
            "control_type": flow_meta.get("control_type"),
        },
        "triggered_event_names": triggered_event_names,
        "violations": violations,
        "event_summaries": [
            {
                "event_name": item.get("event_name"),
                "status": item.get("status"),
                "summary": item.get("summary"),
            }
            for item in event_results
        ],
    }
    prompt = (
        "You summarize manufacturing flow validation results.\n"
        "Write a concise English summary of the supplied violations.\n"
        "Requirements:\n"
        "1. Give the overall result in one sentence.\n"
        "2. List each error with its event_name, rule_id, and core finding.\n"
        "3. Use only the supplied information.\n"
        "4. Do not use a Markdown table.\n\n"
        f"{json.dumps(payload, ensure_ascii=False)}"
    )
    if LLM_CONFIGURED:
        try:
            response = llm.invoke(prompt)
            content = getattr(response, "content", response)
            if isinstance(content, list):
                content = "".join(
                    item.get("text", "") if isinstance(item, dict) else str(item)
                    for item in content
                )
            text = str(content or "").strip()
            if text:
                return text
        except Exception:
            pass

    lines = ["The flow contains rule violations."]
    for item in violations:
        violation = item.get("violation")
        error = ""
        if isinstance(violation, dict):
            error = str(violation.get("error") or "").strip()
        if not error:
            error = str(item.get("message") or "").strip()
        lines.append(
            f"- {item.get('event_name')}/{item.get('rule_id')}: {error or 'Rule violation'}"
        )
    return "\n".join(lines)


def _build_user_response(
    *,
    status: str,
    total_event_count: int,
    present_event_names: list[str],
    matched_event_names: list[str],
    checked_rules: list[dict[str, Any]],
    passed_event_names: list[str],
    total_rule_count: int,
    failed_rule_count: int,
    summary_text: str,
    failure_details: list[dict[str, Any]],
) -> str:
    present_events_text = ", ".join(present_event_names) if present_event_names else "None"
    checked_events_text = ", ".join(matched_event_names) if matched_event_names else "None"
    checked_rules_text = (
        "、".join(str(item.get("rule_id") or "").strip() for item in checked_rules)
        if checked_rules
        else "None"
    )

    if status == "pass":
        return (
            f"The flow contains {total_event_count} events. Event types: {present_events_text}. "
            f"All {total_rule_count} rules passed across {len(matched_event_names)} event types. "
            f"Checked events: {checked_events_text}. "
            f"Checked rules: {checked_rules_text}."
        )

    if status == "no_matching_rules":
        return (
            f"The flow contains {total_event_count} events. Event types: {present_events_text}. "
            "No registered rules matched this flow."
        )

    if not failure_details:
        return summary_text or "Flow validation failed. Review the detailed results."

    if len(failure_details) > MAX_LLM_SUMMARY_VIOLATIONS:
        grouped_failures = _group_failure_details(failure_details)
        grouped_lines = _build_grouped_failure_lines(grouped_failures)
        payload = {
            "total_event_count": total_event_count,
            "present_event_names": present_event_names,
            "matched_event_names": matched_event_names,
            "checked_rule_ids": [
                str(item.get("rule_id") or "").strip() for item in checked_rules
            ],
            "total_rule_count": total_rule_count,
            "total_failure_count": len(failure_details),
            "grouped_failure_count": len(grouped_failures),
            "grouped_failures": grouped_failures[:MAX_FAILURE_DETAILS_IN_RESPONSE],
            "passed_event_names": passed_event_names,
        }
        prompt = (
            "You summarize manufacturing flow validation results for the user.\n"
            "Return a concise English summary.\n"
            "Requirements:\n"
            "1. Give the flow size, checked events, and checked rules.\n"
            "2. Give the total failure count and the number of grouped violation types.\n"
            "3. List each group with event_name, rule_id, occurrence count, error, and event_ids.\n"
            "4. Use only supplied facts. Return prose without JSON or code fences.\n\n"
            f"{json.dumps(payload, ensure_ascii=False)}"
        )
        if LLM_CONFIGURED:
            try:
                response = llm.invoke(prompt)
                content = getattr(response, "content", response)
                if isinstance(content, list):
                    content = "".join(
                        item.get("text", "") if isinstance(item, dict) else str(item)
                        for item in content
                    )
                text = str(content or "").strip()
                if text:
                    return text
            except Exception:
                pass

        lines = [
            f"The flow contains {total_event_count} events across {len(present_event_names)} types: {present_events_text}.",
            "",
            f"Checked {total_rule_count} rules across {len(matched_event_names)} event types: {checked_events_text}. Rules: {checked_rules_text}.",
            "",
            f"Found {len(failure_details)} failures across {len(grouped_failures)} violation groups:",
        ]
        lines.extend(grouped_lines)
        remaining = len(grouped_failures) - MAX_FAILURE_DETAILS_IN_RESPONSE
        if remaining > 0:
            lines.append(f"See the detailed results for the remaining {remaining} violation groups.")
        if passed_event_names:
            lines.append(
                "Event types with all checks passed: " + ", ".join(passed_event_names)
            )
        return "\n".join(lines)

    checked_rules_text = [
        {
            "event_name": item.get("event_name"),
            "rule_id": item.get("rule_id"),
        }
        for item in checked_rules
    ]
    payload = {
        "total_event_count": total_event_count,
        "present_event_names": present_event_names,
        "summary_text": summary_text,
        "total_rule_count": total_rule_count,
        "failed_rule_count": failed_rule_count,
        "matched_event_names": matched_event_names,
        "checked_rules": checked_rules_text,
        "failures": failure_details,
        "passed_event_names": passed_event_names,
    }
    prompt = (
        "You summarize manufacturing flow validation results for the user.\n"
        "Return the summary in English.\n"
        "Requirements:\n"
        "1. Give the event count and event types present.\n"
        "2. List the checked events and rules.\n"
        "3. Identify event types with all checks passed.\n"
        "4. List each failure with event_name, rule_id, event_id, and its specific error.\n"
        "5. Do not include JSON, code fences, or extra explanations.\n"
        "6. Use clear, direct language.\n\n"
        f"{json.dumps(payload, ensure_ascii=False)}"
    )
    if LLM_CONFIGURED:
        try:
            response = llm.invoke(prompt)
            content = getattr(response, "content", response)
            if isinstance(content, list):
                content = "".join(
                    item.get("text", "") if isinstance(item, dict) else str(item)
                    for item in content
                )
            text = str(content or "").strip()
            if text:
                return text
        except Exception:
            pass

    passed_text = ""
    if passed_event_names:
        passed_text = "\nEvent types with all checks passed: " + ", ".join(passed_event_names)
    return (
        f"The flow contains {total_event_count} events. Event types: {present_events_text}.\n"
        f"Checked {total_rule_count} rules across {len(matched_event_names)} event types.\n"
        f"Checked events: {checked_events_text}.\n"
        f"Checked rules: {checked_rules_text}.\n"
        f"{summary_text}\n"
        f"{_build_failure_text(failure_details)}"
        f"{passed_text}"
    )


def validate_all_event_flow(
    flow_data: Any,
    event_names: list[str] | None = None,
    rule_ids: list[str] | None = None,
) -> dict[str, Any]:
    total_start = time.perf_counter()

    parse_start = time.perf_counter()
    events = _coerce_events(flow_data)
    parse_elapsed = time.perf_counter() - parse_start
    if not events:
        total_elapsed = time.perf_counter() - total_start
        logger.info(
            "validate_all_event_flow timing | parse={:.3f}s match=0.000s execute=0.000s summarize=0.000s total={:.3f}s status=invalid_event_flow events=0 matched_events=0 violations=0",
            parse_elapsed,
            total_elapsed,
        )
        return {
            "ok": False,
            "status": "invalid_event_flow",
            "message": "flow_data must include a nonempty, ordered event list.",
        }

    flow_meta = {}
    if isinstance(flow_data, dict):
        flow_meta = _extract_flow_meta(flow_data)

    present_event_names = _distinct_event_names(events)
    selected_event_names = _normalize_selection(event_names)
    selected_rule_ids = _normalize_selection(rule_ids)
    selected_event_name_set = {item.lower() for item in selected_event_names}

    match_start = time.perf_counter()
    matched_records: list[tuple[str, list[dict[str, Any]]]] = []
    for event_name in present_event_names:
        if selected_event_name_set and event_name.lower() not in selected_event_name_set:
            continue
        records = list_validator_scripts_for_event(event_name)
        records = _filter_records_by_rule_ids(records, selected_rule_ids)
        if records:
            matched_records.append((event_name, records))
    match_elapsed = time.perf_counter() - match_start

    if not matched_records:
        filter_message = "No available validators matched the event types in this flow."
        if selected_event_names or selected_rule_ids:
            filter_message = "No available rules matched the selected filters."
        total_elapsed = time.perf_counter() - total_start
        logger.info(
            "validate_all_event_flow timing | parse={:.3f}s match={:.3f}s execute=0.000s summarize=0.000s total={:.3f}s status=no_matching_rules events={} matched_events=0 violations=0",
            parse_elapsed,
            match_elapsed,
            total_elapsed,
            len(events),
        )
        return {
            "ok": True,
            "status": "no_matching_rules",
            "message": filter_message,
            "summary_text": filter_message,
            "present_event_names": present_event_names,
            "selected_event_names": selected_event_names,
            "selected_rule_ids": selected_rule_ids,
            "checked_events": [],
            "checked_rules": [],
            "matched_event_names": [],
            "summary": {
                "total_rules": 0,
                "passed_rules": 0,
                "failed_rules": 0,
                "invalid_rules": 0,
                "missing_scripts": 0,
                "matched_events": 0,
            },
            "event_results": [],
            "violations": [],
        }

    execute_start = time.perf_counter()
    event_results = [
        _validate_event_records(
            event_name=event_name,
            records=records,
            events=events,
            flow_meta=flow_meta,
        )
        for event_name, records in matched_records
    ]
    execute_elapsed = time.perf_counter() - execute_start

    summarize_start = time.perf_counter()
    violations = _collect_all_violations(event_results)
    failure_details = _build_failure_details(violations, events)
    failure_text = _build_failure_text(failure_details)
    summary_text = _summarize_all_event_validation(
        flow_meta=flow_meta,
        triggered_event_names=[event_name for event_name, _ in matched_records],
        event_results=event_results,
        violations=violations,
    )
    checked_rules = [
        {
            "event_name": event_name,
            "rule_id": record.get("rule_id"),
            "rule_text": record.get("rule_text"),
        }
        for event_name, records in matched_records
        for record in records
    ]

    failed_rule_count = sum(
        int(item.get("summary", {}).get("failed_rules", 0)) for item in event_results
    )
    invalid_rule_count = sum(
        int(item.get("summary", {}).get("invalid_rules", 0)) for item in event_results
    )
    missing_rule_count = sum(
        int(item.get("summary", {}).get("missing_scripts", 0)) for item in event_results
    )
    passed_rule_count = sum(
        int(item.get("summary", {}).get("passed_rules", 0)) for item in event_results
    )
    total_rule_count = sum(
        int(item.get("summary", {}).get("total_rules", 0)) for item in event_results
    )
    passed_event_names = [
        str(item.get("event_name") or "").strip()
        for item in event_results
        if str(item.get("status") or "").strip() == "pass"
    ]

    if failed_rule_count:
        status = "fail"
        ok = True
        message = (
            f"Flow validation: {failed_rule_count} of {total_rule_count} rules failed."
        )
    elif invalid_rule_count:
        status = "invalid_validator_result"
        ok = False
        message = f"Flow validation: {invalid_rule_count} validators returned invalid results."
    elif missing_rule_count:
        status = "partial_scripts_missing"
        ok = False
        message = f"Flow validation: {missing_rule_count} of {total_rule_count} scripts are missing."
    else:
        status = "pass"
        ok = True
        message = f"Flow validation: All {total_rule_count} rules passed."

    user_response = _build_user_response(
        status=status,
        total_event_count=len(events),
        present_event_names=present_event_names,
        matched_event_names=[event_name for event_name, _ in matched_records],
        checked_rules=checked_rules,
        passed_event_names=passed_event_names,
        total_rule_count=total_rule_count,
        failed_rule_count=failed_rule_count,
        summary_text=summary_text,
        failure_details=failure_details,
    )
    summarize_elapsed = time.perf_counter() - summarize_start
    total_elapsed = time.perf_counter() - total_start

    logger.info(
        "validate_all_event_flow timing | parse={:.3f}s match={:.3f}s execute={:.3f}s summarize={:.3f}s total={:.3f}s status={} events={} matched_events={} violations={}",
        parse_elapsed,
        match_elapsed,
        execute_elapsed,
        summarize_elapsed,
        total_elapsed,
        status,
        len(events),
        len(matched_records),
        len(violations),
    )

    return {
        "ok": ok,
        "status": status,
        "message": message,
        "user_response": user_response,
        "summary_text": summary_text,
        "selected_event_names": selected_event_names,
        "selected_rule_ids": selected_rule_ids,
        "checked_events": [event_name for event_name, _ in matched_records],
        "checked_rules": [
            {
                "event_name": event_name,
                "rule_id": record.get("rule_id"),
                "rule_text": record.get("rule_text"),
            }
            for event_name, records in matched_records
            for record in records
        ],
        "failure_text": failure_text,
        "failure_details": failure_details,
        "present_event_names": present_event_names,
        "matched_event_names": [event_name for event_name, _ in matched_records],
        "summary": {
            "total_rules": total_rule_count,
            "passed_rules": passed_rule_count,
            "failed_rules": failed_rule_count,
            "invalid_rules": invalid_rule_count,
            "missing_scripts": missing_rule_count,
            "matched_events": len(matched_records),
        },
        "event_results": event_results,
        "violations": violations,
    }
