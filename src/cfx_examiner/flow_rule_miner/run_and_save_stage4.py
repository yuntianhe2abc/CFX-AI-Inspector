from __future__ import annotations

from typing import Any

from loguru import logger

from cfx_examiner.flow_rule_miner.stage4 import (
    CfxFlowRuleReviewRecord,
    load_stage3_review_targets,
    review_flow_rules,
)
from cfx_examiner.utils.constant import (
    EVENT_LIST,
    FLOW_RULE_STAGE4_HEADERS,
    STAGE4_FILE,
    STAGE4_SHEET_NAME,
)
from cfx_examiner.utils.excel_utils import append_row_and_save, init_excel


def build_stage4_row(record: CfxFlowRuleReviewRecord) -> dict[str, Any]:
    return {
        "event_name": record.event_name,
        "original_flow_rule_draft": record.original_flow_rule_draft,
        "user_comment": record.user_comment,
        "review_disposition": record.review_disposition,
        "updated_flow_rule_draft": record.updated_flow_rule_draft,
        "confidence_score": record.confidence_score,
        "explanation_or_evidence": record.explanation_or_evidence,
        "user_comment_addressed": record.user_comment_addressed,
    }


def build_stage4_error_row(event_name: str, error: Exception) -> dict[str, Any]:
    return {
        "event_name": event_name,
        "original_flow_rule_draft": "",
        "user_comment": "",
        "review_disposition": "error",
        "updated_flow_rule_draft": "",
        "confidence_score": 0.0,
        "explanation_or_evidence": f"ERROR: {str(error)}",
        "user_comment_addressed": "",
    }


def run_stage4_and_save(
    output_file: str = STAGE4_FILE,
    output_sheet_name: str = STAGE4_SHEET_NAME,
) -> None:
    init_excel(
        file_path=output_file,
        sheet_name=output_sheet_name,
        headers=FLOW_RULE_STAGE4_HEADERS,
    )

    for event_name in EVENT_LIST:
        current_event_name = str(event_name or "").strip()

        if not current_event_name:
            continue

        try:
            targets = load_stage3_review_targets(current_event_name)

            if not targets:
                logger.info(
                    "Skip Stage4 for {}: no reviewed rules with user comments.",
                    current_event_name,
                )
                continue

            logger.info("Start Stage4 flow rule review: {}", current_event_name)
            records = review_flow_rules(current_event_name)

            if not records:
                logger.info(
                    "No Stage4 refinement output generated: {}",
                    current_event_name,
                )
                continue

            for record in records:
                append_row_and_save(
                    file_path=output_file,
                    sheet_name=output_sheet_name,
                    headers=FLOW_RULE_STAGE4_HEADERS,
                    row=build_stage4_row(record),
                )

            logger.info("Stage4 flow rule review completed: {}", current_event_name)

        except Exception as error:
            logger.exception("Stage4 flow rule review failed: {}", current_event_name)
            append_row_and_save(
                file_path=output_file,
                sheet_name=output_sheet_name,
                headers=FLOW_RULE_STAGE4_HEADERS,
                row=build_stage4_error_row(current_event_name, error),
            )


if __name__ == "__main__":
    run_stage4_and_save()
