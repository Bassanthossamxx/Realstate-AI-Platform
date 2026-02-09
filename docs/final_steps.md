# Final Steps Roadmap

## 1) Units: Models + Endpoints
- Build full unit models with required attributes.
- Implement endpoints for:
  - Dashboard (staff/manager/superuser)
  - Developer portal (developer-owned units)
  - Website/app (public list + detail)
- Support search and filters on units.
- Return in unit responses:
  - `project_id`, `project_name_en`, `project_name_ar`
  - `developer_name_en`, `developer_name_ar` , `developer_id`

## 2) Global Search + Search History
- Implement search across units, projects, and developers for home page.
- Store search history:
  - Authenticated users: save per user.
  - Public users: save per IP (or session identifier).

## 3) Behavior Tracking for Recommendations
- Track customer/public sessions to gather signals for AI recommendations.
- Define what events to capture (views, clicks, favorites, inquiries, etc.).

## 4) Audit System (Staff/Developer Actions)
- Track actions by developers, staff, and managers.
- Expose audit logs only to managers.
- Ensure the log shows who did what and when.

## 5) Favorites / Likes
- Allow customers to like projects and units.
- Provide endpoints:
  - Add favorite
  - List favorites
  - Remove favorite

## 6) Compare System
- Enable comparison for units (unit vs unit).
- Enable comparison for projects (project vs project).
- Restrict comparisons to same type only.

## 7) Documentation Split
- add final units endpoints when finish in `FRONTEND_API_REFERENCE.md`.
- Move other systems "compare,search , favourite , .." documentation to `FRONTEND_API_REFERENCE_systems.md`.

## 8) Special Offers Units
- Add endpoint to return units with a sale/offer flag.

## 9) Resell Units
- Add endpoint to return units marked for resale.

## 10) Recommendation + Chatbot Research
- Research best approach to integrate a chatbot for system data.
- Decide on architecture (FastAPI service vs Django integration).
- Ensure chatbot uses superuser-level access to answer from system data.
