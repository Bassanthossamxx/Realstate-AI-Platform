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

**Note on search queries**: The backend uses fuzzy matching for better search results. Typos and variations in Arabic/English are automatically handled (e.g., "Cairo" vs "Cario", "دبي" vs "دبى").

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

**search_units / recommend_units**:
```json
{
  "units": [
    {
      "id": 38,
      "title_en": "Unit 38",
      "title_ar": "وحدة 38",
      "price": "3535680.00",
      "project_name_en": "cairo here",
      "project_name_ar": "هنا القاهره",
      "country_name_en": "Egypt",
      "country_name_ar": "مصر",
      "city_name_en": "Cairo",
      "city_name_ar": "القاهرة",
      "unit_type_en": "Apartment",
      "unit_type_ar": "شقة"
    }
  ]
}
```

**unit_details**:
```json
{
  "unit": {
    "id": 38,
    "title_en": "Unit 38",
    "title_ar": "وحدة 38",
    "price": "3535680.00",
    "description_en": "...",
    "description_ar": "...",
    "area_sqm": 120.5,
    "bedrooms": 2,
    "bathrooms": 2,
    "project_name_en": "cairo here",
    "project_name_ar": "هنا القاهره",
    "country_name_en": "Egypt",
    "country_name_ar": "مصر",
    "city_name_en": "Cairo",
    "city_name_ar": "القاهرة",
    "unit_type_en": "Apartment",
    "unit_type_ar": "شقة",
    "features": [
      { "id": 1, "name_en": "Pool", "name_ar": "مسبح" }
    ]
  }
}
```

**project_details**:
```json
{
  "project": {
    "id": 1,
    "title_en": "cairo here",
    "title_ar": "هنا القاهره",
    "slug": "cairo-here",
    "country_name_en": "Egypt",
    "country_name_ar": "مصر",
    "city_name_en": "Cairo",
    "city_name_ar": "القاهرة",
    "starting_price": "2500000.00",
    "developer_name_en": "ABC Developments",
    "developer_name_ar": "شركة ABC للتطوير"
  }
}
```
Or `{ "projects": [ ... ] }` when multiple projects match.

**developer_details**: `{ "developer": { id, name_en, name_ar } }`

**compare_units**: `{ "left": { ... }, "right": { ... } }` (uses unit serialization)

**create_inquiry**: `{ "inquiry": { "created": true|false, "status": "created|missing_phone|missing_target|missing_target_and_phone|missing_unit_type" } }`

**Fallback suggestions**:
When no exact results are found, backend may include:
- `suggested_projects`: list of fallback projects (same structure as project_details)
- `suggested_units`: list of fallback units (same structure as search_units)

These should be presented to the user as "You might also like..." or similar.

Personalization signals used by the chatbot:
- recent search history
- event tracking (views, favorites, inquiries)
- recommendation snapshot

### Budget search behavior

When a user mentions a budget (e.g., "3 million"), the backend interprets this as a **flexible range** (±20%):
- Budget 3M → searches for units between 2.4M and 3.6M
- Units within this range are presented as **good matches**, not compromises

If the user explicitly says "under X" or "max X", it's treated as a hard maximum cap.

The response `message` will frame budget matches positively (e.g., "Here are great options within your budget" in Arabic or English).

**Display tips**:
- Show units sorted by price (ascending) as returned by the backend
- Highlight units closest to the stated budget
- Use the localized fields (`title_ar`, `city_name_ar`, etc.) based on `meta.language`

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
