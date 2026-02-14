from collections import defaultdict

from django.db.models import Count, Q
from django.utils import timezone
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework import status
from drf_spectacular.utils import OpenApiExample, OpenApiParameter, OpenApiResponse, extend_schema

from apps.core.choices import EntityType, EventType, ProjectStatus, UnitStatus, UserRoles
from apps.core.permissions import IsStaffOrHigher , IsCustomer
from apps.projects.models import Project
from apps.projects.serializers import ProjectListSerializer
from apps.units.models import Unit
from apps.units.serializers import UnitListSerializer
from .models import ChatMessage, ChatSession, EventLog, SearchHistory
from .serializers import (
    DashboardChatSessionHistorySerializer,
    SearchQuerySerializer,
    SearchResponseSerializer,
    SearchHistorySerializer,
    EventLogSerializer,
)
from .utils import log_event
from django.shortcuts import get_object_or_404
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status

from apps.core.permissions import IsCustomer
from apps.systems.models import ChatSession
from apps.systems.serializers import (
    ChatRequestSerializer,
    ChatResponseSerializer,
)
from apps.systems.chatbot.service import ChatbotService
from apps.systems.models import ChatSession, ChatMessage
from apps.systems.serializers import DashboardChatSessionHistorySerializer
from apps.core.permissions import IsStaffOrHigher



class GlobalSearchView(APIView):
    permission_classes = [AllowAny]

    @extend_schema(
        tags=["Website/App - Search"],
        summary="Global search (projects + units)",
        description=(
            "Public endpoint. Send `Authorization: Bearer <access_token>` when available "
            "to store customer behavior correctly for personalization (recommendations/chatbot)."
        ),
        parameters=[
            OpenApiParameter(name="query", type=str, location=OpenApiParameter.QUERY),
            OpenApiParameter(name="limit", type=int, location=OpenApiParameter.QUERY),
        ],
        responses=SearchResponseSerializer,
    )
    def get(self, request):
        serializer = SearchQuerySerializer(data=request.query_params)
        serializer.is_valid(raise_exception=True)
        query = serializer.validated_data["query"]
        limit = serializer.validated_data["limit"]

        project_q = (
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
        unit_q = (
            Q(title_en__icontains=query)
            | Q(title_ar__icontains=query)
            | Q(project__slug__icontains=query)
            | Q(developer__name_en__icontains=query)
            | Q(developer__name_ar__icontains=query)
            | Q(developer__slug__icontains=query)
            | Q(project__title_en__icontains=query)
            | Q(project__title_ar__icontains=query)
            | Q(unit_type__name_en__icontains=query)
            | Q(unit_type__name_ar__icontains=query)
            | Q(features__name_en__icontains=query)
            | Q(features__name_ar__icontains=query)
        )

        project_qs = (
            Project.objects.select_related("developer", "country", "city")
            .prefetch_related("features")
            .filter(status=ProjectStatus.APPROVED, is_active=True)
            .filter(project_q)
            .distinct()
        )
        unit_qs = (
            Unit.objects.select_related("developer", "project", "unit_type")
            .prefetch_related("features")
            .filter(status=UnitStatus.APPROVED, is_active=True)
            .filter(unit_q)
            .distinct()
        )

        projects = list(project_qs[:limit])
        units = list(unit_qs[:limit])

        user = getattr(request, "user", None)
        history_user = None
        if user is not None and user.is_authenticated and user.role == UserRoles.CUSTOMER:
            history_user = user

        filters_data = {
            key: value
            for key, value in request.query_params.items()
            if key not in {"query", "limit"}
        }

        SearchHistory.objects.create(
            user=history_user,
            ip_address=request.META.get("REMOTE_ADDR", ""),
            query=query,
            filters=filters_data or None,
            results_units=len(units),
            results_projects=len(projects),
        )

        log_event(
            user=user,
            user_agent=request.META.get("HTTP_USER_AGENT", ""),
            event_type=EventType.SEARCH,
            entity_type=EntityType.SEARCH,
            metadata={"query": query},
        )

        return Response(
            {
                "units": UnitListSerializer(units, many=True, context={"request": request}).data,
                "projects": ProjectListSerializer(projects, many=True, context={"request": request}).data,
            }
        )


class GlobalSearchHistoryView(APIView):
    permission_classes = [AllowAny]

    @extend_schema(
        tags=["Website/App - Search"],
        summary="Search history (customer/guest)",
        parameters=[
            OpenApiParameter(name="limit", type=int, location=OpenApiParameter.QUERY),
        ],
        responses=SearchHistorySerializer(many=True),
    )
    def get(self, request):
        limit_raw = request.query_params.get("limit")
        try:
            limit = min(100, max(1, int(limit_raw))) if limit_raw else 20
        except ValueError:
            limit = 20

        user = getattr(request, "user", None)
        if user is not None and user.is_authenticated and user.role != UserRoles.CUSTOMER:
            return Response(
                {"detail": "Only customers can view search history."},
                status=status.HTTP_403_FORBIDDEN,
            )

        if user is not None and user.is_authenticated and user.role == UserRoles.CUSTOMER:
            qs = SearchHistory.objects.filter(user=user)
        else:
            qs = SearchHistory.objects.filter(
                ip_address=request.META.get("REMOTE_ADDR", "")
            )

        rows = list(qs.order_by("-created_at")[:limit])
        serializer = SearchHistorySerializer(rows, many=True)
        return Response(serializer.data)


class DashboardCustomerEventsView(APIView):
    permission_classes = [IsStaffOrHigher]

    @extend_schema(
        tags=["Dashboard - Customer"],
        summary="List customer events (staff+)",
        parameters=[
            OpenApiParameter(name="event_type", type=str, location=OpenApiParameter.QUERY),
            OpenApiParameter(name="entity_type", type=str, location=OpenApiParameter.QUERY),
            OpenApiParameter(name="entity_id", type=int, location=OpenApiParameter.QUERY),
            OpenApiParameter(name="user_id", type=int, location=OpenApiParameter.QUERY),
            OpenApiParameter(name="from", type=str, location=OpenApiParameter.QUERY),
            OpenApiParameter(name="to", type=str, location=OpenApiParameter.QUERY),
            OpenApiParameter(name="limit", type=int, location=OpenApiParameter.QUERY),
        ],
        responses=EventLogSerializer(many=True),
    )
    def get(self, request):
        qs = EventLog.objects.all()

        event_type = request.query_params.get("event_type")
        if event_type:
            qs = qs.filter(event_type=event_type)

        entity_type = request.query_params.get("entity_type")
        if entity_type:
            qs = qs.filter(entity_type=entity_type)

        entity_id = request.query_params.get("entity_id")
        if entity_id:
            qs = qs.filter(entity_id=entity_id)

        user_id = request.query_params.get("user_id")
        if user_id:
            qs = qs.filter(user_id=user_id)

        from_date = request.query_params.get("from")
        if from_date:
            try:
                qs = qs.filter(created_at__gte=timezone.datetime.fromisoformat(from_date))
            except ValueError:
                pass

        to_date = request.query_params.get("to")
        if to_date:
            try:
                qs = qs.filter(created_at__lte=timezone.datetime.fromisoformat(to_date))
            except ValueError:
                pass

        limit_raw = request.query_params.get("limit")
        try:
            limit = min(200, max(1, int(limit_raw))) if limit_raw else 50
        except ValueError:
            limit = 50

        rows = list(qs.order_by("-created_at")[:limit])
        serializer = EventLogSerializer(rows, many=True)
        return Response(serializer.data)


class DashboardCustomerChatHistoryView(APIView):
    permission_classes = [IsStaffOrHigher]

    @extend_schema(
        tags=["Dashboard - Customer"],
        summary="List customer chatbot history (staff+)",
        description=(
            "Returns customer chatbot sessions with nested messages for dashboard review.\n\n"
            "Frontend usage notes:\n"
            "- Use `sessions_limit` to paginate by session count.\n"
            "- Use `messages_limit` to cap messages returned per session.\n"
            "- Use `user_id` or `session_id` to drill down to one customer/session.\n"
            "- Message roles are normalized as `customer` / `ai` for UI display."
        ),
        parameters=[
            OpenApiParameter(name="user_id", type=int, location=OpenApiParameter.QUERY),
            OpenApiParameter(name="session_id", type=int, location=OpenApiParameter.QUERY),
            OpenApiParameter(name="sessions_limit", type=int, location=OpenApiParameter.QUERY),
            OpenApiParameter(name="messages_limit", type=int, location=OpenApiParameter.QUERY),
            OpenApiParameter(name="from", type=str, location=OpenApiParameter.QUERY),
            OpenApiParameter(name="to", type=str, location=OpenApiParameter.QUERY),
        ],
        responses={
            200: OpenApiResponse(
                response=DashboardChatSessionHistorySerializer(many=True),
                description="List of chat sessions, each with user info and recent messages.",
                examples=[
                    OpenApiExample(
                        "Chat History Response",
                        value=[
                            {
                                "session_id": 14,
                                "user_id": 3,
                                "user_full_name": "testcustomer",
                                "user_email": "demo1@test.com",
                                "language": "en",
                                "created_at": "2026-02-14T18:00:00Z",
                                "updated_at": "2026-02-14T18:10:00Z",
                                "total_messages": 12,
                                "returned_messages": 10,
                                "messages": [
                                    {
                                        "id": 100,
                                        "role": "customer",
                                        "original_role": "user",
                                        "content": "need human help",
                                        "intent": None,
                                        "created_at": "2026-02-14T18:01:00Z",
                                    },
                                    {
                                        "id": 101,
                                        "role": "ai",
                                        "original_role": "assistant",
                                        "content": "Sure. To create the inquiry ...",
                                        "intent": "create_inquiry",
                                        "created_at": "2026-02-14T18:01:02Z",
                                    },
                                ],
                            }
                        ],
                        response_only=True,
                    )
                ],
            )
        },
    )
    def get(self, request):
        user_id = request.query_params.get("user_id")
        session_id = request.query_params.get("session_id")
        from_date = request.query_params.get("from")
        to_date = request.query_params.get("to")

        sessions_limit = self._safe_limit(
            request.query_params.get("sessions_limit"),
            default=20,
            max_value=100,
        )
        messages_limit = self._safe_limit(
            request.query_params.get("messages_limit"),
            default=100,
            max_value=500,
        )

        sessions_qs = (
            ChatSession.objects.select_related("user")
            .annotate(total_messages=Count("messages"))
            .order_by("-updated_at")
        )
        if user_id:
            sessions_qs = sessions_qs.filter(user_id=user_id)
        if session_id:
            sessions_qs = sessions_qs.filter(id=session_id)
        if from_date:
            try:
                sessions_qs = sessions_qs.filter(created_at__gte=timezone.datetime.fromisoformat(from_date))
            except ValueError:
                pass
        if to_date:
            try:
                sessions_qs = sessions_qs.filter(created_at__lte=timezone.datetime.fromisoformat(to_date))
            except ValueError:
                pass

        sessions = list(sessions_qs[:sessions_limit])
        if not sessions:
            return Response([])

        session_ids = [session.id for session in sessions]
        messages_qs = (
            ChatMessage.objects.filter(session_id__in=session_ids)
            .only("id", "session_id", "role", "content", "intent", "created_at")
            .order_by("session_id", "-created_at")
        )

        messages_by_session: dict[int, list[ChatMessage]] = defaultdict(list)
        for message in messages_qs:
            bucket = messages_by_session[message.session_id]
            if len(bucket) >= messages_limit:
                continue
            bucket.append(message)

        payload = []
        for session in sessions:
            rows = list(reversed(messages_by_session.get(session.id, [])))
            messages = [
                {
                    "id": row.id,
                    "role": "customer" if row.role == ChatMessage.ROLE_USER else "ai",
                    "original_role": row.role,
                    "content": row.content,
                    "intent": row.intent,
                    "created_at": row.created_at,
                }
                for row in rows
            ]
            payload.append(
                {
                    "session_id": session.id,
                    "user_id": session.user_id,
                    "user_full_name": session.user.full_name,
                    "user_email": session.user.email,
                    "language": session.language,
                    "created_at": session.created_at,
                    "updated_at": session.updated_at,
                    "total_messages": session.total_messages,
                    "returned_messages": len(messages),
                    "messages": messages,
                }
            )

        serializer = DashboardChatSessionHistorySerializer(payload, many=True)
        return Response(serializer.data)

    @staticmethod
    def _safe_limit(value, *, default: int, max_value: int) -> int:
        try:
            parsed = int(value) if value is not None else default
        except (TypeError, ValueError):
            parsed = default
        return min(max_value, max(1, parsed))


class ChatbotView(APIView):
    permission_classes = [IsCustomer]

    @extend_schema(
        tags=["Website/App - Customer"],
        summary="Customer chatbot (website/app)",
        description=(
            "Send a customer message and receive a response from the chatbot. "
            "Pass `session_id` to continue the same conversation. "
            "Language is detected per message (Arabic/English) and stored on the session."
        ),
        request=ChatRequestSerializer,
        responses={
            200: OpenApiResponse(
                response=ChatResponseSerializer,
                description="Chatbot response payload.",
                examples=[
                    OpenApiExample(
                        "Chat Response (EN)",
                        value={
                            "message": "I found matching units. Would you like details?",
                            "intent": "search_units",
                            "data": {
                                "units": [
                                    {
                                        "id": 10,
                                        "title_en": "Studio",
                                        "title_ar": "Studio",
                                        "price": "1200000",
                                        "project_name_en": "New Cairo",
                                        "project_name_ar": "New Cairo",
                                    }
                                ]
                            },
                            "meta": {
                                "session_id": 14,
                                "language": "en",
                                "confidence": 0.82,
                                "latency_ms": 420,
                                "fallback": False,
                            },
                        },
                        response_only=True,
                    )
                ],
            )
        },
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

        payload = service.handle_user_message(
            message=serializer.validated_data["message"]
        )

        response_serializer = ChatResponseSerializer(data=payload)
        response_serializer.is_valid(raise_exception=True)

        return Response(
            response_serializer.validated_data,
            status=status.HTTP_200_OK,
        )

class DashboardChatSessionView(APIView):
    permission_classes = [IsStaffOrHigher]

    @extend_schema(
        tags=["Dashboard - Customer"],
        summary="Retrieve a single chat session (staff+)",
        description="Returns a single chat session with all messages for review.",
        responses=DashboardChatSessionHistorySerializer,
    )
    def get(self, request, session_id):

        session = get_object_or_404(ChatSession, id=session_id)

        messages_qs = session.messages.filter(is_deleted=False)

        messages_data = []
        for m in messages_qs:
            messages_data.append({
                "id": m.id,
                "role": "customer" if m.role == ChatMessage.ROLE_USER else "ai",
                "original_role": m.role,
                "content": m.content,
                "intent": m.intent,
                "created_at": m.created_at,
            })

        payload = {
            "session_id": session.id,
            "user_id": session.user.id,
            "user_full_name": session.user.get_full_name(),
            "user_email": session.user.email,
            "language": session.language,
            "created_at": session.created_at,
            "updated_at": session.updated_at,
            "total_messages": messages_qs.count(),
            "returned_messages": len(messages_data),
            "messages": messages_data,
        }

        serializer = DashboardChatSessionHistorySerializer(payload)

        return Response(serializer.data)
