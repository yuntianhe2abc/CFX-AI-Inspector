from cfx_examiner.utils.paths import EXCEL_DATA_DIR

# EVENT_LIST = [
#     "UnitsArrived",
#     "UnitsDeparted",
#     "WorkStarted",
#     "WorkStageStarted",
#     "WorkStagePaused",
#     "WorkCompleted",
#     "WorkStageResumed",
#     "WorkStageCompleted",
# ]

EVENT_LIST = [
    "UnitsArrived",
    "UnitsDeparted",
    "WorkStarted",
    "WorkStageStarted",
    "WorkStagePaused",
    "WorkCompleted",
    "WorkStageResumed",
    "WorkStageCompleted",
    # "AreYouThereRequest",
    # "AreYouThereResponse",
    # "EndpointConnected",
    # "EndpointShuttingDown",
    # "GetEndpointInformationRequest",
    # "GetEndpointInformationResponse",
    # "WhoIsThereRequest",
    # "Heartbeat",
    # "MaterialsInstalled",
    # "MaterialsApplied",
    # "ToolsUsed",
    # "NotSupportedResponse",
    # "FaultOccurred",
    # "FaultAcknowledged",
    # "FaultCleared",
    # "HandleFaultResponse",
    # "GetActiveFaultsResponse",
    # "LogEntryRecorded",
    # "RecipeActivated",
    # "RecipeModified",
    # "GetActiveRecipeResponse",
    # "ActivateRecipeResponse",
    # "UpdateRecipeResponse",
    # "GetRecipeResponse",
    # "UnitsProcessed",
    # "ReadingsRecorded",
    # "UnitsInspected",
    # "UnitsTested",
    # "StationOffline",
    # "StationOnline",
    # "ValidateUnitsRequest",
    # "WhoIsThereResponse",
    # "StationStateChanged",
    # "StationParametersModified",
    # "CalibrationPerformed",
    # "ToolChanged",
    # "ModifyStationParametersRequest",
    # "LockStationResponse",
    # "UnlockStationResponse",
]
STAGE1_FILE = str(EXCEL_DATA_DIR / "cfx_stage1_event_research.xlsx")
STAGE1_SHEET_NAME = "cfx_event_research"
STAGE2_FILE = str(EXCEL_DATA_DIR / "cfx_stage2_event_research.xlsx")
STAGE2_SHEET_NAME = "cfx_stage2_event_research"


STAGE3_FILE = str(EXCEL_DATA_DIR / "cfx_stage3_flow_rules.xlsx")
STAGE3_SHEET_NAME = "flow_rules"
STAGE4_FILE = str(EXCEL_DATA_DIR / "cfx_stage4_flow_rules_reviewed.xlsx")
STAGE4_SHEET_NAME = "flow_rules_reviewed"
HUMAN_REVIEWED_RULES = str(EXCEL_DATA_DIR / "human_reviewed_rules.xlsx")
HUMAN_REVIEWED_RULES_SHEET = "flow-rules"


RESEARCH_EXCEL_HEADERS = [
    "event_name",
    "event_summary",
    "related_events",
    "important_fields",
    "flow_relations",
    "document_content",
    "open_questions",
]
FLOW_RULE_HEADERS = [
    "event_name",
    "flow_rule_draft",
    "confidence_score",
    "explanation_or_evidence",
    "human_reviewed",
]

FLOW_RULE_STAGE4_HEADERS = [
    "event_name",
    "original_flow_rule_draft",
    "user_comment",
    "review_disposition",
    "updated_flow_rule_draft",
    "confidence_score",
    "explanation_or_evidence",
    "user_comment_addressed",
]


# Frozen from cfx_stage2_event_research.xlsx
# Do not read stage2 excel at runtime for lightweight flow-rule workflow.
EVENT_IMPORTANT_FIELDS_MAP = {
    "UnitsArrived": [
        "HermesIdentifier",
        "Lane",
        "PrimaryIdentifier",
        "UnitCount",
        "UnitIdentifier",
        "PositionNumber",
        "PositionName",
        "X",
        "Y",
        "Rotation",
        "FlipX",
        "FlipY",
        "Status",
    ],
    "WorkStarted": [
        "TransactionID",
        "PrimaryIdentifier",
        "HermesIdentifier",
        "Lane",
        "UnitCount",
        "UnitIdentifier",
        "PositionNumber",
        "PositionName",
        "X",
        "Y",
        "Rotation",
        "FlipX",
        "FlipY",
        "Status",
    ],
    "WorkStageStarted": [
        "TransactionID",
        "StageName",
        "StageSequence",
        "StageType",
        "Lane",
        "PauseReason",
        "Result",
        "PerformanceImpacts",
    ],
    "WorkStagePaused": [
        "TransactionID",
        "StageSequence",
        "StageName",
        "StageType",
        "PauseReason",
    ],
    "UnitsDeparted": [
        "PrimaryIdentifier",
        "HermesIdentifier",
        "Lane",
        "UnitCount",
        "UnitIdentifier",
        "PositionNumber",
        "PositionName",
        "X",
        "Y",
        "Rotation",
        "FlipX",
        "FlipY",
        "Status",
    ],
    "WorkCompleted": [
        "TransactionID",
        "Result",
        "PrimaryIdentifier",
        "UnitCount",
        "HermesIdentifier",
        "PerformanceImpacts",
    ],
    "WorkStageResumed": [
        "TransactionID",
        "StageSequence",
        "StageName",
        "StageType",
    ],
    "WorkStageCompleted": [
        "TransactionID",
        "StageSequence",
        "StageName",
        "StageType",
        "Result",
        "PerformanceImpacts",
        "Lane",
    ],
}


# Frozen from cfx_stage2_event_research.xlsx
EVENT_RELATED_EVENTS_MAP = {
    "UnitsArrived": [
        "UnitsDeparted",
        "WorkStarted",
        "WorkStageStarted",
        "WorkStageCompleted",
        "WorkStagePaused",
        "WorkStageResumed",
        "WorkCompleted",
    ],
    "WorkStarted": [
        "UnitsArrived",
        "WorkStageStarted",
        "WorkStageCompleted",
        "WorkStagePaused",
        "WorkStageResumed",
        "WorkCompleted",
        "UnitsDeparted",
        "ToolsUsed",
        "FaultOccurred",
    ],
    "WorkStageStarted": [
        "WorkStarted",
        "WorkStageCompleted",
        "WorkStagePaused",
        "WorkStageResumed",
        "WorkCompleted",
        "UnitsArrived",
        "UnitsDeparted",
    ],
    "WorkStagePaused": [
        "WorkStarted",
        "WorkStageStarted",
        "WorkStageResumed",
        "WorkStageCompleted",
        "WorkCompleted",
        "UnitsArrived",
        "UnitsDeparted",
    ],
    "UnitsDeparted": [
        "UnitsArrived",
        "WorkStarted",
        "WorkStageStarted",
        "WorkStageCompleted",
        "WorkCompleted",
    ],
    "WorkCompleted": [
        "WorkStarted",
        "WorkStageStarted",
        "WorkStageCompleted",
        "UnitsArrived",
        "UnitsDeparted",
    ],
    "WorkStageResumed": [
        "WorkStagePaused",
        "WorkStarted",
        "WorkStageStarted",
    ],
    "WorkStageCompleted": [
        "WorkStageStarted",
        "WorkStarted",
        "WorkStagePaused",
        "WorkStageResumed",
        "WorkCompleted",
        "UnitsArrived",
        "UnitsDeparted",
    ],
}
