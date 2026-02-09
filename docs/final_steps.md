# Real-state Final Steps Roadmap

## 1) Units: Models + Endpoints "DONE"
- Build full unit models with required attributes.
- Implement endpoints for:
  - Dashboard (staff/manager/superuser)
  - Developer portal (developer-owned units)
  - Website/app (public list + detail)
- Support search and filters on units.
- Return in unit responses:
  - `project_id`, `project_name_en`, `project_name_ar`
  - `developer_name_en`, `developer_name_ar` , `developer_id`
- sorting based on price and popular in future and newest and oldest and same in projects
Alright. Reset.
### UNIT (Final Table Specification)

---

#### Identity & Relations

| Field         | Type    | Required | Notes                               |
| ------------- | ------- | -------- | ----------------------------------- |
| project_id    | FK      | REQ      | Related project                     |
| developer_id  | FK      | REQ      | Developer                           |
| unit_type_id  | FK      | REQ      | Office / Commercial / Medical / etc |
| is_resale     | Boolean | REQ      | true = resale, false = new          |
| purchase_type | Enum    | REQ      | see choices below                   |

**purchase_type – CHOICES**

* `developer` → من المطور
* `individual` → من فرد

---

#### Titles & Descriptions (Bilingual)

| Field          | Type   | Required |
| -------------- | ------ | -------- |
| title_en       | String | REQ      |
| title_ar       | String | REQ      |
| description_en | Text   | REQ      |
| description_ar | Text   | REQ      |

---

#### Unit Details

| Field         | Type    | Required |
| ------------- | ------- | -------- |
| area_sqm      | Decimal | REQ      |
| bedrooms      | Integer | OPT      |
| bathrooms     | Integer | OPT      |
| parking_slots | Integer | OPT      |

---

#### Pricing & Offers

| Field            | Type    | Required | Notes        |
| ---------------- | ------- | -------- | ------------ |
| original_price   | Decimal | REQ      | Base price   |
| has_offer        | Boolean | REQ      | true / false |
| offer_percentage | Integer | OPT      | 0–100        |
| offer_price      | Decimal | OPT      | Calculated   |
| down_payment     | Decimal | OPT      |              |

---

#### Installment & Maintenance (Same Structure)

### Structure (JSON object)

```json
{
  "plan": "monthly | quarterly | half_year | yearly",
  "amount": number
}
```

| Field       | Required |
| ----------- | -------- |
| installment | REQ      |
| maintenance | OPT      |

**plan – CHOICES**

* `monthly` → شهري
* `quarterly` → ربع سنوي
* `half_year` → نصف سنوي
* `yearly` → سنوي

---

####  Delivery & Finishing

| Field            | Type    | Required | Notes            |
| ---------------- | ------- | -------- | ---------------- |
| finishing_status | Enum    | REQ      | see choices      |
| delivery_year    | Integer | OPT      | NULL if finished |
| delivery_type    | Enum    | OPT      | luxury level     |

**finishing_status – CHOICES**

* `finished` → تشطيب كامل وجاهز
* `still` → تحت الإنشاء

**delivery_type – CHOICES**

* `luxury` → لوكس
* `super_luxury` → سوبر لوكس

📌 **Rule**

* If `finishing_status = finished` → `delivery_year = NULL`
* Frontend displays **"Finished / جاهز"** instead of year

---

#### Media as done in before return url and store in db

| Field          | Type     | Required | Notes       |
| -------------- | -------- | -------- | ----------- |
| cover_image    | Image    | REQ      | WebP only   |
| gallery_images | Relation | OPT      | Many images |
| video_url      | URL      | OPT      |             |

---

#### Features 

| Field    | Type | Required |
| -------- | ---- | -------- |
| features | M2M  | OPT      |

Examples (bilingual):

* Club House → كلوب هاوس
* Swimming Pool → حمام سباحة
* Gym & Spa → جيم وسبا
* Commercial Mall → مول تجاري
* Kids Area → منطقة أطفال
* Medical Units → وحدات طبية
* Administrative Units → وحدات إدارية

---

#### SEO & Metadata

| Field | Type | Required |
| ----- | ---- | -------- |
| meta  | JSON | OPT      |

Example:

```json
{
  "title_en": "",
  "title_ar": "",
  "description_en": "",
  "description_ar": ""
}
```

---

####  Status & Audit

| Field      | Type     | Required |
| ---------- | -------- | -------- |
| status     | Enum     | REQ      |
| created_at | Datetime | REQ      |
| updated_at | Datetime | REQ      |
created by | dattime|req|

and status will be approved or pending or rejected and as done in projects if developer who posted it will be pending else approved and have endpoint review as done same in projects okay 

**status – CHOICES**

* `pending` → قيد المراجعة
* `approved` → معتمد
* `rejected` → مرفوض

---
also use our vaslidation core.validations.py and choices.py and storage.py and models.py and media_views.py so we not repeat any code and only build the model in units models.py so them we talk about building serailiazar and views and url and update doc 




## 2) Global Search + Search History "DONE"
- Implement search across units, projects, and developers for home page.
- Store search history:
  - Authenticated users: save per user.
  - Public users: save per IP (or session identifier).

## 3) Behavior Tracking for using in dashbaoard to see customer and any guest events tracking based on access token or ip address or any other way and will be used in Recommendation system too "DONE"
- Track customer/public sessions to gather signals.
- Define what events to capture (views, clicks, favorites, inquiries,searching, etc.).
Discover tracking system context
and have endpoint in dashboard "customers/events" under Dashboard - Customer

## 4) Audit System (Staff/Developer Actions)
- Track actions by developers, staff, and managers.
- Expose audit logs only to managers.
- Ensure the log shows who did what and when.

## 5) Favorites / Likes endpoints (customer) "DONE"
- Allow customers to like projects and units.
- Provide endpoints:
  - Add favorite & List favorites & Remove favorite

## 6) Compare System "Done"
- Enable comparison for units (unit vs unit).
- Enable comparison for projects (project vs project).
- Restrict comparisons to same type only.

## 7) Special Offers Units endpoint "DONE"
- Add endpoint to return units with a sale/offer flag.

## 8) Resell Units endpoint "DONE"
- Add endpoint to return units marked for resale.

## 9) Documentation Split 
- add final units endpoints when finish in `FRONTEND_API_REFERENCE.md`.
- other systems "compare,search , favourite , .." documentation to `FRONTE+ND_API_REFERENCE_systems.md`.

## 10) Rec/Chat Service (Django only vs FastAPI)

#### option 1 : Django only (same DB, fastest to ship)
- **Data models**: `EventLog`, `SearchHistory`, `RecommendationCache` (optional).
- **Event capture**: log `search`, `view_project`, `view_unit`, `favorite`, `inquiry`.
- **Recommendation logic**:
  - Start with rule-based scoring (recent views, popular by city, shared features , similar project and area and feature , similar starting price or price).
  - Add a simple batch job (daily) to precompute recommendations per user.
- **Chatbot flow "arabic and english"**:
  1) Receive question.
  2) Query DB for relevant projects/units/developers.
  3) Build a prompt with the top results and user context.
  4) Call OpenAI‑4o and return a structured response.
- **Optional semantic search**: use pgvector in the same DB to store embeddings.

#### option 2 : FastAPI service (single DB, scalable)
- **Django still owns DB writes**: `EventLog` + `SearchHistory` saved in Django.
- **FastAPI read-only**: connects to the same DB for retrieval + analytics.
- **Recommendation logic**:
  - FastAPI runs heavier ranking or ML models.
  - Can add a background worker to refresh recommendations.
- **Chatbot flow**:
  1) FastAPI receives question.
  2) Reads DB + embeddings (pgvector) for relevant context.
  3) Calls OpenAI‑4o and returns the answer.
- **Pros/cons**:
  - Pros: independent scaling, easier ML stack.
  - Cons: extra service to deploy/monitor.
