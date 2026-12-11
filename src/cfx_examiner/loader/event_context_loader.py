from langchain_core.tools import tool
from cfx_examiner.utils.paths import load_event_sample_text
from cfx_examiner.utils.constant import HUMAN_REVIEWED_RULES, HUMAN_REVIEWED_RULES_SHEET


@tool
def read_sample(event_name: str) -> str:
    """Read the sample payload for a CFX event."""
    print("\n" + "=" * 50, flush=True)
    print("CFX Agent Action", flush=True)
    print(f"Reading sample for event:\n{event_name}", flush=True)
    try:
        sample_text = load_event_sample_text(event_name)
        if not sample_text:
            print("Sample result: not found, continue with documentation research", flush=True)
            return (
                f"SAMPLE_NOT_FOUND: No sample found for event {event_name}.\n"
                "Continue the research using CFX documentation only.\n"
            )
        print("Sample result: sample loaded successfully", flush=True)
        return sample_text
    except Exception as exc:
        print("Sample result: failed to load sample, continue with documentation research", flush=True)
        return (
            f"SAMPLE_NOT_FOUND: Failed to read sample for event {event_name}.\n"
            "Continue the research using CFX documentation only.\n"
            f"Error: {type(exc).__name__}: {exc}\n"
        )


from openpyxl import Workbook, load_workbook


def load_all_human_reviewed_rules(
    file_path: str = HUMAN_REVIEWED_RULES,
    sheet_name: str = HUMAN_REVIEWED_RULES_SHEET,
) -> dict[str, list[str]]:
    wb = load_workbook(file_path, data_only=True)

    if sheet_name not in wb.sheetnames:
        wb.close()
        raise ValueError(f"Sheet not found: {sheet_name}")

    ws = wb[sheet_name]

    current_event_name = ""
    rules_by_event: dict[str, list[str]] = {}

    for row in ws.iter_rows(values_only=True):
        event_cell = str(row[0] or "").strip() if len(row) > 0 else ""
        rule_cell = str(row[1] or "").strip() if len(row) > 1 else ""

        if event_cell:
            current_event_name = event_cell
            rules_by_event.setdefault(current_event_name, [])

        if current_event_name and rule_cell:
            rules_by_event.setdefault(current_event_name, []).append(rule_cell)

    wb.close()

    return rules_by_event
