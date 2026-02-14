# Chatbot Frontend Integration Guide

This guide is for website/mobile/dashboard frontend developers using the chatbot APIs.

## Endpoints

1. Customer chat (website/app)
- `POST /api/chat/`
- Auth: `Bearer` token (customer user)

2. Dashboard chat history (staff/manager/superuser)
- `GET /api/dashboard/customers/chat-history/`
- Auth: `Bearer` token (staff+)

## 1) Customer Chat API

### Request

```json
{
  "message": "show me studios in egypt",
  "session_id": 14
}
```

Fields:
- `message` (required): user message text.
- `session_id` (optional): pass existing session to continue chat context.
  - If omitted, backend creates a new session automatically.

### Response shape

```json
{
  "message": "I found matching units...",
  "intent": "search_units",
  "data": {
    "units": [],
    "cards": []
  },
  "meta": {
    "session_id": 14,
    "language": "en"
  }
}
```

Important:
- `message`: ready-to-render support text.
- `intent`: detected intent for current turn.
- `data`: structured payload for UI components.
- `meta.session_id`: always persist this on frontend for next turns.
- `meta.language`: current response language.

## Language behavior

- Arabic user message -> Arabic response.
- English user message -> English response.
- Neutral message (no clear Arabic/English letters) keeps current session language.

## Main intents you should support in UI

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

## Cards rendering

`data.cards` contains unified cards for quick UI rendering:
- unit card: `type=unit`, `title`, `subtitle`, `price`
- project card: `type=project`, `title`, `subtitle`, `price`
- developer card: `type=developer`, `title`, `slug`
- article card: `type=article`, `title`, `subtitle`

Use `cards` for compact chat UI. Use full objects in `data` for details pages.

## Inquiry flow (multi-turn)

When user asks for human support, bot uses `intent=create_inquiry`.

Required business fields:
- phone
- target (`project` or `unit`)
- unit type (direct or inferred)

Flow:
1. Bot may return missing status (example: `missing_target`, `missing_phone`).
2. Next user message can complete missing info.
3. Bot auto-continues pending inquiry and creates it when enough data exists.
4. Success response includes `created=true` and call SLA (within 24 hours).

Frontend recommendation:
- Do not reset `session_id` during inquiry flow.
- Keep sending user text normally; backend completes pending inquiry state.

## 2) Dashboard Chat History API

### Request

`GET /api/dashboard/customers/chat-history/?sessions_limit=20&messages_limit=100`

Optional query params:
- `user_id`
- `session_id`
- `sessions_limit` (default 20, max 100)
- `messages_limit` (default 100, max 500)
- `from` (ISO datetime)
- `to` (ISO datetime)

### Response shape

```json
[
  {
    "session_id": 14,
    "user_id": 3,
    "user_full_name": "testcustomer",
    "user_email": "demo1@test.com",
    "language": "en",
    "created_at": "2026-02-14T18:00:00Z",
    "updated_at": "2026-02-14T18:10:00Z",
    "total_messages": 12,
    "returned_messages": 10,
    "messages": [
      {
        "id": 100,
        "role": "customer",
        "original_role": "user",
        "content": "need human help",
        "intent": null,
        "created_at": "2026-02-14T18:01:00Z"
      },
      {
        "id": 101,
        "role": "ai",
        "original_role": "assistant",
        "content": "Sure. To create the inquiry...",
        "intent": "create_inquiry",
        "created_at": "2026-02-14T18:01:02Z"
      }
    ]
  }
]
```

Dashboard tips:
- Use `role` for chat bubble style (`customer` vs `ai`).
- Use `intent` for admin tagging/filtering.
- Use `total_messages` vs `returned_messages` to show truncation.

## Swagger

Swagger now includes:
- chat endpoint behavior notes + request/response examples.
- dashboard chat history usage notes + response example.

Open Swagger at `/` and check:
- `Website/App - Customer -> Customer chatbot`
- `Dashboard - Customer -> List customer chatbot history (staff+)`
