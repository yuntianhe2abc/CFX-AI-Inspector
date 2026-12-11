from __future__ import annotations

import difflib
import json
from pathlib import Path
from typing import Any, Literal

from langchain.agents import create_agent
from loguru import logger
from pydantic import BaseModel, Field

from cfx_examiner.code_generator.validator_agent_tools import (
    INVALID_TEST_PACK_PREFIX,
    generate_test_pack_json,
    generate_validator_script_candidate,
    import_smoke_check,
    refine_validator_script,
    run_validator_test_pack,
    save_draft_validator,
    syntax_compile_check,
    validate_test_pack_json_schema,
)
from cfx_examiner.code_generator.validator_prompts import (
    DEFAULT_AGENT_RECURSION_LIMIT,
    ORCHESTRATOR_SYSTEM_PROMPT,
)
from cfx_examiner.code_generator.validator_registry import register_validator_script
from cfx_examiner.utils.llm_util import llm
from cfx_examiner.utils.structure_llm_output import generate_with_structured_output


class ValidatorGenerationResult(BaseModel):
    success: bool = False
    cannot_generate: bool = False
    refusal_reason: str = ""
    script_path: str = ""
    script_text: str = ""
    syntax_compile_ok: bool = False
    check_message: str = ""
    import_smoke_ok: bool = False
    import_message: str = ""
    test_pack_generated: bool = False
    test_pack_json: str = ""
    test_all_passed: bool = False
    test_summary: str = ""
    failure_diagnosis: str = ""
    confidence: float = 0.0
    human_review_recommended: bool = True
    notes: str = ""
    script_generation_count: int = 0
    script_repair_count: int = 0
    test_pack_generation_count: int = 0
    iteration_history: list[dict[str, Any]] = Field(default_factory=list)


class FailureDiagnosis(BaseModel):
    diagnosis: Literal["script_problem", "test_pack_problem", "uncertain"] = (
        "uncertain"
    )
    reason: str = ""


class ControlTypeChoice(BaseModel):
    control_type: Literal["pc_base", "plc_base", ""] = ""


def _truncate_text(text: str, limit: int = 240) -> str:
    compact = " ".join(text.split())
    if len(compact) <= limit:
        return compact
    return compact[: limit - 3] + "..."


def _print_trace_block(title: str, content: str) -> None:
    print(f"\n===== {title} =====")
    print(content)
    print(f"===== END {title} =====\n")


def _pretty_json_text(raw: str) -> str:
    try:
        return json.dumps(json.loads(raw), ensure_ascii=False, indent=2)
    except Exception:
        return raw


def _resolve_rule_control_type(rule_text: str) -> str:
    result = generate_with_structured_output(
        prompt=(
            "Use only the rule_text below to identify a device-type prerequisite. "
            "Return pc_base for an explicit PC-based requirement. "
            "Return plc_base for an explicit PLC-based requirement. "
            'Return "" if no device-type prerequisite is stated.\n\n'
            f"rule_text: {rule_text}"
        ),
        output_model=ControlTypeChoice,
        example_output='{"control_type": ""}',
        max_retries=1,
    )
    control_type = ""
    if result.success and result.data is not None:
        control_type = str(result.data.control_type or "")
    if control_type not in {"pc_base", "plc_base", ""}:
        control_type = ""
    logger.info(control_type)
    return control_type


def _print_root_agent_reply(result: ValidatorGenerationResult) -> None:
    summary = {
        "success": result.success,
        "cannot_generate": result.cannot_generate,
        "refusal_reason": result.refusal_reason,
        "script_path": result.script_path,
        "syntax_compile_ok": result.syntax_compile_ok,
        "check_message": result.check_message,
        "import_smoke_ok": result.import_smoke_ok,
        "import_message": result.import_message,
        "test_pack_generated": result.test_pack_generated,
        "test_all_passed": result.test_all_passed,
        "test_summary": result.test_summary,
        "failure_diagnosis": result.failure_diagnosis,
        "confidence": result.confidence,
        "human_review_recommended": result.human_review_recommended,
        "notes": result.notes,
        "script_generation_count": result.script_generation_count,
        "script_repair_count": result.script_repair_count,
        "test_pack_generation_count": result.test_pack_generation_count,
        "iteration_history": result.iteration_history,
    }
    # _print_trace_block(
    #     "ROOT_AGENT_REPLY_SUMMARY",
    #     json.dumps(summary, ensure_ascii=False, indent=2),
    # )
    # if result.script_text:
    #     _print_trace_block("ROOT_AGENT_REPLY_SCRIPT", result.script_text)
    # if result.test_pack_json:
    #     _print_trace_block(
    #         "ROOT_AGENT_REPLY_TEST_PACK",
    #         _pretty_json_text(result.test_pack_json),
    #     )


def _enforce_final_result_guardrails(
    result: ValidatorGenerationResult,
) -> ValidatorGenerationResult:
    if result.cannot_generate:
        result.success = False
        result.human_review_recommended = True
        result.confidence = min(result.confidence or 0.5, 0.2)
        if not result.failure_diagnosis:
            result.failure_diagnosis = "insufficient_rule_clarity"
        if not result.notes:
            result.notes = result.refusal_reason or "The rule or context is insufficient to generate a reliable validator."
        return result

    reasons: list[str] = []
    if not result.syntax_compile_ok:
        reasons.append("Syntax and compilation check failed")
    if not result.import_smoke_ok:
        reasons.append("Import check failed")
    if not result.test_pack_generated:
        reasons.append("No test pack was generated")
    if not result.test_all_passed:
        reasons.append("Some tests failed")
    if not result.script_path:
        reasons.append("No draft script was saved")

    if reasons:
        result.success = False
        result.human_review_recommended = True
        reason_text = "；".join(reasons)
        if result.failure_diagnosis:
            result.failure_diagnosis = f"{result.failure_diagnosis}；{reason_text}"
        else:
            result.failure_diagnosis = reason_text
        if not result.notes:
            result.notes = "The automated checks did not complete successfully. Human review is recommended."
        result.confidence = min(result.confidence or 0.5, 0.5)
    return result


def build_validator_generation_request(
    event_name: str,
    rule_id: str,
    rule_text: str,
) -> str:
    return f"""
Generate a validator for one CFX rule.

event_name: {event_name}
rule_id: {rule_id}
rule_text: {rule_text}

Requirements:
1. Infer control_type from rule_text, then generate a candidate using generate_validator_script_candidate.
2. Run the syntax, compilation, and import checks.
3. After those checks pass, generate a JSON test pack and run it.
4. Diagnose any failure:
   - Script failure: call refine_validator_script.
   - Test case failure: regenerate the pack with generate_test_pack_json.
   - Uncertain cause: stop and recommend human review.
5. Limit retries:
   - Up to two script repairs.
   - Up to two test-pack regenerations.
   Stop and recommend human review if checks still fail.
6. Save the draft only after all checks pass.
7. Populate the final structured response:
   success, script_path, script_text, syntax_compile_ok, check_message,
   import_smoke_ok, import_message, test_pack_generated, test_pack_json,
   test_all_passed, test_summary, failure_diagnosis, confidence,
   human_review_recommended, notes, cannot_generate, refusal_reason
8. If tests still fail, include the best available candidate, confidence, and whether human review is recommended.
9. If a tool returns __CANNOT_GENERATE__: or __CANNOT_REPAIR__: because evidence is insufficient:
   - Stop immediately.
   - Skip syntax, import, and test tools.
   - Return success=false.
   - Return cannot_generate=true.
   - Use the original text after the colon as refusal_reason.
   - Set failure_diagnosis to insufficient_rule_clarity.
""".strip()


def _extract_refusal_reason(text: str) -> str:
    normalized = str(text or "").strip()
    for prefix in ("__CANNOT_GENERATE__:", "__CANNOT_REPAIR__:"):
        if normalized.startswith(prefix):
            return normalized[len(prefix) :].strip()
    return ""


def _diagnose_test_failure(
    event_name: str,
    rule_id: str,
    rule_text: str,
    script_text: str,
    test_pack_json: str,
    test_result_json: str,
) -> FailureDiagnosis:
    logger.info(
        "root diagnose_test_failure start event={} rule_id={} test_result={}",
        event_name,
        rule_id,
        _truncate_text(test_result_json, limit=320),
    )
    logger.debug(
        "root diagnose_test_failure inputs event={} rule_id={} script_text=\n{}\n test_pack_json={}\n test_result_json={}",
        event_name,
        rule_id,
        script_text,
        test_pack_json,
        test_result_json,
    )
    system_prompt = """
Diagnose failures in the validator generation workflow.

Classify the available evidence using one of these categories:
- script_problem
- test_pack_problem
- uncertain

Return structured output only.
""".strip()
    user_prompt = f"""
Decide whether this failure comes from the script, the test cases, or an uncertain cause.

event_name: {event_name}
rule_id: {rule_id}
rule_text: {rule_text}

script_text:
```python
{script_text}
```

test_pack_json:
{test_pack_json}

test_result_json:
{test_result_json}
""".strip()
    agent = create_agent(
        model=llm,
        tools=[],
        system_prompt=system_prompt,
        response_format=FailureDiagnosis,
    )
    result = agent.invoke(
        {
            "messages": [
                {
                    "role": "user",
                    "content": user_prompt,
                }
            ]
        }
    )
    structured = result.get("structured_response") if isinstance(result, dict) else None
    if structured is None:
        logger.info(
            "root diagnose_test_failure fallback=structured_response_missing event={} rule_id={}",
            event_name,
            rule_id,
        )
        return FailureDiagnosis(
            diagnosis="uncertain",
            reason=f"structured_response missing: {result}",
        )
    diagnosis = (
        structured
        if isinstance(structured, FailureDiagnosis)
        else FailureDiagnosis.model_validate(structured)
    )
    logger.info(
        "root diagnose_test_failure done event={} rule_id={} diagnosis={} reason={}",
        event_name,
        rule_id,
        diagnosis.diagnosis,
        _truncate_text(diagnosis.reason, limit=320),
    )
    return diagnosis


def _tool_call(tool_obj: Any, payload: dict[str, Any]) -> Any:
    if hasattr(tool_obj, "invoke"):
        return tool_obj.invoke(payload)
    return tool_obj(**payload)


def _json_dict(raw: str) -> dict[str, Any]:
    try:
        parsed = json.loads(raw)
    except Exception:
        return {"ok": False, "status": "invalid_json", "message": str(raw)}
    return parsed if isinstance(parsed, dict) else {"ok": False, "status": "not_object"}


def _build_failure_result(
    *,
    script_text: str = "",
    test_pack_json: str = "",
    syntax_result: dict[str, Any] | None = None,
    import_result: dict[str, Any] | None = None,
    test_result: dict[str, Any] | None = None,
    failure_diagnosis: str,
    notes: str,
    confidence: float = 0.5,
    script_generation_count: int = 0,
    script_repair_count: int = 0,
    test_pack_generation_count: int = 0,
    iteration_history: list[dict[str, Any]] | None = None,
) -> ValidatorGenerationResult:
    return ValidatorGenerationResult(
        success=False,
        script_text=script_text,
        syntax_compile_ok=bool((syntax_result or {}).get("ok")),
        check_message=str((syntax_result or {}).get("message") or ""),
        import_smoke_ok=bool((import_result or {}).get("ok")),
        import_message=str((import_result or {}).get("message") or ""),
        test_pack_generated=bool(test_pack_json),
        test_pack_json=test_pack_json,
        test_all_passed=bool((test_result or {}).get("all_passed")),
        test_summary=str(
            (test_result or {}).get("summary")
            or (test_result or {}).get("message")
            or ""
        ),
        failure_diagnosis=failure_diagnosis,
        confidence=confidence,
        human_review_recommended=True,
        notes=notes,
        script_generation_count=script_generation_count,
        script_repair_count=script_repair_count,
        test_pack_generation_count=test_pack_generation_count,
        iteration_history=iteration_history or [],
    )


def _text_change_summary(previous: str, current: str, *, empty_label: str) -> str:
    previous = str(previous or "").strip()
    current = str(current or "").strip()
    if not previous:
        return empty_label
    if previous == current:
        return "unchanged"

    diff_lines: list[str] = []
    for line in difflib.unified_diff(
        previous.splitlines(),
        current.splitlines(),
        lineterm="",
        n=1,
    ):
        if line.startswith(("---", "+++", "@@")):
            continue
        if line.startswith(("+", "-")):
            diff_lines.append(line)
        if len(diff_lines) >= 8:
            break
    if not diff_lines:
        return "content_changed"
    return " | ".join(diff_lines)


def _record_iteration(
    history: list[dict[str, Any]],
    *,
    step: str,
    status: str,
    detail: str,
) -> None:
    history.append(
        {
            "step": step,
            "status": status,
            "detail": detail,
        }
    )


def _run_basic_checks(script_text: str) -> tuple[dict[str, Any], dict[str, Any]]:
    syntax_raw = _tool_call(syntax_compile_check, {"script_text": script_text})
    syntax_result = _json_dict(str(syntax_raw))
    if not syntax_result.get("ok"):
        return syntax_result, {}
    import_raw = _tool_call(import_smoke_check, {"script_text": script_text})
    import_result = _json_dict(str(import_raw))
    return syntax_result, import_result


def _invoke_validator_generation_deterministic(
    event_name: str,
    rule_id: str,
    rule_text: str,
    *,
    control_type: str | None = None,
    enable_logs: bool = True,
) -> ValidatorGenerationResult:
    inferred_control_type = _resolve_rule_control_type(rule_text)
    control_type = inferred_control_type
    script_repairs = 0
    test_regens = 0
    script_generations = 0
    test_pack_generations = 0
    max_script_repairs = 2
    max_test_regens = 2
    iteration_history: list[dict[str, Any]] = []
    _record_iteration(
        iteration_history,
        step="infer_control_type",
        status="generated",
        detail=control_type,
    )
    _print_trace_block("INFER_CONTROL_TYPE", str(control_type or ""))

    previous_script_text = ""
    script_text = str(
        _tool_call(
            generate_validator_script_candidate,
            {
                "event_name": event_name,
                "rule_id": rule_id,
                "rule_text": rule_text,
                "control_type": control_type,
            },
        )
    ).strip()
    script_generations += 1
    _record_iteration(
        iteration_history,
        step=f"script_generate_{script_generations}",
        status="generated",
        detail=_text_change_summary(
            previous_script_text,
            script_text,
            empty_label="initial_script_generated",
        ),
    )
    refusal_reason = _extract_refusal_reason(script_text)
    if refusal_reason:
        return ValidatorGenerationResult(
            success=False,
            cannot_generate=True,
            refusal_reason=refusal_reason,
            failure_diagnosis="insufficient_rule_clarity",
            confidence=0.1,
            human_review_recommended=True,
            notes=refusal_reason,
            script_generation_count=script_generations,
            script_repair_count=script_repairs,
            test_pack_generation_count=test_pack_generations,
            iteration_history=iteration_history,
        )

    syntax_result: dict[str, Any] = {}
    import_result: dict[str, Any] = {}
    test_pack_json = ""
    test_result: dict[str, Any] = {}

    while True:
        syntax_result, import_result = _run_basic_checks(script_text)
        if syntax_result.get("ok") and import_result.get("ok"):
            break

        if script_repairs >= max_script_repairs:
            return _build_failure_result(
                script_text=script_text,
                syntax_result=syntax_result,
                import_result=import_result,
                failure_diagnosis="script_problem",
                notes="The script failed its basic checks and reached the repair limit.",
                confidence=0.2,
                script_generation_count=script_generations,
                script_repair_count=script_repairs,
                test_pack_generation_count=test_pack_generations,
                iteration_history=iteration_history,
            )

        script_repairs += 1
        failure_report = json.dumps(
            {
                "syntax_result": syntax_result,
                "import_result": import_result,
            },
            ensure_ascii=False,
        )
        previous_script_text = script_text
        script_text = str(
            _tool_call(
                refine_validator_script,
                {
                    "event_name": event_name,
                    "rule_id": rule_id,
                    "rule_text": rule_text,
                    "control_type": control_type,
                    "current_script": script_text,
                    "failure_report": failure_report,
                },
            )
        ).strip()
        _record_iteration(
            iteration_history,
            step=f"script_repair_{script_repairs}",
            status="generated",
            detail=_text_change_summary(
                previous_script_text,
                script_text,
                empty_label="repaired_script_generated",
            ),
        )
        refusal_reason = _extract_refusal_reason(script_text)
        if refusal_reason:
            return ValidatorGenerationResult(
                success=False,
                cannot_generate=True,
                refusal_reason=refusal_reason,
                script_text="",
                failure_diagnosis="insufficient_rule_clarity",
                confidence=0.1,
                human_review_recommended=True,
                notes=refusal_reason,
                script_generation_count=script_generations,
                script_repair_count=script_repairs,
                test_pack_generation_count=test_pack_generations,
                iteration_history=iteration_history,
            )

    while True:
        if not test_pack_json:
            previous_test_pack_json = test_pack_json
            test_pack_json = str(
                _tool_call(
                    generate_test_pack_json,
                    {
                        "event_name": event_name,
                        "rule_id": rule_id,
                        "rule_text": rule_text,
                        "control_type": control_type,
                    },
                )
            )
            test_pack_generations += 1
            _record_iteration(
                iteration_history,
                step=f"test_pack_generate_{test_pack_generations}",
                status="generated",
                detail=_text_change_summary(
                    previous_test_pack_json,
                    test_pack_json,
                    empty_label="initial_test_pack_generated",
                ),
            )
            invalid_reason = ""
            stripped_test_pack = test_pack_json.strip()
            if stripped_test_pack.startswith(INVALID_TEST_PACK_PREFIX):
                invalid_reason = stripped_test_pack[len(INVALID_TEST_PACK_PREFIX) :].strip()
            if invalid_reason:
                if test_regens >= max_test_regens:
                    return _build_failure_result(
                        script_text=script_text,
                        test_pack_json=test_pack_json,
                        syntax_result=syntax_result,
                        import_result=import_result,
                        failure_diagnosis="test_pack_problem",
                        notes=f"The test pack failed immediate validation and reached the regeneration limit. {invalid_reason}",
                        confidence=0.2,
                        script_generation_count=script_generations,
                        script_repair_count=script_repairs,
                        test_pack_generation_count=test_pack_generations,
                        iteration_history=iteration_history,
                    )
                test_regens += 1
                _record_iteration(
                    iteration_history,
                    step=f"test_pack_regen_{test_regens}",
                    status="retry",
                    detail=f"generated_test_pack_invalid: {invalid_reason}",
                )
                test_pack_json = ""
                continue

        schema_raw = _tool_call(
            validate_test_pack_json_schema,
            {"test_pack_json": test_pack_json},
        )
        schema_result = _json_dict(str(schema_raw))
        if not schema_result.get("ok") or not schema_result.get("all_case_total", 0):
            if test_regens >= max_test_regens:
                return _build_failure_result(
                    script_text=script_text,
                    test_pack_json=test_pack_json,
                    syntax_result=syntax_result,
                    import_result=import_result,
                    failure_diagnosis="test_pack_problem",
                    notes="The test pack was invalid or empty and reached the regeneration limit.",
                    confidence=0.2,
                    script_generation_count=script_generations,
                    script_repair_count=script_repairs,
                    test_pack_generation_count=test_pack_generations,
                    iteration_history=iteration_history,
                )
            test_regens += 1
            _record_iteration(
                iteration_history,
                step=f"test_pack_regen_{test_regens}",
                status="retry",
                detail=f"schema_invalid_or_empty: {schema_result.get('message') or schema_result.get('status')}",
            )
            test_pack_json = ""
            continue

        test_raw = _tool_call(
            run_validator_test_pack,
            {
                "script_text": script_text,
                "test_pack_json": test_pack_json,
                "control_type": control_type,
            },
        )
        test_result = _json_dict(str(test_raw))
        if test_result.get("all_passed"):
            save_raw = _tool_call(
                save_draft_validator,
                {
                    "event_name": event_name,
                    "rule_id": rule_id,
                    "script_text": script_text,
                },
            )
            save_result = _json_dict(str(save_raw))
            return ValidatorGenerationResult(
                success=True,
                script_path=str(save_result.get("path") or ""),
                script_text=script_text,
                syntax_compile_ok=True,
                check_message=str(syntax_result.get("message") or "ok"),
                import_smoke_ok=True,
                import_message=str(import_result.get("message") or "ok"),
                test_pack_generated=True,
                test_pack_json=test_pack_json,
                test_all_passed=True,
                test_summary=str(test_result.get("summary") or ""),
                failure_diagnosis="",
                confidence=0.9,
                human_review_recommended=False,
                notes="The script passed syntax, import, and test checks, and the draft was saved.",
                script_generation_count=script_generations,
                script_repair_count=script_repairs,
                test_pack_generation_count=test_pack_generations,
                iteration_history=iteration_history,
            )

        diagnosis = _diagnose_test_failure(
            event_name=event_name,
            rule_id=rule_id,
            rule_text=rule_text,
            script_text=script_text,
            test_pack_json=test_pack_json,
            test_result_json=json.dumps(test_result, ensure_ascii=False),
        )
        diagnosis_kind = str(diagnosis.diagnosis or "").strip()
        if enable_logs:
            logger.info(
                "deterministic test failure branch event={} rule_id={} diagnosis={} test_regens={}/{} script_repairs={}/{}",
                event_name,
                rule_id,
                diagnosis_kind,
                test_regens,
                max_test_regens,
                script_repairs,
                max_script_repairs,
            )

        if diagnosis_kind == "test_pack_problem" and test_regens < max_test_regens:
            test_regens += 1
            _record_iteration(
                iteration_history,
                step=f"test_pack_regen_{test_regens}",
                status="retry",
                detail=diagnosis.reason or "diagnosed_as_test_pack_problem",
            )
            test_pack_json = ""
            continue

        if diagnosis_kind == "script_problem" and script_repairs < max_script_repairs:
            script_repairs += 1
            failure_report = json.dumps(
                {
                    "diagnosis": diagnosis.model_dump(),
                    "test_result": test_result,
                    "test_pack_json": test_pack_json,
                },
                ensure_ascii=False,
            )
            previous_script_text = script_text
            script_text = str(
                _tool_call(
                    refine_validator_script,
                    {
                        "event_name": event_name,
                        "rule_id": rule_id,
                        "rule_text": rule_text,
                        "control_type": control_type,
                        "current_script": script_text,
                        "failure_report": failure_report,
                    },
                )
            ).strip()
            _record_iteration(
                iteration_history,
                step=f"script_repair_{script_repairs}",
                status="generated",
                detail=_text_change_summary(
                    previous_script_text,
                    script_text,
                    empty_label="repaired_script_generated",
                ),
            )
            refusal_reason = _extract_refusal_reason(script_text)
            if refusal_reason:
                return ValidatorGenerationResult(
                    success=False,
                    cannot_generate=True,
                    refusal_reason=refusal_reason,
                    failure_diagnosis="insufficient_rule_clarity",
                    confidence=0.1,
                    human_review_recommended=True,
                    notes=refusal_reason,
                    script_generation_count=script_generations,
                    script_repair_count=script_repairs,
                    test_pack_generation_count=test_pack_generations,
                    iteration_history=iteration_history,
                )
            syntax_result, import_result = _run_basic_checks(script_text)
            if not (syntax_result.get("ok") and import_result.get("ok")):
                continue
            continue

        return _build_failure_result(
            script_text=script_text,
            test_pack_json=test_pack_json,
            syntax_result=syntax_result,
            import_result=import_result,
            test_result=test_result,
            failure_diagnosis=diagnosis_kind or "uncertain",
            notes=diagnosis.reason
            or "Tests failed and the automated diagnosis could not resolve the cause. Human review is recommended.",
            confidence=0.5 if diagnosis_kind != "uncertain" else 0.3,
            script_generation_count=script_generations,
            script_repair_count=script_repairs,
            test_pack_generation_count=test_pack_generations,
            iteration_history=iteration_history,
        )


def build_validator_generation_agent() -> Any:
    return create_agent(
        model=llm,
        tools=[
            generate_validator_script_candidate,
            refine_validator_script,
            syntax_compile_check,
            import_smoke_check,
            generate_test_pack_json,
            validate_test_pack_json_schema,
            run_validator_test_pack,
            save_draft_validator,
        ],
        system_prompt=ORCHESTRATOR_SYSTEM_PROMPT,
        response_format=ValidatorGenerationResult,
    )


def invoke_validator_generation_agent(
    event_name: str,
    rule_id: str,
    rule_text: str,
    *,
    control_type: str | None = None,
    thread_id: str | None = None,
    kb_path: str | Path | None = None,
    sample_flow_path: str | Path | None = None,
    enable_logs: bool = True,
    recursion_limit: int | None = DEFAULT_AGENT_RECURSION_LIMIT,
) -> ValidatorGenerationResult:
    del kb_path, sample_flow_path, thread_id
    request_text = build_validator_generation_request(
        event_name=event_name,
        rule_id=rule_id,
        rule_text=rule_text,
    )
    # _print_trace_block("ROOT_AGENT_SYSTEM_PROMPT", ORCHESTRATOR_SYSTEM_PROMPT)
    # _print_trace_block("ROOT_AGENT_USER_REQUEST", request_text)
    if enable_logs:
        logger.info(
            "root invoke start event={} rule_id={} rule_text={}",
            event_name,
            rule_id,
            _truncate_text(rule_text, limit=320),
        )

    final_result = _invoke_validator_generation_deterministic(
        event_name=event_name,
        rule_id=rule_id,
        rule_text=rule_text,
        control_type=control_type,
        enable_logs=enable_logs,
    )
    final_result = _enforce_final_result_guardrails(final_result)
    _print_root_agent_reply(final_result)
    if enable_logs and final_result.failure_diagnosis:
        logger.info(
            "root final diagnosis event={} rule_id={} failure_diagnosis={} notes={}",
            event_name,
            rule_id,
            final_result.failure_diagnosis,
            _truncate_text(final_result.notes, limit=320),
        )
    if final_result.script_path:
        register_validator_script(
            event_name=event_name,
            rule_id=rule_id,
            rule_text=rule_text,
            script_path=final_result.script_path,
        )
    if enable_logs:
        logger.info(
            "final {}",
            json.dumps(
                {
                    "success": final_result.success,
                    "cannot_generate": final_result.cannot_generate,
                    "refusal_reason": final_result.refusal_reason,
                    "syntax_compile_ok": final_result.syntax_compile_ok,
                    "import_smoke_ok": final_result.import_smoke_ok,
                    "test_pack_generated": final_result.test_pack_generated,
                    "test_all_passed": final_result.test_all_passed,
                    "confidence": final_result.confidence,
                    "human_review_recommended": final_result.human_review_recommended,
                },
                ensure_ascii=False,
            ),
        )
    return final_result

    agent = build_validator_generation_agent()
    if enable_logs:
        logger.info("root agent invoke start event={} rule_id={}", event_name, rule_id)
    invoke_payload = {
        "messages": [
            {
                "role": "user",
                "content": request_text,
            }
        ]
    }
    invoke_config = (
        {"recursion_limit": recursion_limit}
        if recursion_limit is not None
        else None
    )
    try:
        result = agent.invoke(invoke_payload, config=invoke_config)
    except Exception as exc:
        exc_name = type(exc).__name__
        exc_text = str(exc)
        if "recursion" not in exc_name.lower() and "recursion" not in exc_text.lower():
            raise
        if enable_logs:
            logger.info(
                "root agent stopped by recursion limit event={} rule_id={} limit={} error={}",
                event_name,
                rule_id,
                recursion_limit,
                _truncate_text(exc_text, limit=320),
            )
        return ValidatorGenerationResult(
            success=False,
            cannot_generate=False,
            syntax_compile_ok=False,
            import_smoke_ok=False,
            test_pack_generated=False,
            test_all_passed=False,
            failure_diagnosis="agent_recursion_limit",
            confidence=0.1,
            human_review_recommended=True,
            notes=(
                "The agent reached its recursion or tool-call limit. "
                "It may have retried failing tests without reaching diagnosis or repair."
            ),
        )
    if enable_logs:
        logger.info(
            "root agent invoke done event={} rule_id={} raw_keys={}",
            event_name,
            rule_id,
            sorted(result.keys()) if isinstance(result, dict) else type(result).__name__,
        )

    structured = result.get("structured_response") if isinstance(result, dict) else None
    if structured is None:
        raise ValueError(
            f"validator generation returned no structured response: {result}"
        )
    final_result = (
        structured
        if isinstance(structured, ValidatorGenerationResult)
        else ValidatorGenerationResult.model_validate(structured)
    )
    refusal_reason = _extract_refusal_reason(final_result.script_text)
    if refusal_reason:
        final_result.cannot_generate = True
        final_result.refusal_reason = refusal_reason
        final_result.script_text = ""
        if not final_result.failure_diagnosis:
            final_result.failure_diagnosis = "insufficient_rule_clarity"
        if not final_result.notes:
            final_result.notes = refusal_reason
    if enable_logs:
        logger.info(
            "root structured response event={} rule_id={} success={} cannot_generate={} syntax_compile_ok={} import_smoke_ok={} test_pack_generated={} test_all_passed={} failure_diagnosis={} test_summary={}",
            event_name,
            rule_id,
            final_result.success,
            final_result.cannot_generate,
            final_result.syntax_compile_ok,
            final_result.import_smoke_ok,
            final_result.test_pack_generated,
            final_result.test_all_passed,
            final_result.failure_diagnosis,
            _truncate_text(final_result.test_summary, limit=220),
        )
    _print_root_agent_reply(final_result)
    if (
        final_result.test_pack_generated
        and not final_result.test_all_passed
        and final_result.script_text
        and final_result.test_pack_json
        and final_result.test_summary
    ):
        if enable_logs:
            logger.info(
                "root fallback diagnosis triggered event={} rule_id={} test_summary={}",
                event_name,
                rule_id,
                _truncate_text(final_result.test_summary, limit=320),
            )
        diagnosis = _diagnose_test_failure(
            event_name=event_name,
            rule_id=rule_id,
            rule_text=rule_text,
            script_text=final_result.script_text,
            test_pack_json=final_result.test_pack_json,
            test_result_json=final_result.test_summary,
        )
        if diagnosis.diagnosis != "uncertain":
            final_result.failure_diagnosis = diagnosis.diagnosis
        elif not final_result.failure_diagnosis:
            final_result.failure_diagnosis = diagnosis.diagnosis
        if diagnosis.reason and diagnosis.reason not in final_result.notes:
            final_result.notes = (
                f"{final_result.notes}\n{diagnosis.reason}"
                if final_result.notes
                else diagnosis.reason
            )
    final_result = _enforce_final_result_guardrails(final_result)
    if enable_logs and final_result.failure_diagnosis:
        logger.info(
            "root final diagnosis event={} rule_id={} failure_diagnosis={} notes={}",
            event_name,
            rule_id,
            final_result.failure_diagnosis,
            _truncate_text(final_result.notes, limit=320),
        )
    if final_result.script_path:
        register_validator_script(
            event_name=event_name,
            rule_id=rule_id,
            rule_text=rule_text,
            script_path=final_result.script_path,
        )
    if enable_logs:
        logger.info(
            "final {}",
            json.dumps(
                {
                    "success": final_result.success,
                    "cannot_generate": final_result.cannot_generate,
                    "refusal_reason": final_result.refusal_reason,
                    "syntax_compile_ok": final_result.syntax_compile_ok,
                    "import_smoke_ok": final_result.import_smoke_ok,
                    "test_pack_generated": final_result.test_pack_generated,
                    "test_all_passed": final_result.test_all_passed,
                    "confidence": final_result.confidence,
                    "human_review_recommended": final_result.human_review_recommended,
                },
                ensure_ascii=False,
            ),
        )
    return final_result
