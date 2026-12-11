from __future__ import annotations

import json
from typing import Any

from deepagents import create_deep_agent
from loguru import logger
from openpyxl import load_workbook
from pydantic import BaseModel

from cfx_examiner.cfx_deep_research.tools import (
    build_research_report_from_excel,
    reset_cfx_doc_dedup_cache,
    search_cfx_pdf_dedup,
    think_tool,
)
from cfx_examiner.utils.constant import (
    STAGE3_FILE,
    STAGE3_SHEET_NAME,
)
from cfx_examiner.utils.excel_utils import load_stage2_rows, row_to_stage_research
from cfx_examiner.utils.llm_util import llm
from cfx_examiner.utils.types import CfxFlowRuleReviewOutput


STAGE4_REVIEW_COMMENT_COLUMNS = [
    "user_comment",
    "review_comment",
    "comment",
    "human_comment",
    "review_notes",
]


class CfxFlowRuleReviewRecord(BaseModel):
    event_name: str
    original_flow_rule_draft: str
    user_comment: str
    review_disposition: str
    updated_flow_rule_draft: str
    confidence_score: float
    explanation_or_evidence: str
    user_comment_addressed: str


CFX_STAGE4_FLOW_RULE_REVIEW_INSTRUCTIONS = """
Review and refine an existing CFX flow rule.

Use these inputs:
1. Stage2 knowledge_base
2. Stage2 document_content
3. Stage 3 flow rules
4. The original rule under review
5. The user's review comment

Recheck the official documentation and return a disposition for the rule.

Workflow:
- Identify whether the comment concerns an omission, an error, an edge case, or unclear wording.
- Read the Stage 2 evidence in document_content first.
- Retrieve more documentation when existing evidence is insufficient.
- Ground each conclusion in the source passages.

Output:
- Set review_disposition to keep, update, delete, or add.
- keep: the original rule is supported as written.
- update: revise the wording, condition, boundary, or field relationship.
- delete: evidence is insufficient or contradicts the rule.
- add: the review identified a missing rule.
- Cite the supporting passage, source, and page in explanation_or_evidence.
- Explain how the decision answers the comment in user_comment_addressed.
- If evidence is insufficient, prefer keep or delete and explain the evidence gap in both fields.
- If the rule depends on undefined external data, fields, or business judgments, delete it or flag it for manual review.
- Return the actionable result for human review.

Target event:
{event_name}

Stage2 knowledge_base:
{knowledge_base}

Stage2 document_content:
{document_content}

All Stage3 rules for this event:
{all_stage3_rules}

Original Stage3 flow rule under review:
{original_flow_rule_draft}

User comment:
{user_comment}
"""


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


def load_stage3_rows(
    file_path: str = STAGE3_FILE,
    sheet_name: str = STAGE3_SHEET_NAME,
) -> tuple[list[str], list[dict[str, Any]]]:
    wb = load_workbook(file_path, data_only=True)

    if sheet_name not in wb.sheetnames:
        wb.close()
        raise ValueError(f"Sheet not found: {sheet_name}")

    ws = wb[sheet_name]
    headers = [str(cell.value or "").strip() for cell in ws[1]]
    rows: list[dict[str, Any]] = []

    for row in ws.iter_rows(min_row=2, values_only=True):
        row_data = {
            headers[index]: row[index] if index < len(row) else ""
            for index in range(len(headers))
        }
        if str(row_data.get("event_name") or "").strip():
            rows.append(row_data)

    wb.close()
    return headers, rows


def _get_first_non_empty_value(row: dict[str, Any], keys: list[str]) -> str:
    for key in keys:
        value = str(row.get(key) or "").strip()
        if value:
            return value
    return ""


def load_stage3_rules_for_event(event_name: str) -> list[dict[str, str]]:
    _, rows = load_stage3_rows()
    matched_rows: list[dict[str, str]] = []

    for row in rows:
        current_event_name = str(row.get("event_name") or "").strip()
        if current_event_name != event_name:
            continue

        flow_rule_draft = str(row.get("flow_rule_draft") or "").strip()
        if not flow_rule_draft:
            continue

        matched_rows.append(
            {
                "flow_rule_draft": flow_rule_draft,
                "explanation_or_evidence": str(
                    row.get("explanation_or_evidence") or ""
                ).strip(),
                "human_reviewed": str(row.get("human_reviewed") or "").strip(),
            }
        )

    return matched_rows


def load_stage3_review_targets(event_name: str) -> list[dict[str, str]]:
    headers, rows = load_stage3_rows()
    available_comment_columns = [
        column for column in STAGE4_REVIEW_COMMENT_COLUMNS if column in headers
    ]

    if not available_comment_columns:
        raise ValueError(
            "No review comment column found in Stage3 file. "
            f"Expected one of: {', '.join(STAGE4_REVIEW_COMMENT_COLUMNS)}"
        )

    targets: list[dict[str, str]] = []

    for row in rows:
        current_event_name = str(row.get("event_name") or "").strip()
        if current_event_name != event_name:
            continue

        original_rule = str(row.get("flow_rule_draft") or "").strip()
        user_comment = _get_first_non_empty_value(row, available_comment_columns)

        if not original_rule or not user_comment:
            continue

        targets.append(
            {
                "original_flow_rule_draft": original_rule,
                "user_comment": user_comment,
            }
        )

    return targets


def build_stage4_agent(
    event_name: str,
    knowledge_base: str,
    document_content: str,
    all_stage3_rules: str,
    original_flow_rule_draft: str,
    user_comment: str,
):
    return create_deep_agent(
        model=llm,
        tools=[
            search_cfx_pdf_dedup,
            think_tool,
        ],
        system_prompt=CFX_STAGE4_FLOW_RULE_REVIEW_INSTRUCTIONS.format(
            event_name=event_name,
            knowledge_base=knowledge_base or "None",
            document_content=document_content or "None",
            all_stage3_rules=all_stage3_rules or "None",
            original_flow_rule_draft=original_flow_rule_draft or "None",
            user_comment=user_comment or "None",
        ),
        response_format=CfxFlowRuleReviewOutput,
    )


def invoke_stage4_review_agent(
    event_name: str,
    knowledge_base: str,
    document_content: str,
    all_stage3_rules: str,
    original_flow_rule_draft: str,
    user_comment: str,
) -> CfxFlowRuleReviewOutput:
    reset_cfx_doc_dedup_cache()
    agent = build_stage4_agent(
        event_name=event_name,
        knowledge_base=knowledge_base,
        document_content=document_content,
        all_stage3_rules=all_stage3_rules,
        original_flow_rule_draft=original_flow_rule_draft,
        user_comment=user_comment,
    )

    result = agent.invoke(
        {
            "messages": [
                {
                    "role": "user",
                    "content": (
                        "Recheck the current rule in light of the review comment. "
                        "Read the Stage 2 document evidence and search for more if needed. "
                        "Return the updated rule review result."
                    ),
                }
            ]
        }
    )

    if isinstance(result, dict) and result.get("structured_response") is not None:
        structured = result["structured_response"]

        if isinstance(structured, CfxFlowRuleReviewOutput):
            return structured

        return CfxFlowRuleReviewOutput.model_validate(structured)

    raise ValueError(
        f"event={event_name}, Stage4 invoke succeeded but structured_response missing, result={result}"
    )


def review_flow_rules(
    event_name: str,
) -> list[CfxFlowRuleReviewRecord]:
    knowledge_base = build_research_report_from_excel(
        event_name=event_name,
        stage="Stage2",
    )
    document_content = load_stage2_document_content(event_name)
    stage3_rules = load_stage3_rules_for_event(event_name)
    review_targets = load_stage3_review_targets(event_name)

    if not review_targets:
        return []

    all_stage3_rules_text = json.dumps(stage3_rules, ensure_ascii=False, indent=2)

    results: list[CfxFlowRuleReviewRecord] = []

    for target in review_targets:
        original_flow_rule_draft = str(
            target.get("original_flow_rule_draft") or ""
        ).strip()
        user_comment = str(target.get("user_comment") or "").strip()

        if not original_flow_rule_draft or not user_comment:
            continue

        logger.debug(
            "Stage4 review event={}, original_rule={}, user_comment={}",
            event_name,
            original_flow_rule_draft,
            user_comment,
        )

        review_output = invoke_stage4_review_agent(
            event_name=event_name,
            knowledge_base=knowledge_base,
            document_content=document_content,
            all_stage3_rules=all_stage3_rules_text,
            original_flow_rule_draft=original_flow_rule_draft,
            user_comment=user_comment,
        )

        for item in review_output.flow_rules:
            disposition = str(item.review_disposition or "").strip().lower()
            updated_rule = str(item.updated_flow_rule_draft or "").strip()

            if disposition not in {"keep", "update", "delete", "add"}:
                continue

            if disposition != "delete" and not updated_rule:
                continue

            results.append(
                CfxFlowRuleReviewRecord(
                    event_name=event_name,
                    original_flow_rule_draft=original_flow_rule_draft,
                    user_comment=user_comment,
                    review_disposition=disposition,
                    updated_flow_rule_draft=updated_rule,
                    confidence_score=item.confidence_score,
                    explanation_or_evidence=str(
                        item.explanation_or_evidence or ""
                    ).strip(),
                    user_comment_addressed=str(
                        item.user_comment_addressed or ""
                    ).strip(),
                )
            )

    return results
