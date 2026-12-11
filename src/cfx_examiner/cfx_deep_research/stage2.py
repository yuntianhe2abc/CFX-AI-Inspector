from __future__ import annotations

import json

from deepagents import create_deep_agent
from loguru import logger
from cfx_examiner.cfx_deep_research.research_agent.prompts import (
    FIELD_DEFINITION,
    CFX_STAGE2_CROSS_EVENT_RESEARCH_INSTRUCTIONS,
)
from cfx_examiner.cfx_deep_research.tools import (
    build_research_report_from_excel,
    think_tool,
)
from cfx_examiner.cfx_deep_research.tools import search_cfx_pdf_dedup
from cfx_examiner.utils.llm_util import llm

from cfx_examiner.utils.types import CfxEventResearchOutput


def build_stage2_prompt(event_name: str) -> str:
    # logger.info("Building prior research context for event={}", event_name)
    stage1_context = build_research_report_from_excel(event_name, stage="Stage1")
    stage1_context_len = len(stage1_context)
    logger.info(
        "Prior research context ready for event={} chars={}",
        event_name,
        stage1_context_len,
    )

    prompt = CFX_STAGE2_CROSS_EVENT_RESEARCH_INSTRUCTIONS.format(
        field_definition=FIELD_DEFINITION,
        stage1_context=json.dumps(stage1_context, ensure_ascii=False, indent=2),
    )
    logger.info(
        "Research prompt built for event={} chars={}",
        event_name,
        len(prompt),
    )
    # logger.debug("Research prompt preview for event={}: {}", event_name, prompt[:1200])
    return prompt


def build_stage2_agent(event_name: str):
    logger.info("Creating research agent for event={}", event_name)
    return create_deep_agent(
        model=llm,
        tools=[
            search_cfx_pdf_dedup,
            think_tool,
        ],
        system_prompt=build_stage2_prompt(event_name),
        response_format=CfxEventResearchOutput,
    )


def invoke_stage2_agent(
    event_name: str,
) -> CfxEventResearchOutput:
    logger.info("Research invoke start event={}", event_name)
    agent = build_stage2_agent(event_name)

    request_payload = {
        "messages": [
            {
                "role": "user",
                "content": f"Begin cross-event research for {event_name}.",
            }
        ]
    }
    logger.info(
        "Research agent invoke payload ready event={} message_chars={}",
        event_name,
        len(request_payload["messages"][0]["content"]),
    )
    try:
        result = agent.invoke(request_payload)
    except Exception as exc:
        logger.exception(
            "Research agent invoke failed event={} error_type={} error={}",
            event_name,
            type(exc).__name__,
            exc,
        )
        raise
    logger.info("Research agent invoke finished event={}", event_name)

    if isinstance(result, dict) and result.get("structured_response") is not None:
        structured = result["structured_response"]
        logger.info(
            "Structured response received event={} structured_type={}",
            event_name,
            type(structured).__name__,
        )

        if isinstance(structured, CfxEventResearchOutput):
            return structured

        return CfxEventResearchOutput.model_validate(structured)

    logger.error(
        "Structured response missing event={} result_type={} result_preview={}",
        event_name,
        type(result).__name__,
        str(result)[:1200],
    )
    raise ValueError(
        f"event={event_name}, invoke succeeded but structured_response missing, result={result}"
    )
