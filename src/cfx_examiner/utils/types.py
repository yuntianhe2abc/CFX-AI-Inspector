from pydantic import BaseModel, Field
from typing import Annotated, Any, TypedDict
import operator


class FlowCase(BaseModel):
    events: list[dict] = Field(default_factory=list)


class FlowTestCases(BaseModel):
    rule_id: str
    positive_cases: list[FlowCase] = Field(default_factory=list)
    negative_cases: list[FlowCase] = Field(default_factory=list)


class AssetBackedFlowCase(BaseModel):
    based_on_window_id: str = Field(
        default="",
        description="The source flow window id used as the basis for this case.",
    )
    source_kind: str = Field(
        default="",
        description="Either real_window_verified or mutated_from_positive.",
    )
    explanation: str = Field(
        default="",
        description="Why this case should be treated as positive or negative for the rule.",
    )
    message: dict[str, Any] = Field(default_factory=dict)
    history: list[dict[str, Any]] = Field(default_factory=list)
    events: list[dict[str, Any]] = Field(
        default_factory=list,
        description="The full ordered event sequence used by validate(events).",
    )
    current_event_index: int | None = Field(
        default=None,
        description="Index of the target event inside events, if known.",
    )


class AssetBackedSamplePackOutput(BaseModel):
    event_name: str = Field(default="")
    rule_id: str = Field(default="")
    positive_cases: list[AssetBackedFlowCase] = Field(default_factory=list)
    negative_cases: list[AssetBackedFlowCase] = Field(default_factory=list)
    selection_notes: list[str] = Field(default_factory=list)


# class FlowValScriptState(TypedDict):
#     event_name: str
#     rule_id: str
#     rule_text: str
#     context_text: str
#     plan: str
#     approved_plan: str
#     script: str
#     test_cases: dict[str, Any]
#     run_test_report: dict[str, Any]
#     test_passed: bool
#     script_retry_count: int
#     feedback: str
#     score: float
#     history: Annotated[list[str], operator.add]
class FlowValScriptState(TypedDict):
    event_name: str
    rule_id: str
    rule_text: str
    context_text: str
    plan: str
    approved_plan: str
    script: str
    feedback: str
    score: float
    script_retry_count: int
    history: Annotated[list[str], operator.add]


class CfxFlowRuleDraftItem(BaseModel):
    flow_rule_draft: str = Field(
        default="",
        description="Flow and logic rule drafts derived from the knowledge base",
    )
    confidence_score: float = Field(
        default=0.0,
        description="Confidence in this draft for human review",
    )
    explanation_or_evidence: str = Field(
        default="",
        description="Evidence from the knowledge base, with an explanation of why this rule matters",
    )


class CfxFlowRuleDraftOutput(BaseModel):
    flow_rules: list[CfxFlowRuleDraftItem] = Field(default_factory=list)


class CfxFlowRuleReviewItem(BaseModel):
    original_flow_rule_draft: str = Field(
        default="",
        description="Original Stage 3 rule, or empty when the review adds a new rule",
    )
    review_disposition: str = Field(
        default="",
        description="Disposition for this review: keep, update, delete, or add",
    )
    updated_flow_rule_draft: str = Field(
        default="",
        description="Reviewed rule text, or empty when the disposition is delete",
    )
    confidence_score: float = Field(
        default=0.0,
        description="Confidence in the revision for further human review",
    )
    explanation_or_evidence: str = Field(
        default="",
        description="Source evidence and explanation, including document and page",
    )
    user_comment_addressed: str = Field(
        default="",
        description="How the decision addresses the review comment",
    )


class CfxFlowRuleReviewOutput(BaseModel):
    flow_rules: list[CfxFlowRuleReviewItem] = Field(default_factory=list)


class CfxEventResearchOutput(BaseModel):
    event_summary: str = Field(
        description="Event meaning and typical context based on documentation and samples."
    )

    related_events: list[str] = Field(
        description="Related CFX event names linked by lifecycle, request and response, state, identifier, or context"
    )

    important_fields: list[str] = Field(
        description="Fields used for flow checks, relationships, state, ID matching, or business meaning"
    )

    flow_relations: list[str] = Field(
        description="Documented flow, ordering, lifecycle, state, or context relationships between events"
    )

    document_content: list[str] = Field(
        description="Source passages about message flows and fields, each with its document and page"
    )

    open_questions: list[str] = Field(
        description="Open questions requiring more evidence or human confirmation"
    )
