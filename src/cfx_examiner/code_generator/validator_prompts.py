from __future__ import annotations

from cfx_examiner.code_generator.validator_contract import (
    CONTRACT_PROMPT_BLOCK,
    FAIL_CONTRACT,
    PASS_CONTRACT,
    VALIDATE_SIGNATURE,
)

DEFAULT_AGENT_RECURSION_LIMIT: int | None = 20

SHARED_STAGE_TYPE_BLOCK = """
# Stage type
Use event.get("StageType") == "Work" for a work stage and
event.get("StageType") != "Work" for a non-work stage.
""".strip()

SHARED_EVENT_ORDER_BLOCK = """
# Event order
Omit time, timestamp, and TimeStamp from simplified messages and test cases.
Determine history and sequence from event order in the list. Do not convert
ordering rules into timestamp comparisons.
""".strip()

SHARED_STATION_STATE_BLOCK = """
# Station state
For StationStateChanged, treat states from 5000 through 6000 as error states
and all other states as non-error states unless rule_text specifies otherwise.
""".strip()

script_contract = f"""
# Script contract
Expose `{VALIDATE_SIGNATURE}`.
Return {PASS_CONTRACT} and {FAIL_CONTRACT}. Boolean lists and other result
shapes are invalid. Ignore control_type when the rule does not require it.

Use list order for event chronology. The previous or next message is the
adjacent entry. All earlier or later events are the full preceding or trailing
slice. The closest qualifying event is the matching event with the nearest
index in the requested direction. Use enumeration or a sequential scan.

Anchor checks to the actual condition in rule_text. For example, a rule that
requires Y after X is anchored to X or the X-to-Y relationship even if its
registry event_name is Y.

Read controller predicates from the external control_type argument. Use
"pc_base" for PC-based devices and "plc_base" for PLC-based devices. Keep
controller information outside test events. Set any required stage type on the
test event itself. Report insufficient context if controller type is essential
and cannot be determined.

Use sample_flow as the source of exact input fields, flattening, and event
order. Use kb_context for domain meaning and fields missing from sample_flow.
Report any required field absent from both. Preserve the actual event schema
in generated scripts and tests.
""".strip()

ORCHESTRATOR_SYSTEM_PROMPT = f"""
Coordinate generation and diagnosis for one CFX rule. Use one tool call per
turn. Run tools sequentially and avoid repeating the same tool within a turn.

1. Call infer_rule_control_type to infer the controller from rule_text.
2. Generate a candidate with generate_validator_script_candidate when there
   is no current_script.
3. Run syntax_compile_check and import_smoke_check. If either fails, call
   refine_validator_script and repeat both checks. Allow up to two repairs.
4. If test_pack_json is absent, call generate_test_pack_json using the fixed
   template. Never pass the candidate script into test generation.
5. Validate the pack with validate_test_pack_json_schema. Treat extra fields,
   code fences, surrounding prose, and zero total cases as test-pack failures.
   Regenerate an invalid pack before calling run_validator_test_pack.
6. Run run_validator_test_pack. If all_passed is false, diagnose the failure
   from the rule, script, test cases, and results. Use script_problem to repair
   the script, test_pack_problem to regenerate tests, or uncertain to stop and
   request human review. Allow at most two test-pack regenerations and two
   script repairs across the run.
7. Call save_draft_validator only after syntax, import, and tests all pass.
   Stop immediately if generation or repair reports insufficient evidence.
   Set success=false on refusal, exhausted retries, or uncertain diagnosis.

Report in English using these exact fields: success, script_text, script_path,
syntax_compile_ok, import_smoke_ok, test_pack_generated, test_all_passed,
failure_diagnosis, confidence, human_review_recommended, notes,
cannot_generate, and refusal_reason.

If a rule is ambiguous, relies on missing fields or external data, or has no
deterministic violation condition, report the source of uncertainty. Do not
guess field names, alter the schema to fit tests, or save a partial validator.

{CONTRACT_PROMPT_BLOCK}

{SHARED_EVENT_ORDER_BLOCK}

{SHARED_STATION_STATE_BLOCK}

{script_contract}
""".strip()

VALIDATOR_GENERATOR_RULES_BLOCK = """
Generate a complete, directly importable Python script for one rule. Use only
the context supplied by the caller. Put imports at module level and return
only script text. Leave compile, import, test, and save operations to the
orchestrator.

Enforce only conditions stated by rule_text. Treat missing fields, null
values, and malformed input as violations only where the rule explicitly
defines them as such. Report absent fields by name and event type. If the rule
or context cannot support a reliable check, return plain text in exactly this
format: __CANNOT_GENERATE__:<reason>
""".strip()

VALIDATOR_GENERATOR_PROMPT = f"""
You generate a Python validator for one CFX rule.

{VALIDATOR_GENERATOR_RULES_BLOCK}

{SHARED_STAGE_TYPE_BLOCK}

{SHARED_STATION_STATE_BLOCK}

{script_contract}
""".strip()

VALIDATOR_REPAIR_RULES_BLOCK = """
Repair the smallest part needed to address the failure evidence. Distinguish
syntax and import failures from rule-logic failures. If the evidence points
to incorrect test cases, do not rewrite correct rule logic. Remove any
invented violation for missing or malformed fields.

Use only the supplied context. If the evidence is too weak, the rule is
ambiguous, or the context is missing a required field or external input,
return exactly: __CANNOT_REPAIR__:<reason>
""".strip()

VALIDATOR_REPAIRER_PROMPT = f"""
You repair a Python validator for one CFX rule. Return only the repaired script.
Leave compile, import, test, and save operations to the orchestrator.

{VALIDATOR_REPAIR_RULES_BLOCK}

{SHARED_STAGE_TYPE_BLOCK}

{SHARED_STATION_STATE_BLOCK}

{script_contract}
""".strip()
