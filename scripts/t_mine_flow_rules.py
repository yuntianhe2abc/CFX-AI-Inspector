from pathlib import Path

import pandas as pd

from cfx_examiner.cfx_deep_research.stage1 import cfx_research_agent
from cfx_examiner.utils.paths import EXCEL_PATH


OUTPUT_XLSX = str(EXCEL_PATH)
OUTPUT_SHEET = "rules-context"
EVIDENCE_SHEET = "cfx_flow_evidence"


def load_assistance_context_from_excel(
    excel_path: str | Path,
    event_name: str,
    sheet_name: str = EVIDENCE_SHEET,
) -> str:
    excel_file = Path(excel_path)

    if not excel_file.exists():
        return ""

    df = pd.read_excel(excel_file, sheet_name=sheet_name)

    required_columns = {"related_events", "assistance_context"}
    missing_columns = required_columns - set(df.columns)

    if missing_columns:
        raise ValueError(f"Missing columns in {sheet_name}: {missing_columns}")

    matched_rows = df[
        df["related_events"].astype(str).str.strip() == event_name.strip()
    ]

    if matched_rows.empty:
        return ""

    contexts = []

    for _, row in matched_rows.iterrows():
        context = row.get("assistance_context")

        if pd.isna(context):
            continue

        context = str(context).strip()

        if context:
            contexts.append(context)

    return "\n\n".join(contexts)


def build_rule_mining_user_prompt(
    event_name: str,
    assistance_context: str = "",
) -> str:
    prompt = f"""
Extract flow and logic rules for the following CFX event:

event_name: {event_name}
""".strip()

    if assistance_context:
        prompt += f"""

Background for planning searches:
{assistance_context}

Requirements:
- Verify rules with the official documents using search_cfx_pdf.
- Use background information to guide searches.
- Return only rules that can be applied to flow validation.
""".strip()

    return prompt


def extract_final_text(result) -> str:
    if isinstance(result, dict):
        structured = result.get("structured_response")

        if structured is not None:
            if isinstance(structured, str):
                return structured.strip()
            return str(structured).strip()

        messages = result.get("messages", [])

        for msg in reversed(messages):
            content = getattr(msg, "content", None)

            if isinstance(content, str) and content.strip():
                return content.strip()

    return ""


def run_one_event(event_name: str) -> dict:
    try:
        assistance_context = load_assistance_context_from_excel(
            excel_path=OUTPUT_XLSX,
            event_name=event_name,
            sheet_name=EVIDENCE_SHEET,
        )

        prompt = build_rule_mining_user_prompt(
            event_name=event_name,
            assistance_context=assistance_context,
        )

        result = cfx_research_agent.invoke(
            {"messages": [{"role": "user", "content": prompt}]}
        )

        final_text = extract_final_text(result)

        if not final_text:
            final_text = f"[EMPTY_RESULT] {event_name}"

        return {
            "event_name": event_name,
            "assistance_context": assistance_context,
            "draft_flow_rule": final_text,
        }

    except Exception as e:
        return {
            "event_name": event_name,
            "assistance_context": "",
            "draft_flow_rule": f"[ERROR] {type(e).__name__}: {e}",
        }


def save_to_excel(
    rows: list[dict],
    output_path: str | Path = OUTPUT_XLSX,
    sheet_name: str = OUTPUT_SHEET,
):
    df = pd.DataFrame(
        rows,
        columns=[
            "event_name",
            "draft_flow_rule",
        ],
    )

    output_file = Path(output_path)

    if output_file.exists():
        with pd.ExcelWriter(
            output_file,
            engine="openpyxl",
            mode="a",
            if_sheet_exists="replace",
        ) as writer:
            df.to_excel(writer, sheet_name=sheet_name, index=False)
    else:
        with pd.ExcelWriter(
            output_file,
            engine="openpyxl",
            mode="w",
        ) as writer:
            df.to_excel(writer, sheet_name=sheet_name, index=False)


def main():
    event_list = [
        "WorkStarted",
        "AreYouThereRequest",
        "AreYouThereResponse",
        "EndpointConnected",
        "EndpointShuttingDown",
        "GetEndpointInformationRequest",
        "GetEndpointInformationResponse",
        "WhoIsThereRequest",
        "Heartbeat",
        "WorkStageStarted",
        "WorkStagePaused",
        "WorkCompleted",
        "UnitsDeparted",
        "FaultOccurred",
        "FaultCleared",
        "StationOffline",
        "StationOnline",
        "StationStateChanged",
    ]

    rows = []

    for event_name in event_list:
        row = run_one_event(event_name)
        rows.append(row)
        print(f"done: {event_name}")

    save_to_excel(rows)

    print(f"saved to {OUTPUT_XLSX} / sheet={OUTPUT_SHEET}")


if __name__ == "__main__":
    main()
