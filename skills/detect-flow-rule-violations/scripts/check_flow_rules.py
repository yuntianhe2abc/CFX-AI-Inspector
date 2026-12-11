from __future__ import annotations

import json
from typing import Any

from cfx_examiner.utils.llm_util import llm


LLM_RULE_CHECK_PROMPT = """You check rules against industrial event flows.
Inputs:
1) One rule as rule_text
2) An ordered sequence of simplified events
3) Optional kb_context

Task:
- Decide whether the flow violates the rule.
- Return only strict JSON:
{
  "understood": true,
  "can_decide": true,
  "answer": "Explain whether the flow passed, count the violations, and give each affected UniqueID.",
  "passed": true,
  "violations": [
    {"unique_id": "...", "time": "...", "reason": "..."}
  ]
}

Rules:
- Return can_decide=false when the rule is ambiguous or evidence is incomplete.
- If can_decide is false, set passed=false. violations may be empty.
""".strip()


def evaluate_rule_on_simplified_flow(
    rule_text: str,
    simplified_flow: dict[str, Any],
    kb_context: str = "",
) -> dict[str, Any]:
    events = simplified_flow.get("events", []) if isinstance(simplified_flow, dict) else []
    if not isinstance(events, list):
        events = []

    user_payload = {
        "rule_text": rule_text,
        "events": events,
    }
    if kb_context.strip():
        user_payload["kb_context"] = kb_context.strip()

    full_prompt = (
        f"{LLM_RULE_CHECK_PROMPT}\n\n"
        f"Input JSON:\n{json.dumps(user_payload, ensure_ascii=False)}\n\n"
        "Return only JSON."
    )
    resp = llm.invoke(full_prompt)
    data = json.loads(str(resp.content or "").strip())

    understood = bool(data.get("understood", True))
    can_decide = bool(data.get("can_decide", True))
    answer = str(data.get("answer", "")).strip()
    passed = bool(data.get("passed", False))
    violations = data.get("violations", [])
    if not isinstance(violations, list):
        violations = []

    clean_violations: list[dict[str, Any]] = []
    for item in violations:
        if not isinstance(item, dict):
            continue
        clean_violations.append(
            {
                "unique_id": item.get("unique_id"),
                "time": item.get("time"),
                "reason": str(item.get("reason", "")).strip(),
            }
        )

    return {
        "rule": rule_text,
        "understood": understood,
        "can_decide": can_decide,
        "passed": passed if can_decide else False,
        "violation_count": len(clean_violations),
        "violations": clean_violations,
        "answer": answer,
    }
