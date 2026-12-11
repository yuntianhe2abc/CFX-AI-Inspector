from __future__ import annotations
from typing import Iterable
from loguru import logger
from cfx_examiner.cfx_deep_research.tools import build_research_report_from_excel
from cfx_examiner.utils.paths import EVENT_DATA_DIR
from cfx_examiner.utils.constant import EVENT_LIST

EVENTS_DIR = EVENT_DATA_DIR


def iter_events(events: Iterable[str] | None = None) -> list[str]:
    if events is not None:
        return [str(e).strip() for e in events if str(e).strip()]

    return [str(e).strip() for e in EVENT_LIST if str(e).strip()]


def export_stage2_kb(events: Iterable[str] | None = None) -> None:
    event_names = iter_events(events)
    EVENTS_DIR.mkdir(parents=True, exist_ok=True)

    for event_name in event_names:
        event_dir = EVENTS_DIR / event_name
        event_dir.mkdir(parents=True, exist_ok=True)
        out_file = event_dir / "kb.md"

        if out_file.exists():
            logger.info(f"Skip existing KB: {out_file}")
            continue

        logger.info(f"Export Stage2 knowledge base: {event_name}")
        kb_text = build_research_report_from_excel(
            event_name=event_name,
            stage="Stage2",
        )
        out_file.write_text(kb_text, encoding="utf-8")
        logger.info(f"Saved: {out_file}")

    logger.info(f"All done. Output dir: {EVENTS_DIR.resolve()}")


if __name__ == "__main__":
    export_stage2_kb()
