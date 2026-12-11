from __future__ import annotations

import os

from loguru import logger
from openpyxl import Workbook, load_workbook

from cfx_examiner.cfx_deep_research.stage1 import (
    CfxEventResearchOutput,
    cfx_stage1_event_research_agent,
)
from cfx_examiner.cfx_deep_research.tools import reset_cfx_doc_dedup_cache
from cfx_examiner.utils.constant import RESEARCH_EXCEL_HEADERS, STAGE1_SHEET_NAME
from cfx_examiner.utils.paths import EXCEL_DATA_DIR

DEFAULT_DEMO_EVENTS = [
    "StationStateChanged",
]

OUTPUT_FILE = str(EXCEL_DATA_DIR / "cfx_stage1_event_research_demo.xlsx")
SHEET_NAME = STAGE1_SHEET_NAME


def get_demo_events() -> list[str]:
    raw = os.getenv("STAGE1_DEMO_EVENTS", "").strip()
    if not raw:
        return DEFAULT_DEMO_EVENTS[:]
    return [part.strip() for part in raw.split(",") if part.strip()]


def run_event_research(event_name: str) -> CfxEventResearchOutput:
    reset_cfx_doc_dedup_cache()

    result = cfx_stage1_event_research_agent.invoke(
        {
            "messages": [
                {
                    "role": "user",
                    "content": f"""
Research the CFX documentation for {event_name}.

Prioritize:
1. Event definition (event_summary)
2. Key fields (important_fields)
3. Directly relevant events (related_events)
4. Relationships between events (flow_relations)
5. Source evidence (document_content)
6. Open questions (open_questions)

Keep this stage descriptive and leave rule drafting to the next stage.
""",
                }
            ]
        }
    )

    if isinstance(result, dict) and result.get("structured_response") is not None:
        structured = result["structured_response"]

        if isinstance(structured, CfxEventResearchOutput):
            return structured

        return CfxEventResearchOutput.model_validate(structured)

    raise ValueError(
        f"event={event_name}, invoke succeeded but structured_response missing, result={result}"
    )


def init_excel(file_path: str) -> None:
    if os.path.exists(file_path):
        return

    wb = Workbook()
    ws = wb.active
    ws.title = SHEET_NAME
    ws.append(RESEARCH_EXCEL_HEADERS)
    wb.save(file_path)
    wb.close()


def normalize_list(value) -> str:
    if not value:
        return ""
    return "\n".join(str(item) for item in value)


def normalize_bullets(value) -> str:
    if not value:
        return ""
    return "\n\n".join(str(item) for item in value)


def build_row(event_name: str, result: CfxEventResearchOutput) -> dict:
    return {
        "event_name": event_name,
        "event_summary": result.event_summary or "",
        "related_events": normalize_list(result.related_events),
        "important_fields": normalize_list(result.important_fields),
        "flow_relations": normalize_bullets(result.flow_relations),
        "document_content": normalize_bullets(result.document_content),
        "open_questions": normalize_bullets(result.open_questions),
    }


def append_row_and_save(file_path: str, row: dict) -> None:
    if not os.path.exists(file_path):
        init_excel(file_path)

    wb = load_workbook(file_path)

    if SHEET_NAME in wb.sheetnames:
        ws = wb[SHEET_NAME]
    else:
        ws = wb.active
        ws.title = SHEET_NAME
    for index, header in enumerate(RESEARCH_EXCEL_HEADERS, start=1):
        ws.cell(row=1, column=index, value=header)

    ws.append(
        [
            row.get("event_name", ""),
            row.get("event_summary", ""),
            row.get("related_events", ""),
            row.get("important_fields", ""),
            row.get("flow_relations", ""),
            row.get("document_content", ""),
            row.get("open_questions", ""),
        ]
    )

    wb.save(file_path)
    wb.close()


def build_error_row(event_name: str, error: Exception) -> dict:
    return {
        "event_name": event_name,
        "event_summary": "",
        "related_events": "",
        "important_fields": "",
        "flow_relations": f"ERROR: {str(error)}",
        "document_content": "",
        "open_questions": "",
    }


def main() -> None:
    event_list = get_demo_events()
    init_excel(OUTPUT_FILE)

    print("=" * 50)
    print("Stage1 Demo Run")
    print("Events:")
    for event_name in event_list:
        print(f"- {event_name}")
    print(f"Output file:\n{OUTPUT_FILE}")

    for event_name in event_list:
        logger.info("Stage1 demo research on event: {}", event_name)

        try:
            result = run_event_research(event_name)
            row = build_row(event_name, result)
            append_row_and_save(OUTPUT_FILE, row)
            print(f"done and saved: {event_name}")

        except Exception as e:
            row = build_error_row(event_name, e)
            append_row_and_save(OUTPUT_FILE, row)
            print(f"failed but saved: {event_name} -> {e}")

    print(f"all finished: {OUTPUT_FILE}")


if __name__ == "__main__":
    main()
