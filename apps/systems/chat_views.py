from __future__ import annotations

from django.shortcuts import get_object_or_404
from drf_spectacular.utils import OpenApiExample, OpenApiResponse, extend_schema
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.permissions import IsCustomer
from apps.systems.models import ChatSession
from apps.systems.serializers import ChatRequestSerializer, ChatResponseSerializer
from apps.systems.services.chatbot_service import ChatbotService


class ChatbotView(APIView):
    permission_classes = [IsCustomer]

    @extend_schema(
        tags=["Website/App - Customer"],
        summary="Customer chatbot",
        description=(
            "Customer chat endpoint for website/mobile app.\n\n"
            "How it works:\n"
            "- Send user message in `message`.\n"
            "- Pass `session_id` to continue same conversation; omit it to start a new session.\n"
            "- Language is auto-switched per message (Arabic message => Arabic response, English message => English response).\n"
            "- Endpoint returns both natural text (`message`) and structured data (`data`) for UI rendering.\n"
            "- Inquiry flow supports multi-turn completion: if required fields are missing "
            "(project/unit/phone), the next message can complete and create the inquiry."
        ),
        request=ChatRequestSerializer,
        responses={
            200: OpenApiResponse(
                response=ChatResponseSerializer,
                description="Chatbot response with support message + structured data payload.",
                examples=[
                    OpenApiExample(
                        "Search Units Response",
                        value={
                            "message": "I found matching units. I recommend ...",
                            "intent": "search_units",
                            "data": {
                                "units": [
                                    {
                                        "id": 34,
                                        "title_en": "Unit 34",
                                        "title_ar": "وحدة 34",
                                        "project_name_en": "Project 4",
                                        "project_name_ar": "مشروع 4",
                                        "original_price": "4019191.00",
                                        "offer_price": "3134968.98",
                                    }
                                ],
                                "cards": [
                                    {
                                        "type": "unit",
                                        "id": 34,
                                        "title": "Unit 34",
                                        "subtitle": "Project 4",
                                        "price": "3134968.98",
                                        "project_slug": "project-4",
                                    }
                                ],
                            },
                            "meta": {"session_id": 14, "language": "en"},
                        },
                        response_only=True,
                    ),
                    OpenApiExample(
                        "Inquiry Missing Target",
                        value={
                            "message": "Great. I have your phone (...) already. Please share the project or unit name ...",
                            "intent": "create_inquiry",
                            "data": {
                                "inquiry": {
                                    "created": False,
                                    "status": "missing_target",
                                    "phone_masked": "*******6663",
                                },
                                "cards": [],
                            },
                            "meta": {"session_id": 14, "language": "en"},
                        },
                        response_only=True,
                    ),
                ],
            )
        },
        examples=[
            OpenApiExample(
                "Start New Session",
                value={"message": "show me studios in egypt"},
                request_only=True,
            ),
            OpenApiExample(
                "Continue Existing Session",
                value={"message": "كلمني عن العروض المتاحة", "session_id": 14},
                request_only=True,
            ),
        ],
    )
    def post(self, request):
        serializer = ChatRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        session_id = serializer.validated_data.get("session_id")
        if session_id:
            session = get_object_or_404(
                ChatSession.objects.filter(user=request.user, is_active=True),
                id=session_id,
            )
        else:
            session = ChatSession.objects.create(user=request.user)

        service = ChatbotService(
            user=request.user,
            session=session,
            user_agent=request.META.get("HTTP_USER_AGENT", ""),
        )
        payload = service.handle_user_message(message=serializer.validated_data["message"])
        meta = payload.get("meta") or {}
        for key in ["confidence", "filters", "result_count", "latency_ms", "fallback"]:
            meta.pop(key, None)
        payload["meta"] = meta

        response_serializer = ChatResponseSerializer(data=payload)
        response_serializer.is_valid(raise_exception=True)
        return Response(response_serializer.validated_data, status=status.HTTP_200_OK)
