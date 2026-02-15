"""Intent extraction from user messages using LLM."""
import json
from .schemas import IntentPayload, ALLOWED_INTENTS


class IntentExtractor:
    """Extracts intent and filters from user messages using LLM."""

    def __init__(self, *, client, session, context_manager):
        self.client = client
        self.session = session
        self.context_manager = context_manager

    def extract(self, message: str) -> IntentPayload:

        system_prompt = f"""
You are an intelligent bilingual (English/Arabic) intent classifier for a real estate chatbot.

Your goal is to extract the user's intent and relevant search filters from their message.
The user may speak in English, Arabic, or a mix of both.

Return strict JSON only (no markdown, no explanations):
{{
    "intent": "...",
    "confidence": 0.0-1.0,
    "filters": {{}},
    "clarification_question": "optional (in the user's language)"
}}

Allowed intents: {", ".join(ALLOWED_INTENTS)}

Filters (extract values exactly as mentioned, or normalize to English if obvious):
- project_id, project_name (or title), project_slug
- country_name, city_name
- developer_id, developer_name, developer_slug
- unit_id, unit_name, unit_type_name (e.g., 'apartment', 'villa', 'chalet', 'studio')
- min_price, max_price (extract numbers; if a budget is mentioned like "3 million", interpret it as max_price)
- budget (extract number if "around X" or "budget X" is mentioned; prefer max_price if "under X" or "limit X")
- min_area, max_area (extract numbers)
- feature_name, feature_ids
- left_id, right_id, left_name, right_name (for comparisons)
- phone (if provided)

Rules:
1. If the user asks for "apartments" or "shqq" or "شقق", set unit_type_name="apartment".
2. If the user asks for "villas" or "flal" or "فلل", set unit_type_name="villa".
3. Use 'general_question' if the request is vague or not about real estate search/inquiry.
4. If a location is mentioned (e.g. "in Dubai", "fi Masr"), extract it as city_name or country_name.
5. If the user says "budget X" or "around X", put X in filters["budget"]. If they say "max X" or "under X", put X in filters["max_price"].
6. If the user asks for "best" or "recommend" or "ahsan", default intent to 'recommend_units' BUT still extract all filters (budget, location, etc.).
7. Search queries might be fuzzy or have typos. Extract the key terms as best as possible.
"""

        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": message},
        ]

        raw = self.client.chat(
            messages=messages,
            temperature=0.0,
            max_tokens=200,
            response_format={"type": "json_object"},
        )

        payload = json.loads(raw)

        return IntentPayload(
            intent=payload.get("intent"),
            confidence=float(payload.get("confidence", 0)),
            filters=payload.get("filters", {}),
            clarification_question=payload.get("clarification_question"),
        )
