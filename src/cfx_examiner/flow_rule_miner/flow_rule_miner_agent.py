from typing import Optional

from langchain.agents import create_agent
from loguru import logger
from openpyxl import load_workbook
from pydantic import BaseModel

from cfx_examiner.utils.paths import EVENT_DATA_DIR, EXCEL_DATA_DIR
from cfx_examiner.utils.excel_utils import load_stage2_rows, row_to_stage_research
from cfx_examiner.utils.llm_util import llm
from cfx_examiner.utils.types import CfxFlowRuleDraftOutput


HUMAN_REVIEWED_RULES = str(EXCEL_DATA_DIR / "human_reviewed_rules.xlsx")
HUMAN_REVIEWED_RULES_SHEET = "flow-rules"


class CfxFlowRuleDraftRecord(BaseModel):
    event_name: str
    flow_rule_draft: str
    confidence_score: float
    explanation_or_evidence: str
    human_reviewed: bool = False


CFX_STAGE3_FLOW_RULE_EXTRACTION_INSTRUCTIONS = """
Extract draft CFX flow rules for one target event.
The knowledge base summarizes protocol documentation for the target and related events.
Identify verifiable constraints on event relationships and sequences.
Examples:
Sample flow rule 1:
GetEndpointInformationResponse must be preceded by EndpointConnected.
Sample flow rule 2:
If EndpointConnected precedes Heartbeat, their CFXHandle values must match.

Write each rule so it can be translated into a deterministic validator.
Inputs:
1. knowledge_base, context summarized from the CFX documentation
2. human_reviewed_rules, rules already defined or reviewed by a person

Requirements:
- Draft only required flow relationships and constraints with adequate source evidence.
  Explain how the cited requirements support the rule and what inconsistency it prevents.
- Read document_content first. Treat a summary as context, not as the source of a requirement.
- Omit candidates without direct and specific support in document_content.
- Omit candidates requiring missing production data, definitions, fields, or other context.
- Omit candidates without an unambiguous, executable pass or fail condition.
- Focus on mandatory conditions that matter to flow consistency.
- Avoid duplicates of human_reviewed_rules.
- Lower confidence_score where support is weaker.
- Inferences require adequate documentary support.
- Include the quoted evidence, source and page in explanation_or_evidence.
- Keep distinct testable rules when a passage supports more than one.
Target event:
{event_name}

evnet knowledge:
{knowledge_base}

document_content:
{document_content}

Output:
flow_rules
- A list.
- Each item contains:
  - flow_rule_draft
  - confidence_score
  - document_content
- Include all supported flow rules.
- Exclude rules already present in human_reviewed_rules.
"""


def load_human_reviewed_rules(
    event_name: str,
    file_path: str = HUMAN_REVIEWED_RULES,
    sheet_name: str = HUMAN_REVIEWED_RULES_SHEET,
) -> str:
    wb = load_workbook(file_path, data_only=True)

    if sheet_name not in wb.sheetnames:
        wb.close()
        raise ValueError(f"Sheet not found: {sheet_name}")

    ws = wb[sheet_name]

    target_event_name = event_name.strip()
    current_event_name = ""
    rules: list[str] = []

    for row in ws.iter_rows(values_only=True):
        event_cell = str(row[0] or "").strip() if len(row) > 0 else ""
        rule_cell = str(row[1] or "").strip() if len(row) > 1 else ""

        if event_cell:
            current_event_name = event_cell

        if current_event_name != target_event_name:
            continue

        if rule_cell:
            rules.append(rule_cell)

    wb.close()

    return "\n".join(f"- {rule}" for rule in rules)


def build_stage3_agent(
    event_name: str,
    knowledge_base: str,
    document_content: str,
    # human_reviewed_rules: str,
):
    return create_agent(
        model=llm,
        tools=[],
        system_prompt=CFX_STAGE3_FLOW_RULE_EXTRACTION_INSTRUCTIONS.format(
            event_name=event_name,
            knowledge_base=knowledge_base,
            document_content=document_content or "None",
            # human_reviewed_rules=human_reviewed_rules or "None",
        ),
        response_format=CfxFlowRuleDraftOutput,
    )


def load_stage2_document_content(event_name: str) -> str:
    rows_by_event = load_stage2_rows()
    current_row = rows_by_event.get(event_name)

    if not current_row:
        raise ValueError(f"Stage2 result not found for event: {event_name}")

    current_event_result = row_to_stage_research(current_row)
    document_content = current_event_result.get("document_content", [])

    if not document_content:
        return ""

    return "\n\n".join(str(item) for item in document_content if str(item).strip())


def load_stage2_kb(event_name: str) -> str:
    kb_path = EVENT_DATA_DIR / event_name / "kb.md"

    if not kb_path.exists():
        raise ValueError(f"Stage2 KB not found for event: {event_name} path={kb_path}")

    content = kb_path.read_text(encoding="utf-8").strip()

    if not content:
        raise ValueError(f"Stage2 KB is empty for event: {event_name} path={kb_path}")

    return content


def invoke_stage3_extract_flow_rules(
    event_name: str,
    knowledge_base: str,
    document_content: str,
    human_reviewed_rules: str,
) -> CfxFlowRuleDraftOutput:
    agent = build_stage3_agent(
        event_name=event_name,
        knowledge_base=knowledge_base,
        document_content=document_content,
        # human_reviewed_rules=human_reviewed_rules,
    )

    result = agent.invoke(
        {
            "messages": [
                {
                    "role": "user",
                    "content": "Draft flow rules using the knowledge base, document evidence, and reviewed rules. Check the source passages before drafting.",
                }
            ]
        }
    )

    structured = result.get("structured_response") if isinstance(result, dict) else None

    if structured is None:
        raise ValueError(
            f"event={event_name}, Stage3 invoke succeeded but structured_response missing, result={result}"
        )

    if isinstance(structured, CfxFlowRuleDraftOutput):
        return structured

    return CfxFlowRuleDraftOutput.model_validate(structured)


def extract_flow_rules(
    event_name: str,
) -> list[CfxFlowRuleDraftRecord]:
    knowledge_base = load_stage2_kb(event_name)
    document_content = load_stage2_document_content(event_name)

    human_reviewed_rules = load_human_reviewed_rules(event_name)

    logger.debug(f"event={event_name}, knowledge_base={knowledge_base}")
    logger.debug(f"event={event_name}, document_content={document_content}")
    logger.debug(f"event={event_name}, human_reviewed_rules={human_reviewed_rules}")

    result = invoke_stage3_extract_flow_rules(
        event_name=event_name,
        knowledge_base=knowledge_base,
        document_content=document_content,
        human_reviewed_rules=human_reviewed_rules,
    )

    records: list[CfxFlowRuleDraftRecord] = []

    for rule in result.flow_rules:
        flow_rule_draft = str(rule.flow_rule_draft or "").strip()

        if not flow_rule_draft:
            continue

        records.append(
            CfxFlowRuleDraftRecord(
                event_name=event_name,
                flow_rule_draft=flow_rule_draft,
                confidence_score=rule.confidence_score,
                explanation_or_evidence=rule.explanation_or_evidence,
                human_reviewed=False,
            )
        )

    return records
