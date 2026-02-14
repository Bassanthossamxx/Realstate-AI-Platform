from __future__ import annotations

from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema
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
        request=ChatRequestSerializer,
        responses={200: ChatResponseSerializer},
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

        response_serializer = ChatResponseSerializer(data=payload)
        response_serializer.is_valid(raise_exception=True)
        return Response(response_serializer.validated_data, status=status.HTTP_200_OK)
