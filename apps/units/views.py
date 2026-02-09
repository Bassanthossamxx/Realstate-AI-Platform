from __future__ import annotations

from django.db.models import Q
from django.db.models import F
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import generics, status
from rest_framework.filters import SearchFilter
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView
from drf_spectacular.utils import OpenApiParameter, extend_schema, extend_schema_view

from apps.core.choices import UnitStatus, UserRoles
from apps.core.filters import parse_bool_param, parse_csv_ints
from apps.core.permissions import IsDeveloper, IsManagerOrSuperadmin, IsStaffOrHigher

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


def _apply_unit_filters(qs, params):
	project_id = params.get("project")
	if project_id:
		qs = qs.filter(project_id=project_id)

	developer_id = params.get("developer")
	if developer_id:
		qs = qs.filter(developer_id=developer_id)

	unit_type_id = params.get("unit_type")
	if unit_type_id:
		qs = qs.filter(unit_type_id=unit_type_id)

	status = params.get("status")
	if status in {choice[0] for choice in UnitStatus.choices}:
		qs = qs.filter(status=status)

	is_active = parse_bool_param(params.get("is_active"))
	if is_active is not None:
		qs = qs.filter(is_active=is_active)

	feature_ids = parse_csv_ints(params.get("features"))
	if feature_ids:
		qs = qs.filter(features__id__in=feature_ids)

	has_offer = parse_bool_param(params.get("has_offer"))
	if has_offer is not None:
		qs = qs.filter(has_offer=has_offer)

	is_resale = parse_bool_param(params.get("is_resale"))
	if is_resale is not None:
		qs = qs.filter(is_resale=is_resale)

	min_price = params.get("min_price")
	if min_price:
		qs = qs.filter(original_price__gte=min_price)

	max_price = params.get("max_price")
	if max_price:
		qs = qs.filter(original_price__lte=max_price)

	min_area = params.get("min_area")
	if min_area:
		qs = qs.filter(area_sqm__gte=min_area)

	max_area = params.get("max_area")
	if max_area:
		qs = qs.filter(area_sqm__lte=max_area)

	return qs.distinct()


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
		qs = _apply_unit_filters(qs, self.request.query_params)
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
		tags=["Website/App - Units", "Developer Portal - Units", "Dashboard - Units"],
		summary="Retrieve unit (public/dashboard)",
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
			return [AllowAny()]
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
		return Response(serializer.data)

	def perform_destroy(self, instance: Unit) -> None:
		user = getattr(self.request, "user", None)
		if user is not None and user.is_authenticated and user.role == UserRoles.DEVELOPER:
			instance.is_active = False
			instance.save(update_fields=["is_active"])
			return
		instance.delete()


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
		qs = (
			Unit.objects.select_related("developer", "project", "unit_type")
			.prefetch_related("features")
			.filter(has_offer=True, status=UnitStatus.APPROVED, is_active=True)
		)
		qs = _apply_unit_filters(qs, self.request.query_params)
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
		qs = (
			Unit.objects.select_related("developer", "project", "unit_type")
			.prefetch_related("features")
			.filter(is_resale=True, status=UnitStatus.APPROVED, is_active=True)
		)
		qs = _apply_unit_filters(qs, self.request.query_params)
		return _apply_unit_sort(qs, self.request.query_params)
