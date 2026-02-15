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
- Database extensions migration: `apps/systems/migrations/0005_enable_extensions.py`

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

### Search behavior

**Fuzzy search**: The executor uses PostgreSQL's `pg_trgm` extension for fuzzy text matching. The `_fuzzy_q()` helper combines exact substring matching (`icontains`) with trigram similarity (`trigram_similar`) to handle typos and variations in both English and Arabic.

**Budget handling**: 
- If the user provides a `budget` filter (e.g., "budget 3 million"), the system searches for units within ±20% of that value (2.4M - 3.6M).
- If the user provides `max_price`, it's treated as a hard cap.
- Search results are sorted by price (ascending) by default.

**Recommendation intent**: When `recommend_units` includes filters (budget, location, etc.), the executor treats it as a filtered search first, then falls back to personalized recommendations if no filters are present.

### Serialization

Units and projects are serialized with comprehensive location and type data:
- `country_name_en`, `country_name_ar`
- `city_name_en`, `city_name_ar`
- `unit_type_en`, `unit_type_ar` (for units)
- `developer_name_en`, `developer_name_ar`

This allows the response generator to create rich, localized descriptions.

## Language detection

`ChatbotService._detect_language()` uses:
- Arabic script detection (Unicode range U+0600 to U+06FF) to switch to `ar`.
- Basic Latin letters to switch to `en`.
- Neutral messages keep the existing session language.

The intent extractor and response generator are both bilingual-aware:
- Intent extraction handles mixed Arabic/English and common real estate terms in both languages.
- Response generation uses Modern Standard Arabic (Fusha) when the session language is `ar`.
- Budget and search terms are normalized across both languages.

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

## Database requirements

**PostgreSQL extensions**:
- `pg_trgm`: Trigram similarity search for fuzzy matching.
- `unaccent`: Text accent removal (optional, enabled for future use).

These are enabled via migration `0005_enable_extensions.py`. Ensure your PostgreSQL user has `CREATE EXTENSION` privileges.

**Why fuzzy search matters**:
- Handles typos in Arabic and English (e.g., "القااهرة" matches "القاهرة").
- Matches similar words without exact substring matching (e.g., "Dubay" matches "Dubai").
- Improves user experience for conversational queries.

## Safe change checklist

Before merging:
1. Validate environment variables for OpenAI.
2. Test English and Arabic switching in the same session.
3. Confirm chat history endpoints still return valid data.
4. Review Swagger examples after changes.
5. Verify PostgreSQL extensions are enabled (`SELECT * FROM pg_extension;`).
6. Test budget searches with various ranges in both languages.
7. Test fuzzy search with intentional typos in city/project names.
