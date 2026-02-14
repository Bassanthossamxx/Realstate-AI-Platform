import json
from .schemas import IntentPayload, ALLOWED_INTENTS


class IntentExtractor:

    def __init__(self, *, client, session, context_manager):
        self.client = client
        self.session = session
        self.context_manager = context_manager

    def extract(self, message: str) -> IntentPayload:

        system_prompt = f"""
You are an intent classifier for a real estate chatbot.

Return strict JSON only:
{{
    "intent": "...",
    "confidence": 0-1,
    "filters": {{}},
    "clarification_question": "optional"
}}

Allowed intents: {", ".join(ALLOWED_INTENTS)}

Filters you can return when relevant (use only if mentioned or implied):
- project_id, project_name, project_slug
- country_name, city_name
- developer_id, developer_name, developer_slug
- unit_id, unit_name, unit_type_name
- min_price, max_price, min_area, max_area
- feature_name, feature_ids
- left_id, right_id, left_name, right_name
- phone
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
