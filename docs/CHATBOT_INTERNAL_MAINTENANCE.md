# Chatbot Internal Maintenance Guide

This document explains how the chatbot works internally, where to edit behavior, and how to extend it safely.

## Core files

- Service logic: `apps/systems/services/chatbot_service.py`
- Public chat endpoint: `apps/systems/chat_views.py`
- Dashboard chat history endpoint: `apps/systems/views.py`
- Chat serializers: `apps/systems/serializers.py`
- Tone/playbook: `docs/CHATBOT_SUPPORT_PLAYBOOK.md`

## High-level architecture

1. Request comes to `POST /api/chat/` in `ChatbotView`.
2. `ChatbotService.handle_user_message()` runs full pipeline.
3. Pipeline:
   - sync language from current message
   - save user `ChatMessage`
   - extract intent + filters using OpenAI (`_extract_intent`)
   - execute DB query/action by intent (`_execute_intent`)
   - attach UI cards (`_attach_cards`)
   - build support-style text message (`_format_assistant_message`)
   - save assistant `ChatMessage`
4. API response is validated by `ChatResponseSerializer`.
5. `chat_views.py` strips internal meta fields before returning response.

## Intents currently supported

Defined in `ALLOWED_INTENTS`:
- `search_units`
- `recommend_units`
- `unit_details`
- `project_details`
- `developer_details`
- `special_offers`
- `resell_units`
- `article_question`
- `compare_units`
- `create_inquiry`
- `change_language`
- `general_question`

## Language behavior

- Session language is synced per incoming message:
  - Arabic text -> Arabic
  - English text -> English
  - Neutral text -> keep previous session language
- Methods:
  - `_sync_session_language_from_message`
  - `_detect_language_with_fallback`

## Response style and support tone

Main formatter:
- `_build_plain_text_message`

Support helpers:
- `_build_units_support_message`
- `_build_developer_support_message`
- `_build_inquiry_support_message`
- `_support_small_talk_response`
- `_support_follow_up_question`
- `_company_intro`

If you need to change chatbot wording, start here first.

## Inquiry flow (important)

Main method:
- `_create_inquiry`

Resolver helpers:
- `_resolve_inquiry_project`
- `_resolve_inquiry_unit`
- `_resolve_inquiry_unit_type`

Business behavior:
- Requires phone + target (project/unit) + unit type (direct or inferred).
- If missing fields, returns pending statuses:
  - `missing_target`
  - `missing_phone`
  - `missing_target_and_phone`
  - `missing_unit_type`
- If complete:
  - creates `CustomerInquiry`
  - logs event via `log_event(... EventType.INQUIRY ...)`
  - returns `created=true`, masked phone, and `contact_eta_hours=24`.

## Multi-turn pending inquiry completion

Implemented in `handle_user_message` with:
- `_get_pending_inquiry_context`
- `_is_inquiry_followup_intent`

Behavior:
- If last assistant inquiry is pending and current user message looks like follow-up,
  service forces `create_inquiry` intent and merges old pending filters with new filters.
- This allows user to provide missing details in next message without restarting flow.

## Meta visibility

Internal tracking fields like confidence/latency are still generated in service.
Public API strips:
- `confidence`
- `filters`
- `result_count`
- `latency_ms`
- `fallback`

Stripping is done in:
- `apps/systems/chat_views.py`

## Swagger docs

Updated endpoint docs with examples in:
- `apps/systems/chat_views.py`
- `apps/systems/views.py` (dashboard chat history)
- field help text in `apps/systems/serializers.py`

## How to add a new intent

1. Add intent to `ALLOWED_INTENTS`.
2. Add schema fields in `INTENT_SCHEMA` if needed.
3. Update extractor system prompt in `_extract_intent`.
4. Add execution branch in `_execute_intent`.
5. Add formatter branch in `_build_plain_text_message`.
6. Add/attach structured data serializers if needed.
7. Update docs:
   - `docs/CHATBOT_FRONTEND_INTEGRATION.md`
   - `docs/CHATBOT_SUPPORT_PLAYBOOK.md`
   - Swagger descriptions/examples

## Safe-change checklist

Before merging:
1. Run `python manage.py check`
2. Test language switching EN<->AR in same session
3. Test inquiry multi-turn:
   - start with missing fields
   - send missing info in next message
   - verify inquiry is created
4. Verify dashboard chat history still returns valid structure
5. Verify public chat `meta` does not leak internal metrics

## Notes

- If you edit support wording, keep it human and sales-support style.
- If you edit inquiry logic, preserve 24-hour callback promise in responses.
- If changing card shapes, coordinate with frontend rendering.
- If adding/removing response fields, update Swagger examples and frontend doc in same PR.
