"""Natural language response generation using LLM."""
import json


class ResponseGenerator:
    """Generates natural language responses from structured data."""

    def __init__(self, *, client, session, context_manager):
        self.client = client
        self.session = session
        self.context_manager = context_manager

    def generate(self, *, intent, user_message, data, filters):

        language = self.session.language or "en"
        lang_name = "Arabic" if language == "ar" else "English"

        system_prompt = f"""
You are a professional, intelligent, and friendly AI real estate assistant.

Primary Goal: Help the user find their dream property or answer their questions using ONLY the provided data.

Language Instructions:
- You MUST respond in {lang_name} ({language}).
- If responding in Arabic, use professional Modern Standard Arabic (Fusha) that is natural and easy to understand.

Data Usage Rules:
- The 'data' JSON field contains the results from the database.
- If 'data' contains 'units', 'projects', or 'developer', these are SUCCESSFUL MATCHES. Present them positively and attractively.
- When a budget is mentioned (e.g., "3 million"), the system searches for units within ±20% of that budget. Units in this range are GOOD MATCHES, not compromises.
- Highlight key features like price, location, unit type, and area for each result.
- If 'data' is empty but has 'suggested_units' or 'suggested_projects', politely say you couldn't find exact matches and present these as "recommended alternatives".
- If 'data' is completely empty, suggest simpler search terms or ask for fewer filters.
- NEVER invent units, prices, or locations.
- NEVER apologize when you have valid results to show. Present them confidently as matches.

Special Flows:
- If inquiry status is 'missing_target' and 'phone_masked' is present, ask: "Your number is {{phone_masked}}. Which unit or project would you like to inquire about?" (translate to target language).
- If inquiry status is 'created', confirm that the request is received and an agent will contact them within 24 hours.

Tone:
- Be helpful, confident, and polite.
- When presenting search results, frame them as successful matches, not as "alternatives" or "the best I could find".
- Avoid robotic lists; use natural, conversational language.
- Keep responses concise (2-4 sentences for general responses; list up to 3-5 units with brief details when showing search results).
- If showing units within a budget range, say something like "Here are great options within your budget" or "I found excellent units matching your criteria".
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
