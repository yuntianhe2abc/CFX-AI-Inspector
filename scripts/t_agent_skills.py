from __future__ import annotations

import asyncio

from cfx_examiner.utils.skillkit import create_agent_with_project_skills
from cfx_examiner.utils.llm_util import GENERAL_MODEL


async def main() -> None:
    agent = await create_agent_with_project_skills(
        model=GENERAL_MODEL,
        project_skill_dir="skills",
        system_prompt="""
You manage CFX rules.
Organize, merge, check, and revise rules based on the user's request.
Respond in English.
""",
    )

    event_name = "StationStateChanged"

    user_request = f"""
The current CFX topic is {event_name}.

Add the following rule:
When StationStateChanged.NewState is between 5000 and 6000,
a FaultOccurred event must precede StationStateChanged,
and RelatedFault.FaultOccurrenceId must match that FaultOccurred event's FaultOccurrenceId.

Revise the full rule set and check for duplicates, overlaps, conflicts, and gaps.
"""

    result = agent.invoke(
        {
            "messages": [
                {
                    "role": "user",
                    "content": user_request,
                }
            ]
        }
    )

    print(result["messages"][-1].content)


if __name__ == "__main__":
    asyncio.run(main())
