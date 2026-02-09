from django.db.models import Q
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework import status
from drf_spectacular.utils import OpenApiParameter, extend_schema

from apps.core.choices import ProjectStatus, UnitStatus, UserRoles
from apps.projects.models import Project
from apps.projects.serializers import ProjectListSerializer
from apps.units.models import Unit
from apps.units.serializers import UnitListSerializer
from .models import SearchHistory
from .serializers import SearchQuerySerializer, SearchResponseSerializer, SearchHistorySerializer


class GlobalSearchView(APIView):
    permission_classes = [AllowAny]

    @extend_schema(
        tags=["Website/App - Search"],
        summary="Global search (projects + units)",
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
            | Q(developer__name_en__icontains=query)
            | Q(developer__name_ar__icontains=query)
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
            | Q(developer__name_en__icontains=query)
            | Q(developer__name_ar__icontains=query)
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
        if user is not None and user.is_authenticated:
            if user.role != UserRoles.CUSTOMER:
                return Response(
                    {"detail": "Only customers can view search history."},
                    status=status.HTTP_403_FORBIDDEN,
                )
            qs = SearchHistory.objects.filter(user=user)
        else:
            qs = SearchHistory.objects.filter(
                ip_address=request.META.get("REMOTE_ADDR", "")
            )

        rows = list(qs.order_by("-created_at")[:limit])
        serializer = SearchHistorySerializer(rows, many=True)
        return Response(serializer.data)
