from __future__ import annotations

from loguru import logger

from cfx_examiner.utils.paths import EXCEL_DATA_DIR
from cfx_examiner.utils.excel_utils import (
    append_row_and_save,
    build_research_error_row,
    build_research_row,
    init_excel,
    load_excel_rows_by_event,
)
from cfx_examiner.cfx_deep_research.stage2 import invoke_stage2_agent
from cfx_examiner.cfx_deep_research.tools import reset_cfx_doc_dedup_cache
from cfx_examiner.utils.constant import (
    RESEARCH_EXCEL_HEADERS,
    STAGE1_FILE,
    STAGE1_SHEET_NAME,
    EVENT_LIST,
)

OUTPUT_FILE = str(EXCEL_DATA_DIR / "cfx_stage2_event_research.xlsx")
SHEET_NAME = "cfx_stage2_event_research"


def main() -> None:
    init_excel(
        file_path=OUTPUT_FILE,
        sheet_name=SHEET_NAME,
        headers=RESEARCH_EXCEL_HEADERS,
    )

    rows_by_event = load_excel_rows_by_event(
        file_path=STAGE1_FILE,
        sheet_name=STAGE1_SHEET_NAME,
    )

    for event_name in EVENT_LIST:
        # logger.info(f"Stage2 research on event: {event_name}")

        try:
            stage1_row = rows_by_event.get(event_name) or rows_by_event.get(event_name)

            if not stage1_row:
                raise ValueError(f"Stage1 result not found for event: {event_name}")
            # logger.info(
            #     "Stage2 stage1 row found for event={} related_events_chars={} document_content_chars={}",
            #     event_name,
            #     len(str(stage1_row.get("related_events", "") or "")),
            #     len(str(stage1_row.get("document_content", "") or "")),
            # )

            reset_cfx_doc_dedup_cache()
            # logger.info("Stage2 dedup cache reset for event={}", event_name)

            result = invoke_stage2_agent(
                event_name=event_name,
            )
            logger.info("Stage2 invoke success event={}", event_name)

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
            logger.info("Stage2 row saved event={} output_file={}", event_name, OUTPUT_FILE)

            print(f"done and saved: {event_name}")

        except Exception as e:
            logger.exception(
                "Stage2 failed on event={} error_type={} error={}",
                event_name,
                type(e).__name__,
                e,
            )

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

            print(f"failed but saved: {event_name} -> {e}")

    print(f"all finished: {OUTPUT_FILE}")


if __name__ == "__main__":
    main()
