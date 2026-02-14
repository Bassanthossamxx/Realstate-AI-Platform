from __future__ import annotations

import json
import logging
import re
import socket
import time
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from urllib import error as url_error
from urllib import request as url_request

from django.conf import settings
from django.db.models import Count, Q
from django.utils import timezone
from jsonschema import ValidationError as JSONSchemaValidationError
from jsonschema import validate as jsonschema_validate

from apps.core.choices import EntityType, EventType, ProjectStatus, UnitStatus
from apps.core.models import Article
from apps.developers.models import Developer
from apps.projects.models import Project
from apps.systems.models import ChatMessage, ChatSession
from apps.systems.recommendations import refresh_customer_recommendation_snapshot
from apps.systems.utils import log_event
from apps.units.models import Unit, UnitType
from apps.users.models import CustomerInquiry

logger = logging.getLogger(__name__)

ALLOWED_INTENTS = {
    "search_units",
    "recommend_units",
    "unit_details",
    "project_details",
    "developer_details",
    "special_offers",
    "resell_units",
    "article_question",
    "compare_units",
    "create_inquiry",
    "change_language",
    "general_question",
}

INTENT_SCHEMA = {
    "type": "object",
    "properties": {
        "intent": {"type": "string", "enum": sorted(ALLOWED_INTENTS)},
        "confidence": {"type": "number", "minimum": 0, "maximum": 1},
        "filters": {
            "type": "object",
            "properties": {
                "language": {"type": "string", "enum": ["en", "ar"]},
                "query": {"type": "string"},
                "sort": {
                    "type": "string",
                    "enum": ["price_asc", "price_desc", "oldest", "popular", "newest"],
                },
                "limit": {"type": "integer", "minimum": 1, "maximum": 20},
                "unit_id": {"type": "integer", "minimum": 1},
                "project_id": {"type": "integer", "minimum": 1},
                "developer_id": {"type": "integer", "minimum": 1},
                "article_id": {"type": "integer", "minimum": 1},
                "left_id": {"type": "integer", "minimum": 1},
                "right_id": {"type": "integer", "minimum": 1},
                "project_slug": {"type": "string"},
                "developer_slug": {"type": "string"},
                "phone": {"type": "string"},
                "unit_type_id": {"type": "integer", "minimum": 1},
                "city_id": {"type": "integer", "minimum": 1},
                "country_id": {"type": "integer", "minimum": 1},
                "bedrooms": {"type": "integer", "minimum": 0},
                "bathrooms": {"type": "integer", "minimum": 0},
                "delivery_year": {"type": "integer", "minimum": 2000, "maximum": 2100},
                "min_price": {"type": "number", "minimum": 0},
                "max_price": {"type": "number", "minimum": 0},
                "min_area": {"type": "number", "minimum": 0},
                "max_area": {"type": "number", "minimum": 0},
                "has_offer": {"type": "boolean"},
                "is_resale": {"type": "boolean"},
                "feature_ids": {
                    "type": "array",
                    "items": {"type": "integer", "minimum": 1},
                    "maxItems": 30,
                },
            },
            # Allow extra filter aliases from model output (e.g. "developer").
            # ORM handlers parse only known keys, so unknown keys are safely ignored.
            "additionalProperties": True,
        },
        "clarification_question": {"type": "string"},
    },
    "required": ["intent", "confidence", "filters"],
    "additionalProperties": False,
}


@dataclass
class IntentPayload:
    intent: str
    confidence: float
    filters: dict[str, Any]
    clarification_question: str | None = None


class OpenAIChatClient:
    def __init__(self, api_key: str, model: str, timeout_seconds: int) -> None:
        self.api_key = api_key.strip()
        self.model = model
        self.timeout_seconds = timeout_seconds

    def chat_completion(
        self,
        *,
        messages: list[dict[str, str]],
        temperature: float,
        max_tokens: int,
        response_format: dict[str, Any] | None = None,
    ) -> str:
        if not self.api_key:
            raise RuntimeError("OPENAI_API_KEY is not configured")

        payload: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        if response_format is not None:
            payload["response_format"] = response_format

        req = url_request.Request(
            url="https://api.openai.com/v1/chat/completions",
            data=json.dumps(payload).encode("utf-8"),
            method="POST",
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
            },
        )

        try:
            with url_request.urlopen(req, timeout=self.timeout_seconds) as response:
                data = json.loads(response.read().decode("utf-8"))
        except url_error.HTTPError as exc:
            body = exc.read().decode("utf-8", errors="ignore")
            logger.error("OpenAI HTTP error status=%s body=%s", exc.code, body[:800])
            raise RuntimeError("OpenAI request failed") from exc
        except (TimeoutError, socket.timeout) as exc:
            raise TimeoutError("OpenAI request timed out") from exc
        except url_error.URLError as exc:
            if isinstance(exc.reason, socket.timeout):
                raise TimeoutError("OpenAI request timed out") from exc
            raise RuntimeError("OpenAI network request failed") from exc

        choices = data.get("choices") or []
        if not choices:
            raise RuntimeError("OpenAI returned empty choices")

        content = (choices[0].get("message") or {}).get("content", "")
        if isinstance(content, str):
            return content
        if isinstance(content, list):
            return "".join(
                str(part.get("text", "")) for part in content if isinstance(part, dict)
            )
        return str(content)


class ChatbotService:
    LOW_CONFIDENCE_THRESHOLD = 0.45
    HISTORY_LIMIT = 10
    COMPANY_OVERVIEW_EN = (
        "21 Real Estate offers units across many projects and developers in Egypt and abroad, "
        "with affordable prices and many location options."
    )
    COMPANY_OVERVIEW_AR = (
        "\u0634\u0631\u0643\u0629 21 \u0644\u0644\u0639\u0642\u0627\u0631\u0627\u062a \u0628\u062a\u0648\u0641\u0631 \u0648\u062d\u062f\u0627\u062a \u0641\u064a \u0645\u0634\u0627\u0631\u064a\u0639 \u0648\u0645\u0637\u0648\u0631\u064a\u0646 \u0645\u062a\u0639\u062f\u062f\u064a\u0646 \u062f\u0627\u062e\u0644 \u0645\u0635\u0631 \u0648\u062e\u0627\u0631\u062c\u0647\u0627\uff0c "
        "\u0628\u0623\u0633\u0639\u0627\u0631 \u0645\u0646\u0627\u0633\u0628\u0629 \u0648\u0641\u064a \u0645\u0648\u0627\u0642\u0639 \u0643\u062b\u064a\u0631\u0629."
    )

    def __init__(self, *, user, session: ChatSession, user_agent: str = "") -> None:
        self.user = user
        self.session = session
        self.user_agent = user_agent
        self.client = OpenAIChatClient(
            api_key=getattr(settings, "OPENAI_API_KEY", ""),
            model=getattr(settings, "OPENAI_MODEL", "gpt-4o"),
            timeout_seconds=getattr(settings, "OPENAI_TIMEOUT_SECONDS", 12),
        )

    def handle_user_message(self, *, message: str) -> dict[str, Any]:
        started_at = time.perf_counter()

        self._sync_session_language_from_message(message)
        self._ensure_session_title(message)

        ChatMessage.objects.create(
            session=self.session,
            role=ChatMessage.ROLE_USER,
            content=message,
            metadata={"user_agent": self.user_agent},
        )

        fallback = False

        try:
            intent_payload = self._extract_intent(message)
            forced_inquiry_followup = False
            pending_inquiry = self._get_pending_inquiry_context()
            if (
                pending_inquiry is not None
                and intent_payload.intent != "create_inquiry"
                and self._is_inquiry_followup_intent(intent_payload.intent)
            ):
                merged_filters = dict(pending_inquiry.get("filters") or {})
                merged_filters.update(intent_payload.filters or {})
                intent_payload = IntentPayload(
                    intent="create_inquiry",
                    confidence=intent_payload.confidence,
                    filters=merged_filters,
                )
                forced_inquiry_followup = True
            if (
                intent_payload.intent != "change_language"
                and intent_payload.confidence < self.LOW_CONFIDENCE_THRESHOLD
                and not forced_inquiry_followup
            ):
                fallback = True
                response = self._build_low_confidence_response(intent_payload)
            else:
                data, query_meta = self._execute_intent(intent_payload, message)
                data = self._attach_cards(intent_payload.intent, data)
                assistant_message = self._format_assistant_message(
                    intent=intent_payload.intent,
                    user_message=message,
                    data=data,
                )
                response = {
                    "message": assistant_message,
                    "intent": intent_payload.intent,
                    "data": data,
                    "meta": {
                        "session_id": self.session.id,
                        "language": self.session.language or ChatSession.LANGUAGE_EN,
                        "confidence": intent_payload.confidence,
                        "filters": intent_payload.filters,
                        **query_meta,
                    },
                }
        except TimeoutError:
            fallback = True
            response = self._build_timeout_response()
        except Exception as exc:
            logger.exception("Chatbot service failure: %s", exc)
            fallback = True
            response = self._build_internal_error_response()

        latency_ms = int((time.perf_counter() - started_at) * 1000)
        response["meta"]["latency_ms"] = latency_ms
        response["meta"]["fallback"] = fallback

        ChatMessage.objects.create(
            session=self.session,
            role=ChatMessage.ROLE_ASSISTANT,
            content=response["message"],
            intent=response["intent"],
            filters=response["meta"].get("filters"),
            latency_ms=latency_ms,
            metadata={
                "confidence": response["meta"].get("confidence"),
                "result_count": response["meta"].get("result_count"),
                "fallback": fallback,
                "inquiry": (
                    (response.get("data") or {}).get("inquiry")
                    if response.get("intent") == "create_inquiry"
                    else None
                ),
            },
        )

        self.session.save(update_fields=["updated_at"])

        logger.info(
            "chatbot session_id=%s user_id=%s intent=%s confidence=%s latency_ms=%s "
            "filters=%s response_size=%s",
            self.session.id,
            self.user.id,
            response["intent"],
            response["meta"].get("confidence"),
            latency_ms,
            response["meta"].get("filters"),
            len(json.dumps(response.get("data", {}), ensure_ascii=False)),
        )

        return response

    def _extract_intent(self, message: str) -> IntentPayload:
        history = self._recent_messages_for_llm(limit=self.HISTORY_LIMIT)
        language = self.session.language or ChatSession.LANGUAGE_EN

        system_prompt = (
            "You are an intent extractor for a real-estate chatbot. "
            "Return strict JSON only. Never include markdown. "
            "Available intents: search_units, recommend_units, unit_details, project_details, "
            "developer_details, special_offers, resell_units, article_question, compare_units, "
            "create_inquiry, change_language, general_question. "
            "Intent rules: "
            "Use project_details for project discovery/listing requests (for example projects in a country/city/developer). "
            "Use search_units for unit discovery/listing requests. "
            "Use developer_details only when the user explicitly asks about a developer profile/company. "
            "If request mentions offers/discounts use special_offers. "
            "Use create_inquiry when the user asks to be contacted, to register interest, "
            "or to submit an inquiry for a project or unit. "
            "Use compact filters with scalar values or arrays. "
            "If user asks to switch language, use change_language and set filters.language "
            "to 'en' or 'ar'. "
            "Set confidence from 0 to 1. "
            f"Current session language is '{language}'."
        )

        user_payload = {
            "session_language": language,
            "recent_messages": history,
            "user_message": message,
        }

        response_text = self.client.chat_completion(
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": json.dumps(user_payload, ensure_ascii=False)},
            ],
            temperature=0.0,
            max_tokens=260,
            # We validate against INTENT_SCHEMA locally. Using json_object avoids
            # strict server-side schema restrictions that can reject optional fields.
            response_format={"type": "json_object"},
        )

        try:
            payload = json.loads(response_text)
            jsonschema_validate(instance=payload, schema=INTENT_SCHEMA)
        except (json.JSONDecodeError, JSONSchemaValidationError) as exc:
            raise ValueError("Invalid intent payload JSON") from exc

        return IntentPayload(
            intent=payload["intent"],
            confidence=float(payload["confidence"]),
            filters=dict(payload.get("filters") or {}),
            clarification_question=payload.get("clarification_question"),
        )

    def _execute_intent(
        self,
        payload: IntentPayload,
        user_message: str,
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        intent = payload.intent
        filters = self._normalize_filters(payload.filters)
        payload.filters = filters

        if intent == "change_language":
            language = self._normalize_language(filters.get("language"))
            if language is None:
                language = self._detect_language(user_message)
            self.session.language = language
            self.session.save(update_fields=["language", "updated_at"])
            data = {"language": language}
            return data, {"result_count": 1}

        if intent == "search_units":
            rows = self._search_units(filters)
            return {"units": rows}, {"result_count": len(rows)}

        if intent == "recommend_units":
            rows = self._recommend_units(filters)
            return {"units": rows}, {"result_count": len(rows)}

        if intent == "unit_details":
            row = self._unit_details(filters)
            return {"unit": row}, {"result_count": 1 if row else 0}

        if intent == "project_details":
            if self._should_return_project_list(filters):
                rows = self._search_projects(filters)
                return {"projects": rows}, {"result_count": len(rows)}
            row = self._project_details(filters)
            if row:
                return {"project": row}, {"result_count": 1}
            rows = self._search_projects(filters)
            return {"projects": rows}, {"result_count": len(rows)}

        if intent == "developer_details":
            row = self._developer_details(filters)
            return {"developer": row}, {"result_count": 1 if row else 0}

        if intent == "special_offers":
            rows = self._special_offer_units(filters)
            return {"units": rows}, {"result_count": len(rows)}

        if intent == "resell_units":
            rows = self._resell_units(filters)
            return {"units": rows}, {"result_count": len(rows)}

        if intent == "article_question":
            rows = self._article_results(filters, user_message)
            return {"articles": rows}, {"result_count": len(rows)}

        if intent == "compare_units":
            left, right = self._compare_units(filters)
            count = int(left is not None) + int(right is not None)
            return {"left": left, "right": right}, {"result_count": count}

        if intent == "create_inquiry":
            inquiry = self._create_inquiry(filters=filters, user_message=user_message)
            return {"inquiry": inquiry}, {"result_count": int(bool(inquiry.get("created")))}

        return {"capabilities": sorted(ALLOWED_INTENTS)}, {"result_count": 0}

    def _search_units(self, filters: dict[str, Any]) -> list[dict[str, Any]]:
        qs = (
            Unit.objects.select_related(
                "project",
                "project__country",
                "project__city",
                "developer",
                "unit_type",
            )
            .prefetch_related("features")
            .filter(status=UnitStatus.APPROVED, is_active=True)
        )
        qs = self._apply_unit_filters(qs, filters)

        query = self._as_text(filters.get("query"))
        if query:
            qs = qs.filter(
                Q(title_en__icontains=query)
                | Q(title_ar__icontains=query)
                | Q(project__title_en__icontains=query)
                | Q(project__title_ar__icontains=query)
                | Q(project__slug__icontains=query)
                | Q(developer__name_en__icontains=query)
                | Q(developer__name_ar__icontains=query)
                | Q(developer__slug__icontains=query)
                | Q(unit_type__name_en__icontains=query)
                | Q(unit_type__name_ar__icontains=query)
                | Q(features__name_en__icontains=query)
                | Q(features__name_ar__icontains=query)
            )

        qs = self._apply_unit_sort(qs, filters)
        limit = self._safe_limit(filters.get("limit"), default=10, max_value=20)
        units = list(qs.distinct()[:limit])
        return [self._serialize_unit(item) for item in units]

    def _search_projects(self, filters: dict[str, Any]) -> list[dict[str, Any]]:
        qs = (
            Project.objects.select_related("developer", "country", "city")
            .prefetch_related("features")
            .filter(status=ProjectStatus.APPROVED, is_active=True)
        )
        qs = self._apply_project_filters(qs, filters)

        query = self._as_text(filters.get("query"))
        if query:
            qs = qs.filter(
                Q(title_en__icontains=query)
                | Q(title_ar__icontains=query)
                | Q(slug__icontains=query)
                | Q(developer__name_en__icontains=query)
                | Q(developer__name_ar__icontains=query)
                | Q(developer__slug__icontains=query)
                | Q(country__name_en__icontains=query)
                | Q(country__name_ar__icontains=query)
                | Q(city__name_en__icontains=query)
                | Q(city__name_ar__icontains=query)
                | Q(features__name_en__icontains=query)
                | Q(features__name_ar__icontains=query)
            )

        qs = self._apply_project_sort(qs, filters)
        limit = self._safe_limit(filters.get("limit"), default=10, max_value=20)
        projects = list(qs.distinct()[:limit])
        return [self._serialize_project(item) for item in projects]

    def _recommend_units(self, filters: dict[str, Any]) -> list[dict[str, Any]]:
        limit = self._safe_limit(filters.get("limit"), default=10, max_value=20)
        snapshot = refresh_customer_recommendation_snapshot(self.user)
        recommendation_ids = list((snapshot.recommendation_unit_ids if snapshot else []) or [])[
            :limit
        ]
        if not recommendation_ids:
            return []

        order_map = {unit_id: index for index, unit_id in enumerate(recommendation_ids)}
        rows = list(
            Unit.objects.select_related(
                "project",
                "project__country",
                "project__city",
                "developer",
                "unit_type",
            )
            .prefetch_related("features")
            .filter(id__in=recommendation_ids, status=UnitStatus.APPROVED, is_active=True)
        )
        rows.sort(key=lambda row: order_map.get(row.id, 9999))
        return [self._serialize_unit(item) for item in rows]

    def _unit_details(self, filters: dict[str, Any]) -> dict[str, Any] | None:
        qs = (
            Unit.objects.select_related(
                "project",
                "project__country",
                "project__city",
                "developer",
                "unit_type",
            )
            .prefetch_related("features")
            .filter(status=UnitStatus.APPROVED, is_active=True)
        )

        unit_id = self._safe_int(filters.get("unit_id"))
        project_slug = self._as_text(filters.get("project_slug"))

        if unit_id is not None:
            if project_slug:
                qs = qs.filter(project__slug=project_slug)
            item = qs.filter(id=unit_id).first()
            return self._serialize_unit(item) if item else None

        query = self._as_text(filters.get("query"))
        if query:
            item = qs.filter(Q(title_en__icontains=query) | Q(title_ar__icontains=query)).first()
            return self._serialize_unit(item) if item else None

        return None

    def _project_details(self, filters: dict[str, Any]) -> dict[str, Any] | None:
        qs = (
            Project.objects.select_related("developer", "country", "city")
            .prefetch_related("features")
            .filter(status=ProjectStatus.APPROVED, is_active=True)
        )

        project_id = self._safe_int(filters.get("project_id"))
        project_slug = self._as_text(filters.get("project_slug"))

        item = None
        if project_id is not None:
            item = qs.filter(id=project_id).first()
        elif project_slug:
            item = qs.filter(slug=project_slug).first()
        else:
            query = self._as_text(filters.get("query"))
            if query:
                item = qs.filter(Q(title_en__icontains=query) | Q(title_ar__icontains=query)).first()
            if item is None:
                project_name = self._first_text(filters, ["project_name", "project"])
                if project_name:
                    item = qs.filter(
                        Q(title_en__icontains=project_name)
                        | Q(title_ar__icontains=project_name)
                        | Q(slug__icontains=project_name)
                    ).first()
            if item is None:
                developer_name = self._first_text(filters, ["developer_name", "developer"])
                if developer_name:
                    item = qs.filter(
                        Q(developer__name_en__icontains=developer_name)
                        | Q(developer__name_ar__icontains=developer_name)
                        | Q(developer__slug__icontains=developer_name)
                    ).first()

        return self._serialize_project(item) if item else None

    def _developer_details(self, filters: dict[str, Any]) -> dict[str, Any] | None:
        qs = Developer.objects.all()

        developer_id = self._safe_int(filters.get("developer_id"))
        developer_slug = self._as_text(filters.get("developer_slug"))

        item = None
        if developer_id is not None:
            item = qs.filter(id=developer_id).first()
        elif developer_slug:
            item = qs.filter(slug=developer_slug).first()
        else:
            query = self._as_text(filters.get("query")) or self._first_text(
                filters, ["developer_name", "developer"]
            )
            if query:
                item = qs.filter(Q(name_en__icontains=query) | Q(name_ar__icontains=query)).first()

        if item is None:
            return None

        now = timezone.now()
        projects_qs = (
            Project.objects.filter(
                developer_id=item.id,
                status=ProjectStatus.APPROVED,
                is_active=True,
            )
            .select_related("country", "city")
            .only(
                "id",
                "slug",
                "title_en",
                "title_ar",
                "starting_price",
                "country__name_en",
                "country__name_ar",
                "city__name_en",
                "city__name_ar",
            )
            .order_by("-created_at")
        )
        units_qs = (
            Unit.objects.filter(
                developer_id=item.id,
                status=UnitStatus.APPROVED,
                is_active=True,
            )
            .select_related("project", "project__country", "project__city", "unit_type")
            .only(
                "id",
                "title_en",
                "title_ar",
                "original_price",
                "offer_price",
                "has_offer",
                "offer_start_at",
                "offer_end_at",
                "is_resale",
                "project__id",
                "project__slug",
                "project__title_en",
                "project__title_ar",
                "project__country__name_en",
                "project__country__name_ar",
                "project__city__name_en",
                "project__city__name_ar",
                "unit_type__id",
                "unit_type__name_en",
                "unit_type__name_ar",
            )
            .order_by("-has_offer", "-created_at")
        )

        active_offer_units_qs = units_qs.filter(
            has_offer=True,
            offer_start_at__lte=now,
            offer_end_at__gte=now,
        )
        unit_counts_by_project = {
            row["project_id"]: row["total"]
            for row in (
                units_qs.values("project_id")
                .annotate(total=Count("id"))
                .order_by()
            )
        }

        profile = self._serialize_developer(item) or {}
        profile["portfolio"] = {
            "projects_count": projects_qs.count(),
            "units_count": units_qs.count(),
            "active_offer_units_count": active_offer_units_qs.count(),
            "projects": [
                self._serialize_project_brief(
                    row,
                    active_units_count=unit_counts_by_project.get(row.id, 0),
                )
                for row in projects_qs[:5]
            ],
            "units": [self._serialize_unit_brief(row) for row in units_qs[:5]],
            "offer_units": [self._serialize_unit_brief(row) for row in active_offer_units_qs[:5]],
        }
        return profile

    def _special_offer_units(self, filters: dict[str, Any]) -> list[dict[str, Any]]:
        now = timezone.now()
        qs = (
            Unit.objects.select_related(
                "project",
                "project__country",
                "project__city",
                "developer",
                "unit_type",
            )
            .prefetch_related("features")
            .filter(
                status=UnitStatus.APPROVED,
                is_active=True,
                has_offer=True,
                offer_start_at__lte=now,
                offer_end_at__gte=now,
            )
        )
        qs = self._apply_unit_filters(qs, filters)
        qs = self._apply_unit_sort(qs, filters)
        limit = self._safe_limit(filters.get("limit"), default=10, max_value=20)
        return [self._serialize_unit(item) for item in qs.distinct()[:limit]]

    def _resell_units(self, filters: dict[str, Any]) -> list[dict[str, Any]]:
        qs = (
            Unit.objects.select_related(
                "project",
                "project__country",
                "project__city",
                "developer",
                "unit_type",
            )
            .prefetch_related("features")
            .filter(status=UnitStatus.APPROVED, is_active=True, is_resale=True)
        )
        qs = self._apply_unit_filters(qs, filters)
        qs = self._apply_unit_sort(qs, filters)
        limit = self._safe_limit(filters.get("limit"), default=10, max_value=20)
        return [self._serialize_unit(item) for item in qs.distinct()[:limit]]
    def _article_results(
        self,
        filters: dict[str, Any],
        user_message: str,
    ) -> list[dict[str, Any]]:
        qs = Article.objects.all().order_by("-created_at")
        article_id = self._safe_int(filters.get("article_id"))
        query = self._as_text(filters.get("query")) or user_message.strip()

        if article_id is not None:
            qs = qs.filter(id=article_id)
        elif query:
            qs = qs.filter(
                Q(title_en__icontains=query)
                | Q(title_ar__icontains=query)
                | Q(content_en_md__icontains=query)
                | Q(content_ar_md__icontains=query)
            )

        limit = self._safe_limit(filters.get("limit"), default=5, max_value=10)
        return [self._serialize_article(item) for item in qs[:limit]]

    def _compare_units(
        self,
        filters: dict[str, Any],
    ) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
        left_id = self._safe_int(filters.get("left_id"))
        right_id = self._safe_int(filters.get("right_id"))
        if left_id is None or right_id is None:
            return None, None

        qs = (
            Unit.objects.select_related(
                "project",
                "project__country",
                "project__city",
                "developer",
                "unit_type",
            )
            .prefetch_related("features")
            .filter(status=UnitStatus.APPROVED, is_active=True)
        )
        left = qs.filter(id=left_id).first()
        right = qs.filter(id=right_id).first()
        return (
            self._serialize_unit(left) if left else None,
            self._serialize_unit(right) if right else None,
        )

    def _create_inquiry(self, *, filters: dict[str, Any], user_message: str) -> dict[str, Any]:
        phone = self._first_text(filters, ["phone", "phone_number", "mobile"]) or self._as_text(
            getattr(self.user, "phone", None)
        )
        project = self._resolve_inquiry_project(filters)
        unit = self._resolve_inquiry_unit(filters, project)
        if project is None and unit is not None:
            project = getattr(unit, "project", None)

        has_target = bool(project or unit)
        if not phone and not has_target:
            return {
                "created": False,
                "status": "missing_target_and_phone",
            }
        if not phone:
            return {
                "created": False,
                "status": "missing_phone",
            }
        if not has_target:
            return {
                "created": False,
                "status": "missing_target",
                "phone_masked": self._mask_phone(phone),
            }

        unit_type = self._resolve_inquiry_unit_type(filters=filters, unit=unit, project=project)
        if unit_type is None:
            return {
                "created": False,
                "status": "missing_unit_type",
                "phone_masked": self._mask_phone(phone),
            }

        inquiry = CustomerInquiry.objects.create(
            customer=self.user if getattr(self.user, "is_authenticated", False) else None,
            phone=phone,
            message=self._first_text(filters, ["message", "note"]) or user_message.strip(),
            interested_in_id=unit_type.id,
            project_id=getattr(project, "id", None),
            unit_id=getattr(unit, "id", None),
        )

        project_ref = project or getattr(unit, "project", None)
        developer_ref = getattr(project_ref, "developer", None)
        log_event(
            user=getattr(self, "user", None),
            user_agent=self.user_agent,
            event_type=EventType.INQUIRY,
            entity_type=EntityType.PROJECT if inquiry.project_id else EntityType.UNIT,
            entity_id=inquiry.project_id or inquiry.unit_id,
            metadata={
                "inquiry_id": inquiry.id,
                "project_id": inquiry.project_id,
                "project_slug": getattr(project_ref, "slug", None),
                "developer_id": getattr(project_ref, "developer_id", None),
                "developer_slug": getattr(developer_ref, "slug", None),
                "unit_id": inquiry.unit_id,
                "unit_type_id": inquiry.interested_in_id,
                "source": "chatbot",
            },
        )

        return {
            "created": True,
            "status": "created",
            "contact_eta_hours": 24,
            "phone_masked": self._mask_phone(phone),
            "project": self._serialize_project_brief(project) if project else None,
            "unit": self._serialize_unit_brief(unit) if unit else None,
            "unit_type": {
                "name_en": getattr(unit_type, "name_en", None),
                "name_ar": getattr(unit_type, "name_ar", None),
            },
        }

    def _resolve_inquiry_project(self, filters: dict[str, Any]) -> Project | None:
        qs = (
            Project.objects.select_related("developer", "country", "city")
            .filter(status=ProjectStatus.APPROVED, is_active=True)
            .order_by("-created_at")
        )

        project_id = self._safe_int(filters.get("project_id"))
        if project_id is not None:
            return qs.filter(id=project_id).first()

        project_slug = self._as_text(filters.get("project_slug"))
        if project_slug:
            return qs.filter(slug__icontains=project_slug).first()

        project_name = self._first_text(filters, ["project_name", "project"])
        if project_name:
            row = qs.filter(
                Q(title_en__icontains=project_name)
                | Q(title_ar__icontains=project_name)
                | Q(slug__icontains=project_name)
            ).first()
            if row:
                return row

        developer_name = self._first_text(filters, ["developer_name", "developer"])
        if developer_name:
            row = qs.filter(
                Q(developer__name_en__icontains=developer_name)
                | Q(developer__name_ar__icontains=developer_name)
                | Q(developer__slug__icontains=developer_name)
            ).first()
            if row:
                return row

        query = self._as_text(filters.get("query"))
        if query:
            row = qs.filter(
                Q(title_en__icontains=query)
                | Q(title_ar__icontains=query)
                | Q(slug__icontains=query)
                | Q(developer__name_en__icontains=query)
                | Q(developer__name_ar__icontains=query)
                | Q(developer__slug__icontains=query)
            ).first()
            if row:
                return row

        return None

    def _resolve_inquiry_unit(
        self,
        filters: dict[str, Any],
        project: Project | None,
    ) -> Unit | None:
        qs = (
            Unit.objects.select_related(
                "project",
                "project__country",
                "project__city",
                "developer",
                "unit_type",
            )
            .filter(status=UnitStatus.APPROVED, is_active=True)
            .order_by("-has_offer", "original_price", "id")
        )

        unit_id = self._safe_int(filters.get("unit_id"))
        if unit_id is not None:
            scoped = qs
            if project is not None:
                scoped = scoped.filter(project_id=project.id)
            return scoped.filter(id=unit_id).first()

        unit_name = self._first_text(filters, ["unit_name"])
        if unit_name:
            scoped = qs
            if project is not None:
                scoped = scoped.filter(project_id=project.id)
            row = scoped.filter(
                Q(title_en__icontains=unit_name) | Q(title_ar__icontains=unit_name)
            ).first()
            if row:
                return row

        query = self._as_text(filters.get("query"))
        if query:
            scoped = qs
            if project is not None:
                scoped = scoped.filter(project_id=project.id)
            row = scoped.filter(
                Q(title_en__icontains=query)
                | Q(title_ar__icontains=query)
                | Q(project__title_en__icontains=query)
                | Q(project__title_ar__icontains=query)
                | Q(developer__name_en__icontains=query)
                | Q(developer__name_ar__icontains=query)
            ).first()
            if row:
                return row

        if project is not None:
            return qs.filter(project_id=project.id).first()
        return None

    def _resolve_inquiry_unit_type(
        self,
        *,
        filters: dict[str, Any],
        unit: Unit | None,
        project: Project | None,
    ) -> UnitType | None:
        if unit is not None and unit.unit_type_id:
            return getattr(unit, "unit_type", None) or UnitType.objects.filter(
                id=unit.unit_type_id
            ).first()

        unit_type_id = self._safe_int(filters.get("unit_type_id"))
        if unit_type_id is not None:
            row = UnitType.objects.filter(id=unit_type_id).first()
            if row:
                return row

        unit_type_name = self._first_text(filters, ["unit_type_name", "unit_type"])
        if unit_type_name:
            row = UnitType.objects.filter(
                Q(name_en__icontains=unit_type_name) | Q(name_ar__icontains=unit_type_name)
            ).first()
            if row:
                return row

        if project is not None:
            fallback_unit = (
                Unit.objects.select_related("unit_type")
                .filter(project_id=project.id, status=UnitStatus.APPROVED, is_active=True)
                .order_by("-has_offer", "original_price", "id")
                .first()
            )
            if fallback_unit is not None:
                return getattr(fallback_unit, "unit_type", None)

        return None

    def _apply_unit_filters(self, qs, filters: dict[str, Any]):
        project_id = self._safe_int(filters.get("project_id")) or self._safe_int(filters.get("project"))
        if project_id is not None:
            qs = qs.filter(project_id=project_id)
        else:
            project_name = self._first_text(filters, ["project_name", "project"])
            if project_name:
                qs = qs.filter(
                    Q(project__title_en__icontains=project_name)
                    | Q(project__title_ar__icontains=project_name)
                    | Q(project__slug__icontains=project_name)
                )

        developer_id = self._safe_int(filters.get("developer_id")) or self._safe_int(filters.get("developer"))
        if developer_id is not None:
            qs = qs.filter(developer_id=developer_id)
        else:
            developer_name = self._first_text(filters, ["developer_name", "developer"])
            if developer_name:
                qs = qs.filter(
                    Q(developer__name_en__icontains=developer_name)
                    | Q(developer__name_ar__icontains=developer_name)
                    | Q(developer__slug__icontains=developer_name)
                )

        unit_type_id = self._safe_int(filters.get("unit_type_id"))
        if unit_type_id is not None:
            qs = qs.filter(unit_type_id=unit_type_id)
        else:
            unit_type_name = self._first_text(filters, ["unit_type_name", "unit_type"])
            if unit_type_name:
                qs = qs.filter(
                    Q(unit_type__name_en__icontains=unit_type_name)
                    | Q(unit_type__name_ar__icontains=unit_type_name)
                )

        city_id = self._safe_int(filters.get("city_id"))
        if city_id is not None:
            qs = qs.filter(project__city_id=city_id)
        else:
            city_name = self._first_text(filters, ["city_name", "city"])
            if city_name:
                qs = qs.filter(
                    Q(project__city__name_en__icontains=city_name)
                    | Q(project__city__name_ar__icontains=city_name)
                )

        country_id = self._safe_int(filters.get("country_id"))
        if country_id is not None:
            qs = qs.filter(project__country_id=country_id)
        else:
            country_name = self._first_text(filters, ["country_name", "country"])
            if country_name:
                qs = qs.filter(
                    Q(project__country__name_en__icontains=country_name)
                    | Q(project__country__name_ar__icontains=country_name)
                )

        min_price = self._safe_float(filters.get("min_price"))
        if min_price is not None:
            qs = qs.filter(original_price__gte=min_price)

        max_price = self._safe_float(filters.get("max_price"))
        if max_price is not None:
            qs = qs.filter(original_price__lte=max_price)

        min_area = self._safe_float(filters.get("min_area"))
        if min_area is not None:
            qs = qs.filter(area_sqm__gte=min_area)

        max_area = self._safe_float(filters.get("max_area"))
        if max_area is not None:
            qs = qs.filter(area_sqm__lte=max_area)

        bedrooms = self._safe_int(filters.get("bedrooms"))
        if bedrooms is not None:
            qs = qs.filter(bedrooms=bedrooms)

        bathrooms = self._safe_int(filters.get("bathrooms"))
        if bathrooms is not None:
            qs = qs.filter(bathrooms=bathrooms)

        delivery_year = self._safe_int(filters.get("delivery_year"))
        if delivery_year is not None:
            qs = qs.filter(delivery_year=delivery_year)

        has_offer = self._safe_bool(filters.get("has_offer"))
        if has_offer is not None:
            qs = qs.filter(has_offer=has_offer)

        is_resale = self._safe_bool(filters.get("is_resale"))
        if is_resale is not None:
            qs = qs.filter(is_resale=is_resale)

        feature_ids = self._safe_int_list(filters.get("feature_ids"))
        if feature_ids:
            qs = qs.filter(features__id__in=feature_ids)
        else:
            feature_name = self._first_text(filters, ["feature_name", "feature"])
            if feature_name:
                qs = qs.filter(
                    Q(features__name_en__icontains=feature_name)
                    | Q(features__name_ar__icontains=feature_name)
                )

        return qs

    def _apply_project_filters(self, qs, filters: dict[str, Any]):
        project_id = self._safe_int(filters.get("project_id"))
        if project_id is not None:
            qs = qs.filter(id=project_id)

        project_slug = self._as_text(filters.get("project_slug"))
        if project_slug:
            qs = qs.filter(slug__icontains=project_slug)

        developer_id = self._safe_int(filters.get("developer_id")) or self._safe_int(filters.get("developer"))
        if developer_id is not None:
            qs = qs.filter(developer_id=developer_id)
        else:
            developer_name = self._first_text(filters, ["developer_name", "developer"])
            if developer_name:
                qs = qs.filter(
                    Q(developer__name_en__icontains=developer_name)
                    | Q(developer__name_ar__icontains=developer_name)
                    | Q(developer__slug__icontains=developer_name)
                )

        country_id = self._safe_int(filters.get("country_id"))
        if country_id is not None:
            qs = qs.filter(country_id=country_id)
        else:
            country_name = self._first_text(filters, ["country_name", "country"])
            if country_name:
                qs = qs.filter(
                    Q(country__name_en__icontains=country_name)
                    | Q(country__name_ar__icontains=country_name)
                )

        city_id = self._safe_int(filters.get("city_id"))
        if city_id is not None:
            qs = qs.filter(city_id=city_id)
        else:
            city_name = self._first_text(filters, ["city_name", "city"])
            if city_name:
                qs = qs.filter(
                    Q(city__name_en__icontains=city_name)
                    | Q(city__name_ar__icontains=city_name)
                )

        feature_ids = self._safe_int_list(filters.get("feature_ids"))
        if feature_ids:
            qs = qs.filter(features__id__in=feature_ids)
        else:
            feature_name = self._first_text(filters, ["feature_name", "feature"])
            if feature_name:
                qs = qs.filter(
                    Q(features__name_en__icontains=feature_name)
                    | Q(features__name_ar__icontains=feature_name)
                )

        min_price = self._safe_float(filters.get("min_price"))
        if min_price is not None:
            qs = qs.filter(starting_price__gte=min_price)

        max_price = self._safe_float(filters.get("max_price"))
        if max_price is not None:
            qs = qs.filter(starting_price__lte=max_price)

        return qs

    def _apply_project_sort(self, qs, filters: dict[str, Any]):
        sort = self._as_text(filters.get("sort"), lower=True)
        if sort == "price_asc":
            return qs.order_by("starting_price", "id")
        if sort == "price_desc":
            return qs.order_by("-starting_price", "-id")
        if sort == "oldest":
            return qs.order_by("created_at", "id")
        if sort == "popular":
            return qs.order_by("-created_at")
        return qs.order_by("-created_at")

    def _should_return_project_list(self, filters: dict[str, Any]) -> bool:
        direct_detail_keys = {"project_id", "project_slug"}
        if any(filters.get(key) not in (None, "") for key in direct_detail_keys):
            return False
        list_hint_keys = {
            "country",
            "country_name",
            "country_id",
            "city",
            "city_name",
            "city_id",
            "developer",
            "developer_name",
            "developer_id",
            "feature",
            "feature_name",
            "feature_ids",
            "min_price",
            "max_price",
            "limit",
        }
        return any(filters.get(key) not in (None, "", []) for key in list_hint_keys)

    def _apply_unit_sort(self, qs, filters: dict[str, Any]):
        sort = self._as_text(filters.get("sort"), lower=True)
        if sort == "price_asc":
            return qs.order_by("original_price", "id")
        if sort == "price_desc":
            return qs.order_by("-original_price", "-id")
        if sort == "oldest":
            return qs.order_by("created_at", "id")
        if sort == "popular":
            return qs.order_by("-view_count", "-created_at")
        return qs.order_by("-created_at")

    def _format_assistant_message(
        self,
        *,
        intent: str,
        user_message: str,
        data: dict[str, Any],
    ) -> str:
        language = self.session.language or ChatSession.LANGUAGE_EN
        return self._build_plain_text_message(
            intent=intent,
            user_message=user_message,
            data=data,
            language=language,
        )

    def _build_plain_text_message(
        self,
        *,
        intent: str,
        user_message: str,
        data: dict[str, Any],
        language: str,
    ) -> str:
        if intent in {"search_units", "recommend_units", "special_offers", "resell_units"}:
            units = data.get("units") or []
            if not units:
                return (
                    "\u0645\u0627\u0644\u0642\u064a\u062a\u0634 \u0648\u062d\u062f\u0627\u062a \u0645\u0637\u0627\u0628\u0642\u0629 \u062f\u0644\u0648\u0642\u062a\u064a. "
                    "\u0642\u0648\u0644\u064a \u0627\u0644\u0628\u0644\u062f/\u0627\u0644\u0645\u062f\u064a\u0646\u0629 \u0648\u0627\u0644\u0645\u064a\u0632\u0627\u0646\u064a\u0629 \u0648\u0623\u0646\u0627 \u0647\u0631\u0634\u062d \u0644\u0643 \u0623\u0641\u0636\u0644 \u062e\u064a\u0627\u0631\u0627\u062a."
                    if language == ChatSession.LANGUAGE_AR
                    else "I could not find matching units yet. Share country/city and budget, and I will shortlist better options."
                )
            return self._build_units_support_message(intent=intent, units=units, language=language)

        if intent == "project_details":
            project = data.get("project")
            projects = data.get("projects") or []
            if not project and not projects:
                return (
                    "\u0645\u0627\u0644\u0642\u064a\u062a\u0634 \u0645\u0634\u0627\u0631\u064a\u0639 \u0645\u0637\u0627\u0628\u0642\u0629. \u0642\u0648\u0644\u064a \u0627\u0644\u0645\u0637\u0648\u0631 \u0623\u0648 \u0627\u0644\u0645\u062f\u064a\u0646\u0629 \u0648\u0623\u0646\u0627 \u0647\u0638\u0628\u0637\u0647\u0627 \u0644\u0643."
                    if language == ChatSession.LANGUAGE_AR
                    else "I could not find matching projects. Share developer or city and I will narrow it down."
                )
            selected_project = project or projects[0]
            project_name = self._project_name(selected_project, language)
            country = self._project_country(selected_project, language) or "-"
            city = self._project_city(selected_project, language) or "-"
            start_price = self._format_price(selected_project.get("starting_price"), language)
            if project:
                return (
                    f"\u0645\u0634\u0631\u0648\u0639 {project_name} \u0641\u064a {country} - {city}. \u0627\u0644\u0623\u0633\u0639\u0627\u0631 \u062a\u0628\u062f\u0623 \u0645\u0646 {start_price}. {self._support_follow_up_question(language)}"
                    if language == ChatSession.LANGUAGE_AR
                    else f"{project_name} is in {country}, {city}. Prices start from {start_price}. {self._support_follow_up_question(language)}"
                )
            names = self._join_names(projects, language, kind="project")
            return (
                f"\u0644\u0642\u064a\u062a {len(projects)} \u0645\u0634\u0631\u0648\u0639 \u0646\u0634\u0637. \u0623\u0628\u0631\u0632\u0647\u0645: {names}. \u0645\u062b\u0644\u0627\u064b {project_name} \u0641\u064a {country} - {city}. {self._support_follow_up_question(language)}"
                if language == ChatSession.LANGUAGE_AR
                else f"I found {len(projects)} active projects. Top options: {names}. For example, {project_name} is in {country}, {city}. {self._support_follow_up_question(language)}"
            )

        if intent == "developer_details":
            developer = data.get("developer")
            if not developer:
                return (
                    "\u0645\u0634 \u0644\u0627\u0642\u064a \u0627\u0644\u0645\u0637\u0648\u0631 \u0628\u062f\u0642\u0629. \u0627\u0628\u0639\u062a\u0644\u064a \u0627\u0644\u0627\u0633\u0645 \u0628\u0634\u0643\u0644 \u0623\u0648\u0636\u062d."
                    if language == ChatSession.LANGUAGE_AR
                    else "I could not match the developer exactly. Send the name more clearly."
                )
            return self._build_developer_support_message(developer=developer, language=language)

        if intent == "unit_details":
            unit = data.get("unit")
            if not unit:
                return (
                    "\u0645\u0634 \u0644\u0627\u0642\u064a \u0648\u062d\u062f\u0629 \u0645\u0637\u0627\u0628\u0642\u0629. \u0627\u0628\u0639\u062a\u0644\u064a \u0627\u0633\u0645 \u0627\u0644\u0648\u062d\u062f\u0629 \u0623\u0648 \u0627\u0644\u0645\u0634\u0631\u0648\u0639."
                    if language == ChatSession.LANGUAGE_AR
                    else "I could not find that unit yet. Send the unit or project name."
                )
            unit_name = self._unit_name(unit, language)
            project_name = self._project_name(unit, language)
            price = self._format_price(unit.get("offer_price") or unit.get("original_price"), language)
            offer_line = self._offer_summary_line([unit], language)
            return (
                f"\u0648\u062d\u062f\u0629 {unit_name} \u062f\u0627\u062e\u0644 {project_name}. \u0627\u0644\u0633\u0639\u0631 \u0645\u0646 {price}. {offer_line} {self._support_follow_up_question(language)}"
                if language == ChatSession.LANGUAGE_AR
                else f"{unit_name} is in {project_name}. Price starts from {price}. {offer_line} {self._support_follow_up_question(language)}"
            )

        if intent == "article_question":
            articles = data.get("articles") or []
            if not articles:
                return (
                    "\u0645\u0627\u0644\u0642\u064a\u062a\u0634 \u0645\u0642\u0627\u0644\u0627\u062a \u0645\u0637\u0627\u0628\u0642\u0629."
                    if language == ChatSession.LANGUAGE_AR
                    else "I could not find matching articles."
                )
            names = self._join_names(articles, language, kind="article")
            return (
                f"\u0644\u0642\u064a\u062a {len(articles)} \u0645\u0642\u0627\u0644\u0627\u062a \u0645\u0641\u064a\u062f\u0629. \u0623\u0628\u0631\u0632 \u0627\u0644\u0639\u0646\u0627\u0648\u064a\u0646: {names}."
                if language == ChatSession.LANGUAGE_AR
                else f"I found {len(articles)} helpful articles. Top titles: {names}."
            )

        if intent == "compare_units":
            left = data.get("left")
            right = data.get("right")
            if not left or not right:
                return (
                    "\u0644\u0645 \u0623\u062a\u0645\u0643\u0646 \u0645\u0646 \u062a\u062c\u0647\u064a\u0632 \u0627\u0644\u0645\u0642\u0627\u0631\u0646\u0629. \u0627\u0628\u0639\u062a\u0644\u064a \u0627\u0633\u0645\u064a\u0646 \u0648\u062d\u062f\u0627\u062a \u0623\u0648 \u0631\u0642\u0645\u0647\u0645."
                    if language == ChatSession.LANGUAGE_AR
                    else "I could not compare units yet. Send two unit names (or IDs)."
                )
            left_name = self._unit_name(left, language)
            right_name = self._unit_name(right, language)
            return (
                f"\u062c\u0647\u0632\u062a \u0645\u0642\u0627\u0631\u0646\u0629 \u0648\u0627\u0636\u062d\u0629 \u0628\u064a\u0646 {left_name} \u0648 {right_name}. {self._support_follow_up_question(language)}"
                if language == ChatSession.LANGUAGE_AR
                else f"I prepared a clear comparison between {left_name} and {right_name}. {self._support_follow_up_question(language)}"
            )

        if intent == "create_inquiry":
            return self._build_inquiry_support_message(data=data, language=language)

        if intent == "change_language":
            return (
                "\u062a\u0645 \u062a\u063a\u064a\u064a\u0631 \u0627\u0644\u0644\u063a\u0629. \u0643\u0645\u0644 \u0627\u0644\u0645\u062f\u064a\u0646\u0629 \u0648\u0627\u0644\u0645\u064a\u0632\u0627\u0646\u064a\u0629 \u0648\u0623\u0646\u0627 \u0645\u0639\u0627\u0643."
                if language == ChatSession.LANGUAGE_AR
                else "Language updated. Share city and budget, and I will continue with you."
            )

        quick_reply = self._support_small_talk_response(user_message, language)
        if quick_reply:
            return quick_reply
        return f"{self._company_intro(language)} {self._support_follow_up_question(language)}"

    def _build_units_support_message(
        self,
        *,
        intent: str,
        units: list[dict[str, Any]],
        language: str,
    ) -> str:
        top_names = self._join_names(units[:3], language, kind="unit")
        start_price = self._format_price(self._min_effective_price(units), language)
        offer_line = self._offer_summary_line(units, language)

        if intent == "special_offers":
            return (
                f"\u0644\u0642\u064a\u062a {len(units)} \u0648\u062d\u062f\u0627\u062a \u0639\u0644\u064a\u0647\u0627 \u0639\u0631\u0648\u0636 \u0646\u0634\u0637\u0629. "
                f"\u0623\u0641\u0636\u0644 \u062a\u0631\u0634\u064a\u062d\u0627\u062a: {top_names}. "
                f"\u0627\u0644\u0623\u0633\u0639\u0627\u0631 \u062a\u0628\u062f\u0623 \u0645\u0646 {start_price}. {offer_line} "
                f"{self._support_follow_up_question(language)}"
                if language == ChatSession.LANGUAGE_AR
                else f"I found {len(units)} units with active offers. My top picks are {top_names}. Prices start from {start_price}. {offer_line} {self._support_follow_up_question(language)}"
            )
        if intent == "resell_units":
            return (
                f"\u0644\u0642\u064a\u062a {len(units)} \u0648\u062d\u062f\u0627\u062a \u0625\u0639\u0627\u062f\u0629 \u0628\u064a\u0639. "
                f"\u0623\u0641\u0636\u0644 \u0627\u0644\u062e\u064a\u0627\u0631\u0627\u062a: {top_names}. "
                f"\u0627\u0644\u0623\u0633\u0639\u0627\u0631 \u062a\u0628\u062f\u0623 \u0645\u0646 {start_price}. "
                f"{self._support_follow_up_question(language)}"
                if language == ChatSession.LANGUAGE_AR
                else f"I found {len(units)} resale units. Top options are {top_names}. Prices start from {start_price}. {self._support_follow_up_question(language)}"
            )
        if intent == "recommend_units":
            return (
                f"\u0647\u0630\u0647 \u062a\u0648\u0635\u064a\u0627\u062a\u064a \u0644\u0643: {top_names}. "
                f"\u0627\u0644\u0623\u0633\u0639\u0627\u0631 \u062a\u0628\u062f\u0623 \u0645\u0646 {start_price}. {offer_line} "
                f"{self._support_follow_up_question(language)}"
                if language == ChatSession.LANGUAGE_AR
                else f"These are my recommended units for you: {top_names}. Prices start from {start_price}. {offer_line} {self._support_follow_up_question(language)}"
            )
        return (
            f"\u0644\u0642\u064a\u062a {len(units)} \u0648\u062d\u062f\u0629 \u0645\u0637\u0627\u0628\u0642\u0629. "
            f"\u0623\u0631\u0634\u062d \u0644\u0643: {top_names}. "
            f"\u0627\u0644\u0623\u0633\u0639\u0627\u0631 \u062a\u0628\u062f\u0623 \u0645\u0646 {start_price}. {offer_line} "
            f"{self._support_follow_up_question(language)}"
            if language == ChatSession.LANGUAGE_AR
            else f"I found {len(units)} matching units. I recommend {top_names}. Prices start from {start_price}. {offer_line} {self._support_follow_up_question(language)}"
        )

    def _build_developer_support_message(self, *, developer: dict[str, Any], language: str) -> str:
        name = self._developer_name(developer, language)
        portfolio = developer.get("portfolio") or {}
        projects = portfolio.get("projects") or []
        units = portfolio.get("units") or []
        offer_units = portfolio.get("offer_units") or []
        projects_count = int(portfolio.get("projects_count") or len(projects))
        units_count = int(portfolio.get("units_count") or len(units))

        featured_project = projects[0] if projects else None
        featured_project_name = self._project_name(featured_project or {}, language)
        featured_country = self._project_country(featured_project or {}, language) or "-"
        featured_city = self._project_city(featured_project or {}, language) or "-"
        featured_units_count = featured_project.get("active_units_count") if featured_project else None

        preferred_units = (offer_units or units)[:3]
        top_unit_names = self._join_names(preferred_units, language, kind="unit")
        start_price = self._format_price(self._min_effective_price(units or preferred_units), language)
        offer_line = self._offer_summary_line(offer_units or units, language)

        if language == ChatSession.LANGUAGE_AR:
            parts = [
                f"{name} \u0639\u0646\u062f\u0647 {projects_count} \u0645\u0634\u0631\u0648\u0639 \u0646\u0634\u0637 \u0648 {units_count} \u0648\u062d\u062f\u0629 \u0646\u0634\u0637\u0629.",
            ]
            if featured_project:
                parts.append(
                    f"\u0645\u0646 \u0623\u0647\u0645 \u0645\u0634\u0627\u0631\u064a\u0639\u0647 {featured_project_name} \u0641\u064a {featured_country} - {featured_city}."
                )
            if featured_units_count is not None:
                parts.append(
                    f"\u062f\u0627\u062e\u0644 \u0627\u0644\u0645\u0634\u0631\u0648\u0639 \u062f\u0647 \u0641\u064a {featured_units_count} \u0648\u062d\u062f\u0629 \u0646\u0634\u0637\u0629."
                )
            parts.append(
                f"\u0623\u0641\u0636\u0644 \u062a\u0631\u0634\u064a\u062d\u0627\u062a\u064a \u0644\u0643: {top_unit_names}. \u0627\u0644\u0623\u0633\u0639\u0627\u0631 \u062a\u0628\u062f\u0623 \u0645\u0646 {start_price}."
            )
            if offer_line:
                parts.append(offer_line)
            parts.append(self._support_follow_up_question(language))
            return " ".join(parts)

        parts = [f"{name} has {projects_count} active projects and {units_count} active units."]
        if featured_project:
            parts.append(
                f"One key project is {featured_project_name} in {featured_country}, {featured_city}."
            )
        if featured_units_count is not None:
            parts.append(f"It currently has {featured_units_count} active units.")
        parts.append(f"My top recommendations are {top_unit_names}. Prices start from {start_price}.")
        if offer_line:
            parts.append(offer_line)
        parts.append(self._support_follow_up_question(language))
        return " ".join(parts)

    def _build_inquiry_support_message(self, *, data: dict[str, Any], language: str) -> str:
        inquiry = data.get("inquiry") or {}
        status = inquiry.get("status")
        phone_masked = self._as_text(inquiry.get("phone_masked"))
        if inquiry.get("created"):
            project = inquiry.get("project") or {}
            unit = inquiry.get("unit") or {}
            project_name = self._project_name(project, language)
            unit_name = self._unit_name(unit, language)
            target_name = project_name if project_name and project_name != "-" else unit_name
            return (
                f"\u062a\u0645 \u062a\u0633\u062c\u064a\u0644 \u0637\u0644\u0628\u0643 \u0628\u0646\u062c\u0627\u062d \u0639\u0644\u0649 {target_name}. \u0623\u062d\u062f \u0623\u0639\u0636\u0627\u0621 \u0641\u0631\u064a\u0642\u0646\u0627 \u0647\u064a\u062a\u0648\u0627\u0635\u0644 \u0645\u0639\u0627\u0643 \u062e\u0644\u0627\u0644 24 \u0633\u0627\u0639\u0629."
                if language == ChatSession.LANGUAGE_AR
                else f"Your inquiry has been created successfully for {target_name}. One of our team members will call you within 24 hours."
            )
        if status == "missing_target_and_phone":
            return (
                "\u062a\u0645\u0627\u0645. \u0639\u0634\u0627\u0646 \u0646\u0633\u062c\u0644 \u0637\u0644\u0628 \u0627\u0633\u062a\u0641\u0633\u0627\u0631 \u0648\u064a\u062a\u0648\u0627\u0635\u0644 \u0645\u0639\u0627\u0643 \u062d\u062f \u0645\u0646 \u0641\u0631\u064a\u0642\u0646\u0627 \u062e\u0644\u0627\u0644 24 \u0633\u0627\u0639\u0629\u060c \u0627\u0628\u0639\u062a \u0627\u0633\u0645 \u0627\u0644\u0645\u0634\u0631\u0648\u0639 \u0623\u0648 \u0627\u0644\u0648\u062d\u062f\u0629 \u0648\u0631\u0642\u0645 \u0647\u0627\u062a\u0641\u0643."
                if language == ChatSession.LANGUAGE_AR
                else "Sure. To create the inquiry and have one of our team call you within 24 hours, please share the project or unit name and your phone number."
            )
        if status == "missing_phone":
            return (
                "\u0639\u0634\u0627\u0646 \u0623\u0633\u062c\u0644 \u0637\u0644\u0628 \u0627\u0644\u0627\u0633\u062a\u0641\u0633\u0627\u0631 \u0648\u064a\u062a\u0648\u0627\u0635\u0644 \u0645\u0639\u0627\u0643 \u062d\u062f \u0645\u0646 \u0641\u0631\u064a\u0642\u0646\u0627 \u062e\u0644\u0627\u0644 24 \u0633\u0627\u0639\u0629\u060c \u0627\u0628\u0639\u062a \u0631\u0642\u0645 \u0647\u0627\u062a\u0641\u0643 \u0648\u0627\u0633\u0645 \u0627\u0644\u0645\u0634\u0631\u0648\u0639 \u0623\u0648 \u0627\u0644\u0648\u062d\u062f\u0629."
                if language == ChatSession.LANGUAGE_AR
                else "To create the inquiry and get a call from our team within 24 hours, please share your phone number and the project or unit name."
            )
        if status == "missing_target":
            return (
                f"\u062a\u0645\u0627\u0645. \u0631\u0642\u0645 \u0627\u0644\u0647\u0627\u062a\u0641 \u0627\u0644\u0645\u0633\u062c\u0644 {phone_masked or '-'} \u0648\u0627\u0635\u0644. \u0641\u0636\u0644\u0627\u064b \u0627\u0628\u0639\u062a \u0627\u0633\u0645 \u0627\u0644\u0645\u0634\u0631\u0648\u0639 \u0623\u0648 \u0627\u0644\u0648\u062d\u062f\u0629 \u0639\u0634\u0627\u0646 \u0646\u0643\u0645\u0644 \u0627\u0644\u0627\u0633\u062a\u0641\u0633\u0627\u0631\u060c \u0648\u0641\u0631\u064a\u0642\u0646\u0627 \u0647\u064a\u062a\u0648\u0627\u0635\u0644 \u0645\u0639\u0627\u0643 \u062e\u0644\u0627\u0644 24 \u0633\u0627\u0639\u0629."
                if language == ChatSession.LANGUAGE_AR
                else f"Great. I have your phone ({phone_masked or '-'}) already. Please share the project or unit name to complete the inquiry, and one of our team will call you within 24 hours."
            )
        if status == "missing_unit_type":
            return (
                "\u0644\u0625\u0643\u0645\u0627\u0644 \u0627\u0644\u0627\u0633\u062a\u0641\u0633\u0627\u0631\u060c \u0627\u0628\u0639\u062a \u0646\u0648\u0639 \u0627\u0644\u0648\u062d\u062f\u0629 (\u0634\u0642\u0629\u060c \u0641\u064a\u0644\u0627...) \u0648\u0641\u0631\u064a\u0642\u0646\u0627 \u0647\u064a\u062a\u0648\u0627\u0635\u0644 \u0645\u0639\u0627\u0643 \u062e\u0644\u0627\u0644 24 \u0633\u0627\u0639\u0629."
                if language == ChatSession.LANGUAGE_AR
                else "To complete the inquiry, please share the unit type (apartment, villa, etc.), and our team will call you within 24 hours."
            )
        return (
            "\u0642\u062f\u0631\u0646\u0627 \u0646\u0633\u062c\u0644 \u0637\u0644\u0628 \u0627\u0644\u0627\u0633\u062a\u0641\u0633\u0627\u0631\u060c \u0627\u0644\u0631\u062c\u0627\u0621 \u0627\u0628\u0639\u062a \u0627\u0633\u0645 \u0627\u0644\u0645\u0634\u0631\u0648\u0639/\u0627\u0644\u0648\u062d\u062f\u0629 \u0648\u0631\u0642\u0645 \u0627\u0644\u0647\u0627\u062a\u0641."
            if language == ChatSession.LANGUAGE_AR
            else "I can create the inquiry. Please share the project/unit name and your phone number."
        )

    def _support_small_talk_response(self, user_message: str, language: str) -> str:
        normalized = self._as_text(user_message, lower=True)
        if not normalized:
            return ""

        greeting_tokens_en = ["hello", "hi", "hey", "good morning", "good evening"]
        greeting_tokens_ar = [
            "\u0627\u0647\u0644\u0627",
            "\u0645\u0631\u062d\u0628\u0627",
            "\u0633\u0644\u0627\u0645",
            "\u0635\u0628\u0627\u062d \u0627\u0644\u062e\u064a\u0631",
            "\u0645\u0633\u0627\u0621 \u0627\u0644\u062e\u064a\u0631",
        ]
        thanks_tokens_en = ["thanks", "thank you"]
        thanks_tokens_ar = [
            "\u0634\u0643\u0631\u0627",
            "\u0645\u062a\u0634\u0643\u0631",
            "\u062a\u0633\u0644\u0645",
        ]

        if any(token in normalized for token in greeting_tokens_en + greeting_tokens_ar):
            return (
                f"\u0623\u0647\u0644\u0627 \u0628\u064a\u0643. {self._company_intro(language)} {self._support_follow_up_question(language)}"
                if language == ChatSession.LANGUAGE_AR
                else f"Hello. {self._company_intro(language)} {self._support_follow_up_question(language)}"
            )
        if any(token in normalized for token in thanks_tokens_en + thanks_tokens_ar):
            return (
                "\u0639\u0641\u0648\u0627\u064b \u0641\u064a \u0623\u064a \u0648\u0642\u062a. \u0627\u0628\u0639\u062a \u0645\u064a\u0632\u0627\u0646\u064a\u062a\u0643 \u0648\u0623\u0646\u0627 \u0623\u0638\u0628\u0637 \u0644\u0643 \u062e\u064a\u0627\u0631\u0627\u062a \u0623\u062f\u0642."
                if language == ChatSession.LANGUAGE_AR
                else "You are welcome. Share your budget and I will prepare a more accurate shortlist."
            )
        return ""

    def _company_intro(self, language: str) -> str:
        if language == ChatSession.LANGUAGE_AR:
            return self.COMPANY_OVERVIEW_AR
        return self.COMPANY_OVERVIEW_EN

    def _support_follow_up_question(self, language: str) -> str:
        return (
            "\u0644\u0648 \u062d\u0627\u0628\u0628 \u062a\u0641\u0627\u0635\u064a\u0644 \u0623\u0643\u062a\u0631\u060c \u0642\u0648\u0644\u064a \u0645\u064a\u0632\u0627\u0646\u064a\u062a\u0643 \u0648\u0647\u0631\u0634\u062d \u0644\u0643 \u0623\u0646\u0633\u0628 \u0627\u0644\u0623\u0645\u0627\u0643\u0646."
            if language == ChatSession.LANGUAGE_AR
            else "If you want more details, share your budget and I will recommend the best places for you."
        )

    def _offer_summary_line(self, rows: list[dict[str, Any]], language: str) -> str:
        for row in rows:
            if not self._safe_bool(row.get("has_offer")):
                continue
            offer_price = row.get("offer_price")
            original_price = row.get("original_price")
            if offer_price in (None, "") or original_price in (None, ""):
                continue
            name = self._unit_name(row, language)
            offer_text = self._format_price(offer_price, language)
            original_text = self._format_price(original_price, language)
            days_text = self._offer_days_window_text(row, language)
            return (
                f"\u0648\u0641\u064a \u0639\u0631\u0636 \u062d\u0627\u0644\u064a \u0639\u0644\u0649 {name}: {offer_text} \u0628\u062f\u0644 {original_text}{days_text}."
                if language == ChatSession.LANGUAGE_AR
                else f"There is an active offer on {name}: {offer_text} instead of {original_text}{days_text}."
            )
        return ""

    def _offer_days_window_text(self, row: dict[str, Any], language: str) -> str:
        offer_end_raw = self._as_text(row.get("offer_end_at"))
        if not offer_end_raw:
            return ""
        try:
            offer_end_at = datetime.fromisoformat(offer_end_raw.replace("Z", "+00:00"))
        except ValueError:
            return ""
        if timezone.is_naive(offer_end_at):
            offer_end_at = timezone.make_aware(offer_end_at, timezone=timezone.get_current_timezone())
        remaining_days = max(0, int((offer_end_at - timezone.now()).total_seconds() // 86400))
        if remaining_days <= 0:
            return ""
        if language == ChatSession.LANGUAGE_AR:
            return f" \u0644\u0645\u062f\u0629 {min(remaining_days, 10)} \u0623\u064a\u0627\u0645 \u0642\u0627\u062f\u0645\u0629"
        return f" for the next {min(remaining_days, 10)} days"

    def _min_effective_price(self, rows: list[dict[str, Any]]) -> float | None:
        values: list[float] = []
        for row in rows:
            candidate = row.get("offer_price") or row.get("original_price")
            parsed = self._safe_float(candidate)
            if parsed is not None:
                values.append(parsed)
        if not values:
            return None
        return min(values)

    def _format_price(self, value: Any, language: str) -> str:
        parsed = self._safe_float(value)
        if parsed is None:
            return "-"
        if parsed.is_integer():
            text = f"{int(parsed):,}"
        else:
            text = f"{parsed:,.2f}"
        return text

    def _project_country(self, row: dict[str, Any], language: str) -> str:
        if language == ChatSession.LANGUAGE_AR:
            return self._as_text(row.get("country_name_ar")) or self._as_text(row.get("country_name_en"))
        return self._as_text(row.get("country_name_en")) or self._as_text(row.get("country_name_ar"))

    def _project_city(self, row: dict[str, Any], language: str) -> str:
        if language == ChatSession.LANGUAGE_AR:
            return self._as_text(row.get("city_name_ar")) or self._as_text(row.get("city_name_en"))
        return self._as_text(row.get("city_name_en")) or self._as_text(row.get("city_name_ar"))

    def _attach_cards(self, intent: str, data: dict[str, Any]) -> dict[str, Any]:
        cards: list[dict[str, Any]] = []

        for unit in data.get("units") or []:
            cards.append(self._build_unit_card(unit))
        for project in data.get("projects") or []:
            cards.append(self._build_project_card(project))
        if data.get("unit"):
            cards.append(self._build_unit_card(data["unit"]))
        if data.get("project"):
            cards.append(self._build_project_card(data["project"]))
        if data.get("developer"):
            developer = data["developer"]
            cards.append(self._build_developer_card(developer))
            portfolio = developer.get("portfolio") or {}
            for project in portfolio.get("projects") or []:
                cards.append(self._build_project_card(project))
            for unit in portfolio.get("offer_units") or []:
                cards.append(self._build_unit_card(unit))
        for article in data.get("articles") or []:
            cards.append(self._build_article_card(article))
        if data.get("left"):
            cards.append(self._build_unit_card(data["left"]))
        if data.get("right"):
            cards.append(self._build_unit_card(data["right"]))

        unique_cards: list[dict[str, Any]] = []
        seen: set[tuple[str, Any]] = set()
        for card in cards:
            key = (card.get("type", ""), card.get("id"))
            if key in seen:
                continue
            seen.add(key)
            unique_cards.append(card)

        enriched = dict(data)
        enriched["cards"] = unique_cards[:20]
        return enriched

    def _build_unit_card(self, unit: dict[str, Any]) -> dict[str, Any]:
        title = unit.get("title_en") or unit.get("title_ar") or f"Unit {unit.get('id')}"
        subtitle = unit.get("project_name_en") or unit.get("project_name_ar") or unit.get("project_slug") or ""
        return {
            "type": "unit",
            "id": unit.get("id"),
            "title": title,
            "subtitle": subtitle,
            "price": unit.get("offer_price") or unit.get("original_price"),
            "project_slug": unit.get("project_slug"),
        }

    def _build_project_card(self, project: dict[str, Any]) -> dict[str, Any]:
        title = project.get("title_en") or project.get("title_ar") or f"Project {project.get('id')}"
        subtitle = project.get("city_name_en") or project.get("city_name_ar") or project.get("slug") or ""
        return {
            "type": "project",
            "id": project.get("id"),
            "title": title,
            "subtitle": subtitle,
            "price": project.get("starting_price"),
            "slug": project.get("slug"),
        }

    def _build_developer_card(self, developer: dict[str, Any]) -> dict[str, Any]:
        title = developer.get("name_en") or developer.get("name_ar") or f"Developer {developer.get('id')}"
        return {
            "type": "developer",
            "id": developer.get("id"),
            "title": title,
            "subtitle": developer.get("website_url") or "",
            "slug": developer.get("slug"),
        }

    def _build_article_card(self, article: dict[str, Any]) -> dict[str, Any]:
        title = article.get("title_en") or article.get("title_ar") or f"Article {article.get('id')}"
        return {
            "type": "article",
            "id": article.get("id"),
            "title": title,
            "subtitle": article.get("created_at") or "",
        }

    def _join_names(self, rows: list[dict[str, Any]], language: str, *, kind: str) -> str:
        names: list[str] = []
        for row in rows[:5]:
            if kind == "unit":
                names.append(self._unit_name(row, language))
            elif kind == "project":
                names.append(self._project_name(row, language))
            elif kind == "article":
                names.append(row.get("title_ar") if language == ChatSession.LANGUAGE_AR else row.get("title_en") or row.get("title_ar") or "")
        clean = [name for name in names if name]
        if not clean:
            return "-"
        return ", ".join(clean)

    def _unit_name(self, row: dict[str, Any], language: str) -> str:
        primary = row.get("title_ar") if language == ChatSession.LANGUAGE_AR else row.get("title_en")
        candidate = primary or row.get("title_en") or row.get("title_ar") or ""
        if self._looks_generic_name(candidate, "unit"):
            unit_type = (
                row.get("unit_type_name_ar")
                if language == ChatSession.LANGUAGE_AR
                else row.get("unit_type_name_en")
            ) or row.get("unit_type_name_en") or row.get("unit_type_name_ar")
            project = self._project_name(row, language)
            if unit_type and project and project != "-":
                return (
                    f"{unit_type} \u0641\u064a {project}"
                    if language == ChatSession.LANGUAGE_AR
                    else f"{unit_type} in {project}"
                )
        if candidate:
            return candidate
        return "\u0648\u062d\u062f\u0629 \u0645\u062a\u0627\u062d\u0629" if language == ChatSession.LANGUAGE_AR else "an available unit"

    def _project_name(self, row: dict[str, Any], language: str) -> str:
        primary = row.get("title_ar") if language == ChatSession.LANGUAGE_AR else row.get("title_en")
        candidate = primary or row.get("title_en") or row.get("title_ar") or ""
        if self._looks_generic_name(candidate, "project"):
            city = self._project_city(row, language)
            if city:
                return (
                    f"\u0645\u0634\u0631\u0648\u0639 \u0641\u064a {city}"
                    if language == ChatSession.LANGUAGE_AR
                    else f"project in {city}"
                )
        if candidate:
            return candidate
        return "\u0645\u0634\u0631\u0648\u0639 \u0645\u062a\u0627\u062d" if language == ChatSession.LANGUAGE_AR else "an available project"

    def _developer_name(self, row: dict[str, Any], language: str) -> str:
        primary = row.get("name_ar") if language == ChatSession.LANGUAGE_AR else row.get("name_en")
        candidate = primary or row.get("name_en") or row.get("name_ar") or ""
        if self._looks_generic_name(candidate, "developer"):
            candidate = ""
        if candidate:
            return candidate
        return "\u0647\u0630\u0627 \u0627\u0644\u0645\u0637\u0648\u0631" if language == ChatSession.LANGUAGE_AR else "this developer"

    def _looks_generic_name(self, name: str, kind: str) -> bool:
        text = self._as_text(name, lower=True)
        if not text:
            return True
        if kind == "unit":
            return bool(re.match(r"^(unit|وحدة)\s*\d+$", text))
        if kind == "project":
            return bool(re.match(r"^(project|مشروع)\s*\d+$", text))
        if kind == "developer":
            return bool(re.match(r"^(developer|مطور)\s*\d+$", text))
        return False

    def _recent_messages_for_llm(self, *, limit: int) -> list[dict[str, str]]:
        rows = list(
            self.session.messages.filter(
                role__in=[ChatMessage.ROLE_USER, ChatMessage.ROLE_ASSISTANT]
            ).order_by("-created_at")[:limit]
        )
        rows.reverse()
        context: list[dict[str, str]] = []
        for row in rows:
            text = (row.content or "").strip()
            if not text:
                continue
            context.append({"role": row.role, "content": text[:600]})
        return context

    def _is_inquiry_followup_intent(self, intent: str) -> bool:
        return intent in {
            "general_question",
            "project_details",
            "unit_details",
            "developer_details",
            "search_units",
        }

    def _get_pending_inquiry_context(self) -> dict[str, Any] | None:
        row = (
            self.session.messages.filter(
                role=ChatMessage.ROLE_ASSISTANT,
                intent="create_inquiry",
            )
            .order_by("-created_at")
            .first()
        )
        if row is None:
            return None

        inquiry_meta = (row.metadata or {}).get("inquiry") or {}
        if inquiry_meta.get("created"):
            return None

        status = self._as_text(inquiry_meta.get("status"), lower=True)
        pending_statuses = {
            "missing_target",
            "missing_phone",
            "missing_target_and_phone",
            "missing_unit_type",
        }
        if status not in pending_statuses:
            return None

        return {
            "status": status,
            "filters": dict(row.filters or {}),
        }

    def _build_low_confidence_response(self, payload: IntentPayload) -> dict[str, Any]:
        language = self.session.language or ChatSession.LANGUAGE_EN
        if language == ChatSession.LANGUAGE_AR:
            default_text = (
                "\u0645\u0645\u0643\u0646 \u062a\u0648\u0636\u062d \u0637\u0644\u0628\u0643 \u0623\u0643\u062b\u0631\u061f "
                "\u0645\u062b\u0627\u0644: \u0634\u0642\u0629 \u0641\u064a \u0627\u0644\u0642\u0627\u0647\u0631\u0629 \u0628\u0645\u064a\u0632\u0627\u0646\u064a\u0629 5 \u0645\u0644\u064a\u0648\u0646. "
                f"{self._support_follow_up_question(language)}"
            )
        else:
            default_text = (
                "Please clarify your request. Example: apartment in Cairo with a budget of 5 million. "
                f"{self._support_follow_up_question(language)}"
            )

        message = payload.clarification_question or default_text
        return {
            "message": message,
            "intent": "general_question",
            "data": {},
            "meta": {
                "session_id": self.session.id,
                "language": language,
                "confidence": payload.confidence,
                "filters": payload.filters,
                "low_confidence": True,
                "result_count": 0,
            },
        }

    def _build_timeout_response(self) -> dict[str, Any]:
        language = self.session.language or ChatSession.LANGUAGE_EN
        if language == ChatSession.LANGUAGE_AR:
            msg = (
                "\u0627\u0644\u062e\u062f\u0645\u0629 \u0628\u0637\u064a\u0626\u0629 \u0634\u0648\u064a\u0629 \u062f\u0644\u0648\u0642\u062a\u064a\u060c "
                "\u062d\u0627\u0648\u0644 \u0628\u0639\u062f \u062b\u0648\u0627\u0646\u064a."
            )
        else:
            msg = "The service is a bit slow right now. Please try again in a few seconds."

        return {
            "message": msg,
            "intent": "general_question",
            "data": {},
            "meta": {
                "session_id": self.session.id,
                "language": language,
                "confidence": 0.0,
                "filters": {},
                "timeout": True,
                "result_count": 0,
            },
        }

    def _build_internal_error_response(self) -> dict[str, Any]:
        language = self.session.language or ChatSession.LANGUAGE_EN
        if language == ChatSession.LANGUAGE_AR:
            msg = (
                "\u062d\u0635\u0644 \u062e\u0637\u0623 \u063a\u064a\u0631 \u0645\u062a\u0648\u0642\u0639. \u062d\u0627\u0648\u0644 \u0645\u0631\u0629 \u062a\u0627\u0646\u064a\u060c \u0648\u0623\u0646\u0627 \u0645\u0639\u0627\u0643."
            )
        else:
            msg = "An unexpected error occurred. Please try again and I will continue helping you."

        return {
            "message": msg,
            "intent": "general_question",
            "data": {},
            "meta": {
                "session_id": self.session.id,
                "language": language,
                "confidence": 0.0,
                "filters": {},
                "error": True,
                "result_count": 0,
            },
        }

    def _sync_session_language_from_message(self, message: str) -> None:
        current = self.session.language or ChatSession.LANGUAGE_EN
        detected = self._detect_language_with_fallback(message, current)
        if self.session.language == detected:
            return
        self.session.language = detected
        self.session.save(update_fields=["language", "updated_at"])

    def _ensure_session_title(self, message: str) -> None:
        if self.session.title:
            return
        title = " ".join((message or "").split())[:120]
        if title:
            self.session.title = title
            self.session.save(update_fields=["title", "updated_at"])

    def _detect_language(self, text: str) -> str:
        if re.search(r"[\u0600-\u06FF]", text or ""):
            return ChatSession.LANGUAGE_AR
        return ChatSession.LANGUAGE_EN

    def _detect_language_with_fallback(self, text: str, fallback: str) -> str:
        source = text or ""
        has_arabic = bool(re.search(r"[\u0600-\u06FF]", source))
        has_latin = bool(re.search(r"[A-Za-z]", source))
        if has_arabic and not has_latin:
            return ChatSession.LANGUAGE_AR
        if has_latin and not has_arabic:
            return ChatSession.LANGUAGE_EN
        if has_arabic:
            return ChatSession.LANGUAGE_AR
        if has_latin:
            return ChatSession.LANGUAGE_EN
        return fallback or ChatSession.LANGUAGE_EN

    def _normalize_language(self, value: Any) -> str | None:
        text = self._as_text(value, lower=True)
        if text in {"ar", "arabic", "\u0627\u0644\u0639\u0631\u0628\u064a\u0629", "\u0639\u0631\u0628\u064a"}:
            return ChatSession.LANGUAGE_AR
        if text in {"en", "english"}:
            return ChatSession.LANGUAGE_EN
        return None

    def _safe_limit(self, value: Any, *, default: int, max_value: int) -> int:
        parsed = self._safe_int(value)
        if parsed is None:
            return default
        return max(1, min(parsed, max_value))

    def _safe_int(self, value: Any) -> int | None:
        if value is None or value == "":
            return None
        try:
            return int(value)
        except (TypeError, ValueError):
            return None

    def _safe_float(self, value: Any) -> float | None:
        if value is None or value == "":
            return None
        try:
            return float(value)
        except (TypeError, ValueError):
            return None

    def _safe_bool(self, value: Any) -> bool | None:
        if isinstance(value, bool):
            return value
        text = self._as_text(value, lower=True)
        if text in {"true", "1", "yes", "y", "t"}:
            return True
        if text in {"false", "0", "no", "n", "f"}:
            return False
        return None

    def _safe_int_list(self, value: Any) -> list[int]:
        if isinstance(value, list):
            result: list[int] = []
            for item in value:
                parsed = self._safe_int(item)
                if parsed is not None:
                    result.append(parsed)
            return result

        if isinstance(value, str):
            raw_items = [item.strip() for item in value.split(",")]
            result = []
            for item in raw_items:
                parsed = self._safe_int(item)
                if parsed is not None:
                    result.append(parsed)
            return result

        return []

    def _as_text(self, value: Any, *, lower: bool = False) -> str:
        if value is None:
            return ""
        text = str(value).strip()
        return text.lower() if lower else text

    def _mask_phone(self, value: str) -> str:
        text = self._as_text(value)
        if len(text) <= 4:
            return text
        return f"{'*' * (len(text) - 4)}{text[-4:]}"

    def _first_text(self, data: dict[str, Any], keys: list[str]) -> str:
        for key in keys:
            value = self._as_text(data.get(key))
            if value:
                return value
        return ""

    def _normalize_filters(self, raw: dict[str, Any]) -> dict[str, Any]:
        normalized = dict(raw or {})
        alias_map = {
            "developer": "developer_name",
            "project": "project_name",
            "city": "city_name",
            "country": "country_name",
            "unit_type": "unit_type_name",
            "feature": "feature_name",
        }
        for source_key, target_key in alias_map.items():
            source_value = normalized.get(source_key)
            if source_value in (None, ""):
                continue
            # Keep explicit target value if provided by model.
            if normalized.get(target_key) in (None, ""):
                normalized[target_key] = source_value
        return normalized

    def _serialize_unit(self, unit: Unit | None) -> dict[str, Any] | None:
        if unit is None:
            return None

        feature_rows = [
            {"id": feature.id, "name_en": feature.name_en, "name_ar": feature.name_ar}
            for feature in unit.features.all()
        ]
        return {
            "id": unit.id,
            "project_id": unit.project_id,
            "project_slug": getattr(unit.project, "slug", None),
            "project_name_en": getattr(unit.project, "title_en", None),
            "project_name_ar": getattr(unit.project, "title_ar", None),
            "country_name_en": getattr(getattr(unit.project, "country", None), "name_en", None),
            "country_name_ar": getattr(getattr(unit.project, "country", None), "name_ar", None),
            "city_name_en": getattr(getattr(unit.project, "city", None), "name_en", None),
            "city_name_ar": getattr(getattr(unit.project, "city", None), "name_ar", None),
            "developer_id": unit.developer_id,
            "developer_slug": getattr(unit.developer, "slug", None),
            "developer_name_en": getattr(unit.developer, "name_en", None),
            "developer_name_ar": getattr(unit.developer, "name_ar", None),
            "unit_type_id": unit.unit_type_id,
            "unit_type_name_en": getattr(unit.unit_type, "name_en", None),
            "unit_type_name_ar": getattr(unit.unit_type, "name_ar", None),
            "title_en": unit.title_en,
            "title_ar": unit.title_ar,
            "original_price": str(unit.original_price),
            "offer_price": str(unit.offer_price) if unit.offer_price is not None else None,
            "has_offer": unit.has_offer,
            "offer_start_at": unit.offer_start_at.isoformat() if unit.offer_start_at else None,
            "offer_end_at": unit.offer_end_at.isoformat() if unit.offer_end_at else None,
            "is_resale": unit.is_resale,
            "area_sqm": str(unit.area_sqm),
            "bedrooms": unit.bedrooms,
            "bathrooms": unit.bathrooms,
            "delivery_year": unit.delivery_year,
            "features": feature_rows,
        }

    def _serialize_project(self, project: Project | None) -> dict[str, Any] | None:
        if project is None:
            return None

        feature_rows = [
            {"id": feature.id, "name_en": feature.name_en, "name_ar": feature.name_ar}
            for feature in project.features.all()
        ]
        return {
            "id": project.id,
            "slug": project.slug,
            "title_en": project.title_en,
            "title_ar": project.title_ar,
            "developer_id": project.developer_id,
            "developer_slug": getattr(project.developer, "slug", None),
            "developer_name_en": getattr(project.developer, "name_en", None),
            "developer_name_ar": getattr(project.developer, "name_ar", None),
            "country_id": project.country_id,
            "country_name_en": getattr(project.country, "name_en", None),
            "country_name_ar": getattr(project.country, "name_ar", None),
            "city_id": project.city_id,
            "city_name_en": getattr(project.city, "name_en", None),
            "city_name_ar": getattr(project.city, "name_ar", None),
            "starting_price": str(project.starting_price),
            "features": feature_rows,
        }

    def _serialize_developer(self, developer: Developer | None) -> dict[str, Any] | None:
        if developer is None:
            return None

        return {
            "id": developer.id,
            "slug": developer.slug,
            "name_en": developer.name_en,
            "name_ar": developer.name_ar,
            "description_en": developer.description_en,
            "description_ar": developer.description_ar,
            "website_url": developer.website_url,
        }

    def _serialize_article(self, article: Article) -> dict[str, Any]:
        return {
            "id": article.id,
            "title_en": article.title_en,
            "title_ar": article.title_ar,
            "snippet_en": (article.content_en_md or "")[:280],
            "snippet_ar": (article.content_ar_md or "")[:280],
            "created_at": article.created_at.isoformat(),
        }

    def _serialize_project_brief(
        self,
        project: Project,
        *,
        active_units_count: int | None = None,
    ) -> dict[str, Any]:
        return {
            "id": project.id,
            "slug": project.slug,
            "title_en": project.title_en,
            "title_ar": project.title_ar,
            "country_name_en": getattr(project.country, "name_en", None),
            "country_name_ar": getattr(project.country, "name_ar", None),
            "city_name_en": getattr(project.city, "name_en", None),
            "city_name_ar": getattr(project.city, "name_ar", None),
            "starting_price": str(project.starting_price),
            "active_units_count": active_units_count,
        }

    def _serialize_unit_brief(self, unit: Unit) -> dict[str, Any]:
        offer_active = bool(
            unit.has_offer
            and unit.offer_start_at is not None
            and unit.offer_end_at is not None
            and unit.offer_start_at <= timezone.now() <= unit.offer_end_at
        )
        return {
            "id": unit.id,
            "title_en": unit.title_en,
            "title_ar": unit.title_ar,
            "project_id": unit.project_id,
            "project_slug": getattr(unit.project, "slug", None),
            "project_name_en": getattr(unit.project, "title_en", None),
            "project_name_ar": getattr(unit.project, "title_ar", None),
            "country_name_en": getattr(getattr(unit.project, "country", None), "name_en", None),
            "country_name_ar": getattr(getattr(unit.project, "country", None), "name_ar", None),
            "city_name_en": getattr(getattr(unit.project, "city", None), "name_en", None),
            "city_name_ar": getattr(getattr(unit.project, "city", None), "name_ar", None),
            "unit_type_id": unit.unit_type_id,
            "unit_type_name_en": getattr(unit.unit_type, "name_en", None),
            "unit_type_name_ar": getattr(unit.unit_type, "name_ar", None),
            "original_price": str(unit.original_price),
            "offer_price": str(unit.offer_price) if unit.offer_price is not None else None,
            "has_offer": unit.has_offer,
            "offer_active": offer_active,
            "offer_start_at": unit.offer_start_at.isoformat() if unit.offer_start_at else None,
            "offer_end_at": unit.offer_end_at.isoformat() if unit.offer_end_at else None,
            "is_resale": unit.is_resale,
        }
