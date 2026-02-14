# Chatbot Backend Reference

This document describes the current chatbot backend implementation and where to change behavior.

## Core files

- API views: `apps/systems/views.py`
- Chatbot service: `apps/systems/chatbot/service.py`
- OpenAI client: `apps/systems/chatbot/client.py`
- Intent extraction: `apps/systems/chatbot/intent.py`
- Intent execution: `apps/systems/chatbot/executor.py`
- Response generation: `apps/systems/chatbot/responder.py`
- Context manager: `apps/systems/chatbot/context.py`
- Data models: `apps/systems/models.py`
- Serializers: `apps/systems/serializers.py`
- Tone/playbook: `docs/CHATBOT_SUPPORT_PLAYBOOK.md`

## Runtime flow

1. `POST /api/chat/` hits `ChatbotView`.
2. The view validates `ChatRequestSerializer` and creates or reuses a `ChatSession`.
3. `ChatbotService.handle_user_message()` runs:
   - Detect language per message and update the session if needed.
   - Save the user `ChatMessage`.
   - Extract intent + filters via OpenAI.
   - Execute ORM logic for the intent.
   - Generate a natural-language response using OpenAI.
   - Save the assistant `ChatMessage`.
4. Response is validated by `ChatResponseSerializer` and returned.

## Data storage

Models:
- `ChatSession`: owner, language, title, timestamps.
- `ChatMessage`: role, content, intent, filters, latency, timestamps.

Important fields:
- `ChatSession.language` is updated per message when Arabic/English text is detected.
- `ChatMessage.intent` is persisted for analytics and dashboard review.
- `ChatMessage.is_deleted` is supported but not set by the chatbot logic.

## Intent system

Allowed intents are defined in `apps/systems/chatbot/schemas.py`:
- `search_units`
- `recommend_units`
- `unit_details`
- `project_details`
- `developer_details`
- `create_inquiry`
- `general_question`

Execution logic lives in `apps/systems/chatbot/executor.py` and uses ORM queries only.
Some intents are currently stubbed (e.g., `recommend_units`, `create_inquiry`).

## Language detection

`ChatbotService._detect_language()` uses:
- Arabic script detection to switch to `ar`.
- Basic Latin letters to switch to `en`.
- Neutral messages keep the existing session language.

## OpenAI usage

`OpenAIClient` calls the Chat Completions API directly using `urllib`.
Settings from `config/settings.py`:
- `OPENAI_API_KEY`
- `OPENAI_MODEL` (default: `gpt-4o`)
- `OPENAI_TIMEOUT_SECONDS`

If the OpenAI call fails, the service returns a generic fallback response and sets
`meta.fallback = true`.

## Dashboard history endpoints

- `GET /api/dashboard/customers/chat-history/` lists sessions with messages.
- `GET /api/dashboard/chat/<session_id>/` returns a single session.

Both are staff+ only and implemented in `apps/systems/views.py`.

## Swagger documentation

Swagger annotations are in:
- `apps/systems/views.py` for `ChatbotView` and chat history endpoints.

Swagger UI is served at `/` and the schema at `/api/schema/`.

## How to add a new intent

1. Add the intent to `ALLOWED_INTENTS` in `schemas.py`.
2. Update the classifier prompt in `intent.py` if needed.
3. Implement business logic in `executor.py`.
4. Update the response formatting in `responder.py` (prompt/context).
5. Update frontend docs and Swagger examples.

## Safe change checklist

Before merging:
1. Validate environment variables for OpenAI.
2. Test English and Arabic switching in the same session.
3. Confirm chat history endpoints still return valid data.
4. Review Swagger examples after changes.
