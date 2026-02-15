"""Main chatbot service orchestrating intent extraction, execution, and response generation."""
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
from .client import OpenAIClient, OpenAIClientError
from .intent import IntentExtractor
from .schemas import (
    IntentPayload, 
    HUMAN_SUPPORT_KEYWORDS,
    INQUIRY_STATUS_MISSING_TARGET,
    INQUIRY_STATUS_MISSING_BOTH,
    INQUIRY_STATUS_MISSING_PHONE,
    INQUIRY_STATUS_MISSING_UNIT_TYPE,
)
from .executor import IntentExecutor
from .responder import ResponseGenerator
from .context import ConversationContextManager


logger = logging.getLogger(__name__)


class ChatbotService:
    """Main chatbot service for handling customer conversations."""

    # Number of suggested items when no results found
    SUGGESTION_LIMIT = 3
    
    # Default fallback messages by language
    FALLBACK_MESSAGES = {
        "en": "I'm having trouble processing your request. Please try again or contact our support team.",
        "ar": "أواجه مشكلة في معالجة طلبك. يرجى المحاولة مرة أخرى أو التواصل مع فريق الدعم.",
    }

    def __init__(self, *, user, session: ChatSession, user_agent: str = ""):
        """
        Initialize chatbot service.
        
        Args:
            user: Current user
            session: Chat session
            user_agent: User agent string for tracking
        """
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
        """
        Handle incoming user message and generate response.
        
        Args:
            message: User's message text
            
        Returns:
            dict: Response containing message, intent, data, and metadata
        """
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
            if payload.is_low_confidence():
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

        except OpenAIClientError as exc:
            logger.error("OpenAI client error: %s", exc)
            fallback = True
            response = self._error_response()
            
        except Exception as exc:
            logger.exception("Unexpected chatbot failure: %s", exc)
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

    def _forced_inquiry_intent(self, message: str) -> IntentPayload | None:
        """
        Check if user explicitly requests human support.
        
        Args:
            message: User message
            
        Returns:
            IntentPayload for inquiry if human support keywords detected, None otherwise
        """
        text = (message or "").lower()
        if any(keyword in text for keyword in HUMAN_SUPPORT_KEYWORDS):
            return IntentPayload(
                intent="create_inquiry",
                confidence=1.0,
                filters={},
            )
        return None

    def _pending_inquiry_intent(self, message: str) -> IntentPayload | None:
        """
        Check if there's a pending incomplete inquiry.
        
        Args:
            message: User message
            
        Returns:
            IntentPayload for inquiry if pending, None otherwise
        """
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
        
        # Check if inquiry is incomplete
        if status in {
            INQUIRY_STATUS_MISSING_TARGET,
            INQUIRY_STATUS_MISSING_BOTH,
            INQUIRY_STATUS_MISSING_PHONE,
            INQUIRY_STATUS_MISSING_UNIT_TYPE,
        }:
            return IntentPayload(
                intent="create_inquiry",
                confidence=1.0,
                filters={},
            )
        return None

    def _attach_suggestions(self, data: dict[str, Any], intent: str) -> dict[str, Any]:
        """
        Attach suggested projects/units when no results found.
        
        Args:
            data: Current response data
            intent: Current intent
            
        Returns:
            dict: Data enriched with suggestions
        """
        enriched = dict(data or {})

        if intent in {"project_details", "general_question"}:
            projects = list(
                Project.objects.select_related("country", "city", "developer")
                .filter(status=ProjectStatus.APPROVED, is_active=True)
                .order_by("-created_at")[:self.SUGGESTION_LIMIT]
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
                .order_by("-created_at")[:self.SUGGESTION_LIMIT]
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

    def _ensure_language(self, message: str) -> None:
        """Detect and update session language based on message content."""
        detected = self._detect_language(message)
        if not detected:
            return
        if self.session.language == detected:
            return
        self.session.language = detected
        self.session.save(update_fields=["language"])

    @staticmethod
    def _detect_language(message: str) -> str | None:
        """
        Detect language from message text.
        
        Args:
            message: User message
            
        Returns:
            'ar' for Arabic, 'en' for English, None if unclear
        """
        # Arabic takes precedence when we see Arabic script.
        if any("\u0600" <= c <= "\u06FF" for c in message):
            return ChatSession.LANGUAGE_AR
        # Basic Latin letters signal English.
        if any("A" <= c <= "Z" or "a" <= c <= "z" for c in message):
            return ChatSession.LANGUAGE_EN
        return None

    def _ensure_session_title(self, message: str) -> None:
        """Set session title from first message if not already set."""
        if self.session.title:
            return
        self.session.title = message[:120]
        self.session.save(update_fields=["title"])

    def _low_confidence(self, payload: IntentPayload) -> dict:
        """
        Handle low-confidence intent classification.
        
        Args:
            payload: Intent payload with clarification question
            
        Returns:
            dict: Response asking for clarification
        """
        language = self.session.language or "en"
        default_msg = (
            "Could you please clarify your request?" if language == "en"
            else "هل يمكنك توضيح طلبك من فضلك؟"
        )
        
        return {
            "message": payload.clarification_question or default_msg,
            "intent": "general_question",
            "data": {},
            "meta": {
                "session_id": self.session.id,
                "language": self.session.language,
                "confidence": payload.confidence,
                "low_confidence": True,
            },
        }

    def _error_response(self) -> dict:
        """
        Generate fallback error response.
        
        Returns:
            dict: Generic error response
        """
        language = self.session.language or "en"
        message = self.FALLBACK_MESSAGES.get(language, self.FALLBACK_MESSAGES["en"])
        
        return {
            "message": message,
            "intent": "general_question",
            "data": {},
            "meta": {
                "session_id": self.session.id,
                "language": self.session.language,
                "error": True,
            },
        }
