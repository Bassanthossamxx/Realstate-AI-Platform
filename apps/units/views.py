from __future__ import annotations

from collections import Counter
from datetime import timedelta
from decimal import Decimal, InvalidOperation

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

from apps.core.choices import EntityType, EventType, UnitStatus, UserRoles
from apps.core.filters import apply_unit_filters
from apps.core.permissions import IsCustomer, IsDeveloper, IsManagerOrSuperadmin, IsStaffOrHigher
from apps.systems.models import EventLog, SearchHistory
from apps.systems.utils import log_event
from apps.users.models import Favorite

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
		qs = (
			Unit.objects.select_related("developer", "project", "unit_type")
			.prefetch_related("features")
			.filter(is_resale=True, status=UnitStatus.APPROVED, is_active=True)
		)
		qs = apply_unit_filters(qs, self.request.query_params)
		return _apply_unit_sort(qs, self.request.query_params)


def _clamp_recommendation_limit(raw_limit: str | None) -> int:
	try:
		limit = int(raw_limit) if raw_limit is not None else 10
	except (TypeError, ValueError):
		limit = 10
	return min(30, max(10, limit))


def _to_decimal(value) -> Decimal | None:
	if value is None:
		return None
	try:
		return Decimal(str(value))
	except (InvalidOperation, TypeError, ValueError):
		return None


def _score_distance(value: Decimal | None, target: Decimal | None) -> float:
	if value is None or target is None:
		return 0.0
	denominator = max(abs(float(target)), 1.0)
	diff_ratio = abs(float(value - target)) / denominator
	return max(0.0, 1.0 - diff_ratio)


def _score_with_range(value: Decimal | None, minimum: Decimal | None, maximum: Decimal | None) -> float:
	if value is None:
		return 0.0
	if minimum is not None and value < minimum:
		delta = minimum - value
		denominator = max(abs(float(minimum)), 1.0)
		return max(0.0, 1.0 - (float(delta) / denominator))
	if maximum is not None and value > maximum:
		delta = value - maximum
		denominator = max(abs(float(maximum)), 1.0)
		return max(0.0, 1.0 - (float(delta) / denominator))
	return 1.0 if minimum is not None or maximum is not None else 0.0


def _score_year_distance(value: int | None, target: float | None) -> float:
	if value is None or target is None:
		return 0.0
	diff = abs(float(value) - target)
	# Within 1 year is very strong; degrade over 10 years window.
	return max(0.0, 1.0 - (diff / 10.0))


def _extract_customer_preferences(user) -> dict:
	now = timezone.now()
	since = now - timedelta(days=60)

	weight_map = {
		EventType.FAVORITE_ADD: 5,
		EventType.INQUIRY: 4,
		EventType.COMPARE: 3,
		EventType.UNIT_VIEW: 2,
	}

	unit_ids: set[int] = set()
	developer_weights: Counter[int] = Counter()
	project_weights: Counter[int] = Counter()
	feature_weights: Counter[int] = Counter()
	interacted_unit_ids: set[int] = set()

	weighted_price_sum = Decimal("0")
	weighted_area_sum = Decimal("0")
	total_value_weight = Decimal("0")
	weighted_delivery_year_sum = 0.0
	total_delivery_weight = 0.0

	price_mins: list[Decimal] = []
	price_maxs: list[Decimal] = []
	area_mins: list[Decimal] = []
	area_maxs: list[Decimal] = []

	events = list(
		EventLog.objects.filter(
			user=user,
			created_at__gte=since,
			event_type__in=[
				EventType.UNIT_VIEW,
				EventType.FAVORITE_ADD,
				EventType.INQUIRY,
				EventType.COMPARE,
			],
		)
		.order_by("-created_at")[:500]
	)

	for event in events:
		weight = weight_map.get(event.event_type, 1)
		metadata = event.metadata or {}

		if event.entity_type == EntityType.UNIT and event.entity_id:
			unit_ids.add(event.entity_id)
			interacted_unit_ids.add(event.entity_id)

		if event.entity_type == EntityType.PROJECT and event.entity_id:
			project_weights[event.entity_id] += weight

		project_id = metadata.get("project_id")
		if isinstance(project_id, int):
			project_weights[project_id] += weight

		developer_id = metadata.get("developer_id")
		if isinstance(developer_id, int):
			developer_weights[developer_id] += weight

		unit_id = metadata.get("unit_id")
		if isinstance(unit_id, int):
			unit_ids.add(unit_id)
			interacted_unit_ids.add(unit_id)

		left_id = metadata.get("left_id")
		if isinstance(left_id, int):
			unit_ids.add(left_id)
			interacted_unit_ids.add(left_id)

		right_id = metadata.get("right_id")
		if isinstance(right_id, int):
			unit_ids.add(right_id)
			interacted_unit_ids.add(right_id)

	favorites = list(
		Favorite.objects.filter(user=user)
		.select_related("unit", "project")
		.order_by("-created_at")[:200]
	)
	for favorite in favorites:
		if favorite.unit_id:
			unit_ids.add(favorite.unit_id)
			interacted_unit_ids.add(favorite.unit_id)
		if favorite.project_id:
			project_weights[favorite.project_id] += 5

	seed_units = list(
		Unit.objects.filter(id__in=unit_ids, status=UnitStatus.APPROVED, is_active=True)
		.prefetch_related("features")
		.only("id", "project_id", "developer_id", "original_price", "area_sqm")
	)

	for unit in seed_units:
		developer_weights[unit.developer_id] += 1
		project_weights[unit.project_id] += 1
		for feature in unit.features.all():
			feature_weights[feature.id] += 1

		price = _to_decimal(unit.original_price)
		area = _to_decimal(unit.area_sqm)
		if price is not None:
			weighted_price_sum += price
			total_value_weight += Decimal("1")
		if area is not None:
			weighted_area_sum += area
		if unit.delivery_year is not None:
			weighted_delivery_year_sum += float(unit.delivery_year)
			total_delivery_weight += 1.0

	search_rows = list(
		SearchHistory.objects.filter(user=user, created_at__gte=since)
		.order_by("-created_at")[:200]
	)
	for row in search_rows:
		filters = row.filters or {}

		feature_ids_raw = filters.get("features")
		if isinstance(feature_ids_raw, str):
			for item in feature_ids_raw.split(","):
				item = item.strip()
				if item.isdigit():
					feature_weights[int(item)] += 2

		developer_raw = filters.get("developer")
		if isinstance(developer_raw, str) and developer_raw.isdigit():
			developer_weights[int(developer_raw)] += 2

		project_raw = filters.get("project")
		if isinstance(project_raw, str) and project_raw.isdigit():
			project_weights[int(project_raw)] += 2

		min_price = _to_decimal(filters.get("min_price"))
		max_price = _to_decimal(filters.get("max_price"))
		min_area = _to_decimal(filters.get("min_area"))
		max_area = _to_decimal(filters.get("max_area"))

		if min_price is not None:
			price_mins.append(min_price)
		if max_price is not None:
			price_maxs.append(max_price)
		if min_area is not None:
			area_mins.append(min_area)
		if max_area is not None:
			area_maxs.append(max_area)

	target_price = None
	target_area = None
	target_delivery_year = None
	if total_value_weight > 0:
		target_price = weighted_price_sum / total_value_weight
		target_area = weighted_area_sum / total_value_weight
	if total_delivery_weight > 0:
		target_delivery_year = weighted_delivery_year_sum / total_delivery_weight

	return {
		"interacted_unit_ids": interacted_unit_ids,
		"feature_weights": feature_weights,
		"developer_weights": developer_weights,
		"project_weights": project_weights,
		"target_price": target_price,
		"target_area": target_area,
		"target_delivery_year": target_delivery_year,
		"price_min": max(price_mins) if price_mins else None,
		"price_max": min(price_maxs) if price_maxs else None,
		"area_min": max(area_mins) if area_mins else None,
		"area_max": min(area_maxs) if area_maxs else None,
	}


def _score_unit_recommendation(unit: Unit, profile: dict) -> float:
	feature_weights: Counter[int] = profile["feature_weights"]
	developer_weights: Counter[int] = profile["developer_weights"]
	project_weights: Counter[int] = profile["project_weights"]
	target_price: Decimal | None = profile["target_price"]
	target_area: Decimal | None = profile["target_area"]
	target_delivery_year: float | None = profile["target_delivery_year"]

	total_feature_pref = sum(feature_weights.values())
	if total_feature_pref > 0:
		match_weight = sum(feature_weights.get(feature.id, 0) for feature in unit.features.all())
		feature_score = min(1.0, match_weight / total_feature_pref)
	else:
		feature_score = 0.0

	price_score = _score_distance(_to_decimal(unit.original_price), target_price)
	area_score = _score_distance(_to_decimal(unit.area_sqm), target_area)
	delivery_year_score = _score_year_distance(unit.delivery_year, target_delivery_year)

	range_price_score = _score_with_range(
		_to_decimal(unit.original_price),
		profile["price_min"],
		profile["price_max"],
	)
	range_area_score = _score_with_range(
		_to_decimal(unit.area_sqm),
		profile["area_min"],
		profile["area_max"],
	)

	if range_price_score > 0:
		price_score = (price_score * 0.7) + (range_price_score * 0.3)
	if range_area_score > 0:
		area_score = (area_score * 0.7) + (range_area_score * 0.3)

	max_dev_weight = max(developer_weights.values()) if developer_weights else 0
	max_proj_weight = max(project_weights.values()) if project_weights else 0

	developer_score = (
		(developer_weights.get(unit.developer_id, 0) / max_dev_weight)
		if max_dev_weight
		else 0.0
	)
	project_score = (
		(project_weights.get(unit.project_id, 0) / max_proj_weight)
		if max_proj_weight
		else 0.0
	)

	return (
		(feature_score * 0.35)
		+ (price_score * 0.15)
		+ (area_score * 0.15)
		+ (delivery_year_score * 0.15)
		+ (developer_score * 0.1)
		+ (project_score * 0.1)
	)


@extend_schema(
	tags=["Website/App - Units"],
	summary="List unit recommendations for current customer",
	description=(
		"Customer-only endpoint. Default `limit` is 10. "
		"Allowed range is 10..30."
	),
	parameters=[
		OpenApiParameter(name="limit", type=int, location=OpenApiParameter.QUERY),
	],
)
class UnitRecommendationView(APIView):
	permission_classes = [IsCustomer]

	def get(self, request):
		limit = _clamp_recommendation_limit(request.query_params.get("limit"))
		user = request.user

		base_qs = (
			Unit.objects.select_related("developer", "project", "unit_type")
			.prefetch_related("features")
			.filter(status=UnitStatus.APPROVED, is_active=True)
		)

		profile = _extract_customer_preferences(user)
		interacted_unit_ids: set[int] = profile["interacted_unit_ids"]

		has_personal_signal = any(
			[
				bool(profile["feature_weights"]),
				bool(profile["developer_weights"]),
				bool(profile["project_weights"]),
				profile["target_price"] is not None,
				profile["target_area"] is not None,
				profile["target_delivery_year"] is not None,
			]
		)

		results: list[Unit] = []
		seen_ids: set[int] = set()

		if has_personal_signal:
			candidate_filter = Q()
			top_features = [feature_id for feature_id, _ in profile["feature_weights"].most_common(15)]
			top_developers = [dev_id for dev_id, _ in profile["developer_weights"].most_common(10)]
			top_projects = [project_id for project_id, _ in profile["project_weights"].most_common(10)]

			if top_features:
				candidate_filter |= Q(features__id__in=top_features)
			if top_developers:
				candidate_filter |= Q(developer_id__in=top_developers)
			if top_projects:
				candidate_filter |= Q(project_id__in=top_projects)

			if candidate_filter:
				candidates = list(
					base_qs.filter(candidate_filter)
					.exclude(id__in=interacted_unit_ids)
					.distinct()[:500]
				)
				scored = sorted(
					candidates,
					key=lambda unit: (_score_unit_recommendation(unit, profile), unit.view_count, unit.created_at),
					reverse=True,
				)
				for unit in scored:
					if unit.id in seen_ids:
						continue
					results.append(unit)
					seen_ids.add(unit.id)
					if len(results) >= limit:
						break

		if len(results) < limit:
			trending_fill = list(
				base_qs.exclude(id__in=seen_ids)
				.exclude(id__in=interacted_unit_ids)
				.order_by("-view_count", "-created_at")[: (limit * 3)]
			)
			for unit in trending_fill:
				if unit.id in seen_ids:
					continue
				results.append(unit)
				seen_ids.add(unit.id)
				if len(results) >= limit:
					break

		serializer = UnitListSerializer(results[:limit], many=True, context={"request": request})
		return Response(
			{
				"count": len(serializer.data),
				"limit": limit,
				"results": serializer.data,
			}
		)
