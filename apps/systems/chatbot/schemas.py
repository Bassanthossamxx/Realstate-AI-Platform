from dataclasses import dataclass

ALLOWED_INTENTS = {
    "search_units",
    "recommend_units",
    "unit_details",
    "project_details",
    "developer_details",
    "compare_units",
    "create_inquiry",
    "general_question",
}


@dataclass
class IntentPayload:
    intent: str
    confidence: float
    filters: dict
    clarification_question: str | None = None
