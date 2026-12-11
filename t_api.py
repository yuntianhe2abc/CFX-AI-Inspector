"""Call the local single-event validation endpoint with a synthetic flow."""

import json
from pathlib import Path

import requests


def main() -> None:
    fixture = Path(__file__).resolve().parent / "data/event_data/WorkCompleted/sample_flow.json"
    flow = json.loads(fixture.read_text(encoding="utf-8"))
    response = requests.post(
        "http://127.0.0.1:8000/validator/validate_event_flow",
        json={"event_name": "WorkCompleted", "flow_data": flow},
        timeout=30,
    )
    response.raise_for_status()
    print(json.dumps(response.json(), indent=2))


if __name__ == "__main__":
    main()
