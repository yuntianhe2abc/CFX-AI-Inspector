from __future__ import annotations

import json
import time
from pathlib import Path
from urllib.request import Request, urlopen

API_URL = "http://127.0.0.1:8000/validator/validate_all_flow"
FLOW_PATH = (
    Path(__file__).resolve().parents[1] / "data" / "event_data" / "WorkCompleted" / "sample_flow.json"
)

TIMEOUT_SECONDS = 180
EVENT_NAMES: list[str] | None = ["WorkCompleted"]
RULE_IDS: list[str] | None = None


def main() -> None:
    total_start = time.perf_counter()

    load_start = time.perf_counter()
    flow_data = json.loads(FLOW_PATH.read_text(encoding="utf-8"))
    load_elapsed = time.perf_counter() - load_start

    request_body = {"flow_data": flow_data}
    if EVENT_NAMES:
        request_body["event_names"] = EVENT_NAMES
    if RULE_IDS:
        request_body["rule_ids"] = RULE_IDS
    payload = json.dumps(request_body, ensure_ascii=False).encode("utf-8")
    request = Request(
        API_URL,
        data=payload,
        method="POST",
        headers={"Content-Type": "application/json"},
    )

    request_start = time.perf_counter()
    with urlopen(request, timeout=TIMEOUT_SECONDS) as response:
        raw = response.read().decode("utf-8")
    request_elapsed = time.perf_counter() - request_start

    data = json.loads(raw)
    total_elapsed = time.perf_counter() - total_start

    print(f"flow load time: {load_elapsed:.3f}s")
    print(f"api round-trip time: {request_elapsed:.3f}s")
    print(f"total time: {total_elapsed:.3f}s")
    print(str(data.get("message") or "").strip())


if __name__ == "__main__":
    main()
