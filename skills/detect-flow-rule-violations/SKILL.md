---
name: detect-flow-rule-violations
description: Check a single JSON device flow against a rule and return a human-readable finding without generating a validator.
---

# Detect Flow Rule Violations

## When to use

Use this skill when the goal is fast rule violation detection on a real flow file, without generating validator code or synthetic test packs.

## What this skill does

1. Read a single JSON flow file (for example under `data/event_data/`).
2. Normalize each payload into `event_name` + key fields.
3. Run deterministic checks for selected rules.
4. Save a compact report with:
- `passed: true|false`
- `violation_count`
- `violations` (index/time/reason)

## Agent-facing usage

For deep agent usage, prefer:

- tool `simplify_flow_messages(input_json_path)`
- tool `flow_violation_skill(rule_text, simplified_flow_json, kb_path="")`

The deep agent should output natural language final answer and include violated message `UniqueID`s.

## Supported rules (initial)

- `FaultCleared must follow FaultOccurred with the same FaultOccurrenceId.`
- `WorkStageCompleted must follow WorkStageStarted with the same TransactionID.`
- `WorkStarted must follow UnitsArrived and precede any WorkStageStarted.`
- `WorkStarted must include the same TransactionID as related work-stage and completion events.`

## Run

```bash
python3 skills/detect-flow-rule-violations/scripts/check_flow_rules.py \
  --input data/event_data/WorkCompleted/sample_flow.json \
  --output output/flow_rule_checks/OT00390089_report.json
```

Only run one built-in rule:

```bash
python3 skills/detect-flow-rule-violations/scripts/check_flow_rules.py \
  --input data/event_data/WorkCompleted/sample_flow.json \
  --rule "WorkCompleted must follow WorkStarted with the same TransactionID."
```

Run one arbitrary rule with your local model:

```bash
python3 skills/detect-flow-rule-violations/scripts/check_flow_rules.py \
  --input data/event_data/WorkCompleted/sample_flow.json \
  --use-llm \
  --rule-text "FaultCleared must follow FaultOccurred with the same FaultOccurrenceId." \
  --output output/flow_rule_checks/one_rule_report.json
```

`--use-llm` calls the model configured in `src/cfx_examiner/utils/llm_util.py`.
