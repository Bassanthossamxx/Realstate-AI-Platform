---
name: Backend Completion Plan
overview: "Complete the missing backend modules for the 21 Real Estate Platform: Projects, Units, Developer Portal, Approval Workflow, Search API, Favorites, and infrastructure improvements (pagination, rate limiting, bug fixes)."
todos:
  - id: projects-model
    content: Create Project and ProjectGallery models in apps/projects/models.py with all required fields, relationships, and approval workflow fields
    status: in_progress
  - id: units-model
    content: Create Unit, UnitGallery, and PaymentPlan models in apps/units/models.py with all required fields and relationships
    status: pending
  - id: favorites-model
    content: Add Favorite model to apps/users/models.py with unique_together constraints
    status: pending
  - id: search-history-model
    content: Create SearchHistory model in apps/core/models.py or new apps/search/models.py
    status: pending
  - id: update-inquiry-model
    content: Enhance CustomerInquiry model with project/unit FKs, full_name, country_code, email fields
    status: pending
  - id: projects-serializers
    content: Create ProjectSerializer, ProjectListSerializer, ProjectCreateSerializer, ProjectGallerySerializer, ProjectApprovalSerializer in apps/projects/serializers.py
    status: pending
  - id: units-serializers
    content: Create UnitSerializer, UnitListSerializer, UnitCreateSerializer, UnitGallerySerializer, PaymentPlanSerializer, UnitApprovalSerializer in apps/units/serializers.py
    status: pending
  - id: favorites-serializers
    content: Add FavoriteSerializer to apps/users/serializers.py
    status: pending
  - id: search-serializers
    content: Create SearchResultSerializer and SearchHistorySerializer
    status: pending
  - id: projects-views
    content: Create ProjectViewSet with filtering, search, pagination, featured action, and ProjectApprovalViewSet in apps/projects/views.py
    status: pending
  - id: units-views
    content: Create UnitViewSet with filtering, search, pagination, UnitApprovalViewSet, and ProjectUnitsView in apps/units/views.py
    status: pending
  - id: developer-portal-views
    content: Create DeveloperProjectsViewSet and DeveloperUnitsViewSet with auto-pending logic
    status: pending
  - id: favorites-views
    content: Create FavoriteViewSet with custom actions for add/remove unit/project
    status: pending
  - id: search-views
    content: Create SearchView, SearchSuggestionsView, and SearchHistoryViewSet
    status: pending
  - id: comparison-views
    content: Create CompareUnitsView and CompareProjectsView
    status: pending
  - id: areas-featured-views
    content: Create AreaViewSet and FeaturedPropertiesView
    status: pending
  - id: projects-urls
    content: Create apps/projects/urls.py with all project routes including approval endpoints
    status: pending
  - id: units-urls
    content: Update apps/units/urls.py with all unit routes including approval and project units endpoints
    status: pending
  - id: developer-portal-urls
    content: Add developer portal routes to apps/developers/urls.py or create new file
    status: pending
  - id: search-urls
    content: Add search routes to apps/core/urls.py or create apps/search/urls.py
    status: pending
  - id: comparison-urls
    content: Add comparison routes to apps/core/urls.py
    status: pending
  - id: areas-featured-urls
    content: Add areas and featured properties routes to apps/core/urls.py
    status: pending
  - id: favorites-urls
    content: Add favorites routes to apps/users/urls.py
    status: pending
  - id: fix-inquiry-typo
    content: "Fix customer inquiry URL typo: change 'inqury' to 'inquiry' in apps/users/customer_urls.py and all references"
    status: pending
  - id: projects-permissions
    content: "Implement project permissions: public read, developer CRUD own (pending), staff/manager CRUD all, manager/superuser delete/approve"
    status: pending
  - id: units-permissions
    content: Implement unit permissions following same pattern as projects
    status: pending
  - id: developer-owner-permission
    content: Create IsDeveloperOwner permission class for developer portal
    status: pending
  - id: pagination-config
    content: Add DEFAULT_PAGINATION_CLASS and PAGE_SIZE to REST_FRAMEWORK in config/settings.py
    status: pending
  - id: rate-limiting-config
    content: Add DEFAULT_THROTTLE_CLASSES and DEFAULT_THROTTLE_RATES to REST_FRAMEWORK in config/settings.py
    status: pending
  - id: filter-backends-config
    content: Add django-filter to requirements.txt and configure DEFAULT_FILTER_BACKENDS
    status: pending
  - id: slug-generation
    content: Implement auto-slug generation in Project model save() method
    status: pending
  - id: reference-generation
    content: Implement auto-reference generation for Unit model
    status: pending
  - id: approval-workflow-logic
    content: "Implement approval workflow: auto-pending for developers, auto-approved for staff/manager, approval endpoints"
    status: pending
  - id: search-logic
    content: Implement full-text search across Projects, Units, Developers, Cities, Countries with unified results
    status: pending
  - id: create-migrations
    content: Create Django migrations for all new models and field additions
    status: pending
  - id: model-tests
    content: Write unit tests for Project, Unit, Favorite, SearchHistory models
    status: pending
  - id: api-tests
    content: Write API endpoint tests for authentication, permissions, filtering, search, pagination, approval workflow
    status: pending
  - id: update-swagger
    content: Verify all new endpoints are properly documented in Swagger/OpenAPI via drf-spectacular
    status: pending
  - id: update-api-docs
    content: Update docs/FRONTEND_API_REFERENCE.md with all new endpoints, request/response examples, filtering parameters
    status: pending
isProject: false
---

# Backend Completion Plan for 21 Real Estate Platform

## Overview

This plan implements the critical missing business logic modules: Projects, Units, Developer Portal with approval workflow, Search API, User Favorites, and infrastructure improvements.

## Architecture Decisions

- **Gallery**: Separate models (`ProjectGallery`, `UnitGallery`) with FK relationships
- **Payment Plan**: Separate `PaymentPlan` model with FK to Unit
- **Location**: Text fields (`location`, `location_ar`) + JSON field (`location_coordinates`) for map integration
- **Master Plan**: Single image file field on Project model
- **Status Badge**: Text fields (`status_badge`, `status_badge_ar`)

## Implementation Phases

### Phase 1: Core Models & Migrations (Critical)

#### 1.1 Projects Model (`apps/projects/models.py`)

Create `Project` model with fields:

- Basic: `name`, `name_ar`, `slug` (unique, auto-generated), `description`, `description_ar`
- Relationships: `developer` (FK), `country` (FK), `city` (FK, optional), `consultant` (FK to Developer, optional)
- Location: `location`, `location_ar`, `location_coordinates` (JSONField)
- Status: `status` (choices: upcoming/ongoing/completed), `completion_date`, `delivery_year`, `delivery_year_ar`
- Media: `image`, `master_plan` (ImageField)
- Badges: `status_badge`, `status_badge_ar`
- Pricing: `starting_price`, `average_price`, `currency`, `has_offers`
- JSON fields: `features_json` (view, view_ar, property_types, property_types_ar, area_range, area_range_ar, down_payment, down_payment_ar, installments, installments_ar)
- Approval: `approval_status` (choices: pending/approved/rejected), `approved_by` (FK, nullable), `approved_at` (DateTimeField, nullable)
- Timestamps: `created_at`, `updated_at`
- Relationships: `amenities` (M2M to Feature), reverse FK to Unit

Create `ProjectGallery` model:

- `project` (FK), `image` (ImageField), `order` (IntegerField, default=0), `created_at`

#### 1.2 Units Model (`apps/units/models.py`)

Create `Unit` model with fields:

- Basic: `reference` (unique), `name`, `name_ar`, `description`, `description_ar`
- Relationships: `project` (FK), `property_type` (FK to UnitType)
- Pricing: `price`, `currency`
- Specifications: `area`, `bedrooms`, `bathrooms`, `parking_spaces`, `floor`, `view`, `view_ar`
- Status: `status` (choices: available/sold/reserved/upcoming)
- Media: `image`
- Approval: `approval_status`, `approved_by`, `approved_at`
- Timestamps: `created_at`, `updated_at`
- Relationships: `features` (M2M to Feature), `payment_plan` (FK, optional)

Create `UnitGallery` model:

- `unit` (FK), `image` (ImageField), `order` (IntegerField, default=0), `created_at`

Create `PaymentPlan` model:

- `unit` (FK), `name`, `name_ar`, `down_payment`, `installments_count`, `installment_amount`, `currency`, `details` (JSONField), `created_at`

#### 1.3 User Favorites Model (`apps/users/models.py`)

Add `Favorite` model:

- `user` (FK), `unit` (FK, nullable), `project` (FK, nullable)
- `created_at`
- Meta: `unique_together` on (`user`, `unit`) and (`user`, `project`)
- Validation: at least one of `unit` or `project` must be set

#### 1.4 Search History Model (`apps/core/models.py` or new `apps/search/models.py`)

Create `SearchHistory` model:

- `user` (FK, nullable for anonymous), `query` (CharField), `results_count` (IntegerField), `created_at`

#### 1.5 Update CustomerInquiry Model (`apps/users/models.py`)

Enhance existing model:

- Add `project` (FK, nullable), `unit` (FK, nullable)
- Add `full_name`, `country_code`, `email` fields
- Keep `project_id`, `unit_id` for backward compatibility (deprecated)

### Phase 2: Serializers

#### 2.1 Projects Serializers (`apps/projects/serializers.py`)

- `ProjectSerializer`: Full serializer with nested developer, country, city, amenities
- `ProjectListSerializer`: Lightweight for list views
- `ProjectCreateSerializer`: For creation with validation
- `ProjectGallerySerializer`: For gallery images
- `ProjectApprovalSerializer`: For approval/rejection actions

#### 2.2 Units Serializers (`apps/units/serializers.py`)

- `UnitSerializer`: Full serializer with nested project, property_type, features, payment_plan
- `UnitListSerializer`: Lightweight for list views
- `UnitCreateSerializer`: For creation with validation
- `UnitGallerySerializer`: For gallery images
- `PaymentPlanSerializer`: For payment plan details
- `UnitApprovalSerializer`: For approval/rejection actions

#### 2.3 Favorites Serializers (`apps/users/serializers.py`)

- `FavoriteSerializer`: With nested unit/project details

#### 2.4 Search Serializers (`apps/core/serializers.py` or new file)

- `SearchResultSerializer`: Generic serializer for search results
- `SearchHistorySerializer`: For user search history

### Phase 3: Views & ViewSets

#### 3.1 Projects Views (`apps/projects/views.py`)

- `ProjectViewSet`: Full CRUD with filtering, search, pagination
  - Custom actions: `featured`, `pending` (dashboard)
  - Filtering: country, city, location, status, developer, has_offers, min_price, max_price, currency
  - Search: name, name_ar, description, description_ar
  - Slug-based retrieve: `get_object()` override
- `ProjectApprovalViewSet`: Approval/rejection endpoints (manager/staff)
- `ProjectInquiryView`: POST endpoint for project-specific inquiries

#### 3.2 Units Views (`apps/units/views.py`)

- `UnitViewSet`: Full CRUD with filtering, search, pagination
  - Custom action: `pending` (dashboard)
  - Filtering: project, property_type, status, min_price, max_price, currency, min_area, max_area, bedrooms, bathrooms, country, city
  - Search: name, name_ar, description, description_ar, reference
- `UnitApprovalViewSet`: Approval/rejection endpoints
- `UnitInquiryView`: POST endpoint for unit-specific inquiries
- `ProjectUnitsView`: GET endpoint for `/api/projects/{id}/units/`

#### 3.3 Developer Portal Views (`apps/developers/views.py` or new `apps/developer_portal/views.py`)

- `DeveloperProjectsViewSet`: CRUD for developer's own projects
  - Filtered queryset: `developer.user == request.user.developer`
  - Auto-set `approval_status='pending'` on create/update
- `DeveloperUnitsViewSet`: CRUD for developer's own units
  - Same filtering and auto-pending logic

#### 3.4 Favorites Views (`apps/users/views.py`)

- `FavoriteViewSet`: List, create, delete favorites
  - Custom actions: `add_unit`, `remove_unit`, `add_project`, `remove_project`

#### 3.5 Search Views (`apps/core/views.py` or new `apps/search/views.py`)

- `SearchView`: POST endpoint for general search
- `SearchSuggestionsView`: GET endpoint for search suggestions
- `SearchHistoryViewSet`: GET/DELETE for user search history

#### 3.6 Comparison Views (`apps/core/views.py` or new file)

- `CompareUnitsView`: GET endpoint comparing multiple units
- `CompareProjectsView`: GET endpoint comparing multiple projects

#### 3.7 Areas Views (`apps/core/views.py`)

- `AreaViewSet`: List/retrieve cities with `appear_on_home_page=True`

#### 3.8 Featured Properties View (`apps/core/views.py`)

- `FeaturedPropertiesView`: GET endpoint returning featured projects and units

### Phase 4: URLs & Routing

#### 4.1 Projects URLs (`apps/projects/urls.py`)

- Router for `ProjectViewSet`: `/api/projects/`
- Custom routes: `/api/projects/featured/`, `/api/projects/{id}/inquiry/`
- Approval routes: `/api/dashboard/projects/{id}/approve/`, `/api/dashboard/projects/{id}/reject/`, `/api/dashboard/projects/pending/`

#### 4.2 Units URLs (`apps/units/urls.py`)

- Router for `UnitViewSet`: `/api/units/`
- Custom route: `/api/units/{id}/inquiry/`
- Project units: `/api/projects/{id}/units/`
- Approval routes: `/api/dashboard/units/{id}/approve/`, `/api/dashboard/units/{id}/reject/`, `/api/dashboard/units/pending/`

#### 4.3 Developer Portal URLs (`apps/developers/urls.py` or new file)

- Routes: `/api/developer/me/projects/`, `/api/developer/me/units/`

#### 4.4 Search URLs (`apps/core/urls.py` or new file)

- Routes: `/api/search/`, `/api/search/suggestions/`, `/api/search/history/`

#### 4.5 Comparison URLs (`apps/core/urls.py`)

- Routes: `/api/compare/units/`, `/api/compare/projects/`

#### 4.6 Areas URLs (`apps/core/urls.py`)

- Router for `AreaViewSet`: `/api/areas/`

#### 4.7 Featured Properties URL (`apps/core/urls.py`)

- Route: `/api/properties/featured/`

#### 4.8 Favorites URLs (`apps/users/urls.py`)

- Router for `FavoriteViewSet`: `/api/user/favorites/`

#### 4.9 Fix Customer Inquiry URL Typo

- Update `apps/users/customer_urls.py`: Change `/api/customer/inqury/` to `/api/customer/inquiry/`
- Update all references in views, serializers, and documentation

### Phase 5: Permissions

#### 5.1 Project Permissions (`apps/projects/permissions.py` or use `apps/core/permissions.py`)

- Public: List, retrieve
- Developer: CRUD own projects (auto-pending)
- Staff/Manager: CRUD all projects
- Manager/Superuser: Delete, approve/reject

#### 5.2 Unit Permissions (`apps/units/permissions.py` or use core)

- Same pattern as projects

#### 5.3 Developer Portal Permissions

- `IsDeveloperOwner`: Check developer owns the project/unit

### Phase 6: Infrastructure

#### 6.1 Pagination (`config/settings.py`)

Add to `REST_FRAMEWORK`:

```python
'DEFAULT_PAGINATION_CLASS': 'rest_framework.pagination.PageNumberPagination',
'PAGE_SIZE': 20
```

#### 6.2 Rate Limiting (`config/settings.py`)

Add to `REST_FRAMEWORK`:

```python
'DEFAULT_THROTTLE_CLASSES': [
    'rest_framework.throttling.AnonRateThrottle',
    'rest_framework.throttling.UserRateThrottle'
],
'DEFAULT_THROTTLE_RATES': {
    'anon': '100/hour',
    'user': '1000/hour'
}
```

#### 6.3 Filtering Backends

Add `django-filter` to requirements.txt and configure in `REST_FRAMEWORK`:

```python
'DEFAULT_FILTER_BACKENDS': [
    'django_filters.rest_framework.DjangoFilterBackend',
    'rest_framework.filters.SearchFilter',
    'rest_framework.filters.OrderingFilter'
]
```

### Phase 7: Validation & Business Logic

#### 7.1 Slug Generation

- Auto-generate slugs from `name_en` in Project model `save()` method
- Ensure uniqueness with suffix if needed

#### 7.2 Reference Generation

- Auto-generate unique references for Units (format: `UNIT-{project_id}-{sequential}`)

#### 7.3 Approval Workflow Logic

- On developer create/update: set `approval_status='pending'`
- On staff/manager create: set `approval_status='approved'`
- Public querysets filter: `approval_status='approved'`
- Approval action: set `approved_by`, `approved_at`, `approval_status='approved'`

#### 7.4 Search Logic

- Full-text search across Projects, Units, Developers, Cities, Countries
- Return unified results with type indicators
- Store search history for authenticated users

### Phase 8: Testing

#### 8.1 Model Tests

- Project/Unit model validation tests
- Slug/reference uniqueness tests
- Approval workflow tests

#### 8.2 API Tests

- Endpoint authentication tests
- Permission tests (public, developer, staff, manager)
- Filtering and search tests
- Pagination tests
- Approval workflow tests

### Phase 9: Documentation Updates

#### 9.1 Swagger/OpenAPI

- All new endpoints auto-documented via drf-spectacular
- Add tags: Projects, Units, Developer Portal, Search, Favorites

#### 9.2 API Reference (`docs/FRONTEND_API_REFERENCE.md`)

- Document all new endpoints
- Request/response examples
- Filtering parameters
- Permission requirements

## File Structure

```
apps/
├── projects/
│   ├── models.py          # Project, ProjectGallery
│   ├── serializers.py     # All project serializers
│   ├── views.py           # ProjectViewSet, ProjectApprovalViewSet
│   ├── urls.py            # Project routes
│   └── admin.py           # Admin registration
├── units/
│   ├── models.py          # Unit, UnitGallery, PaymentPlan (add to existing)
│   ├── serializers.py     # All unit serializers (add to existing)
│   ├── views.py           # UnitViewSet, UnitApprovalViewSet (add to existing)
│   ├── urls.py            # Unit routes (update existing)
│   └── admin.py           # Admin registration
├── users/
│   ├── models.py          # Add Favorite model, enhance CustomerInquiry
│   ├── serializers.py     # Add FavoriteSerializer (update existing)
│   ├── views.py           # Add FavoriteViewSet (update existing)
│   └── customer_urls.py   # Fix typo: inqury -> inquiry
├── developers/
│   └── views.py           # Add DeveloperProjectsViewSet, DeveloperUnitsViewSet
├── core/
│   ├── models.py          # Add SearchHistory (or create apps/search/)
│   ├── views.py           # Add SearchView, CompareViews, AreaViewSet, FeaturedPropertiesView
│   └── urls.py            # Add search, compare, areas, featured routes
config/
└── settings.py            # Add pagination, throttling, filter backends
```

## Dependencies to Add

- `django-filter`: For advanced filtering capabilities

## Migration Strategy

1. Create migrations for all new models
2. Create data migration to set existing data `approval_status='approved'` (if any)
3. Run migrations in order: Projects → Units → Favorites → SearchHistory → CustomerInquiry updates

## Priority Order

1. **Critical**: Projects model + API, Units model + API
2. **High**: Developer portal endpoints, Approval workflow
3. **High**: Search API
4. **Medium**: User favorites, Pagination & rate limiting, Project/Unit inquiry endpoints
5. **Low**: Comparison endpoints, Special offers (optional)
6. **Bug Fix**: Customer inquiry URL typo

