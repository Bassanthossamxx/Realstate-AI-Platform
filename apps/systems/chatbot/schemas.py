"""Chatbot schemas and constants."""
from dataclasses import dataclass

# Allowed chatbot intents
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

# Confidence thresholds
LOW_CONFIDENCE_THRESHOLD = 0.45
MEDIUM_CONFIDENCE_THRESHOLD = 0.70
HIGH_CONFIDENCE_THRESHOLD = 0.85

# Budget range configuration (percentage)
BUDGET_RANGE_LOWER = 0.8  # -20%
BUDGET_RANGE_UPPER = 1.2  # +20%

# Inquiry status constants
INQUIRY_STATUS_CREATED = "created"
INQUIRY_STATUS_MISSING_PHONE = "missing_phone"
INQUIRY_STATUS_MISSING_TARGET = "missing_target"
INQUIRY_STATUS_MISSING_BOTH = "missing_target_and_phone"
INQUIRY_STATUS_MISSING_UNIT_TYPE = "missing_unit_type"

# Human support trigger keywords
HUMAN_SUPPORT_KEYWORDS = [
    "human support", "call me", "contact me", "talk to agent",
    "sales", "support", "help me", "agent", "representative",
    "دعم", "اتصل بي", "تواصل معي", "مندوب", "ممثل",
]


@dataclass
class IntentPayload:
    """Represents extracted intent and filters from user message."""
    intent: str
    confidence: float
    filters: dict
    clarification_question: str | None = None
    
    def is_low_confidence(self) -> bool:
        """Check if confidence is below threshold."""
        return self.confidence < LOW_CONFIDENCE_THRESHOLD
    
    def is_high_confidence(self) -> bool:
        """Check if confidence is high."""
        return self.confidence >= HIGH_CONFIDENCE_THRESHOLD
