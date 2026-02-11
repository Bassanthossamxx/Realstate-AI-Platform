from __future__ import annotations

from django.db.models import Case, F, IntegerField, When
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import generics, status
from rest_framework.filters import SearchFilter
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView
from drf_spectacular.utils import OpenApiParameter, extend_schema, extend_schema_view

from apps.core.choices import EntityType, EventType, UnitStatus, UserRoles
from apps.core.filters import apply_unit_filters
from apps.core.permissions import IsCustomer, IsDeveloper, IsManagerOrSuperadmin, IsStaffOrHigher
from apps.systems.recommendations import (
	clamp_recommendation_limit,
	refresh_customer_recommendation_snapshot,
	trigger_weekly_recommendation_refresh_for_request,
)
from apps.systems.utils import log_event

from .models import Unit, UnitType
from .serializers import (
	UnitDetailSerializer,
	UnitListSerializer,
	UnitReviewSerializer,
	UnitTypeSerializer,
	UnitWriteSerializer,
)


@extend_schema_view(
	get=extend_schema(tags=['Website/App - Unit Types'], summary='List unit types (public)'),
	post=extend_schema(tags=['Dashboard - Unit Types'], summary='Create unit type (staff+)'),
)
class UnitTypeListCreateView(generics.ListCreateAPIView):
	queryset = UnitType.objects.all().order_by('id')
	serializer_class = UnitTypeSerializer
	filter_backends = [SearchFilter]
	search_fields = ['name_en', 'name_ar']

	def get_permissions(self):
		if self.request.method in ['GET', 'HEAD', 'OPTIONS']:
			return [AllowAny()]
		return [IsStaffOrHigher()]


@extend_schema_view(
	get=extend_schema(tags=['Website/App - Unit Types'], summary='Retrieve unit type (public)'),
	put=extend_schema(tags=['Dashboard - Unit Types'], summary='Update unit type (staff+)'),
	patch=extend_schema(tags=['Dashboard - Unit Types'], summary='Partially update unit type (staff+)'),
	delete=extend_schema(tags=['Dashboard - Unit Types'], summary='Delete unit type (manager+)'),
)
class UnitTypeRetrieveUpdateDestroyView(generics.RetrieveUpdateDestroyAPIView):
	queryset = UnitType.objects.all()
	serializer_class = UnitTypeSerializer

	def get_permissions(self):
		if self.request.method in ['GET', 'HEAD', 'OPTIONS']:
			return [AllowAny()]
		if self.request.method in ['PUT', 'PATCH']:
			return [IsStaffOrHigher()]
		if self.request.method == 'DELETE':
			return [IsManagerOrSuperadmin()]
		return [AllowAny()]


def _scope_units(qs, request):
	user = getattr(request, "user", None)
	if user is None or not user.is_authenticated:
		return qs.filter(status=UnitStatus.APPROVED, is_active=True)

	if user.role == UserRoles.DEVELOPER:
		if user.developer_id:
			return qs.filter(developer_id=user.developer_id)
		return qs.none()

	if user.role in {UserRoles.STAFF, UserRoles.MANAGER, UserRoles.SUPERUSER}:
		return qs

	return qs.filter(status=UnitStatus.APPROVED, is_active=True)


def _apply_unit_sort(qs, params):
	sort = (params.get("sort") or "").strip().lower()
	if sort == "price_asc":
		return qs.order_by("original_price", "id")
	if sort == "price_desc":
		return qs.order_by("-original_price", "-id")
	if sort == "oldest":
		return qs.order_by("created_at", "id")
	if sort == "popular":
		return qs.order_by("-view_count", "-created_at")
	return qs.order_by("-created_at")


@extend_schema_view(
	get=extend_schema(
		tags=["Website/App - Units", "Developer Portal - Units", "Dashboard - Units"],
		summary="List units (public/dashboard)",
		description=(
			"Public for read operations. Send `Authorization: Bearer <access_token>` when available "
			"so customer behavior can be tracked for recommendations/chatbot personalization."
		),
		parameters=[
			OpenApiParameter(name="search", type=str, location=OpenApiParameter.QUERY),
			OpenApiParameter(name="project", type=int, location=OpenApiParameter.QUERY),
			OpenApiParameter(name="developer", type=int, location=OpenApiParameter.QUERY),
			OpenApiParameter(name="unit_type", type=int, location=OpenApiParameter.QUERY),
			OpenApiParameter(name="features", type=str, location=OpenApiParameter.QUERY),
			OpenApiParameter(name="status", type=str, location=OpenApiParameter.QUERY),
			OpenApiParameter(name="is_active", type=bool, location=OpenApiParameter.QUERY),
			OpenApiParameter(name="has_offer", type=bool, location=OpenApiParameter.QUERY),
			OpenApiParameter(name="is_resale", type=bool, location=OpenApiParameter.QUERY),
			OpenApiParameter(name="min_price", type=str, location=OpenApiParameter.QUERY),
			OpenApiParameter(name="max_price", type=str, location=OpenApiParameter.QUERY),
			OpenApiParameter(name="min_area", type=str, location=OpenApiParameter.QUERY),
			OpenApiParameter(name="max_area", type=str, location=OpenApiParameter.QUERY),
			OpenApiParameter(name="sort", type=str, location=OpenApiParameter.QUERY),
		],
	),
	post=extend_schema(
		tags=["Developer Portal - Units", "Dashboard - Units"],
		summary="Create unit (developer/staff+)",
	),
)
class UnitListCreateView(generics.ListCreateAPIView):
	filter_backends = [SearchFilter]
	search_fields = [
		"title_en",
		"title_ar",
		"developer__name_en",
		"developer__name_ar",
		"project__title_en",
		"project__title_ar",
		"unit_type__name_en",
		"unit_type__name_ar",
		"features__name_en",
		"features__name_ar",
	]

	def get_queryset(self):
		trigger_weekly_recommendation_refresh_for_request(self.request)
		qs = (
			Unit.objects.select_related(
				"developer",
				"project",
				"unit_type",
				"created_by",
				"approved_by",
			)
			.prefetch_related("features")
		)
		qs = _scope_units(qs, self.request)
		qs = apply_unit_filters(qs, self.request.query_params)
		return _apply_unit_sort(qs, self.request.query_params)

	def get_serializer_class(self):
		if self.request.method in ["GET", "HEAD", "OPTIONS"]:
			return UnitListSerializer
		return UnitWriteSerializer

	def get_permissions(self):
		if self.request.method in ["GET", "HEAD", "OPTIONS"]:
			return [AllowAny()]
		return [(IsStaffOrHigher | IsDeveloper)()]

	def create(self, request, *args, **kwargs):
		serializer = self.get_serializer(data=request.data)
		serializer.is_valid(raise_exception=True)
		self.perform_create(serializer)
		instance = serializer.instance
		response_serializer = UnitDetailSerializer(
			instance, context={"request": request}
		)
		headers = self.get_success_headers(response_serializer.data)
		return Response(response_serializer.data, status=status.HTTP_201_CREATED, headers=headers)


@extend_schema_view(
	get=extend_schema(
		tags=["Developer Portal - Units", "Dashboard - Units"],
		summary="Retrieve unit (dashboard/developer portal)",
	),
	put=extend_schema(
		tags=["Developer Portal - Units", "Dashboard - Units"],
		summary="Update unit (developer/staff+)",
	),
	patch=extend_schema(
		tags=["Developer Portal - Units", "Dashboard - Units"],
		summary="Partially update unit (developer/staff+)",
	),
	delete=extend_schema(
		tags=["Developer Portal - Units", "Dashboard - Units"],
		summary="Delete unit (developer soft-delete / staff+ hard-delete)",
	),
)
class UnitRetrieveUpdateDestroyView(generics.RetrieveUpdateDestroyAPIView):
	def get_queryset(self):
		qs = (
			Unit.objects.select_related(
				"developer",
				"project",
				"unit_type",
				"created_by",
				"approved_by",
			)
			.prefetch_related("features", "images")
		)
		return _scope_units(qs, self.request)

	def get_serializer_class(self):
		if self.request.method in ["GET", "HEAD", "OPTIONS"]:
			return UnitDetailSerializer
		return UnitWriteSerializer

	def get_permissions(self):
		if self.request.method in ["GET", "HEAD", "OPTIONS"]:
			return [(IsStaffOrHigher | IsDeveloper)()]
		return [(IsStaffOrHigher | IsDeveloper)()]

	def update(self, request, *args, **kwargs):
		partial = kwargs.pop("partial", False)
		instance = self.get_object()
		serializer = self.get_serializer(instance, data=request.data, partial=partial)
		serializer.is_valid(raise_exception=True)
		self.perform_update(serializer)
		response_serializer = UnitDetailSerializer(
			serializer.instance, context={"request": request}
		)
		return Response(response_serializer.data)

	def retrieve(self, request, *args, **kwargs):
		instance = self.get_object()
		Unit.objects.filter(id=instance.id).update(view_count=F("view_count") + 1)
		instance.refresh_from_db(fields=["view_count"])
		serializer = UnitDetailSerializer(instance, context={"request": request})
		log_event(
			user=getattr(request, "user", None),
			user_agent=request.META.get("HTTP_USER_AGENT", ""),
			event_type=EventType.UNIT_VIEW,
			entity_type=EntityType.UNIT,
			entity_id=instance.id,
			metadata={
				"project_id": instance.project_id,
				"project_slug": getattr(instance.project, "slug", None),
				"developer_id": instance.developer_id,
				"developer_slug": getattr(instance.developer, "slug", None),
				"unit_type_id": instance.unit_type_id,
			},
		)
		return Response(serializer.data)

	def perform_destroy(self, instance: Unit) -> None:
		user = getattr(self.request, "user", None)
		if user is not None and user.is_authenticated and user.role == UserRoles.DEVELOPER:
			instance.is_active = False
			instance.save(update_fields=["is_active"])
			return
		instance.delete()


@extend_schema(
	tags=["Website/App - Units"],
	summary="Retrieve unit by project slug + unit id (public)",
	description=(
		"Public endpoint. Send `Authorization: Bearer <access_token>` when available "
		"to track views for recommendation/chatbot quality."
	),
)
class UnitPublicRetrieveView(APIView):
	permission_classes = [AllowAny]

	def get(self, request, project_slug: str, unit_id: int):
		qs = (
			Unit.objects.select_related("developer", "project", "unit_type")
			.prefetch_related("features", "images")
			.filter(
				status=UnitStatus.APPROVED,
				is_active=True,
				project__slug=project_slug,
			)
		)
		instance = get_object_or_404(qs, id=unit_id)
		Unit.objects.filter(id=instance.id).update(view_count=F("view_count") + 1)
		instance.refresh_from_db(fields=["view_count"])
		serializer = UnitDetailSerializer(instance, context={"request": request})
		log_event(
			user=getattr(request, "user", None),
			user_agent=request.META.get("HTTP_USER_AGENT", ""),
			event_type=EventType.UNIT_VIEW,
			entity_type=EntityType.UNIT,
			entity_id=instance.id,
			metadata={
				"project_id": instance.project_id,
				"project_slug": getattr(instance.project, "slug", None),
				"developer_id": instance.developer_id,
				"developer_slug": getattr(instance.developer, "slug", None),
				"unit_type_id": instance.unit_type_id,
			},
		)
		return Response(serializer.data)


@extend_schema(
	tags=["Dashboard - Units"],
	summary="Approve or reject unit (staff+)",
	request=UnitReviewSerializer,
	responses={200: UnitDetailSerializer},
)
class UnitReviewView(APIView):
	permission_classes = [IsStaffOrHigher]

	def post(self, request, pk: int):
		unit = get_object_or_404(Unit, pk=pk)
		serializer = UnitReviewSerializer(data=request.data)
		serializer.is_valid(raise_exception=True)
		approve = serializer.validated_data["approve"]
		rejection_comment = serializer.validated_data.get("rejection_comment")

		if approve:
			unit.status = UnitStatus.APPROVED
			unit.rejection_comment = None
			unit.approved_by = request.user
			unit.approved_at = timezone.now()
		else:
			unit.status = UnitStatus.REJECTED
			unit.rejection_comment = rejection_comment
			unit.approved_by = None
			unit.approved_at = None

		unit.save(update_fields=["status", "rejection_comment", "approved_by", "approved_at"])

		response_serializer = UnitDetailSerializer(unit, context={"request": request})
		return Response(response_serializer.data, status=status.HTTP_200_OK)


@extend_schema(
	tags=["Dashboard - Units"],
	summary="Restore unit (staff+)",
	responses={200: UnitDetailSerializer},
)
class UnitRestoreView(APIView):
	permission_classes = [IsStaffOrHigher]

	def post(self, request, pk: int):
		unit = get_object_or_404(Unit, pk=pk)
		unit.is_active = True
		unit.save(update_fields=["is_active"])

		serializer = UnitDetailSerializer(unit, context={"request": request})
		return Response(serializer.data, status=status.HTTP_200_OK)


@extend_schema(
	tags=["Website/App - Units"],
	summary="List special offer units (public)",
)
class UnitSpecialOffersView(generics.ListAPIView):
	serializer_class = UnitListSerializer
	permission_classes = [AllowAny]
	filter_backends = [SearchFilter]
	search_fields = [
		"title_en",
		"title_ar",
		"developer__name_en",
		"developer__name_ar",
		"project__title_en",
		"project__title_ar",
		"unit_type__name_en",
		"unit_type__name_ar",
	]

	def get_queryset(self):
		trigger_weekly_recommendation_refresh_for_request(self.request)
		now = timezone.now()
		qs = (
			Unit.objects.select_related("developer", "project", "unit_type")
			.prefetch_related("features")
			.filter(
				has_offer=True,
				offer_start_at__lte=now,
				offer_end_at__gte=now,
				status=UnitStatus.APPROVED,
				is_active=True,
			)
		)
		qs = apply_unit_filters(qs, self.request.query_params)
		return _apply_unit_sort(qs, self.request.query_params)


@extend_schema(
	tags=["Website/App - Units"],
	summary="List resale units (public)",
)
class UnitResaleListView(generics.ListAPIView):
	serializer_class = UnitListSerializer
	permission_classes = [AllowAny]
	filter_backends = [SearchFilter]
	search_fields = [
		"title_en",
		"title_ar",
		"developer__name_en",
		"developer__name_ar",
		"project__title_en",
		"project__title_ar",
		"unit_type__name_en",
		"unit_type__name_ar",
	]

	def get_queryset(self):
		trigger_weekly_recommendation_refresh_for_request(self.request)
		qs = (
			Unit.objects.select_related("developer", "project", "unit_type")
			.prefetch_related("features")
			.filter(is_resale=True, status=UnitStatus.APPROVED, is_active=True)
		)
		qs = apply_unit_filters(qs, self.request.query_params)
		return _apply_unit_sort(qs, self.request.query_params)

@extend_schema(
	tags=["Website/App - Units"],
	summary="List unit recommendations for current customer",
	description=(
		"Customer-only endpoint. Default `limit` is 10. "
		"Allowed range is 10..30. Recommendations are stored per customer in DB "
		"and refreshed weekly."
	),
	parameters=[
		OpenApiParameter(name="limit", type=int, location=OpenApiParameter.QUERY),
	],
)
class UnitRecommendationView(APIView):
	permission_classes = [IsCustomer]

	def get(self, request):
		limit = clamp_recommendation_limit(request.query_params.get("limit"))
		user = request.user
		snapshot = refresh_customer_recommendation_snapshot(user)
		recommended_ids = list((snapshot.recommendation_unit_ids if snapshot else []) or [])
		target_ids = recommended_ids[:limit]

		if target_ids:
			preserved_order = Case(
				*[When(id=unit_id, then=index) for index, unit_id in enumerate(target_ids)],
				output_field=IntegerField(),
			)
			results = list(
				Unit.objects.select_related("developer", "project", "unit_type")
				.prefetch_related("features")
				.filter(id__in=target_ids, status=UnitStatus.APPROVED, is_active=True)
				.order_by(preserved_order)
			)
		else:
			results = []

		serializer = UnitListSerializer(results, many=True, context={"request": request})
		return Response(
			{
				"count": len(serializer.data),
				"limit": limit,
				"results": serializer.data,
				"refreshed_at": snapshot.refreshed_at if snapshot else None,
				"valid_until": snapshot.valid_until if snapshot else None,
			}
		)
