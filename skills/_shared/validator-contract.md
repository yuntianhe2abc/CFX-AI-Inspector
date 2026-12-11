# Validator Contract

Single source of truth for validator output contract.

## Function signature

```python
def validate(events: list[dict[str, Any]]) -> list[dict[str, Any]]
```

## Return contract

- pass -> `[]`
- fail -> `[{"rule_id": "...", "error": "...", "event": ...}]`

Notes:
- `event` is recommended and should include the violating event payload.
- Boolean lists like `[True, False]` are invalid contract outputs.
