import asyncio
import os

from dotenv import load_dotenv
from loguru import logger
from openai import OpenAI
from langchain_openai import ChatOpenAI

load_dotenv()

GENERAL_MODEL = os.getenv("CFX_LLM_MODEL", "gpt-4.1-mini")

# Allow local validation to import this module without an LLM credential.
LLM_CONFIGURED = bool(os.getenv("OPENAI_API_KEY"))
_api_key = os.getenv("OPENAI_API_KEY") or "unconfigured"
_base_url = os.getenv("OPENAI_BASE_URL") or None

client = OpenAI(api_key=_api_key, base_url=_base_url, timeout=80)
llm = ChatOpenAI(
    model=GENERAL_MODEL, api_key=_api_key, base_url=_base_url, timeout=120,
)
llm_stream = ChatOpenAI(
    model=GENERAL_MODEL, api_key=_api_key, base_url=_base_url, timeout=30, streaming=True,
)


class LLMUnavailable(Exception):
    pass


async def safe_invoke(messages, *, retries=2, base_sleep=0.4):
    last = None
    for i in range(retries + 1):
        try:
            return await llm.ainvoke(messages)
        except Exception as e:
            last = e
            logger.error(f"[LLM] call failed ({i}/{retries}): {e}")
            if i < retries:
                await asyncio.sleep(base_sleep * (2**i))
    raise LLMUnavailable(str(last))


def chat_with_tools(messages, system_prompt, tools=None):
    # print(">>> LLM request sent (with tools context)")

    system_rules = {
        "role": "system",
        "content": system_prompt,
    }

    full_messages = [system_rules] + messages

    resp = client.chat.completions.create(
        model=GENERAL_MODEL,
        messages=full_messages,
        tools=tools,
        tool_choice="auto" if tools else None,
    )

    # print(">>> LLM response received")
    return resp.choices[0].message
