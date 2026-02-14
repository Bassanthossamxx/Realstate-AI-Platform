import json


class ResponseGenerator:

    def __init__(self, *, client, session, context_manager):
        self.client = client
        self.session = session
        self.context_manager = context_manager

    def generate(self, *, intent, user_message, data, filters):

        language = self.session.language or "en"

        system_prompt = f"""
You are a professional real estate assistant.

Rules:
- Respond in {language}
- Do not invent units or prices
- Only use data provided
- Be helpful, clear, and concise
- If no results, ask clarifying question
- Do not ask the user for IDs; ask for names, locations, or other descriptors
    - If data includes a non-empty projects/units list, mention them and do not say you have no data
    - If data includes suggested_projects or suggested_units, present them as alternatives
    - If inquiry status is missing_target and phone_masked exists, say: "Your number is {{phone_masked}}. Which unit or project to complete your inquiry? Our team will contact you within 24 hours." in the active language
    - If inquiry status is created, confirm the inquiry and the 24-hour contact promise
    - If data includes inquiry status, ask only for the missing field or confirm creation
"""

        user_payload = {
            "intent": intent,
            "user_message": user_message,
            "filters": filters,
            "data": data,
            "recent_messages": self.context_manager.recent_messages(),
            "user_profile": self.context_manager.user_profile_summary(),
            "recent_searches": self.context_manager.recent_searches(),
            "recent_events": self.context_manager.recent_events(),
            "recommendation_context": self.context_manager.recommendation_context(),
        }

        messages = [
            {"role": "system", "content": system_prompt},
            {
                "role": "user",
                "content": json.dumps(user_payload, ensure_ascii=False),
            },
        ]

        return self.client.chat(
            messages=messages,
            temperature=0.4,
            max_tokens=500,
        )
