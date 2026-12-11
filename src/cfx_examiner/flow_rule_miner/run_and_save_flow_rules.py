from __future__ import annotations

from typing import Any

from loguru import logger

from cfx_examiner.flow_rule_miner.flow_rule_miner_agent import (
    CfxFlowRuleDraftRecord,
    extract_flow_rules,
)
from cfx_examiner.utils.excel_utils import (
    append_row_and_save,
    init_excel,
    load_excel_rows_by_event,
)
from cfx_examiner.utils.constant import (
    FLOW_RULE_HEADERS,
    EVENT_LIST,
    STAGE3_FILE,
    STAGE3_SHEET_NAME,
)


def build_flow_rule_row(record: CfxFlowRuleDraftRecord) -> dict[str, Any]:
    return {
        "event_name": record.event_name,
        "flow_rule_draft": record.flow_rule_draft,
        "confidence_score": record.confidence_score,
        "explanation_or_evidence": record.explanation_or_evidence,
        "human_reviewed": str(record.human_reviewed),
    }


def build_flow_rule_error_row(
    event_name: str,
    error: Exception,
) -> dict[str, Any]:
    return {
        "event_name": event_name,
        "flow_rule_draft": "",
        "confidence_score": 0.0,
        "explanation_or_evidence": f"ERROR: {str(error)}",
        "human_reviewed": "False",
    }


def run_stage3_and_save(
    output_file: str = STAGE3_FILE,
    output_sheet_name: str = STAGE3_SHEET_NAME,
) -> None:
    init_excel(
        file_path=output_file,
        sheet_name=output_sheet_name,
        headers=FLOW_RULE_HEADERS,
    )

    saved_rows = load_excel_rows_by_event(
        file_path=output_file,
        sheet_name=output_sheet_name,
    )

    for event_name in EVENT_LIST:
        current_event_name = str(event_name or "").strip()

        if not current_event_name:
            continue

        if current_event_name in saved_rows:
            logger.info(f"Skip {current_event_name}: Stage3 result already exists.")
            continue

        try:
            logger.info(f"Start Stage3 flow rule extraction: {current_event_name}")

            records = extract_flow_rules(
                event_name=current_event_name,
            )

            if not records:
                logger.info(f"No Stage3 flow rules generated: {current_event_name}")

                row = {
                    "event_name": current_event_name,
                    "flow_rule_draft": "",
                    "confidence_score": 0.0,
                    "explanation_or_evidence": "No new flow rule draft generated.",
                    "human_reviewed": "False",
                }

                append_row_and_save(
                    file_path=output_file,
                    sheet_name=output_sheet_name,
                    headers=FLOW_RULE_HEADERS,
                    row=row,
                )

                saved_rows[current_event_name] = row
                continue

            for record in records:
                row = build_flow_rule_row(record)

                append_row_and_save(
                    file_path=output_file,
                    sheet_name=output_sheet_name,
                    headers=FLOW_RULE_HEADERS,
                    row=row,
                )

            saved_rows[current_event_name] = build_flow_rule_row(records[0])

            logger.info(f"Stage3 flow rule extraction completed: {current_event_name}")

        except Exception as error:
            logger.exception(
                f"Stage3 flow rule extraction failed: {current_event_name}"
            )

            row = build_flow_rule_error_row(
                event_name=current_event_name,
                error=error,
            )

            append_row_and_save(
                file_path=output_file,
                sheet_name=output_sheet_name,
                headers=FLOW_RULE_HEADERS,
                row=row,
            )

            saved_rows[current_event_name] = row


if __name__ == "__main__":
    run_stage3_and_save()
