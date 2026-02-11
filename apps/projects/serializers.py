from __future__ import annotations

from django.db import transaction
from django.db.models import Count
from django.utils import timezone
from rest_framework import serializers

from apps.core.choices import AddedByRoles, AdAppearPlace, ProjectStatus, UnitStatus, UserRoles
from apps.core.serializers import AbsoluteMediaUrlMixin
from apps.core.models import Ad, Feature
from apps.units.models import Unit

from .models import Project, ProjectImage


class ProjectImageSerializer(AbsoluteMediaUrlMixin, serializers.ModelSerializer):
    media_fields = ("image",)

    class Meta:
        model = ProjectImage
        fields = [
            "id",
            "image",
            "created_at",
        ]
        read_only_fields = ["id", "created_at"]


class ProjectBaseSerializer(AbsoluteMediaUrlMixin, serializers.ModelSerializer):
    media_fields = ("cover_image",)

    developer_name_en = serializers.CharField(source="developer.name_en", read_only=True)
    developer_name_ar = serializers.CharField(source="developer.name_ar", read_only=True)
    developer_slug = serializers.CharField(source="developer.slug", read_only=True)
    country_name_en = serializers.CharField(source="country.name_en", read_only=True)
    country_name_ar = serializers.CharField(source="country.name_ar", read_only=True)
    city_name_en = serializers.CharField(source="city.name_en", read_only=True)
    city_name_ar = serializers.CharField(source="city.name_ar", read_only=True)

    features = serializers.SerializerMethodField()
    top_unit_types = serializers.SerializerMethodField()
    ads_ids = serializers.SerializerMethodField()

    class Meta:
        model = Project
        fields = [
            "id",
            "slug",
            "developer",
            "developer_name_en",
            "developer_name_ar",
            "developer_slug",
            "ads_ids",
            "country",
            "country_name_en",
            "country_name_ar",
            "city",
            "city_name_en",
            "city_name_ar",
            "title_en",
            "title_ar",
            "badge_en",
            "badge_ar",
            "description_en",
            "description_ar",
            "location_text",
            "starting_price",
            "cover_image",
            "map_location",
            "status",
            "appear_on_home_page",
            "is_active",
            "links",
            "meta",
            "features",
            "top_unit_types",
            "rejection_comment",
            "created_by",
            "created_by_role",
            "approved_by",
            "approved_at",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "slug",
            "status",
            "is_active",
            "rejection_comment",
            "created_by",
            "created_by_role",
            "approved_by",
            "approved_at",
            "created_at",
            "updated_at",
        ]

    def to_representation(self, instance):
        data = super().to_representation(instance)
        request = self.context.get("request")
        user = getattr(request, "user", None)
        if user is None or not user.is_authenticated:
            data.pop("approved_by", None)
            data.pop("approved_at", None)
            data.pop("rejection_comment", None)
            data.pop("created_by", None)
            data.pop("created_by_role", None)
            return data

        if user.role not in {UserRoles.STAFF, UserRoles.MANAGER, UserRoles.SUPERUSER, UserRoles.DEVELOPER}:
            data.pop("approved_by", None)
            data.pop("approved_at", None)
            data.pop("rejection_comment", None)
            data.pop("created_by", None)
            data.pop("created_by_role", None)

        return data

    def get_features(self, obj: Project) -> list[dict]:
        return [
            {
                "id": feature.id,
                "name_en": feature.name_en,
                "name_ar": feature.name_ar,
            }
            for feature in obj.features.all()
        ]

    def get_top_unit_types(self, obj: Project) -> list[dict]:
        request = self.context.get("request")
        user = getattr(request, "user", None)

        qs = Unit.objects.filter(project=obj)
        if user is None or not user.is_authenticated:
            qs = qs.filter(status=UnitStatus.APPROVED, is_active=True)
        elif user.role == UserRoles.DEVELOPER:
            if user.developer_id:
                qs = qs.filter(developer_id=user.developer_id)
            else:
                return []
        elif user.role not in {UserRoles.STAFF, UserRoles.MANAGER, UserRoles.SUPERUSER}:
            qs = qs.filter(status=UnitStatus.APPROVED, is_active=True)

        rows = (
            qs.values("unit_type_id", "unit_type__name_en", "unit_type__name_ar")
            .annotate(total_units=Count("id"))
            .order_by("-total_units", "unit_type__name_en")[:5]
        )
        return [
            {
                "id": row["unit_type_id"],
                "name_en": row["unit_type__name_en"],
                "name_ar": row["unit_type__name_ar"],
                "total_units": row["total_units"],
            }
            for row in rows
        ]

    def get_ads_ids(self, _obj: Project) -> list[int]:
        return list(
            Ad.objects.filter(appear_place=AdAppearPlace.PROJECTS).values_list("id", flat=True)
        )


class ProjectListSerializer(ProjectBaseSerializer):
    """Public/project list serializer: cover image only (no gallery)."""

    class Meta(ProjectBaseSerializer.Meta):
        fields = ProjectBaseSerializer.Meta.fields


class ProjectDetailSerializer(ProjectBaseSerializer):
    developer_logo = serializers.SerializerMethodField()
    developer_website_url = serializers.CharField(source="developer.website_url", read_only=True)
    developer_description_en = serializers.CharField(source="developer.description_en", read_only=True)
    developer_description_ar = serializers.CharField(source="developer.description_ar", read_only=True)
    images = ProjectImageSerializer(many=True, read_only=True)

    class Meta(ProjectBaseSerializer.Meta):
        fields = ProjectBaseSerializer.Meta.fields + [
            "developer_logo",
            "developer_website_url",
            "developer_description_en",
            "developer_description_ar",
            "images",
        ]

    def get_developer_logo(self, obj: Project) -> str | None:
        logo = getattr(getattr(obj, "developer", None), "logo", None)
        if not logo:
            return None
        url = logo.url
        request = self.context.get("request")
        if request and isinstance(url, str) and url.startswith("/"):
            return request.build_absolute_uri(url)
        return url


class ProjectReviewSerializer(serializers.Serializer):
    approve = serializers.BooleanField()
    rejection_comment = serializers.CharField(allow_blank=True, required=False)


class ProjectWriteSerializer(ProjectBaseSerializer):
    images = ProjectImageSerializer(many=True, required=False, write_only=True)
    feature_ids = serializers.PrimaryKeyRelatedField(
        source="features",
        many=True,
        queryset=Feature.objects.all(),
        required=False,
        write_only=True,
    )

    class Meta(ProjectBaseSerializer.Meta):
        fields = ProjectBaseSerializer.Meta.fields + ["images", "feature_ids"]

    def _resolve_created_by_role(self, user) -> str:
        if user.role == UserRoles.DEVELOPER:
            return AddedByRoles.DEVELOPER
        if user.role == UserRoles.STAFF:
            return AddedByRoles.STAFF
        return AddedByRoles.MANAGER

    def _resolve_status(self, user) -> str:
        if user.role in {UserRoles.STAFF, UserRoles.MANAGER, UserRoles.SUPERUSER}:
            return ProjectStatus.APPROVED
        return ProjectStatus.PENDING

    @transaction.atomic
    def create(self, validated_data):
        request = self.context.get("request")
        user = getattr(request, "user", None)
        images = validated_data.pop("images", [])

        if user is not None and user.is_authenticated:
            validated_data["created_by"] = user
            validated_data["created_by_role"] = self._resolve_created_by_role(user)
            status = self._resolve_status(user)
            validated_data["status"] = status
            if status == ProjectStatus.APPROVED and user.role in {
                UserRoles.STAFF,
                UserRoles.MANAGER,
                UserRoles.SUPERUSER,
            }:
                validated_data["approved_by"] = user
                validated_data["approved_at"] = timezone.now()

        project = super().create(validated_data)

        if images:
            ProjectImage.objects.bulk_create(
                [ProjectImage(project=project, **image) for image in images]
            )

        return project

    @transaction.atomic
    def update(self, instance: Project, validated_data):
        request = self.context.get("request")
        user = getattr(request, "user", None)
        images = validated_data.pop("images", None)

        if user is not None and user.is_authenticated and user.role == UserRoles.DEVELOPER:
            # Developer edits re-pend the project for review.
            validated_data["status"] = ProjectStatus.PENDING
            validated_data["rejection_comment"] = None
            validated_data["approved_by"] = None
            validated_data["approved_at"] = None

        project = super().update(instance, validated_data)

        if images is not None:
            ProjectImage.objects.filter(project=project).delete()
            if images:
                ProjectImage.objects.bulk_create(
                    [ProjectImage(project=project, **image) for image in images]
                )

        return project
