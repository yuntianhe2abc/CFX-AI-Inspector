from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException
from loguru import logger
from pydantic import AliasChoices, BaseModel, Field

from cfx_examiner.utils.llm_util import LLM_CONFIGURED

from cfx_examiner.code_generator.validator_service import (
    generate_validator_script,
    validate_all_event_flow,
    validate_event_flow,
)

router = APIRouter(prefix="/validator", tags=["Validator Script API"])


class GenerateValidatorRequest(BaseModel):
    event_name: str
    rule_id: str
    rule_text: str


class ValidateEventFlowRequest(BaseModel):
    event_name: str
    flow_data: Any = Field(
        validation_alias=AliasChoices("flow_data", "event_flow"),
        serialization_alias="flow_data",
    )


class ValidateAllEventFlowRequest(BaseModel):
    flow_data: Any
    event_names: list[str] | None = None
    rule_ids: list[str] | None = None


@router.post("/generate_script")
def generate_script(req: GenerateValidatorRequest):
    if not LLM_CONFIGURED:
        raise HTTPException(status_code=503, detail="Set OPENAI_API_KEY to generate validators.")
    try:
        logger.info(
            "generate_script start: event_name={}, rule_id={}",
            req.event_name,
            req.rule_id,
        )
        result = generate_validator_script(
            event_name=req.event_name,
            rule_id=req.rule_id,
            rule_text=req.rule_text,
        )
        logger.info(
            "generate_script done: event_name={}, rule_id={}, status={}",
            req.event_name,
            req.rule_id,
            result.get("status", ""),
        )
        return result
    except Exception as exc:
        logger.exception("generate_script failed")
        raise HTTPException(status_code=500, detail=str(exc))


def _validate_flow(req: ValidateEventFlowRequest):
    try:
        logger.info("validate_flow start: event_name={}", req.event_name)
        result = validate_event_flow(
            event_name=req.event_name,
            flow_data=req.flow_data,
        )
        logger.info(
            "validate_flow done: event_name={}, status={}",
            req.event_name,
            result.get("status", ""),
        )
        return result
    except Exception as exc:
        logger.exception("validate_flow failed")
        raise HTTPException(status_code=500, detail=str(exc))


@router.post("/validate_event_flow")
def validate_event_flow_api(req: ValidateEventFlowRequest):
    return _validate_flow(req)


@router.post("/validate_all_flow")
def validate_all_flow(req: ValidateAllEventFlowRequest):
    try:
        logger.info(
            "validate_all_flow start: event_names={}, rule_ids={}",
            req.event_names,
            req.rule_ids,
        )
        result = validate_all_event_flow(
            flow_data=req.flow_data,
            event_names=req.event_names,
            rule_ids=req.rule_ids,
        )
        message = (
            str(result.get("user_response") or "").strip()
            or str(result.get("summary_text") or "").strip()
            or str(result.get("message") or "").strip()
            or "Flow validation is complete."
        )
        logger.info(
            "validate_all_flow done: status={}, selected_event_names={}, selected_rule_ids={}",
            result.get("status", ""),
            result.get("selected_event_names"),
            result.get("selected_rule_ids"),
        )
        return {"message": message}
    except Exception as exc:
        logger.exception("validate_all_flow failed")
        return {
            "message": "Flow validation failed. Try again or contact the application maintainer."
        }
