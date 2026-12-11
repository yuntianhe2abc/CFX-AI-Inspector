import os

from cfx_examiner.utils.paths import EXCEL_PATH
from cfx_examiner.cfx_deep_research.stage1 import (
    cfx_research_agent,
    CfxRawFlowEvidenceOutput,
)
from openpyxl import Workbook, load_workbook
from loguru import logger

# EVENT_LIST = [
#     "WorkStarted" "AreYouThereRequest",
#     "AreYouThereResponse",
#     "EndpointConnected",
#     "EndpointShuttingDown",
#     "GetEndpointInformationRequest",
#     "GetEndpointInformationResponse",
#     "WhoIsThereRequest",
#     "Heartbeat",
#     "WorkStageStarted",
#     "WorkStagePaused",
#     "WorkCompleted",
#     "UnitsDeparted",
#     "FaultOccurred",
#     "FaultCleared",
#     "StationOffline",
#     "StationOnline",
#     "StationStateChanged",
# ]
EVENT_LIST = [
    # "WorkStageStarted",
    # "WorkStagePaused",
    # "WorkCompleted",
    # "UnitsDeparted",
    "StationStateChanged",
    # "WorkStageResumed",
    # "WorkStageCompleted"
]


OUTPUT_FILE = str(EXCEL_PATH)
SHEET_NAME = "cfx_flow_evidence"
HEADERS = [
    "event_name",
    "related_events",
    "important_fields",
    "relations",
    "document_content",
]


def run_event_research(event_name: str) -> CfxRawFlowEvidenceOutput:
    result = cfx_research_agent.invoke(
        {
            "messages": [
                {
                    "role": "user",
                    "content": f"Research the CFX documentation for workflow rules related to {event_name}.",
                }
            ]
        }
    )

    if isinstance(result, dict) and result.get("structured_response") is not None:
        structured = result["structured_response"]
        if isinstance(structured, CfxRawFlowEvidenceOutput):
            return structured
        return CfxRawFlowEvidenceOutput.model_validate(structured)

    raise ValueError(
        f"event={event_name}, invoke succeeded but structured_response missing, result={result}"
    )


def init_excel(file_path: str):
    if os.path.exists(file_path):
        return

    wb = Workbook()
    ws = wb.active
    ws.title = SHEET_NAME
    ws.append(HEADERS)
    wb.save(file_path)
    wb.close()


def normalize_list(value) -> str:
    if not value:
        return ""
    return "\n".join(str(item) for item in value)


def normalize_paragraph(value) -> str:
    if value is None:
        return ""
    return str(value)


def normalize_bullets(value) -> str:
    if not value:
        return ""
    return "\n\n".join(str(item) for item in value)


def build_row(event_name: str, result: CfxRawFlowEvidenceOutput) -> dict:
    return {
        "event_name": event_name,
        "related_events": normalize_list(result.related_events),
        "important_fields": normalize_list(result.important_fields),
        "relations": normalize_paragraph(result.relations),
        "document_content": normalize_bullets(result.document_content),
    }


def append_row_and_save(file_path: str, row: dict):
    if not os.path.exists(file_path):
        wb = Workbook()
        ws = wb.active
        ws.title = SHEET_NAME
        ws.append(HEADERS)
        wb.save(file_path)
        wb.close()

    wb = load_workbook(file_path)
    ws = wb.active
    ws.append(
        [
            row.get("event_name", ""),
            row.get("related_events", ""),
            row.get("important_fields", ""),
            row.get("relations", ""),
            row.get("document_content", ""),
        ]
    )
    wb.save(file_path)
    wb.close()


def save_results_to_excel(rows: list[dict], output_path: str):
    wb = Workbook()
    ws = wb.active
    ws.title = SHEET_NAME
    ws.append(HEADERS)

    for row in rows:
        ws.append(
            [
                row.get("event_name", ""),
                row.get("related_events", ""),
                row.get("important_fields", ""),
                row.get("relations", ""),
                row.get("document_content", ""),
            ]
        )

    wb.save(output_path)
    wb.close()


if __name__ == "__main__":
    init_excel(OUTPUT_FILE)

    for event_name in EVENT_LIST:
        logger.info(f"Deep research on event: {event_name}")
        try:
            result = run_event_research(event_name)
            row = build_row(event_name, result)
            append_row_and_save(OUTPUT_FILE, row)
            print(f"done and saved: {event_name}")
        except Exception as e:
            row = {
                "event_name": event_name,
                "related_events": "",
                "important_fields": "",
                "relations": f"ERROR: {str(e)}",
                "document_content": "",
            }
            append_row_and_save(OUTPUT_FILE, row)
            print(f"failed but saved: {event_name} -> {e}")

    print(f"all finished: {OUTPUT_FILE}")

# if __name__ == "__main__":
#     init_excel(OUTPUT_FILE)

#     for event_name in EVENT_LIST:
#         logger.info(f"[Deep research on event {event_name}")
#         result = cfx_research_agent.invoke(
#             {
#                 "messages": [
#                     {
#                         "role": "user",
#                         "content": f"Research CFX workflow rules and constraints for {event_name}.",
#                     }
#                 ]
#             }
#         )
#         logger.info(f"[Deep research result on event {result}")
