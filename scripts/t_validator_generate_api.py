from __future__ import annotations

import json
import requests

API_URL = "http://127.0.0.1:8000/validator/generate_script"
TIMEOUT_SECONDS = 180

# ===== constants (edit anytime) =====
EVENT_NAME = "StationStateChanged"
RULE_ID = "StationStateChanged_R3"

RULE_TEXT = """When an Error-level FaultOccurred event remains uncleared, StationStateChanged must report a NewState from 5000 through 6000. After FaultCleared clears all such faults, StationStateChanged must report a NewState outside that range.
"""


def print_block(title: str, content: str) -> None:
    print(f"\n===== {title} =====")
    print(content)
    print(f"===== END {title} =====")


def pretty_json_text(raw: str) -> str:
    try:
        return json.dumps(json.loads(raw), ensure_ascii=False, indent=2)
    except Exception:
        return raw


def main() -> None:
    session = requests.Session()
    session.trust_env = False

    payload = {
        "event_name": EVENT_NAME,
        "rule_id": RULE_ID,
        "rule_text": RULE_TEXT,
    }

    response = session.post(API_URL, json=payload, timeout=TIMEOUT_SECONDS)
    print("=== /validator/generate_script ===")
    print("status:", response.status_code)
    data = response.json()
    details = data.get("details", {}) if isinstance(data, dict) else {}
    summary = dict(data) if isinstance(data, dict) else {"raw": data}
    if isinstance(summary, dict):
        summary.pop("script_text", None)
        summary.pop("script", None)
        summary.pop("details", None)

    print_block(
        "API_RESPONSE_SUMMARY", json.dumps(summary, ensure_ascii=False, indent=2)
    )

    script_block = data.get("script", {}) if isinstance(data, dict) else {}
    script_lines = (
        script_block.get("lines", []) if isinstance(script_block, dict) else []
    )
    script_text = (
        (
            "\n".join(script_lines)
            if isinstance(script_lines, list) and script_lines
            else (
                script_block.get("content", "")
                if isinstance(script_block, dict)
                else ""
            )
        )
        or details.get("script_text")
        or data.get("script_text", "")
    )
    if script_text:
        print_block("API_RESPONSE_SCRIPT", script_text)

    test_pack_json = details.get("test_pack_json", "")
    if test_pack_json:
        print_block("API_RESPONSE_TEST_PACK", pretty_json_text(test_pack_json))

    test_summary = details.get("test_summary", "")
    if test_summary:
        print_block("API_RESPONSE_TEST_SUMMARY", test_summary)


if __name__ == "__main__":
    main()
