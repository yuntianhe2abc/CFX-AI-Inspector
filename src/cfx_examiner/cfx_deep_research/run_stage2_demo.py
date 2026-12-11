from __future__ import annotations

import os

from loguru import logger

from cfx_examiner.cfx_deep_research.stage2 import invoke_stage2_agent
from cfx_examiner.cfx_deep_research.tools import reset_cfx_doc_dedup_cache
from cfx_examiner.utils.excel_utils import (
    append_row_and_save,
    build_research_error_row,
    build_research_row,
    init_excel,
    load_excel_rows_by_event,
)
from cfx_examiner.utils.constant import (
    RESEARCH_EXCEL_HEADERS,
    STAGE1_FILE,
    STAGE1_SHEET_NAME,
)
from cfx_examiner.utils.paths import EXCEL_DATA_DIR

DEFAULT_DEMO_EVENTS = [
    "WorkStagePaused",
]

OUTPUT_FILE = str(EXCEL_DATA_DIR / "cfx_stage2_event_research_demo.xlsx")
SHEET_NAME = "cfx_stage2_event_research_demo"


def get_demo_events() -> list[str]:
    raw = os.getenv("STAGE2_DEMO_EVENTS", "").strip()
    if not raw:
        return DEFAULT_DEMO_EVENTS[:]
    return [part.strip() for part in raw.split(",") if part.strip()]


def print_demo_intro(event_name: str, stage1_row: dict) -> None:
    related_events = str(stage1_row.get("related_events", "") or "").strip()
    document_content = str(stage1_row.get("document_content", "") or "").strip()

    print("\n" + "=" * 50, flush=True)
    print(f"Event:\n{event_name}", flush=True)
    print(
        f"Related events loaded: {len([x for x in related_events.splitlines() if x.strip()])}",
        flush=True,
    )
    print(
        f"Document evidence length: {len(document_content)} characters",
        flush=True,
    )


def main() -> None:
    event_list = get_demo_events()
    init_excel(
        file_path=OUTPUT_FILE,
        sheet_name=SHEET_NAME,
        headers=RESEARCH_EXCEL_HEADERS,
    )

    rows_by_event = load_excel_rows_by_event(
        file_path=STAGE1_FILE,
        sheet_name=STAGE1_SHEET_NAME,
    )

    print("=" * 50, flush=True)
    print("Events:", flush=True)
    for event_name in event_list:
        print(f"- {event_name}", flush=True)
    print(f"Input file:\n{STAGE1_FILE}", flush=True)
    print(f"Output file:\n{OUTPUT_FILE}", flush=True)

    for event_name in event_list:
        logger.info("Research on event: {}", event_name)

        try:
            stage1_row = rows_by_event.get(event_name) or rows_by_event.get(event_name)
            if not stage1_row:
                raise ValueError(f"Research result not found for event: {event_name}")

            print_demo_intro(event_name, stage1_row)

            reset_cfx_doc_dedup_cache()
            result = invoke_stage2_agent(event_name=event_name)

            row = build_research_row(
                event_name=event_name,
                result=result,
            )
            append_row_and_save(
                file_path=OUTPUT_FILE,
                sheet_name=SHEET_NAME,
                headers=RESEARCH_EXCEL_HEADERS,
                row=row,
            )
            print(f"done and saved: {event_name}", flush=True)

        except Exception as e:
            row = build_research_error_row(
                event_name=event_name,
                error=e,
            )
            append_row_and_save(
                file_path=OUTPUT_FILE,
                sheet_name=SHEET_NAME,
                headers=RESEARCH_EXCEL_HEADERS,
                row=row,
            )
            print(f"failed but saved: {event_name} -> {e}", flush=True)

    print(f"all finished: {OUTPUT_FILE}", flush=True)


if __name__ == "__main__":
    main()
