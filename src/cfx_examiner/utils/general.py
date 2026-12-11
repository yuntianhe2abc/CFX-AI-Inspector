from fastapi import HTTPException


def normalize_cfx_event_name(cfx_name: str) -> str:
    if not cfx_name or not isinstance(cfx_name, str):
        raise ValueError("cfx_name is required")

    cfx_name = cfx_name.strip()
    if not cfx_name:
        raise ValueError("cfx_name is empty")

    return cfx_name.split(".")[-1]


def extract_event_and_body(message: dict):

    try:

        if "$type" in message:
            body = message
        else:
            raw = message["data"]["Data"]["RawData"]
            body = raw["MessageBody"]

        event = body["$type"].split(",")[0].split(".")[-1]

    except Exception:
        raise HTTPException(400, "Invalid CFX message format")

    return event, body
