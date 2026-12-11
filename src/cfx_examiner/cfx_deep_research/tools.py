import json
import re
from pathlib import Path

from langchain_core.tools import tool
from loguru import logger
from cfx_examiner.check_rag.check_retrieve import retrieve_cfx_docs
from typing import Any
from cfx_examiner.utils.excel_utils import load_stage1_rows, load_stage2_rows
from cfx_examiner.utils.llm_util import llm
from cfx_examiner.utils.paths import RESEARCH_CACHE_DIR


@tool
def search_cfx_pdf(query: str, fetch_k: int = 8):
    """Retrieve CFX documentation chunks for a query."""
    docs = retrieve_cfx_docs(query, fetchK=fetch_k)
    return docs


SEEN_CFX_DOC_CHUNK_IDS: set[str] = set()


def reset_cfx_doc_dedup_cache() -> None:
    SEEN_CFX_DOC_CHUNK_IDS.clear()


@tool
def search_cfx_pdf_dedup(query: str, fetch_k: int = 12) -> list[dict[str, Any]]:
    """Retrieve CFX documentation chunks and skip chunks already returned in the current research run"""
    query_preview = " ".join(str(query).split())
    docs = retrieve_cfx_docs(query, fetchK=fetch_k)
    # logger.info("[CFX PDF SEARCH IDS] {}", [doc.get("id") for doc in docs])

    new_docs: list[dict[str, Any]] = []
    duplicated_count = 0
    missing_id_count = 0

    for doc in docs:
        doc_id = str(doc.get("id", "")).strip()

        if not doc_id:
            missing_id_count += 1
            new_docs.append(doc)
            continue

        if doc_id in SEEN_CFX_DOC_CHUNK_IDS:
            duplicated_count += 1
            continue

        SEEN_CFX_DOC_CHUNK_IDS.add(doc_id)
        new_docs.append(doc)

    # logger.info(
    #     "[CFX PDF SEARCH] query='{}', fetched={}, new={}, duplicated={}, missing_id={}, seen_total={}",
    #     query,
    #     len(docs),
    #     len(new_docs),
    #     duplicated_count,
    #     missing_id_count,
    #     len(SEEN_CFX_DOC_CHUNK_IDS),
    # )

    print(
        "CHECK summary | query={} | fetched={} new={} duplicated={} total_seen={}".format(
            query_preview,
            len(docs),
            len(new_docs),
            duplicated_count,
            len(SEEN_CFX_DOC_CHUNK_IDS),
        ),
        flush=True,
    )

    if not new_docs:
        print("CHECK summary | no new chunks kept", flush=True)
        return [
            {
                "id": "__NO_NEW_CHUNKS__",
                "score": 0,
                "source": "",
                "content": (
                    "No new chunks found in this research run. "
                    "Try a more specific query with related event names, field names, lifecycle terms, "
                    "or business value terms."
                ),
            }
        ]

    return new_docs


@tool
def think_tool(reflection: str) -> str:
    """Tool for structured reflection during CFX event rule-context research.

    Use this tool after each retrieval step to assess research progress and decide next actions.

    Reflection should focus on:
    1. What event-specific evidence was found
    2. Whether definition / structure / related events / lifecycle hints were found
    3. What important dimensions are still missing
    4. Whether another retrieval round is needed
    5. Whether rule skeleton drafting can begin

    Args:
        reflection: Structured reflection on findings, gaps, and next-step decision

    Returns:
        Confirmation that reflection was recorded
    """
    print("\n" + "=" * 50, flush=True)
    print("CFX Check Action", flush=True)
    print("Reviewing retrieved evidence and planning the next step", flush=True)
    preview = " ".join(str(reflection).split())
    print(f"Agent thinking:\n{preview}", flush=True)
    return f"Reflection recorded: {reflection}"


from cfx_examiner.utils.excel_utils import (
    load_stage1_rows,
    row_to_stage_research,
)


def _sanitize_cache_key(value: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", value.strip())
    return cleaned or "unknown"


def get_research_report_cache_path(event_name: str, stage: str) -> Path:
    cache_dir = RESEARCH_CACHE_DIR / _sanitize_cache_key(stage)
    return cache_dir / f"{_sanitize_cache_key(event_name)}.txt"


def load_cached_research_report(event_name: str, stage: str) -> str | None:
    cache_path = get_research_report_cache_path(event_name, stage)
    if not cache_path.exists():
        return None
    return cache_path.read_text(encoding="utf-8")


def save_cached_research_report(event_name: str, stage: str, content: str) -> Path:
    cache_path = get_research_report_cache_path(event_name, stage)
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    cache_path.write_text(content, encoding="utf-8")
    return cache_path


def build_research_report_from_excel(
    event_name: str,
    stage: str = "Stage1",
    *,
    use_cache: bool = True,
    refresh_cache: bool = False,
) -> str:
    if use_cache and not refresh_cache:
        cached = load_cached_research_report(event_name, stage)
        if cached is not None:
            logger.info(
                "Loaded cached research report stage={} event={} chars={}",
                stage,
                event_name,
                len(cached),
            )
            return cached

    if stage == "Stage1":
        rows_by_event = load_stage1_rows()
    elif stage == "Stage2":
        rows_by_event = load_stage2_rows()
    else:
        raise ValueError(f"Unsupported stage: {stage}")

    current_row = rows_by_event.get(event_name)

    if not current_row:
        raise ValueError(f"f{stage} result not found for event: {event_name}")

    current_event_result = row_to_stage_research(current_row)
    related_events = current_event_result.get("related_events", [])

    related_events_result: list[dict[str, Any]] = []
    missing_related_events: list[str] = []

    for related_event in related_events:
        related_row = rows_by_event.get(related_event)

        if not related_row:
            missing_related_events.append(related_event)
            continue

        related_events_result.append(row_to_stage_research(related_row))

    prompt = f"""
You consolidate CFX event research.

Read the interim findings for the target and related events.
Explain how they relate in one research report.

Preserve facts and uncertainty from the source findings.

Target event:
{event_name}

Target research findings:
{json.dumps(current_event_result, ensure_ascii=False, indent=2)}

Related-event research findings:
{json.dumps(related_events_result, ensure_ascii=False, indent=2)}

Missing related-event findings:
{json.dumps(missing_related_events, ensure_ascii=False, indent=2)}

Return an English report in prose.

Requirements:
- Retain relevant findings from the research stages.
- Merge duplicates.
- Preserve the source meaning and confidence.
- Label unresolved claims as uncertain.
- Use English.
""".strip()

    logger.info(
        "Generating research report via llm stage={} event={} related_events={} missing_related_events={}",
        stage,
        event_name,
        len(related_events_result),
        len(missing_related_events),
    )
    result = llm.invoke(prompt)
    content = getattr(result, "content", None)

    report_text = str(content) if content is not None else str(result)

    if use_cache:
        cache_path = save_cached_research_report(event_name, stage, report_text)
        logger.info(
            "Saved research report cache stage={} event={} path={}",
            stage,
            event_name,
            cache_path,
        )

    return report_text
