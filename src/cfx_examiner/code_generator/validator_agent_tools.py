from __future__ import annotations

import importlib.util
import json
import tempfile
from pathlib import Path
from typing import Any
from pydantic import BaseModel, ConfigDict, Field

from langchain.agents import create_agent
from langchain_core.tools import tool
from loguru import logger
from cfx_examiner.code_generator.validator_contract import (
    CONTRACT_PROMPT_BLOCK,
    classify_validate_result,
    invoke_validate,
)
from cfx_examiner.code_generator.validator_prompts import (
    SHARED_STAGE_TYPE_BLOCK,
    SHARED_STATION_STATE_BLOCK,
    VALIDATOR_GENERATOR_PROMPT,
    VALIDATOR_GENERATOR_RULES_BLOCK,
    VALIDATOR_REPAIRER_PROMPT,
    VALIDATOR_REPAIR_RULES_BLOCK,
    script_contract,
)
from cfx_examiner.utils.llm_util import llm
from cfx_examiner.utils.paths import (
    DATA_DIR,
    EVENT_DATA_DIR,
    load_event_sample_text,
    load_event_sample_flow_text,
)

PROJECT_ROOT = Path(__file__).resolve().parents[3]
VALIDATOR_ASSET_DIR = PROJECT_ROOT / "skills" / "generate-validators"
DEFAULT_CONTEXT_DIR = VALIDATOR_ASSET_DIR / "assets"
WORK_LIFECYCLE_EVENTS = {
    "UnitsArrived",
    "UnitsDeparted",
    "WorkStarted",
    "WorkStageStarted",
    "WorkStagePaused",
    "WorkStageResumed",
    "WorkStageCompleted",
    "WorkCompleted",
}


class TestPack(BaseModel):
    model_config = ConfigDict(extra="forbid")
    event_name: str | None = ""
    rule_id: str | None = ""
    rule_text: str | None = ""
    positive_cases: list[list[dict[str, Any]]] = Field(default_factory=list)
    negative_cases: list[list[dict[str, Any]]] = Field(default_factory=list)


class ValidatorScriptDraft(BaseModel):
    script_text: str = ""


class RepairResult(BaseModel):
    repaired_script: str = ""
    diagnosis: str = ""
    summary: str = ""


class ControlTypeInferenceResult(BaseModel):
    control_type: str = ""


def _truncate_text(text: str, limit: int = 240) -> str:
    compact = " ".join(text.split())
    if len(compact) <= limit:
        return compact
    return compact[: limit - 3] + "..."


def _script_preview(script_text: str) -> str:
    lines = [line.rstrip() for line in script_text.strip().splitlines() if line.strip()]
    preview = " | ".join(lines[:4])
    return _truncate_text(preview, limit=300)


def _json_preview(text: str, limit: int = 400) -> str:
    return _truncate_text(text, limit=limit)


def _has_extra_rule_violation_on_missing_fields(script_text: str) -> bool:
    lowered = script_text.lower()
    return (
        "missing required" in lowered
        or " is missing " in lowered
        or "txn_id is none or stage_seq is none" in lowered
        or "transactionid or stagesequence" in lowered
    )


def _print_trace_block(title: str, content: str) -> None:
    print(f"\n===== {title} =====")
    print(content)
    print(f"===== END {title} =====\n")


@tool
def infer_rule_control_type(event_name: str, rule_id: str, rule_text: str) -> str:
    """Infer control_type from rule_text using LLM before validator generation."""
    logger.info(
        "tool infer_rule_control_type start event={} rule_id={} rule_text={}",
        event_name,
        rule_id,
        _truncate_text(rule_text),
    )
    system_prompt = """
Infer the controller type from the rule text.

Task:
Identify an explicitly stated device-type prerequisite.

Output:
1. Return structured output only.
2. Use one of these exact control_type values:
   - `plc_base`
   - `pc_base`
   - `""`
3. Return pc_base or plc_base only when the rule explicitly requires a PC- or PLC-based device.
4. Return an empty string when the rule specifies no device-type prerequisite.
5. Do not infer a controller type from event names or contextual assumptions.
""".strip()
    user_prompt = f"""
event_name: {event_name}
rule_id: {rule_id}
rule_text: {rule_text}
""".strip()
    agent = create_agent(
        model=llm,
        tools=[],
        system_prompt=system_prompt,
        response_format=ControlTypeInferenceResult,
    )
    result = agent.invoke(
        {"messages": [{"role": "user", "content": user_prompt}]}
    )
    structured = _extract_structured_response(result, ControlTypeInferenceResult)
    normalized = str(structured.control_type or "").strip()
    if normalized not in {"pc_base", "plc_base", ""}:
        normalized = ""
    payload = {
        "ok": True,
        "control_type": normalized,
    }
    logger.info(
        "tool infer_rule_control_type done event={} rule_id={} control_type={}",
        event_name,
        rule_id,
        payload["control_type"],
    )
    return json.dumps(payload, ensure_ascii=False)


TEST_CASE_GENERATOR_PROMPT = f"""
Generate a JSON test pack for one CFX rule.

Use the rule text and supplied context only.

Requirements:
1. Return raw JSON without Markdown or surrounding prose.
2. Generate cases independently of the current validator script.
3. Cover the behavior the rule specifies and avoid tailoring tests to an implementation.
4. Leave compilation, imports, execution, and saving to the caller.
5. Include these case counts:
   - 2 to 4 positive_cases.
   - 2 to 4 negative_cases.
6. Use exactly event_name, rule_id, rule_text, positive_cases, and negative_cases.
7. Do not use aliases such as expected_positive_cases or synthetic_negative_cases.
8. The result must parse directly with json.loads.
9. Each positive case is an array of events for a single flow.
10. Each negative case is also an array of events for a single flow.
11. Use the actual event field names from the supplied context.
12. Negative cases must violate the current rule itself.
13. Satisfy the stated stage or other prerequisite in every case.
14. Exclude out-of-scope cases and filler.
15. Supply PC or PLC type externally. Keep it out of test events.
16. Prefer sample_flow for input fields, flattened shape, and ordering. Use kb_context for domain meaning.
17. Report missing context when a required field is absent from both sources.
18. Cover distinct relevant scenarios:
   - Include one canonical passing case.
   - Include one canonical failing case.
   - Change meaningful conditions rather than only UniqueID.
   - Include an ordering variant when the rule depends on order.
   - Keep all variants within the rule's prerequisites.
19. Interpret history over the complete event stream:
   - Earlier means all events before the anchor.
   - Later means all events after the anchor.
   - Use list order only. Omit time fields.
   - Check adjacency only when the rule explicitly requires it.
20. Evaluate prerequisites for conditional rules over the entire relevant preceding or trailing context.
21. Use sample_flow to understand realistic sequences and event combinations without duplicating it.
22. Omit time, timestamp, and TimeStamp from all generated events.

{SHARED_STAGE_TYPE_BLOCK}

{SHARED_STATION_STATE_BLOCK}

{script_contract}
""".strip()


def _load_module(module_name: str, path: Path) -> Any:
    spec = importlib.util.spec_from_file_location(module_name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Cannot load module from {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


CHECK_MODULE = _load_module(
    "validator_check_python_script",
    VALIDATOR_ASSET_DIR / "scripts" / "check_python_script.py",
)
SAVE_MODULE = _load_module(
    "validator_save_script",
    VALIDATOR_ASSET_DIR / "scripts" / "save_validator_script.py",
)


def _load_generated_module(path: Path) -> Any:
    return _load_module(f"generated_validator_{path.stem}", path)


def _normalize_test_pack(raw: Any) -> dict[str, Any]:
    if isinstance(raw, str):
        parsed = json.loads(raw)
    elif isinstance(raw, dict):
        parsed = raw
    else:
        raise TypeError(f"Unsupported test pack type: {type(raw)!r}")

    validated = TestPack.model_validate(parsed)
    return validated.model_dump()


def _validate_test_pack_schema(test_pack: dict[str, Any]) -> str | None:
    positives = test_pack.get("positive_cases")
    negatives = test_pack.get("negative_cases")

    if not isinstance(positives, list):
        return "positive_cases must be a list"
    if not isinstance(negatives, list):
        return "negative_cases must be a list"
    if not 2 <= len(positives) <= 4:
        return "positive_cases must contain between 2 and 4 cases"
    if not 2 <= len(negatives) <= 4:
        return "negative_cases must contain between 2 and 4 cases"
    if len(positives) == 0 and len(negatives) == 0:
        return "test pack cannot be empty: both positive and negative cases are missing"

    for index, case in enumerate(positives, start=1):
        if not isinstance(case, list) or len(case) == 0:
            return f"positive case #{index} must provide non-empty events list"

    for index, case in enumerate(negatives, start=1):
        if not isinstance(case, list) or len(case) == 0:
            return f"negative case #{index} must provide non-empty events list"

    return None


def _safe_read_text(path: Path) -> str:
    if not path.exists() or not path.is_file():
        return ""
    return path.read_text(encoding="utf-8")


TEMPORAL_KEYS = {"time", "timestamp", "TimeStamp"}
INVALID_TEST_PACK_PREFIX = "__INVALID_TEST_PACK__:"


def _strip_temporal_fields(value: Any) -> Any:
    if isinstance(value, dict):
        sanitized = {
            key: _strip_temporal_fields(item)
            for key, item in value.items()
            if key not in TEMPORAL_KEYS
        }
        if "event_name" in sanitized:
            sanitized = {
                key: item for key, item in sanitized.items() if not isinstance(item, dict)
            }
        return sanitized
    if isinstance(value, list):
        return [_strip_temporal_fields(item) for item in value]
    return value


def _extract_invalid_test_pack_reason(text: str) -> str:
    stripped = str(text or "").strip()
    if stripped.startswith(INVALID_TEST_PACK_PREFIX):
        return stripped[len(INVALID_TEST_PACK_PREFIX) :].strip()
    return ""


def _load_sanitized_json_text(path: Path) -> str:
    raw = _safe_read_text(path)
    if not raw:
        return ""
    try:
        parsed = json.loads(raw)
    except Exception:
        return raw
    sanitized = _strip_temporal_fields(parsed)
    return json.dumps(sanitized, ensure_ascii=False, indent=2)


def _strip_temporal_fields_from_text(text: str) -> str:
    if not text:
        return ""
    try:
        parsed = json.loads(text)
    except Exception:
        return text
    sanitized = _strip_temporal_fields(parsed)
    return json.dumps(sanitized, ensure_ascii=False, indent=2)


def _load_preferred_text(path: Path) -> str:
    candidates = [
        path.with_name(f"{path.stem}.slim{path.suffix}"),
        path.with_name(f"{path.stem}.brief{path.suffix}"),
        path,
    ]
    for candidate in candidates:
        text = _load_sanitized_json_text(candidate)
        if text:
            return text
        text = _safe_read_text(candidate)
        if text:
            return text
    return ""


def _resolve_event_kb_path(event_name: str) -> Path:
    if event_name in WORK_LIFECYCLE_EVENTS:
        return DATA_DIR / "kb" / "work_kb.md"
    return EVENT_DATA_DIR / event_name / "kb.md"


@tool
def get_context(event_name: str, control_type: str | None = None) -> str:
    """Load minimal kb context by event_name for validator generation and test-case generation."""
    payload = load_generator_context(event_name, control_type=control_type)
    return json.dumps(payload, ensure_ascii=False)


def load_context_bundle(event_name: str) -> dict[str, Any]:
    """Load context bundle by event_name for agent bootstrap or tools."""
    event_kb_path = _resolve_event_kb_path(event_name)
    event_kb = _load_preferred_text(event_kb_path)
    event_sample = _strip_temporal_fields_from_text(load_event_sample_text(event_name))
    default_kb = ""
    if not event_kb:
        default_kb = _load_preferred_text(DATA_DIR / "kb" / "work_kb.md")

    return {
        "ok": True,
        "event_name": event_name,
        "context": {
            "event_kb": event_kb,
            "event_sample": event_sample,
            "default_kb": default_kb,
        },
    }


def _load_kb_context(event_name: str) -> str:
    event_kb_path = _resolve_event_kb_path(event_name)
    event_kb = _load_preferred_text(event_kb_path)
    if event_kb:
        return event_kb
    return _load_preferred_text(DATA_DIR / "kb" / "work_kb.md")


def load_generator_context(
    event_name: str,
    control_type: str | None = None,
) -> dict[str, Any]:
    """Load context bundle for generator/repair, including sample_flow."""
    kb_context = _load_kb_context(event_name)
    sample_flow_context = _strip_temporal_fields_from_text(
        load_event_sample_flow_text(event_name)
    )

    return {
        "ok": True,
        "event_name": event_name,
        "context": {
            "kb_context": kb_context,
            "sample_flow": sample_flow_context,
            "control_type": control_type,
        },
    }


def load_test_case_context(
    event_name: str,
    control_type: str | None = None,
) -> dict[str, Any]:
    """Load context bundle for test-case generation, including sample_flow."""
    del control_type
    kb_context = _load_kb_context(event_name)
    sample_flow_context = _strip_temporal_fields_from_text(
        load_event_sample_flow_text(event_name)
    )

    return {
        "ok": True,
        "event_name": event_name,
        "context": {
            "kb_context": kb_context,
            "sample_flow": sample_flow_context,
        },
    }


def _build_context_prompt(context_bundle: dict[str, Any]) -> str:
    return "Use the following supplied context directly:\n" + json.dumps(
        context_bundle, ensure_ascii=False
    )


def _extract_structured_response(result: Any, model_type: type[BaseModel]) -> BaseModel:
    structured = result.get("structured_response") if isinstance(result, dict) else None
    if structured is None:
        raise ValueError(f"structured_response missing: {result}")
    if isinstance(structured, model_type):
        return structured
    return model_type.model_validate(structured)


def _build_validator_generation_request(
    event_name: str,
    rule_id: str,
    rule_text: str,
    control_type: str | None = None,
) -> str:
    return f"""
Generate a Python validator for the following rule.

event_name: {event_name}
rule_id: {rule_id}
rule_text: {rule_text}
control_type: {control_type}
""".strip()


def _build_validator_repair_request(
    event_name: str,
    rule_id: str,
    rule_text: str,
    control_type: str | None,
    current_script: str,
    failure_report: str,
) -> str:
    return f"""
Repair the following validator.

event_name: {event_name}
rule_id: {rule_id}
rule_text: {rule_text}
control_type: {control_type}

current_script:
```python
{current_script}
```

failure_report:
{failure_report}
""".strip()


@tool
def generate_validator_script_candidate(
    event_name: str,
    rule_id: str,
    rule_text: str,
    control_type: str | None = None,
) -> str:
    """Generate one validator script candidate via a structured agent and return raw Python script text."""
    logger.info(
        "tool generate_validator_script_candidate start event={} rule_id={} rule_text={}",
        event_name,
        rule_id,
        _truncate_text(rule_text),
    )
    context_bundle = load_generator_context(event_name, control_type=control_type)
    system_prompt = (
        VALIDATOR_GENERATOR_PROMPT
        + "\n\n"
        + VALIDATOR_GENERATOR_RULES_BLOCK
        + "\n\n"
        + _build_context_prompt(context_bundle)
    )
    request_text = _build_validator_generation_request(
        event_name=event_name,
        rule_id=rule_id,
        rule_text=rule_text,
        control_type=control_type,
    )
    logger.info(
        "generator prompt length event={} rule_id={} system_chars={} request_chars={} total_chars={}",
        event_name,
        rule_id,
        len(system_prompt),
        len(request_text),
        len(system_prompt) + len(request_text),
    )
    # _print_trace_block("GENERATOR_AGENT_SYSTEM_PROMPT", system_prompt)
    # _print_trace_block("GENERATOR_AGENT_USER_REQUEST", request_text)
    agent = create_agent(
        model=llm,
        tools=[],
        system_prompt=system_prompt,
        response_format=ValidatorScriptDraft,
    )
    result = agent.invoke(
        {
            "messages": [
                {
                    "role": "user",
                    "content": request_text,
                }
            ]
        }
    )
    structured = _extract_structured_response(result, ValidatorScriptDraft)
    # _print_trace_block("GENERATOR_AGENT_REPLY", structured.script_text)
    logger.info(
        "tool generate_validator_script_candidate done event={} rule_id={} script_preview={} extra_rule_violation_on_missing_fields={}",
        event_name,
        rule_id,
        _script_preview(structured.script_text),
        _has_extra_rule_violation_on_missing_fields(structured.script_text),
    )
    return structured.script_text.strip()


@tool
def refine_validator_script(
    event_name: str,
    rule_id: str,
    rule_text: str,
    current_script: str,
    failure_report: str,
    control_type: str | None = None,
) -> str:
    """Repair one validator script via a structured agent and return raw repaired Python script text."""
    logger.info(
        "tool refine_validator_script start event={} rule_id={} failure_report={}",
        event_name,
        rule_id,
        _truncate_text(failure_report, limit=320),
    )
    context_bundle = load_generator_context(event_name, control_type=control_type)
    system_prompt = (
        VALIDATOR_REPAIRER_PROMPT
        + "\n\n"
        + VALIDATOR_REPAIR_RULES_BLOCK
        + "\n\n"
        + _build_context_prompt(context_bundle)
    )
    request_text = _build_validator_repair_request(
        event_name=event_name,
        rule_id=rule_id,
        rule_text=rule_text,
        control_type=control_type,
        current_script=current_script,
        failure_report=failure_report,
    )
    # _print_trace_block("REPAIR_AGENT_SYSTEM_PROMPT", system_prompt)
    # _print_trace_block("REPAIR_AGENT_USER_REQUEST", request_text)
    agent = create_agent(
        model=llm,
        tools=[],
        system_prompt=system_prompt,
        response_format=RepairResult,
    )
    result = agent.invoke(
        {
            "messages": [
                {
                    "role": "user",
                    "content": request_text,
                }
            ]
        }
    )
    structured = _extract_structured_response(result, RepairResult)
    # _print_trace_block("REPAIR_AGENT_REPLY", structured.repaired_script)
    logger.info(
        "tool refine_validator_script done event={} rule_id={} diagnosis={} summary={} script_preview={} extra_rule_violation_on_missing_fields={}",
        event_name,
        rule_id,
        structured.diagnosis,
        _truncate_text(structured.summary),
        _script_preview(structured.repaired_script),
        _has_extra_rule_violation_on_missing_fields(structured.repaired_script),
    )
    return structured.repaired_script.strip()


def _build_test_case_generation_request(
    event_name: str,
    rule_id: str,
    rule_text: str,
    control_type: str | None = None,
) -> str:
    del control_type
    return f"""
Generate a JSON test pack for the following rule.

event_name: {event_name}
rule_id: {rule_id}
rule_text: {rule_text}

Requirements:
1. Use the rule text and supplied context.
2. Generate the test cases independently of any validator script.
3. Return only raw JSON.
4. Use exactly event_name, rule_id, rule_text, positive_cases, and negative_cases.
5. Every positive case must be an array of events for one flow.
6. Every negative case must be an array of events for one flow.
7. Match the event schema in context.
8. Use kb_context as a reference for known fields. Report missing fields rather than inventing them.
9. Include 2 to 4 positive and 2 to 4 negative cases. Every negative case must violate the rule.
10. Cover meaningful differences between cases.
11. Include one canonical passing case, one canonical failure, and an ordering variant where relevant.
12. Satisfy the rule's prerequisites in every case.
13. Interpret history over the complete event flow rather than only adjacent entries.
14. Evaluate prerequisites of conditional rules over the entire relevant context.
""".strip()


@tool
def generate_test_pack_json(
    event_name: str,
    rule_id: str,
    rule_text: str,
    control_type: str | None = None,
) -> str:
    """Generate test pack JSON from a fixed template without exposing current validator script."""
    logger.info(
        "tool generate_test_pack_json start event={} rule_id={} rule_text={}",
        event_name,
        rule_id,
        _truncate_text(rule_text),
    )
    context_bundle = load_test_case_context(event_name, control_type=control_type)
    system_prompt = (
        TEST_CASE_GENERATOR_PROMPT + "\n\n" + _build_context_prompt(context_bundle)
    )
    request_text = _build_test_case_generation_request(
        event_name=event_name,
        rule_id=rule_id,
        rule_text=rule_text,
        control_type=control_type,
    )
    logger.info(
        "test case generator prompt length event={} rule_id={} system_chars={} request_chars={} total_chars={}",
        event_name,
        rule_id,
        len(system_prompt),
        len(request_text),
        len(system_prompt) + len(request_text),
    )
    _print_trace_block("TEST_CASE_AGENT_SYSTEM_PROMPT", system_prompt)
    _print_trace_block("TEST_CASE_AGENT_USER_REQUEST", request_text)
    agent = create_agent(
        model=llm,
        tools=[],
        system_prompt=system_prompt,
        response_format=TestPack,
    )
    result = agent.invoke(
        {
            "messages": [
                {
                    "role": "user",
                    "content": request_text,
                }
            ]
        }
    )
    structured = _extract_structured_response(result, TestPack)
    generated_pack = structured.model_dump()
    _print_trace_block(
        "TEST_CASE_AGENT_REPLY",
        json.dumps(generated_pack, ensure_ascii=False, indent=2),
    )
    schema_error = _validate_test_pack_schema(generated_pack)
    if schema_error:
        logger.info(
            "tool generate_test_pack_json status=invalid_generated_test_pack event={} rule_id={} message={}",
            event_name,
            rule_id,
            _truncate_text(schema_error),
        )
        return f"{INVALID_TEST_PACK_PREFIX}{schema_error}"
    logger.info(
        "tool generate_test_pack_json done event={} rule_id={} positive_total={} negative_total={}",
        event_name,
        rule_id,
        len(structured.positive_cases),
        len(structured.negative_cases),
    )
    return json.dumps(generated_pack, ensure_ascii=False)


@tool
def syntax_compile_check(script_text: str) -> str:
    """Check whether Python script text passes ast.parse and compile."""
    ok, message = CHECK_MODULE.check_python_script_text(script_text)
    logger.info(
        "tool syntax_compile_check status={} message={} script_preview={}",
        "ok" if ok else "syntax_error",
        _truncate_text(message),
        _script_preview(script_text),
    )
    return json.dumps(
        {
            "ok": ok,
            "message": message,
            "status": "ok" if ok else "syntax_error",
        },
        ensure_ascii=False,
    )


@tool
def import_smoke_check(script_text: str) -> str:
    """Check whether a validator script can be imported and exposes validate(events)."""
    with tempfile.TemporaryDirectory(prefix="validator-import-") as temp_dir:
        temp_path = Path(temp_dir) / "validator.py"
        temp_path.write_text(script_text, encoding="utf-8")
        try:
            module = _load_generated_module(temp_path)
            has_validate = hasattr(module, "validate")
            logger.info(
                "tool import_smoke_check status={} script_preview={}",
                "ok" if has_validate else "contract_error",
                _script_preview(script_text),
            )
            return json.dumps(
                {
                    "ok": has_validate,
                    "message": "ok" if has_validate else "validate function missing",
                    "status": "ok" if has_validate else "contract_error",
                },
                ensure_ascii=False,
            )
        except Exception as exc:
            logger.info(
                "tool import_smoke_check status=import_error message={} script_preview={}",
                _truncate_text(f"{type(exc).__name__}: {exc}"),
                _script_preview(script_text),
            )
            return json.dumps(
                {
                    "ok": False,
                    "message": f"{type(exc).__name__}: {exc}",
                    "status": "import_error",
                },
                ensure_ascii=False,
            )


@tool
def save_draft_validator(event_name: str, rule_id: str, script_text: str) -> str:
    """Save validator script into the standard draft validator output folder and return its path."""
    path = SAVE_MODULE.save_validator_script(
        event_name=event_name,
        rule_id=rule_id,
        script_text=script_text,
    )
    logger.info(
        "tool save_draft_validator done event={} rule_id={} path={}",
        event_name,
        rule_id,
        path,
    )
    return json.dumps(
        {
            "ok": True,
            "path": str(path),
            "status": "saved",
        },
        ensure_ascii=False,
    )


@tool
def validate_test_pack_json_schema(test_pack_json: str) -> str:
    """Validate raw test pack JSON text against the strict schema without running validator code."""
    invalid_reason = _extract_invalid_test_pack_reason(test_pack_json)
    if invalid_reason:
        logger.info(
            "tool validate_test_pack_json_schema status=test_pack_schema_error message={}",
            _truncate_text(invalid_reason),
        )
        return json.dumps(
            {
                "ok": False,
                "status": "test_pack_schema_error",
                "message": invalid_reason,
            },
            ensure_ascii=False,
        )
    try:
        test_pack = _normalize_test_pack(test_pack_json)
    except Exception as exc:
        logger.info(
            "tool validate_test_pack_json_schema status=test_pack_schema_error message={}",
            _truncate_text(f"{type(exc).__name__}: {exc}"),
        )
        return json.dumps(
            {
                "ok": False,
                "status": "test_pack_schema_error",
                "message": f"{type(exc).__name__}: {exc}",
            },
            ensure_ascii=False,
        )

    schema_error = _validate_test_pack_schema(test_pack)
    if schema_error:
        logger.info(
            "tool validate_test_pack_json_schema status=test_pack_schema_error message={}",
            _truncate_text(schema_error),
        )
        return json.dumps(
            {
                "ok": False,
                "status": "test_pack_schema_error",
                "message": schema_error,
            },
            ensure_ascii=False,
        )
    logger.info(
        "tool validate_test_pack_json_schema status=ok event={} rule_id={} positive_total={} negative_total={}",
        test_pack.get("event_name", ""),
        test_pack.get("rule_id", ""),
        len(test_pack.get("positive_cases", [])),
        len(test_pack.get("negative_cases", [])),
    )
    return json.dumps(
        {
            "ok": True,
            "status": "ok",
            "message": "test pack schema ok",
            "event_name": test_pack.get("event_name", ""),
            "rule_id": test_pack.get("rule_id", ""),
            "positive_total": len(test_pack.get("positive_cases", [])),
            "negative_total": len(test_pack.get("negative_cases", [])),
            "all_case_total": len(test_pack.get("positive_cases", []))
            + len(test_pack.get("negative_cases", [])),
        },
        ensure_ascii=False,
    )


@tool
def run_validator_test_pack(
    script_text: str,
    test_pack_json: str,
    control_type: str | None = None,
) -> str:
    """Run validate(events[, control_type]) against positive and negative cases in a test pack JSON string."""
    invalid_reason = _extract_invalid_test_pack_reason(test_pack_json)
    if invalid_reason:
        return json.dumps(
            {
                "ok": False,
                "status": "test_pack_schema_error",
                "summary": invalid_reason,
                "all_passed": False,
                "positive_total": 0,
                "positive_passed": 0,
                "positive_failed": 0,
                "negative_total": 0,
                "negative_passed": 0,
                "negative_failed": 0,
                "details": [],
            },
            ensure_ascii=False,
        )
    try:
        test_pack = _normalize_test_pack(test_pack_json)
    except Exception as exc:
        logger.info(
            "tool run_validator_test_pack status=test_pack_schema_error message={}",
            _truncate_text(f"{type(exc).__name__}: {exc}"),
        )
        return json.dumps(
            {
                "ok": False,
                "status": "test_pack_schema_error",
                "message": f"{type(exc).__name__}: {exc}",
            },
            ensure_ascii=False,
        )

    schema_error = _validate_test_pack_schema(test_pack)
    if schema_error:
        logger.info(
            "tool run_validator_test_pack status=test_pack_schema_error message={}",
            _truncate_text(schema_error),
        )
        return json.dumps(
            {
                "ok": False,
                "status": "test_pack_schema_error",
                "message": schema_error,
            },
            ensure_ascii=False,
        )

    with tempfile.TemporaryDirectory(prefix="validator-test-") as temp_dir:
        validator_path = Path(temp_dir) / "validator.py"
        validator_path.write_text(script_text, encoding="utf-8")

        try:
            module = _load_generated_module(validator_path)
        except Exception as exc:
            logger.info(
                "tool run_validator_test_pack status=import_error message={} script_preview={}",
                _truncate_text(f"{type(exc).__name__}: {exc}"),
                _script_preview(script_text),
            )
            return json.dumps(
                {
                    "ok": False,
                    "status": "import_error",
                    "message": f"{type(exc).__name__}: {exc}",
                },
                ensure_ascii=False,
            )

        validate_fn = getattr(module, "validate", None)
        if not callable(validate_fn):
            logger.info(
                "tool run_validator_test_pack status=validator_contract_error message=validate(events) function is missing or not callable",
            )
            return json.dumps(
                {
                    "ok": False,
                    "status": "validator_contract_error",
                    "message": "validate(events) function is missing or not callable",
                },
                ensure_ascii=False,
            )

        try:
            contract_probe = invoke_validate(validate_fn, [], control_type)
        except Exception as exc:
            logger.info(
                "tool run_validator_test_pack status=validator_runtime_error message={} script_preview={}",
                _truncate_text(f"{type(exc).__name__}: {exc}"),
                _script_preview(script_text),
            )
            return json.dumps(
                {
                    "ok": False,
                    "status": "validator_runtime_error",
                    "message": f"{type(exc).__name__}: {exc}",
                },
                ensure_ascii=False,
            )

        probe_kind = classify_validate_result(contract_probe)
        if probe_kind == "invalid":
            logger.info(
                "tool run_validator_test_pack status=validator_contract_error message=validate(events) contract invalid",
            )
            return json.dumps(
                {
                    "ok": False,
                    "status": "validator_contract_error",
                    "message": f"validate(events) contract invalid. {CONTRACT_PROMPT_BLOCK}",
                },
                ensure_ascii=False,
            )

        report = {
            "ok": True,
            "status": "pass",
            "event_name": test_pack.get("event_name", ""),
            "rule_id": test_pack.get("rule_id", ""),
            "positive_total": 0,
            "positive_passed": 0,
            "positive_failed": 0,
            "negative_total": 0,
            "negative_passed": 0,
            "negative_failed": 0,
            "details": [],
            "failed_case_ids": [],
        }
        try:
            for case in test_pack.get("positive_cases", []):
                report["positive_total"] += 1
                events = case
                result = invoke_validate(module.validate, events, control_type)
                result_kind = classify_validate_result(result)
                if result_kind == "invalid":
                    report["ok"] = False
                    report["status"] = "validator_contract_error"
                    report["message"] = (
                        f"positive case #{report['positive_total']} returned invalid contract result"
                    )
                    return json.dumps(report, ensure_ascii=False)
                passed = result_kind == "pass_list"
                report["details"].append(
                    {
                        "case_kind": "positive",
                        "case_id": f"positive_{report['positive_total']}",
                        "passed": passed,
                        "result": result,
                    }
                )
                if passed:
                    report["positive_passed"] += 1
                else:
                    report["positive_failed"] += 1
                    report["failed_case_ids"].append(
                        f"positive_{report['positive_total']}"
                    )

            for case in test_pack.get("negative_cases", []):
                report["negative_total"] += 1
                events = case
                result = invoke_validate(module.validate, events, control_type)
                result_kind = classify_validate_result(result)
                if result_kind == "invalid":
                    report["ok"] = False
                    report["status"] = "validator_contract_error"
                    report["message"] = (
                        f"negative case #{report['negative_total']} returned invalid contract result"
                    )
                    return json.dumps(report, ensure_ascii=False)
                passed = result_kind == "error_list"
                report["details"].append(
                    {
                        "case_kind": "negative",
                        "case_id": f"negative_{report['negative_total']}",
                        "passed": passed,
                        "result": result,
                    }
                )
                if passed:
                    report["negative_passed"] += 1
                else:
                    report["negative_failed"] += 1
                    report["failed_case_ids"].append(
                        f"negative_{report['negative_total']}"
                    )
        except Exception as exc:
            report["ok"] = False
            report["status"] = "validator_runtime_error"
            report["message"] = f"{type(exc).__name__}: {exc}"
            logger.info(
                "tool run_validator_test_pack status=validator_runtime_error message={}",
                _truncate_text(report["message"]),
            )
            return json.dumps(report, ensure_ascii=False)

        all_passed = (
            report["positive_total"] == report["positive_passed"]
            and report["negative_total"] == report["negative_passed"]
        )
        report["all_case_total"] = report["positive_total"] + report["negative_total"]
        report["all_passed"] = all_passed
        report["status"] = "pass" if all_passed else "failures_detected"
        report["summary"] = (
            f"positive {report['positive_passed']}/{report['positive_total']} passed; "
            f"negative {report['negative_passed']}/{report['negative_total']} passed"
        )
        logger.info(
            "tool run_validator_test_pack done event={} rule_id={} status={} summary={} failed_case_ids={}",
            report["event_name"],
            report["rule_id"],
            report["status"],
            report["summary"],
            report["failed_case_ids"],
        )
        return json.dumps(report, ensure_ascii=False)
