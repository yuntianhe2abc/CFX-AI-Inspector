from __future__ import annotations

from deepagents import create_deep_agent

from cfx_examiner.cfx_deep_research.research_agent.prompts import (
    CFX_STAGE1_EVENT_RESEARCH_INSTRUCTIONS,
)
from cfx_examiner.cfx_deep_research.tools import think_tool
from cfx_examiner.loader.event_context_loader import read_sample
from cfx_examiner.utils.llm_util import llm
from cfx_examiner.utils.types import CfxEventResearchOutput
from cfx_examiner.cfx_deep_research.tools import search_cfx_pdf_dedup

cfx_stage1_event_research_agent = create_deep_agent(
    model=llm,
    tools=[
        read_sample,
        search_cfx_pdf_dedup,
        think_tool,
    ],
    system_prompt=CFX_STAGE1_EVENT_RESEARCH_INSTRUCTIONS,
    response_format=CfxEventResearchOutput,
)
