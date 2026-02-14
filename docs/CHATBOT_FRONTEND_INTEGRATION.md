# Chatbot Frontend Integration

This guide covers the public chatbot endpoint and dashboard history endpoints for frontend teams.

## Endpoints

Customer chat (website/app):
- `POST /api/chat/`
- Auth: `Bearer` token (customer user)

Dashboard chat history (staff/manager/superuser):
- `GET /api/dashboard/customers/chat-history/`
- `GET /api/dashboard/chat/<session_id>/`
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
- `session_id` (optional): pass an existing session to keep context. If omitted, the backend creates a new session.

### Response

```json
{
  "message": "I found matching units. Would you like details?",
  "intent": "search_units",
  "data": {
    "units": []
  },
  "meta": {
    "session_id": 14,
    "language": "en",
    "confidence": 0.82,
    "result_count": 0,
    "latency_ms": 420,
    "fallback": false
  }
}
```

Important:
- `message`: ready-to-render response text.
- `intent`: detected intent for the current turn.
- `data`: structured payload for UI rendering.
- `meta.session_id`: store this and send it with the next user message.
- `meta.language`: active session language (`en` or `ar`).
- `meta.confidence`: intent confidence.
- `meta.result_count`: number of matches when applicable.
- `meta.fallback`: `true` when the service used the generic error response.

### Session rules

- If you omit `session_id`, the backend creates a new session and returns `meta.session_id`.
- Use the same `session_id` to preserve context and recent messages.

### Language switching

- Arabic script in the message sets the session language to `ar`.
- English letters in the message set the session language to `en`.
- Neutral messages (no Arabic/English letters) keep the current session language.

### Intent data shapes

Depending on `intent`, `data` includes:
- `search_units`: `{ "units": [ { id, title_en, title_ar, price, project_name_en, project_name_ar } ] }`
- `unit_details`: `{ "unit": { id, title_en, title_ar, price } }`
- `project_details`: `{ "project": { id, title_en, title_ar, starting_price } }` or `{ "projects": [ ... ] }`
- `developer_details`: `{ "developer": { id, name_en, name_ar } }`
- `recommend_units`: `{ "units": [ ... ] }` (personalized using recommendations + event history)
- `compare_units`: `{ "left": { ... }, "right": { ... } }`
- `create_inquiry`: `{ "inquiry": { "created": true|false, "status": "created|missing_phone|missing_target|missing_target_and_phone|missing_unit_type" } }`

When no exact results are found, backend may include suggestions:
- `suggested_projects`: list of fallback projects
- `suggested_units`: list of fallback units

Personalization signals used by the chatbot:
- recent search history
- event tracking (views, favorites, inquiries)
- recommendation snapshot

### Low-confidence behavior

If the classifier is unsure, you may receive:
- `intent: "general_question"`
- `meta.low_confidence: true`
The message will ask the user to clarify.

## 2) Dashboard Chat History APIs

### List sessions

`GET /api/dashboard/customers/chat-history/?sessions_limit=20&messages_limit=100`

Optional query params:
- `user_id`
- `session_id`
- `sessions_limit` (default 20, max 100)
- `messages_limit` (default 100, max 500)
- `from` (ISO datetime)
- `to` (ISO datetime)

### Single session

`GET /api/dashboard/chat/<session_id>/`

### Response shape (list or single session)

```json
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
    }
  ]
}
```

Dashboard tips:
- Use `role` for chat bubble style (`customer` vs `ai`).
- Use `intent` for admin tagging or filtering.
- `total_messages` vs `returned_messages` shows truncation when limits apply.

## Swagger / Interactive Testing

- Swagger UI: `/`
- Schema JSON: `/api/schema/`

Look under:
- `Website/App - Customer -> Customer chatbot`
- `Dashboard - Customer -> List customer chatbot history (staff+)`
- `Dashboard - Customer -> Retrieve a single chat session (staff+)`
