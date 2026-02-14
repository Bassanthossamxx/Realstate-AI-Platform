from __future__ import annotations

import time
import logging
from typing import Any

from django.conf import settings
from django.utils import timezone

from apps.systems.models import ChatMessage, ChatSession
from apps.projects.models import Project
from apps.units.models import Unit
from apps.core.choices import ProjectStatus, UnitStatus
from .client import OpenAIClient
from .intent import IntentExtractor
from .schemas import IntentPayload
from .executor import IntentExecutor
from .responder import ResponseGenerator
from .context import ConversationContextManager


logger = logging.getLogger(__name__)


class ChatbotService:

    LOW_CONFIDENCE_THRESHOLD = 0.45

    def __init__(self, *, user, session: ChatSession, user_agent: str = ""):
        self.user = user
        self.session = session
        self.user_agent = user_agent

        self.client = OpenAIClient(
            api_key=settings.OPENAI_API_KEY,
            model=settings.OPENAI_MODEL,
            timeout=settings.OPENAI_TIMEOUT_SECONDS,
        )

        self.context_manager = ConversationContextManager(user=user, session=session)
        self.intent_extractor = IntentExtractor(
            client=self.client,
            session=session,
            context_manager=self.context_manager,
        )

        self.executor = IntentExecutor(user=user, session=session)
        self.responder = ResponseGenerator(
            client=self.client,
            session=session,
            context_manager=self.context_manager,
        )

    # ==============================
    # PUBLIC ENTRYPOINT
    # ==============================

    def handle_user_message(self, *, message: str) -> dict[str, Any]:
        started = time.perf_counter()

        self._ensure_language(message)
        self._ensure_session_title(message)

        ChatMessage.objects.create(
            session=self.session,
            role=ChatMessage.ROLE_USER,
            content=message,
        )

        fallback = False

        try:
            # 1️⃣ Extract intent (force inquiry on human-support or pending inquiry)
            forced_intent = self._forced_inquiry_intent(message) or self._pending_inquiry_intent(message)
            if forced_intent:
                payload = forced_intent
            else:
                payload = self.intent_extractor.extract(message)

            # 2️⃣ Low confidence handling
            if payload.confidence < self.LOW_CONFIDENCE_THRESHOLD:
                return self._low_confidence(payload)

            # 3️⃣ Execute business logic (ORM only)
            data, meta = self.executor.execute(payload, message)

            if meta.get("result_count", 0) == 0:
                data = self._attach_suggestions(data, payload.intent)

            # 4️⃣ Generate natural response using LLM
            assistant_message = self.responder.generate(
                intent=payload.intent,
                user_message=message,
                data=data,
                filters=payload.filters,
            )

            response = {
                "message": assistant_message,
                "intent": payload.intent,
                "data": data,
                "meta": {
                    "session_id": self.session.id,
                    "language": self.session.language,
                    "confidence": payload.confidence,
                    **meta,
                },
            }

        except Exception as exc:
            logger.exception("Chatbot failure: %s", exc)
            fallback = True
            response = self._error_response()

        latency = int((time.perf_counter() - started) * 1000)
        response["meta"]["latency_ms"] = latency
        response["meta"]["fallback"] = fallback

        ChatMessage.objects.create(
            session=self.session,
            role=ChatMessage.ROLE_ASSISTANT,
            content=response["message"],
            intent=response["intent"],
            filters=response["meta"].get("filters"),
            latency_ms=latency,
            metadata={
                "inquiry": (response.get("data") or {}).get("inquiry"),
            },
        )

        self.session.updated_at = timezone.now()
        self.session.save(update_fields=["updated_at"])

        return response

    def _forced_inquiry_intent(self, message: str):
        text = (message or "").lower()
        keywords = [
            "human support",
            "call me",
            "contact me",
            "talk to agent",
            "sales",
            "support",
            "help me",
        ]
        if any(keyword in text for keyword in keywords):
            return IntentPayload(
                intent="create_inquiry",
                confidence=1.0,
                filters={},
            )
        return None

    def _pending_inquiry_intent(self, message: str):
        last = (
            self.session.messages.filter(
                role=ChatMessage.ROLE_ASSISTANT,
                intent="create_inquiry",
            )
            .order_by("-created_at")
            .first()
        )
        if not last:
            return None
        inquiry = (last.metadata or {}).get("inquiry") or {}
        status = inquiry.get("status")
        if status in {
            "missing_target",
            "missing_target_and_phone",
            "missing_phone",
            "missing_unit_type",
        }:
            return IntentPayload(
                intent="create_inquiry",
                confidence=1.0,
                filters={},
            )
        return None

    def _attach_suggestions(self, data: dict[str, Any], intent: str) -> dict[str, Any]:
        enriched = dict(data or {})

        if intent in {"project_details", "general_question"}:
            projects = list(
                Project.objects.select_related("country", "city", "developer")
                .filter(status=ProjectStatus.APPROVED, is_active=True)
                .order_by("-created_at")[:3]
            )
            if projects:
                enriched["suggested_projects"] = [
                    {
                        "id": p.id,
                        "title_en": p.title_en,
                        "title_ar": p.title_ar,
                        "country_name_en": getattr(getattr(p, "country", None), "name_en", None),
                        "country_name_ar": getattr(getattr(p, "country", None), "name_ar", None),
                        "city_name_en": getattr(getattr(p, "city", None), "name_en", None),
                        "city_name_ar": getattr(getattr(p, "city", None), "name_ar", None),
                        "starting_price": str(p.starting_price),
                    }
                    for p in projects
                ]

        if intent in {"search_units", "unit_details", "general_question"}:
            units = list(
                Unit.objects.select_related("project")
                .filter(status=UnitStatus.APPROVED, is_active=True)
                .order_by("-created_at")[:3]
            )
            if units:
                enriched["suggested_units"] = [
                    {
                        "id": u.id,
                        "title_en": u.title_en,
                        "title_ar": u.title_ar,
                        "price": str(u.original_price),
                        "project_name_en": u.project.title_en if u.project else None,
                        "project_name_ar": u.project.title_ar if u.project else None,
                    }
                    for u in units
                ]

        return enriched

    # ==============================
    # UTILITIES
    # ==============================

    def _ensure_language(self, message: str):
        detected = self._detect_language(message)
        if not detected:
            return
        if self.session.language == detected:
            return
        self.session.language = detected
        self.session.save(update_fields=["language"])

    @staticmethod
    def _detect_language(message: str) -> str | None:
        # Arabic takes precedence when we see Arabic script.
        if any("\u0600" <= c <= "\u06FF" for c in message):
            return ChatSession.LANGUAGE_AR
        # Basic Latin letters signal English.
        if any("A" <= c <= "Z" or "a" <= c <= "z" for c in message):
            return ChatSession.LANGUAGE_EN
        return None

    def _ensure_session_title(self, message: str):
        if self.session.title:
            return
        self.session.title = message[:120]
        self.session.save(update_fields=["title"])

    def _low_confidence(self, payload):
        return {
            "message": payload.clarification_question
            or "Please clarify your request.",
            "intent": "general_question",
            "data": {},
            "meta": {
                "session_id": self.session.id,
                "language": self.session.language,
                "confidence": payload.confidence,
                "low_confidence": True,
            },
        }

    def _error_response(self):
        return {
            "message": "Something went wrong. Please try again.",
            "intent": "general_question",
            "data": {},
            "meta": {
                "session_id": self.session.id,
                "language": self.session.language,
                "error": True,
            },
        }
