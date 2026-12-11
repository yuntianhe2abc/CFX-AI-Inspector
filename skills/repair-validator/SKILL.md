---
name: repair-validator
description: Use this skill when a generated validator script failed syntax checks, import checks, or rule test cases, and the agent needs to repair the validator based on failure evidence.
---

# Repair Validator
This skill is for repairing one generated validator script after a failure.

## Use This Skill When
- A validator script was generated but failed syntax/compile
- A validator script failed import smoke check
- A validator script passed basic checks but failed rule test cases
- You have failure evidence such as check output or test report

## Inputs
Required:
- `event_name`
- `rule_id`
- `rule_text`
- `kb_context`
- `sample_flow_context`
- `current_script`
- `failure_report`

## Repair Rules
Canonical reference:
- `skills/_shared/validator-contract.md`

- Preserve the validator contract:
  - `validate(events: list[dict[str, Any]]) -> list[dict[str, Any]]`
  - pass returns `[]`
  - fail returns `[{"rule_id": "...", "error": "...", "event": ...}]`
  - boolean lists like `[True, False]` are invalid
- Repair the smallest possible part first
- Distinguish syntax/import issues from logic issues
- If the failure report points to bad test cases rather than bad script logic, do not blindly rewrite the validator

## Standard Post-Repair Steps
1. Re-check syntax/compile
2. Re-check importability
3. Re-run test cases
4. Save the repaired draft if it improves the result
