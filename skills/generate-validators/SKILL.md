---
name: generate-validators
description: Use this skill when the user asks to generate one standalone Python validator script from one rule_text for one lifecycle event, using externally provided lifecycle context, then verify it can be imported and save it as a draft validator.
---

# Generate Validator
This skill is for single-rule validator script generation only.

## Use This Skill When
- Input is one `rule_text` (not a whole rule set merge)
- Target is one lifecycle event (`event_name`)
- You need a standalone Python validator script with top-level imports and direct-call validate(events)
- You need the result saved as a draft validator script

## Inputs
Required:
- `event_name`
- `rule_id`
- `rule_text`

Required:
- `kb_context`
- `sample_flow_context`

## Context References
Use externally provided context:
- `kb_context`: lifecycle semantics and field meaning
- `sample_flow_context`: production-like sequence shape (including noise events)

Do not assume the skill should read `assets/work_kb.md` or `assets/sample_event_flow.json` by itself.
Those files may still exist as defaults for the caller, but they must be loaded outside the skill and passed in as context.

## Field Grounding Rules
- Treat `sample_flow_context` as the authority for the simplified/flattened event schema used by the validator.
- Use messages in `sample_flow_context` to determine which fields exist and what their exact field names are.
- Do not invent fields, aliases, or nested paths that are not shown in `sample_flow_context` or other explicit event context.
- If `rule_text` requires validating a field that does not appear in the simplified messages from `sample_flow_context`, do not silently continue.
- In that case, explicitly report the mismatch:
  - which field the rule appears to require
  - which event(s) need that field
  - that the simplified sample-flow messages do not contain it
  - therefore a reliable validator/test script cannot be generated from the current context
- The same rule applies to test generation: do not fabricate missing fields just to make a positive/negative case.

## Generation Path
Use external tools to:
1. generate the validator draft
2. check syntax/compile
3. check importability
4. save into the draft validator folder

## Tools In This Skill
- validator generation tool
- syntax/compile check tool
- import smoke check tool
- draft save tool

## Output Contract (Generated Script)
Canonical reference:
- `skills/_shared/validator-contract.md`

Expected script contract:
```python
from typing import Any

def check_xxx(events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    ...

def validate(events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return check_xxx(events)
```

Script requirements:
- all imports must be at module top level
- script must be directly importable
- `validate(events)` must be callable immediately after import
- no manual post-edit should be needed to add imports or wrapper

Return contract:
- pass: `[]`
- fail: `[{"rule_id": "<rule_id>", "error": "<reason>", "event": <event_dict_optional>}]`
- boolean lists like `[True, False]` are invalid

## Work-stage predicates
When a rule depends on whether an event represents a work stage, inspect StageType.
For example, a work-stage WorkStageCompleted may require a preceding WorkStageStarted with the same TransactionID.
Use `event.get("StageType") == "Work"` for a work stage.
Use `event.get("StageType") != "Work"` for a non-work stage.

## Standard Post-Generation Steps
After generating code:
1. Run syntax/compile check
2. Confirm the script can be imported and exposes `validate`
3. If check fails, hand off to `repair-validator`
4. Save the current successful result as a draft validator
