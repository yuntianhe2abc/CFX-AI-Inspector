import json
import re
from pathlib import Path
from typing import Any

from cfx_examiner.code_generator.validator_orchestrator_agent import (
    invoke_validator_generation_agent,
)
from cfx_examiner.code_generator.validator_contract import invoke_validate


def _normalize_name(text: str) -> str:
    text = text.strip()
    text = re.sub(r"[^a-zA-Z0-9]+", "_", text)
    text = re.sub(r"_+", "_", text)
    return text.strip("_").lower()


def _ensure_standalone_script_header(script_text: str) -> str:
    lines = script_text.strip().splitlines()
    body_lines = [line.rstrip() for line in lines]

    if any(line.strip() == "from typing import Any" for line in body_lines):
        body_lines = [
            line
            for line in body_lines
            if line.strip() != "from typing import Any"
        ]
    header_lines: list[str] = []

    if not any(line.strip() == "from __future__ import annotations" for line in body_lines):
        header_lines.append("from __future__ import annotations")

    header_lines.append("from typing import Any")

    if not header_lines:
        return "\n".join(body_lines).strip()

    return "\n".join(header_lines) + "\n\n" + "\n".join(body_lines).strip()


def generate_rule_script_pipeline(
    prompt_pack: dict[str, Any],
    max_review_rounds: int = 2,
) -> dict[str, Any]:
    del max_review_rounds
    result = invoke_validator_generation_agent(
        event_name=prompt_pack["event_name"],
        rule_id=prompt_pack["rule_id"],
        rule_text=prompt_pack["rule_text"],
    )
    reviews = [
        {
            "score": 10 if result.success and result.syntax_compile_ok else 0,
            "approved": bool(
                result.success
                and result.syntax_compile_ok
                and result.import_smoke_ok
            ),
            "issues": [] if result.import_smoke_ok else [result.import_message],
            "summary": result.notes or result.check_message or "",
        }
    ]

    return {
        "plan": "generated via validator agent workflow",
        "script": result.script_text,
        "reviews": reviews,
        "script_path": result.script_path,
        "success": result.success,
        "cannot_generate": result.cannot_generate,
        "refusal_reason": result.refusal_reason,
        "syntax_compile_ok": result.syntax_compile_ok,
        "import_smoke_ok": result.import_smoke_ok,
        "check_message": result.check_message,
        "import_message": result.import_message,
    }


def build_single_rule_validator_code(
    event_name: str,
    rule_id: str,
    script: str,
) -> str:
    function_name = f"check_{_normalize_name(event_name)}_{_normalize_name(rule_id)}"
    script_text = _ensure_standalone_script_header(script.strip())

    if re.search(r"(?m)^def validate\s*\(", script_text):
        return script_text

    return (
        script_text
        + "\n\n"
        + "def validate(events: list[dict[str, Any]], control_type: str | None = None) -> list[dict[str, Any]]:\n"
        + f"    return {function_name}(events)\n"
    )


def load_validator_module(path: Path):
    import importlib.util

    spec = importlib.util.spec_from_file_location("generated_validator", path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Cannot load validator module: {path}")

    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    if not hasattr(module, "validate"):
        raise RuntimeError(
            "Generated validator does not define validate(events)."
        )
    return module


def run_test_pack(
    validator_path: Path,
    test_pack: dict[str, Any],
) -> dict[str, Any]:
    module = load_validator_module(validator_path)

    report = {
        "event_name": test_pack["event_name"],
        "rule_id": test_pack["rule_id"],
        "positive_total": 0,
        "positive_passed": 0,
        "negative_total": 0,
        "negative_passed": 0,
        "details": [],
    }

    for case in test_pack.get("positive_cases", []):
        report["positive_total"] += 1
        events = case.get("events") or (case.get("history", []) + [case.get("message", {})])
        result = invoke_validate(module.validate, events)
        passed = isinstance(result, list) and result == []
        report["details"].append(
            {
                "case_kind": "positive",
                "window_id": case.get("window_id"),
                "passed": passed,
                "result": result,
            }
        )
        if passed:
            report["positive_passed"] += 1

    for case in test_pack.get("negative_cases", []):
        report["negative_total"] += 1
        events = case.get("events") or (case.get("history", []) + [case.get("message", {})])
        result = invoke_validate(module.validate, events)
        passed = isinstance(result, list) and len(result) > 0
        report["details"].append(
            {
                "case_kind": "negative",
                "case_type": case.get("case_type"),
                "passed": passed,
                "result": result,
            }
        )
        if passed:
            report["negative_passed"] += 1

    report["all_passed"] = (
        report["positive_total"] == report["positive_passed"]
        and report["negative_total"] == report["negative_passed"]
    )
    return report
