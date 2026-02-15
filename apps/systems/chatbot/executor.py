"""Intent execution logic with ORM queries and business rules.

This module contains the IntentExecutor class responsible for:
- Executing chatbot intents (search, recommend, details, compare, inquire)
- Applying fuzzy search with PostgreSQL trigram matching
- Implementing business rules (budget ranges, approval status, active filters)
- Creating customer inquiries with proper validation
- Logging events and refreshing recommendations

Key Features:
- Bilingual support (English/Arabic)
- Budget flexibility (±20% range)
- Fuzzy matching for typos and variations
- Comprehensive error handling and logging
"""
from typing import Tuple, Dict, Any
import re
import logging

from django.db.models import Q

from apps.core.choices import ProjectStatus, UnitStatus, EventType, EntityType
from apps.units.models import Unit, UnitType
from apps.projects.models import Project
from apps.developers.models import Developer
from apps.users.models import CustomerInquiry
from apps.systems.models import ChatSession
from apps.systems.utils import log_event
from apps.systems.recommendations import refresh_customer_recommendation_snapshot
from .schemas import (
    BUDGET_RANGE_LOWER,
    BUDGET_RANGE_UPPER,
    INQUIRY_STATUS_CREATED,
    INQUIRY_STATUS_MISSING_PHONE,
    INQUIRY_STATUS_MISSING_TARGET,
    INQUIRY_STATUS_MISSING_BOTH,
    INQUIRY_STATUS_MISSING_UNIT_TYPE,
)


logger = logging.getLogger(__name__)


class IntentExecutor:
    """Executes chatbot intents with database queries.
    
    This class handles all database operations for chatbot intents including:
    - Unit search and recommendations with fuzzy matching
    - Entity detail retrieval (units, projects, developers)
    - Unit comparison
    - Customer inquiry creation and validation
    
    Attributes:
        user: The current user (authenticated or anonymous)
        session: The current chat session
    """

    # Result limits
    UNIT_SEARCH_LIMIT = 10
    PROJECT_SEARCH_LIMIT = 10
    RECOMMENDATION_LIMIT = 10

    def __init__(self, *, user, session: ChatSession):
        """
        Initialize intent executor.
        
        Args:
            user: Current user
            session: Chat session
        """
        self.user = user
        self.session = session

    # ============================================
    # PUBLIC
    # ============================================

    def execute(self, payload, message: str) -> Tuple[Dict[str, Any], Dict[str, Any]]:
        """
        Execute intent and return structured data.
        
        Args:
            payload: Intent payload with filters
            message: Original user message
            
        Returns:
            Tuple of (data dict, metadata dict)
        """
        intent = payload.intent
        filters = payload.filters or {}

        if intent == "search_units":
            units = self._search_units(filters, message)
            return {"units": units}, {"result_count": len(units)}

        if intent == "unit_details":
            unit = self._unit_details(filters, message)
            return {"unit": unit}, {"result_count": 1 if unit else 0}

        if intent == "project_details":
            data, count = self._project_details(filters, message)
            return data, {"result_count": count}

        if intent == "developer_details":
            developer = self._developer_details(filters, message)
            return {"developer": developer}, {"result_count": 1 if developer else 0}

        if intent == "recommend_units":
            # If user has filters like budget/location, treat it as search first, then supplement with recommendations
            if filters.get("budget") or filters.get("max_price") or filters.get("project_name") or filters.get("city_name"):
                units = self._search_units(filters, message)
                if units:
                    # Return search results but label intent as recommendation if needed by frontend
                    return {"units": units}, {"result_count": len(units)}
            
            units = self._recommend_units()
            return {"units": units}, {"result_count": len(units)}

        if intent == "compare_units":
            left, right = self._compare_units(filters, message)
            count = int(bool(left)) + int(bool(right))
            return {"left": left, "right": right}, {"result_count": count}

        if intent == "create_inquiry":
            return self._create_inquiry(filters, message)

        return {}, {"result_count": 0}

    # ============================================
    # SEARCH LOGIC (Fuzzy & Exact)
    # ============================================

    def _fuzzy_q(self, field: str, value: str) -> Q:
        """
        Returns a Q object for fuzzy + exact matching.
        
        Combines exact substring matching (icontains) with trigram similarity
        for handling typos and variations in both Arabic and English.
        
        Args:
            field: Django ORM field path (e.g., 'project__title_en')
            value: Search value
            
        Returns:
            Q object for filtering
        """
        if not value:
            return Q()
        return Q(**{f"{field}__icontains": value}) | Q(**{f"{field}__trigram_similar": value})

    def _search_units(self, filters, message: str):
        """
        Search for units based on filters with fuzzy matching.
        
        Applies comprehensive filters including:
        - Location (city, country)
        - Project and developer names
        - Unit type and features
        - Price range (budget with ±20% flexibility or hard max_price)
        - Area range (min/max square meters)
        - General query matching across multiple fields
        
        Args:
            filters: Dict of search filters from intent extraction
            message: Original user message for fallback matching
            
        Returns:
            List of serialized unit dicts (up to UNIT_SEARCH_LIMIT)
        """
        qs = Unit.objects.select_related(
            "project", "project__country", "project__city", "developer", "unit_type"
        ).filter(status=UnitStatus.APPROVED, is_active=True)

        # Default ordering is by price ascending
        qs = qs.order_by("original_price")

        city = self._as_text(filters.get("city_name"))
        if city:
            qs = qs.filter(
                self._fuzzy_q("project__city__name_en", city)
                | self._fuzzy_q("project__city__name_ar", city)
            )

        country = self._as_text(filters.get("country_name"))
        if country:
            qs = qs.filter(
                self._fuzzy_q("project__country__name_en", country)
                | self._fuzzy_q("project__country__name_ar", country)
            )

        project_name = self._as_text(filters.get("project_name"))
        if project_name:
            qs = qs.filter(
                self._fuzzy_q("project__title_en", project_name)
                | self._fuzzy_q("project__title_ar", project_name)
                | Q(project__slug__icontains=project_name)
            )

        project_slug = self._as_text(filters.get("project_slug"))
        if project_slug:
            qs = qs.filter(project__slug__icontains=project_slug)

        developer_name = self._as_text(filters.get("developer_name"))
        if developer_name:
            qs = qs.filter(
                self._fuzzy_q("developer__name_en", developer_name)
                | self._fuzzy_q("developer__name_ar", developer_name)
                | Q(developer__slug__icontains=developer_name)
            )

        feature_ids = self._safe_int_list(filters.get("feature_ids"))
        if feature_ids:
            qs = qs.filter(features__id__in=feature_ids)

        feature_name = self._as_text(filters.get("feature_name"))
        if feature_name:
            qs = qs.filter(
                self._fuzzy_q("features__name_en", feature_name)
                | self._fuzzy_q("features__name_ar", feature_name)
            )

        unit_type_name = self._as_text(filters.get("unit_type_name"))
        if unit_type_name:
            qs = qs.filter(
                self._fuzzy_q("unit_type__name_en", unit_type_name)
                | self._fuzzy_q("unit_type__name_ar", unit_type_name)
            )

        min_price = self._safe_float(filters.get("min_price"))
        if min_price is not None:
            qs = qs.filter(original_price__gte=min_price)

        max_price = self._safe_float(filters.get("max_price"))
        if max_price is not None:
            qs = qs.filter(original_price__lte=max_price)
        
        budget = self._safe_float(filters.get("budget"))
        if budget is not None:
            # If explicit budget is "around X", provide a range (±20%)
            lower = budget * BUDGET_RANGE_LOWER
            upper = budget * BUDGET_RANGE_UPPER
            qs = qs.filter(original_price__gte=lower, original_price__lte=upper)

        min_area = self._safe_float(filters.get("min_area"))
        if min_area is not None:
            qs = qs.filter(area_sqm__gte=min_area)
        if min_area is not None:
            qs = qs.filter(area_sqm__gte=min_area)

        max_area = self._safe_float(filters.get("max_area"))
        if max_area is not None:
            qs = qs.filter(area_sqm__lte=max_area)

        query = self._extract_query(filters, message)
        if query:
            qs = qs.filter(
                self._fuzzy_q("title_en", query)
                | self._fuzzy_q("title_ar", query)
                | self._fuzzy_q("project__title_en", query)
                | self._fuzzy_q("project__title_ar", query)
                | Q(project__slug__icontains=query)
                | self._fuzzy_q("project__country__name_en", query)
                | self._fuzzy_q("project__country__name_ar", query)
                | self._fuzzy_q("project__city__name_en", query)
                | self._fuzzy_q("project__city__name_ar", query)
                | self._fuzzy_q("developer__name_en", query)
                | self._fuzzy_q("developer__name_ar", query)
                | Q(developer__slug__icontains=query)
            )

        return [
            {
                "id": u.id,
                "title_en": u.title_en,
                "title_ar": u.title_ar,
                "price": str(u.original_price),
                "area_sqm": u.area_sqm,
                "project_name_en": u.project.title_en if u.project else None,
                "project_name_ar": u.project.title_ar if u.project else None,
                "country_name_en": getattr(getattr(u.project, "country", None), "name_en", None),
                "country_name_ar": getattr(getattr(u.project, "country", None), "name_ar", None),
                "city_name_en": getattr(getattr(u.project, "city", None), "name_en", None),
                "city_name_ar": getattr(getattr(u.project, "city", None), "name_ar", None),
                "unit_type_en": u.unit_type.name_en if u.unit_type else None,
                "unit_type_ar": u.unit_type.name_ar if u.unit_type else None,
            }
            for u in qs[:self.UNIT_SEARCH_LIMIT]
        ]

    def _unit_details(self, filters, message: str):
        unit_id = self._safe_int(filters.get("unit_id"))
        if unit_id:
            u = Unit.objects.filter(
                id=unit_id,
                status=UnitStatus.APPROVED,
                is_active=True,
            ).select_related("project", "unit_type").prefetch_related("features").first()
            return self._serialize_unit_detail(u) if u else None

        unit_name = self._as_text(filters.get("unit_name"))
        if not unit_name:
            unit_name = self._extract_unit_name_from_message(message)
        if not unit_name:
            unit_name = self._extract_query(filters, message)
        if not unit_name:
            return None

        u = Unit.objects.filter(
            status=UnitStatus.APPROVED,
            is_active=True,
        ).select_related("project", "unit_type").prefetch_related("features").filter(
            self._fuzzy_q("title_en", unit_name)
            | self._fuzzy_q("title_ar", unit_name)
        ).first()
        return self._serialize_unit_detail(u) if u else None

    def _project_details(self, filters, message: str):
        project_id = self._safe_int(filters.get("project_id"))
        if project_id:
            p = Project.objects.filter(
                id=project_id,
                status=ProjectStatus.APPROVED,
                is_active=True,
            ).select_related("country", "city", "developer").first()
            if not p:
                return {"project": None}, 0
            return {"project": self._serialize_project(p)}, 1

        projects = self._search_projects(filters, message)
        if len(projects) == 1:
            return {"project": projects[0]}, 1
        if projects:
            return {"projects": projects}, len(projects)
        return {"project": None}, 0

    def _search_projects(self, filters, message: str):
        qs = (
            Project.objects.select_related("country", "city", "developer")
            .filter(status=ProjectStatus.APPROVED, is_active=True)
        )

        country = self._as_text(filters.get("country_name"))
        if country:
            qs = qs.filter(
                self._fuzzy_q("country__name_en", country)
                | self._fuzzy_q("country__name_ar", country)
            )

        city = self._as_text(filters.get("city_name"))
        if city:
            qs = qs.filter(
                self._fuzzy_q("city__name_en", city)
                | self._fuzzy_q("city__name_ar", city)
            )

        developer_name = self._as_text(filters.get("developer_name"))
        if developer_name:
            qs = qs.filter(
                self._fuzzy_q("developer__name_en", developer_name)
                | self._fuzzy_q("developer__name_ar", developer_name)
                | Q(developer__slug__icontains=developer_name)
            )

        project_name = self._as_text(filters.get("project_name"))
        if not project_name:
            project_name = self._extract_project_name_from_message(message)
        if project_name:
            qs = qs.filter(
                self._fuzzy_q("title_en", project_name)
                | self._fuzzy_q("title_ar", project_name)
                | Q(slug__icontains=project_name)
            )

        project_slug = self._as_text(filters.get("project_slug"))
        if project_slug:
            qs = qs.filter(slug__icontains=project_slug)

        query = self._extract_query(filters, message)
        if query:
            qs = qs.filter(
                self._fuzzy_q("title_en", query)
                | self._fuzzy_q("title_ar", query)
                | Q(slug__icontains=query)
                | self._fuzzy_q("country__name_en", query)
                | self._fuzzy_q("country__name_ar", query)
                | self._fuzzy_q("city__name_en", query)
                | self._fuzzy_q("city__name_ar", query)
                | self._fuzzy_q("developer__name_en", query)
                | self._fuzzy_q("developer__name_ar", query)
                | Q(developer__slug__icontains=query)
            )

        rows = list(qs.order_by("-created_at")[:self.PROJECT_SEARCH_LIMIT])
        return [self._serialize_project(row) for row in rows]

    def _developer_details(self, filters, message: str):
        developer_id = self._safe_int(filters.get("developer_id"))
        if developer_id:
            d = Developer.objects.filter(id=developer_id).first()
            if d:
                return {
                    "id": d.id,
                    "name_en": d.name_en,
                    "name_ar": d.name_ar,
                }

        developer_slug = self._as_text(filters.get("developer_slug"))
        developer_name = self._as_text(filters.get("developer_name"))
        query = developer_slug or developer_name or self._extract_query(filters, message)
        if not query:
            return None

        d = Developer.objects.filter(
            Q(name_en__icontains=query)
            | Q(name_ar__icontains=query)
            | Q(slug__icontains=query)
        ).first()
        if not d:
            return None

        return {
            "id": d.id,
            "name_en": d.name_en,
            "name_ar": d.name_ar,
        }

    def _recommend_units(self):
        """
        Get personalized unit recommendations for user.
        
        Returns:
            List of recommended unit dicts
        """
        snapshot = refresh_customer_recommendation_snapshot(self.user)
        unit_ids = list(getattr(snapshot, "recommendation_unit_ids", []) or [])
        if not unit_ids:
            logger.info("No recommendations available for user %s", self.user.id)
            return []

        # Fetch the unit objects manually to preserve order/sort if needed, or just by ID
        qs = (
            Unit.objects.filter(id__in=unit_ids, status=UnitStatus.APPROVED, is_active=True)
            .select_related("project", "project__country", "project__city", "developer", "unit_type")
        )
        # Convert to list and serialize
        rows = list(qs)
        # Sort by the original order in unit_ids (if provided)
        # Create a mapping first
        order_map = {uid: idx for idx, uid in enumerate(unit_ids)}
        rows.sort(key=lambda row: order_map.get(row.id, 9999))
        return [self._serialize_unit(row) for row in rows[:self.RECOMMENDATION_LIMIT]]

    def _create_inquiry(self, filters, message):
        """
        Create customer inquiry for human support.
        
        Args:
            filters: Extracted filters
            message: User message
            
        Returns:
            Tuple of (data dict, metadata dict) with inquiry status
        """
        phone = self._extract_phone(filters, message)
        project = self._find_project(filters, message)
        unit = self._find_unit(filters, message)

        # Case 1: Missing both phone and target
        has_target = bool(project or unit)
        if not phone and not has_target:
            return (
                {"inquiry": {"created": False, "status": INQUIRY_STATUS_MISSING_BOTH}},
                {"result_count": 0},
            )
            
        # Case 2: Missing only phone
        if not phone:
            return (
                {"inquiry": {"created": False, "status": INQUIRY_STATUS_MISSING_PHONE}},
                {"result_count": 0},
            )
            
        # Case 3: Missing only target
        if not has_target:
            return {
                "inquiry": {
                    "created": False,
                    "status": INQUIRY_STATUS_MISSING_TARGET,
                    "phone_masked": self._mask_phone(phone),
                }
            }, {"result_count": 0}

        unit_type = self._find_unit_type(filters, unit, project)
        if not unit_type and not project and not unit:
            return {
                "inquiry": {
                    "created": False,
                    "status": INQUIRY_STATUS_MISSING_UNIT_TYPE,
                    "phone_masked": self._mask_phone(phone),
                }
            }, {"result_count": 0}

        # Create inquiry with error handling
        try:
            inquiry = CustomerInquiry.objects.create(
                customer=self.user if getattr(self.user, "is_authenticated", False) else None,
                phone=phone,
                message=message.strip(),
                interested_in=unit_type if unit_type else None,
                project=project,
                unit_id=unit.id if unit else None,
            )
            logger.info(
                f"Created inquiry {inquiry.id} for user {self.user.id if self.user else 'anonymous'} "
                f"with phone {self._mask_phone(phone)}"
            )
        except Exception as e:
            logger.error(f"Failed to create inquiry: {e}")
            return {
                "inquiry": {
                    "created": False,
                    "status": "error",
                    "error": "Failed to create inquiry",
                }
            }, {"result_count": 0}

        # Log inquiry event
        target_entity = EntityType.PROJECT if project else EntityType.UNIT
        target_id = project.id if project else (unit.id if unit else None)
        try:
            log_event(
                user=self.user,
                user_agent="",
                event_type=EventType.INQUIRY,
                entity_type=target_entity,
                entity_id=target_id,
                metadata={
                    "inquiry_id": inquiry.id,
                    "project_id": project.id if project else None,
                    "unit_id": unit.id if unit else None,
                    "source": "chatbot",
                },
            )
        except Exception as e:
            logger.warning(f"Failed to log inquiry event: {e}")

        return {
            "inquiry": {
                "created": True,
                "status": INQUIRY_STATUS_CREATED,
                "contact_eta_hours": 24,
                "phone_masked": self._mask_phone(phone),
                "project": self._serialize_project(project) if project else None,
                "unit": self._serialize_unit(unit) if unit else None,
                "unit_type": {
                    "id": unit_type.id,
                    "name_en": unit_type.name_en,
                    "name_ar": unit_type.name_ar,
                } if unit_type else None,
            }
        }, {"result_count": 1}

    def _find_project(self, filters, message: str):
        project_id = self._safe_int(filters.get("project_id"))
        if project_id:
            return Project.objects.filter(
                id=project_id,
                status=ProjectStatus.APPROVED,
                is_active=True,
            ).select_related("country", "city", "developer").first()

        project_slug = self._as_text(filters.get("project_slug"))
        if project_slug:
            return (
                Project.objects.filter(status=ProjectStatus.APPROVED, is_active=True)
                .select_related("country", "city", "developer")
                .filter(slug__icontains=project_slug)
                .first()
            )

        project_name = self._as_text(filters.get("project_name"))
        if not project_name:
            project_name = self._extract_project_name_from_message(message)
        query = project_name or self._extract_query(filters, message)
        if not query:
            return None

        return (
            Project.objects.filter(status=ProjectStatus.APPROVED, is_active=True)
            .select_related("country", "city", "developer")
            .filter(
                Q(title_en__icontains=query)
                | Q(title_ar__icontains=query)
                | Q(slug__icontains=query)
            )
            .first()
        )

    def _find_unit(self, filters, message: str):
        unit_id = self._safe_int(filters.get("unit_id"))
        if unit_id:
            return Unit.objects.filter(
                id=unit_id,
                status=UnitStatus.APPROVED,
                is_active=True,
            ).select_related("project", "project__country", "project__city", "developer", "unit_type").first()

        unit_name = self._as_text(filters.get("unit_name"))
        query = unit_name or self._extract_query(filters, message)
        if not query:
            return None

        return (
            Unit.objects.filter(status=UnitStatus.APPROVED, is_active=True)
            .select_related("project", "project__country", "project__city", "developer", "unit_type")
            .filter(
                Q(title_en__icontains=query)
                | Q(title_ar__icontains=query)
                | Q(project__title_en__icontains=query)
                | Q(project__title_ar__icontains=query)
            )
            .first()
        )

    def _find_unit_type(self, filters, unit, project):
        if unit and unit.unit_type:
            return unit.unit_type

        unit_type_id = self._safe_int(filters.get("unit_type_id"))
        if unit_type_id:
            return UnitType.objects.filter(id=unit_type_id).first()

        unit_type_name = self._as_text(filters.get("unit_type_name"))
        if unit_type_name:
            return UnitType.objects.filter(
                Q(name_en__icontains=unit_type_name) | Q(name_ar__icontains=unit_type_name)
            ).first()

        if project:
            unit = (
                Unit.objects.filter(project=project, status=UnitStatus.APPROVED, is_active=True)
                .select_related("unit_type")
                .first()
            )
            if unit:
                return unit.unit_type
        return None

    def _serialize_project(self, p: Project | None) -> dict | None:
        if not p:
            return None
        return {
            "id": p.id,
            "slug": p.slug,
            "title_en": p.title_en,
            "title_ar": p.title_ar,
            "country_name_en": getattr(getattr(p, "country", None), "name_en", None),
            "country_name_ar": getattr(getattr(p, "country", None), "name_ar", None),
            "city_name_en": getattr(getattr(p, "city", None), "name_en", None),
            "city_name_ar": getattr(getattr(p, "city", None), "name_ar", None),
            "starting_price": str(p.starting_price),
        }

    def _serialize_unit(self, u: Unit | None) -> dict | None:
        if not u:
            return None
        return {
            "id": u.id,
            "title_en": u.title_en,
            "title_ar": u.title_ar,
            "price": str(u.original_price),
            "project_name_en": u.project.title_en if u.project else None,
            "project_name_ar": u.project.title_ar if u.project else None,
        }

    def _extract_query(self, filters, message: str) -> str:
        query = self._as_text(filters.get("query"))
        if query:
            return query
        text = self._as_text(message)
        if not text:
            return ""

        lowered = text.lower()
        keyword_patterns = [
            r"country\s+([a-z0-9\s\-]+)",
            r"city\s+([a-z0-9\s\-]+)",
            r"developer\s+([a-z0-9\s\-]+)",
            r"project\s+([a-z0-9\s\-]+)",
            r"unit\s+([a-z0-9\s\-]+)",
            r"in\s+([a-z0-9\s\-]+)",
            r"مشروع\s+([^\n\r]+)",
            r"مدينة\s+([^\n\r]+)",
            r"بلد\s+([^\n\r]+)",
            r"دولة\s+([^\n\r]+)",
            r"وحدة\s+([^\n\r]+)",
            r"مطو\w+\s+([^\n\r]+)",
        ]
        for pattern in keyword_patterns:
            match = re.search(pattern, lowered)
            if match:
                return match.group(1).strip()[:120]

        return text[:120]

    @staticmethod
    def _extract_project_name_from_message(message: str | None) -> str:
        if not message:
            return ""
        match = re.search(r"مشروع\s+([^\n\r]+)", message)
        if match:
            return match.group(1).strip()
        match = re.search(r"project\s+(.+)$", message, re.IGNORECASE)
        if match:
            return match.group(1).strip()
        return ""

    def _extract_phone(self, filters, message: str) -> str | None:
        phone = self._as_text(filters.get("phone"))
        if phone:
            return phone
        user_phone = getattr(self.user, "phone", None)
        if user_phone:
            return str(user_phone)
        match = re.search(r"\+?\d{8,15}", message or "")
        if match:
            return match.group(0)
        return None

    @staticmethod
    def _mask_phone(value: str) -> str:
        if not value:
            return ""
        if len(value) <= 4:
            return value
        return "*" * (len(value) - 4) + value[-4:]

    @staticmethod
    def _as_text(value) -> str:
        if value is None:
            return ""
        return str(value).strip()

    @staticmethod
    def _safe_int(value) -> int | None:
        try:
            return int(value)
        except (TypeError, ValueError):
            return None

    @staticmethod
    def _safe_int_list(value) -> list[int]:
        if isinstance(value, list):
            parsed = []
            for item in value:
                item_val = IntentExecutor._safe_int(item)
                if item_val is not None:
                    parsed.append(item_val)
            return parsed
        if isinstance(value, str):
            items = [item.strip() for item in value.split(",")]
            parsed = []
            for item in items:
                item_val = IntentExecutor._safe_int(item)
                if item_val is not None:
                    parsed.append(item_val)
            return parsed
        return []

    @staticmethod
    def _safe_float(value) -> float | None:
        try:
            return float(value)
        except (TypeError, ValueError):
            return None

    def _serialize_project(self, p: Project):
        return {
            "id": p.id,
            "title_en": p.title_en,
            "title_ar": p.title_ar,
            "slug": p.slug,
            "country_name_en": getattr(getattr(p, "country", None), "name_en", None),
            "country_name_ar": getattr(getattr(p, "country", None), "name_ar", None),
            "city_name_en": getattr(getattr(p, "city", None), "name_en", None),
            "city_name_ar": getattr(getattr(p, "city", None), "name_ar", None),
            "starting_price": str(p.starting_price),
            "developer_name_en": p.developer.name_en if p.developer else None,
            "developer_name_ar": p.developer.name_ar if p.developer else None,
        }

    def _serialize_unit(self, u: Unit):
        return {
            "id": u.id,
            "title_en": u.title_en,
            "title_ar": u.title_ar,
            "price": str(u.original_price),
            "project_name_en": u.project.title_en if u.project else None,
            "project_name_ar": u.project.title_ar if u.project else None,
            "country_name_en": getattr(getattr(u.project, "country", None), "name_en", None),
            "country_name_ar": getattr(getattr(u.project, "country", None), "name_ar", None),
            "city_name_en": getattr(getattr(u.project, "city", None), "name_en", None),
            "city_name_ar": getattr(getattr(u.project, "city", None), "name_ar", None),
            "unit_type_en": u.unit_type.name_en if u.unit_type else None,
            "unit_type_ar": u.unit_type.name_ar if u.unit_type else None,
        }

    def _serialize_unit_detail(self, u: Unit | None) -> dict | None:
        if not u:
            return None
        base = self._serialize_unit(u)
        base.update({
            "description_en": u.description_en,
            "description_ar": u.description_ar,
            "area_sqm": u.area_sqm,
            "bedrooms": u.bedrooms,
            "bathrooms": u.bathrooms,
            "features": [
                {
                    "id": f.id,
                    "name_en": f.name_en,
                    "name_ar": f.name_ar,
                }
                for f in u.features.all()
            ],
            # Ensure these are present if not already in base (depending on implementation evolution)
            "unit_type_en": u.unit_type.name_en if u.unit_type else None,
            "unit_type_ar": u.unit_type.name_ar if u.unit_type else None,
        })
        return base

    @staticmethod
    def _extract_unit_name_from_message(message: str | None) -> str:
        if not message:
            return ""
        match = re.search(r"unit\s+(.+)$", message, re.IGNORECASE)
        if match:
            return match.group(1).strip()
        return ""

    def _compare_units(self, filters, message: str):
        left_id = self._safe_int(filters.get("left_id"))
        right_id = self._safe_int(filters.get("right_id"))

        left_name = self._as_text(filters.get("left_name"))
        right_name = self._as_text(filters.get("right_name"))

        if not left_name or not right_name:
            match = re.search(r"compare\s+(.+?)\s+and\s+(.+)", message or "", re.IGNORECASE)
            if match:
                left_name = left_name or match.group(1).strip()
                right_name = right_name or match.group(2).strip()

        left = self._find_unit_by_identifier(left_id, left_name)
        right = self._find_unit_by_identifier(right_id, right_name)
        return (
            self._serialize_unit(left) if left else None,
            self._serialize_unit(right) if right else None,
        )

    def _find_unit_by_identifier(self, unit_id: int | None, name: str | None):
        """Find unit by ID or name with fuzzy matching support."""
        if unit_id:
            return Unit.objects.filter(
                id=unit_id,
                status=UnitStatus.APPROVED,
                is_active=True,
            ).first()
        if not name:
            return None
        # Use fuzzy matching for better name-based unit discovery
        return Unit.objects.filter(
            status=UnitStatus.APPROVED,
            is_active=True,
        ).filter(
            self._fuzzy_q("title_en", name) | self._fuzzy_q("title_ar", name)
        ).first()
