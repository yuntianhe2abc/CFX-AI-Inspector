---
name: mine-typical-work-lifecycles
description: Sample representative manufacturing event flows from CFX JSONL and Stage 2 research for validator generation and testing.
---

# Mine Typical Work Lifecycles

## When to use

Use this skill when the user wants a few representative real production `work lifecycle` flows instead of a generalized asset pipeline.

## What this skill does

1. Read the `stage2` Excel context for the target work events.
2. Scan real production `jsonl` files under `lm-data/cfx/`.
3. Group candidate events by `source/device`.
4. Use `TransactionID` as the strong key for `Work*` events.
5. Attach nearest `UnitsArrived` / `UnitsDeparted` around the `Work*` transaction as weak device-level boundaries.
6. Emit a few simplified flows for downstream prompt or test use.

## Default target lifecycle

The default target events are:

- `UnitsArrived`
- `WorkStarted`
- `WorkStageStarted`
- `WorkStagePaused`
- `WorkStageResumed`
- `WorkCompleted`
- `UnitsDeparted`

## Output shape

Return or save a compact JSON payload shaped like:

```json
{
  "label": "normal_flow_xxx",
  "flow_kind": "work_normal",
  "deviceId": "...",
  "source": "...",
  "events": [
    {"event_name": "UnitsArrived", "...": "..."},
    {"event_name": "WorkStarted", "...": "..."},
    {"event_name": "WorkStageStarted", "...": "..."},
    {"event_name": "WorkCompleted", "...": "..."},
    {"event_name": "UnitsDeparted", "...": "..."}
  ]
}
```

Keep only the important fields needed later:

- `event_name`
- `time`
- `TransactionID`
- `PrimaryIdentifier`
- `Lane`
- `UnitIdentifier`
- `Status`
- `StageSequence`
- `StageName`
- `StageType`
- `PauseReason`
- `Result`
- `UniqueID`

## Preferred workflow

Run the bundled script:

```bash
python3 skills/mine-typical-work-lifecycles/scripts/mine_work_lifecycles.py
```

Useful options:

```bash
python3 skills/mine-typical-work-lifecycles/scripts/mine_work_lifecycles.py --limit 3
python3 skills/mine-typical-work-lifecycles/scripts/mine_work_lifecycles.py --include-paused
python3 skills/mine-typical-work-lifecycles/scripts/mine_work_lifecycles.py --output output/typical_work_lifecycles.json
```

## Selection guidance

- Prefer one clean `normal` flow:
  `UnitsArrived -> WorkStarted -> WorkStageStarted -> WorkCompleted -> UnitsDeparted`
- Prefer one `pause/resume` flow:
  `UnitsArrived -> WorkStarted -> WorkStageStarted -> WorkStagePaused -> WorkStageResumed -> WorkCompleted -> UnitsDeparted`
- Prefer flows where:
  - `Work*` events share the same `TransactionID`
  - `UnitsArrived` and `UnitsDeparted` are on the same `source/device`
  - `Lane` is not obviously contradictory
  - the event sequence is short and readable

## Important caveat

`UnitsArrived` and `UnitsDeparted` usually do not carry `TransactionID`, so their attachment to the `Work*` chain is heuristic:

- same `source/device`
- nearest earlier `UnitsArrived`
- nearest later `UnitsDeparted`
- optionally checked with `Lane`, `PrimaryIdentifier`, `UnitIdentifier`

Do not overclaim that such a flow is protocol-perfect; present it as a representative real production flow candidate.
