"""Run a deterministic validator against two synthetic manufacturing flows."""

import json
from pathlib import Path
from runpy import run_path


def main() -> None:
    root = Path(__file__).resolve().parents[1]
    validator_path = (
        root / "data" / "event_data" / "WorkCompleted" / "validators"
        / "reviewed" / "WorkCompleted_DEMO-001_validator.py"
    )
    validate = run_path(str(validator_path))["validate"]

    flow_path = root / "data" / "event_data" / "WorkCompleted" / "sample_flow.json"
    flow = json.loads(flow_path.read_text(encoding="utf-8"))
    print("Valid flow:", json.dumps(validate(flow), indent=2))
    print("Incomplete flow:", json.dumps(validate(flow[1:]), indent=2))


if __name__ == "__main__":
    main()
