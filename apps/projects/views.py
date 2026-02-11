from __future__ import annotations

from django.db.models import Count
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import generics, status
from rest_framework.filters import SearchFilter
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView
from drf_spectacular.utils import OpenApiParameter, extend_schema, extend_schema_view

from apps.core.choices import EntityType, EventType, ProjectStatus, UserRoles
from apps.core.filters import apply_project_filters
from apps.core.permissions import IsDeveloper, IsStaffOrHigher
from apps.systems.recommendations import trigger_weekly_recommendation_refresh_for_request
from apps.systems.utils import log_event

from .models import Project
from .serializers import (
	ProjectDetailSerializer,
	ProjectListSerializer,
	ProjectReviewSerializer,
	ProjectWriteSerializer,
)


def _scope_projects(qs, request):
	"""Apply role-based visibility rules for projects."""
	user = getattr(request, "user", None)
	if user is None or not user.is_authenticated:
		return qs.filter(status=ProjectStatus.APPROVED, is_active=True)

	if user.role == UserRoles.DEVELOPER:
		if user.developer_id:
			return qs.filter(developer_id=user.developer_id)
		return qs.none()

	if user.role in {UserRoles.STAFF, UserRoles.MANAGER, UserRoles.SUPERUSER}:
		return qs

	return qs.filter(status=ProjectStatus.APPROVED, is_active=True)


def _apply_project_sort(qs, params):
	sort = (params.get("sort") or "").strip().lower()
	if sort == "price_asc":
		return qs.order_by("starting_price", "id")
	if sort == "price_desc":
		return qs.order_by("-starting_price", "-id")
	if sort == "newest":
		return qs.order_by("-created_at")
	if sort == "oldest":
		return qs.order_by("created_at", "id")
	if sort == "popular":
		return qs.annotate(
			favorite_count=Count("favorites", distinct=True)
		).order_by("-favorite_count", "-created_at")
	return qs.order_by("-created_at")


@extend_schema_view(
	get=extend_schema(
		tags=[
			"Website/App - Projects",
			"Developer Portal - Projects",
			"Dashboard - Projects",
		],
		summary="List projects (public/dashboard)",
		description=(
			"Public users see approved + active projects only. Developers see their own projects. "
			"Staff/manager/superuser see all projects. Supports search, filters, and sort. "
			"Each project includes top_unit_types (top 5 by unit count). "
			"Send `Authorization: Bearer <access_token>` when available to improve "
			"recommendation/chatbot personalization signals."
		),
		parameters=[
			OpenApiParameter(name="search", type=str, location=OpenApiParameter.QUERY),
			OpenApiParameter(name="developer", type=int, location=OpenApiParameter.QUERY),
			OpenApiParameter(name="country", type=int, location=OpenApiParameter.QUERY),
			OpenApiParameter(name="city", type=int, location=OpenApiParameter.QUERY),
			OpenApiParameter(name="features", type=str, location=OpenApiParameter.QUERY),
			OpenApiParameter(name="status", type=str, location=OpenApiParameter.QUERY),
			OpenApiParameter(name="is_active", type=bool, location=OpenApiParameter.QUERY),
			OpenApiParameter(name="developer_name", type=str, location=OpenApiParameter.QUERY),
			OpenApiParameter(name="country_name", type=str, location=OpenApiParameter.QUERY),
			OpenApiParameter(name="city_name", type=str, location=OpenApiParameter.QUERY),
			OpenApiParameter(name="feature_name", type=str, location=OpenApiParameter.QUERY),
			OpenApiParameter(name="sort", type=str, location=OpenApiParameter.QUERY),
		],
	),
	post=extend_schema(
		tags=["Developer Portal - Projects", "Dashboard - Projects"],
		summary="Create project (developer/staff+)",
		description=(
			"Developers create pending projects. Staff/manager/superuser create approved projects. "
			"Use multipart/form-data for cover_image and images."
		),
	),
)
class ProjectListCreateView(generics.ListCreateAPIView):
	"""List + create projects with role-aware visibility and filters."""

	filter_backends = [SearchFilter]
	search_fields = [
		"title_en",
		"title_ar",
		"developer__name_en",
		"developer__name_ar",
		"country__name_en",
		"country__name_ar",
		"city__name_en",
		"city__name_ar",
		"features__name_en",
		"features__name_ar",
	]

	def get_queryset(self):
		trigger_weekly_recommendation_refresh_for_request(self.request)
		qs = (
			Project.objects.select_related("developer", "country", "city", "created_by")
			.prefetch_related("features")
		)
		qs = _scope_projects(qs, self.request)
		qs = apply_project_filters(qs, self.request.query_params)
		return _apply_project_sort(qs, self.request.query_params)

	def get_serializer_class(self):
		if self.request.method in ["GET", "HEAD", "OPTIONS"]:
			return ProjectListSerializer
		return ProjectWriteSerializer

	def get_permissions(self):
		if self.request.method in ["GET", "HEAD", "OPTIONS"]:
			return [AllowAny()]
		return [(IsStaffOrHigher | IsDeveloper)()]

	def create(self, request, *args, **kwargs):
		# Return the detail serializer after write for a consistent payload.
		serializer = self.get_serializer(data=request.data)
		serializer.is_valid(raise_exception=True)
		self.perform_create(serializer)
		instance = serializer.instance
		response_serializer = ProjectDetailSerializer(
			instance, context={"request": request}
		)
		headers = self.get_success_headers(response_serializer.data)
		return Response(response_serializer.data, status=status.HTTP_201_CREATED, headers=headers)


@extend_schema_view(
	get=extend_schema(
		tags=[
			"Developer Portal - Projects",
			"Dashboard - Projects",
		],
		summary="Retrieve project (dashboard/developer portal)",
		description=(
			"Detail returns gallery images, developer details, and top_unit_types "
			"(top 5 by unit count)."
		),
	),
	put=extend_schema(
		tags=["Developer Portal - Projects", "Dashboard - Projects"],
		summary="Update project (developer/staff+)",
		description="Developer edits reset status to pending for review.",
	),
	patch=extend_schema(
		tags=["Developer Portal - Projects", "Dashboard - Projects"],
		summary="Partially update project (developer/staff+)",
		description="Developer edits reset status to pending for review.",
	),
	delete=extend_schema(
		tags=["Developer Portal - Projects", "Dashboard - Projects"],
		summary="Delete project (developer soft-delete / staff+ hard-delete)",
	),
)
class ProjectRetrieveUpdateDestroyView(generics.RetrieveUpdateDestroyAPIView):
	"""Retrieve + update + delete projects with role-aware access rules."""

	def get_queryset(self):
		qs = (
			Project.objects.select_related("developer", "country", "city", "created_by")
			.prefetch_related("features", "images")
			.order_by("-created_at")
		)
		return _scope_projects(qs, self.request)

	def get_serializer_class(self):
		if self.request.method in ["GET", "HEAD", "OPTIONS"]:
			return ProjectDetailSerializer
		return ProjectWriteSerializer

	def get_permissions(self):
		if self.request.method in ["GET", "HEAD", "OPTIONS"]:
			return [(IsStaffOrHigher | IsDeveloper)()]
		return [(IsStaffOrHigher | IsDeveloper)()]

	def update(self, request, *args, **kwargs):
		# Keep response shape consistent with details.
		partial = kwargs.pop("partial", False)
		instance = self.get_object()
		serializer = self.get_serializer(instance, data=request.data, partial=partial)
		serializer.is_valid(raise_exception=True)
		self.perform_update(serializer)
		response_serializer = ProjectDetailSerializer(
			serializer.instance, context={"request": request}
		)
		return Response(response_serializer.data)

	def retrieve(self, request, *args, **kwargs):
		response = super().retrieve(request, *args, **kwargs)
		instance = self.get_object()
		log_event(
			user=getattr(request, "user", None),
			user_agent=request.META.get("HTTP_USER_AGENT", ""),
			event_type=EventType.PROJECT_VIEW,
			entity_type=EntityType.PROJECT,
			entity_id=instance.id,
			metadata={
				"project_slug": instance.slug,
				"developer_id": instance.developer_id,
				"developer_slug": getattr(instance.developer, "slug", None),
			},
		)
		return response

	def perform_destroy(self, instance: Project) -> None:
		user = getattr(self.request, "user", None)
		if user is not None and user.is_authenticated and user.role == UserRoles.DEVELOPER:
			instance.is_active = False
			instance.save(update_fields=["is_active"])
			return
		instance.delete()


@extend_schema_view(
	get=extend_schema(
		tags=["Website/App - Projects"],
		summary="Retrieve project by slug (public)",
		description=(
			"Detail returns gallery images, developer details, and top_unit_types "
			"(top 5 by unit count). Public endpoint, but send `Authorization: Bearer <access_token>` "
			"when available to track customer behavior for personalization."
		),
	),
)
class ProjectPublicRetrieveView(generics.RetrieveAPIView):
	permission_classes = [AllowAny]
	serializer_class = ProjectDetailSerializer
	lookup_field = "slug"
	lookup_url_kwarg = "slug"

	def get_queryset(self):
		return (
			Project.objects.select_related("developer", "country", "city", "created_by")
			.prefetch_related("features", "images")
			.filter(status=ProjectStatus.APPROVED, is_active=True)
			.order_by("-created_at")
		)

	def retrieve(self, request, *args, **kwargs):
		response = super().retrieve(request, *args, **kwargs)
		instance = self.get_object()
		log_event(
			user=getattr(request, "user", None),
			user_agent=request.META.get("HTTP_USER_AGENT", ""),
			event_type=EventType.PROJECT_VIEW,
			entity_type=EntityType.PROJECT,
			entity_id=instance.id,
		)
		return response


@extend_schema(
	tags=["Dashboard - Projects"],
	summary="Approve or reject project (staff+)",
	description=(
		"Send `approve=true` to approve the project or `approve=false` to reject it. "
		"When rejecting, you may include an optional `rejection_comment`."
	),
	request=ProjectReviewSerializer,
	responses={200: ProjectDetailSerializer},
)
class ProjectReviewView(APIView):
	permission_classes = [IsStaffOrHigher]

	def post(self, request, pk: int):
		project = get_object_or_404(Project, pk=pk)
		serializer = ProjectReviewSerializer(data=request.data)
		serializer.is_valid(raise_exception=True)
		approve = serializer.validated_data["approve"]
		rejection_comment = serializer.validated_data.get("rejection_comment")

		if approve:
			project.status = ProjectStatus.APPROVED
			project.rejection_comment = None
			project.approved_by = request.user
			project.approved_at = timezone.now()
		else:
			project.status = ProjectStatus.REJECTED
			project.rejection_comment = rejection_comment
			project.approved_by = None
			project.approved_at = None

		project.save(update_fields=["status", "rejection_comment", "approved_by", "approved_at"])

		response_serializer = ProjectDetailSerializer(project, context={"request": request})
		return Response(response_serializer.data, status=status.HTTP_200_OK)


@extend_schema(
	tags=["Dashboard - Projects"],
	summary="Restore project (staff+)",
	description="Restores a soft-deleted project by setting is_active=true.",
	responses={200: ProjectDetailSerializer},
)
class ProjectRestoreView(APIView):
	permission_classes = [IsStaffOrHigher]

	def post(self, request, pk: int):
		project = get_object_or_404(Project, pk=pk)
		project.is_active = True
		project.save(update_fields=["is_active"])

		serializer = ProjectDetailSerializer(project, context={"request": request})
		return Response(serializer.data, status=status.HTTP_200_OK)
