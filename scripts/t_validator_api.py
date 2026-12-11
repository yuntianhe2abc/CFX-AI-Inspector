from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import requests

DEFAULT_API_BASE = "http://127.0.0.1:8000/validator"
DEFAULT_TIMEOUT_SECONDS = 120

def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--api-base", default=DEFAULT_API_BASE)
    parser.add_argument("--event-name", required=True)
    parser.add_argument(
        "--flow-data",
        required=True,
        help="Raw JSON string, or a path to a JSON file.",
    )
    parser.add_argument(
        "--event-flow",
        dest="flow_data_compat",
        help="Backward-compatible alias for --flow-data.",
    )
    parser.add_argument("--timeout", type=int, default=DEFAULT_TIMEOUT_SECONDS)
    return parser.parse_args()


def normalize_api_base(api_base: str) -> str:
    normalized = api_base.strip().rstrip("/")
    if normalized.endswith("/validator"):
        return normalized
    return f"{normalized}/validator"


def load_event_flow(event_flow_arg: str) -> object:
    event_flow_path = Path(event_flow_arg)
    if event_flow_path.exists():
        return json.loads(event_flow_path.read_text(encoding="utf-8"))
    return json.loads(event_flow_arg)


def print_messages_only(payload: object) -> None:
    if not isinstance(payload, dict):
        print(payload)
        return

    messages = payload.get("messages")
    if isinstance(messages, str):
        print(messages)
        return

    if isinstance(messages, list):
        for index, message in enumerate(messages):
            if index > 0:
                print()
            if isinstance(message, str):
                print(message)
            else:
                print(json.dumps(message, ensure_ascii=False, indent=2))
        return

    message = payload.get("message")
    if isinstance(message, str):
        print(message)
        return

    print(json.dumps(payload, ensure_ascii=False, indent=2))


def main() -> None:
    args = parse_args()
    session = requests.Session()
    session.trust_env = False
    api_base = normalize_api_base(args.api_base)
    flow_data_arg = args.flow_data or args.flow_data_compat
    event_flow = load_event_flow(flow_data_arg)

    validate_payload = {
        "event_name": args.event_name,
        "flow_data": event_flow,
    }
    try:
        resp = session.post(
            f"{api_base}/validate_flow",
            json=validate_payload,
            timeout=args.timeout,
        )
        print_messages_only(resp.json())
    except requests.RequestException as exc:
        print("request failed:", exc, file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
