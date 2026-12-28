# Real Estate AI Platform — Backend

Django REST backend for an Egyptian real-estate marketplace. It powers the public website (developers, projects, units), customer features, role-based admin dashboards, a **personalized unit recommendation engine**, and a **bilingual (Arabic/English) AI chatbot** that answers from live listing data instead of guessing.

**Stack:** Python · Django 6 · Django REST Framework · PostgreSQL (pg_trgm, unaccent) · SimpleJWT · OpenAI API · drf-spectacular · Docker · Gunicorn · DigitalOcean


---

## Backend

### Domain model

```
Developer ──< Project ──< Unit >── UnitType
                │           │
          ProjectImage   UnitImage, Features
Customer ──< Favorite, Inquiry, SearchHistory, EventLog, ChatSession ──< ChatMessage
```

- **Listings:** developers, projects and units, with public SEO-friendly slug pages, special offers, resale units and side-by-side unit comparison.
- **Content:** countries, cities, homepage sliders, ads, features and Markdown articles.
- **Bilingual data:** English and Arabic fields with dedicated validators for each language.

### Roles and permissions

Six roles on a custom email-based user model: **superuser, manager, staff, developer, content creator, customer**.

- Every endpoint is **authenticated by default**; public read endpoints opt out explicitly.
- Reusable permission classes (`IsCustomer`, `IsDeveloper`, `IsStaffOrHigher`, `IsManagerOrSuperadmin` …) keep access rules out of the views.
- Dashboard user management is scoped by role, so each role only sees the users it is allowed to manage.

### Content workflow

- Projects and units follow a **pending → approved** review flow before they appear publicly.
- **Soft delete with restore**, so removed listings can be recovered.

### Search and filtering

- **Global search** across projects and units, with per-customer search history.
- **Fuzzy matching** using PostgreSQL **trigram similarity** (`pg_trgm`) plus `unaccent`, so typos and Arabic/English spelling variations still match.
- Shared filter helpers for price, area, city, developer, unit type and features, with optimized queries (`select_related` / `prefetch_related`) and pagination.

### Security and reliability

- JWT access and refresh tokens with **refresh-token rotation and blacklisting**.
- **Rate limiting:** 60 requests/min for anonymous users, 600/min for authenticated users.
- Strict input validation: phone numbers, URLs, coordinates, payment-plan JSON, and real image checks (not just the file extension).
- Media files are stored through a **custom database storage backend**, so the app needs no external file storage.

---

## AI

### 1. Bilingual chatbot (`POST /api/chat/`)

A three-step pipeline. The LLM understands the request and writes the reply, but **all data comes from the database**, so answers stay grounded in real listings.

```
User message (EN / AR / mixed)
   │
   ▼
1. IntentExtractor ── OpenAI (JSON mode) ──► { intent, confidence, filters }
   │
   ▼
2. IntentExecutor ── Django ORM only ──► units / projects / developers / recommendations / inquiry
   │
   ▼
3. ResponseGenerator ── OpenAI ──► answer in the user's language, using ONLY the returned data
```

- **8 intents:** search units, recommend units, unit details, project details, developer details, compare units, create inquiry, general question.
- **Filter extraction:** city, developer, project, unit type, price range, area, features. A spoken budget such as "around 3 million" becomes a ±20% price range.
- **Confidence thresholds:** low-confidence requests get a clarifying question instead of a wrong answer.
- **Conversation memory:** recent messages, the customer's profile, recent searches, activity and recommendations are added to the context.
- **Lead capture:** the bot can create a sales inquiry from the chat. It detects human-support requests in both languages ("call me", "تواصل معي") and asks for any missing details (unit, phone) across turns.
- **Graceful fallbacks:** when nothing matches, it suggests related projects and units; when the LLM fails, it returns a safe bilingual fallback message.
- **Observability:** every message is stored with its intent, filters, latency and fallback flag, and staff can review full chat sessions from the dashboard.

### 2. Recommendation engine (`GET /api/units/recommendation/`)

- Learns each customer's preferences from weighted activity: **favorites (5) > inquiries (4) > comparisons (3) > unit views (2)**.
- Builds a profile of preferred price, area and other attributes, then **scores and ranks units** against it.
- Stores results as **recommendation snapshots** that refresh weekly, and shares them with the chatbot so both give consistent suggestions.

---

## Project structure

```
config/                 # settings, URLs, WSGI/ASGI
apps/
├── users/              # custom user, roles, auth, favorites, inquiries, dashboard users
├── developers/         # real-estate developers
├── projects/           # projects, images, review & restore
├── units/              # units, unit types, offers, resale, comparison, recommendations API
├── core/               # locations, content, permissions, validation, filters, DB media storage
└── systems/            # global search, event tracking, recommendation engine
    └── chatbot/        # client · intent · executor · responder · context · service
docs/                   # SRS, ERD, auth design, API reference, chatbot docs
```

## Main endpoints

| Area | Endpoints |
|---|---|
| Auth | `/api/auth/register/` · `login/` · `logout/` · `refresh/` · `me/` |
| Listings | `/api/developers/` · `/api/projects/` · `/api/units/` · `/api/units/offers/` · `/api/units/resale/` |
| Customer | `/api/customer/favorites/` · `/api/customer/inqury/` · `/api/customer/compare/units/` |
| AI | `POST /api/chat/` · `/api/units/recommendation/` |
| Search | `/api/search/` · `/api/search/history/` |
| Dashboard | `/api/dashboard/...` (users, chat sessions, customer events) |

Swagger UI is served at `/`; the OpenAPI schema is at `/api/schema/`.

## Getting started

```bash
git clone https://github.com/Bassanthossamxx/Realstate-AI-Platform.git
cd Realstate-AI-Platform
cp .env.example .env
```

| Variable | Description |
|---|---|
| `DATABASE_URL` | PostgreSQL connection URL (required) |
| `SECRET_KEY` | Django secret key |
| `DEBUG` | `True` locally, `False` in production |
| `ALLOWED_HOSTS` | Comma-separated hosts |
| `CORS_ALLOW_ALL_ORIGINS` | `True` locally, `False` in production |
| `OPENAI_API_KEY` | Required for the chatbot |
| `OPENAI_MODEL` | Default `gpt-4o` |
| `OPENAI_TIMEOUT_SECONDS` | Default `12` |

**Run with Docker**

```bash
docker compose up --build
```

**Or locally**

```bash
python -m venv venv && source venv/bin/activate
pip install -r requirements.txt
python manage.py migrate      # also enables pg_trgm and unaccent
python manage.py createsuperuser
python manage.py runserver
```

## Deployment (DigitalOcean App Platform)

- The Dockerfile is production-ready (Gunicorn, dependency caching) and binds to the `PORT` that App Platform provides.
- Set `DATABASE_URL`, `SECRET_KEY` and `OPENAI_API_KEY` in DigitalOcean, with `DEBUG=False`, your domain in `ALLOWED_HOSTS` and `CORS_ALLOW_ALL_ORIGINS=False`.
- Optional Gunicorn tuning: `WEB_CONCURRENCY` (default 4) and `GUNICORN_TIMEOUT` (default 120).
- Run `python manage.py migrate` as a release command.

## Docs

The [`docs/`](docs/) folder contains the SRS, ERD, auth and permissions design, frontend API reference, and chatbot integration and maintenance guides.
