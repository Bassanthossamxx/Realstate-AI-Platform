from __future__ import annotations

from django.db import transaction
from django.utils import timezone
from rest_framework import serializers

from apps.core.choices import ProjectStatus, UnitStatus, UserRoles
from apps.core.serializers import AbsoluteMediaUrlMixin
from apps.core.models import Feature

from .models import Unit, UnitImage, UnitType


class UnitTypeSerializer(serializers.ModelSerializer):
    class Meta:
        model = UnitType
        fields = [
            'id',
            'name_en',
            'name_ar',
        ]
        read_only_fields = ['id']


class UnitImageSerializer(AbsoluteMediaUrlMixin, serializers.ModelSerializer):
    media_fields = ("image",)

    class Meta:
        model = UnitImage
        fields = ["id", "image", "created_at"]
        read_only_fields = ["id", "created_at"]


class UnitBaseSerializer(AbsoluteMediaUrlMixin, serializers.ModelSerializer):
    media_fields = ("cover_image",)

    project_name_en = serializers.CharField(source="project.title_en", read_only=True)
    project_name_ar = serializers.CharField(source="project.title_ar", read_only=True)
    developer_id = serializers.IntegerField(source="developer.id", read_only=True)
    developer_name_en = serializers.CharField(source="developer.name_en", read_only=True)
    developer_name_ar = serializers.CharField(source="developer.name_ar", read_only=True)

    features = serializers.SerializerMethodField()

    class Meta:
        model = Unit
        fields = [
            "id",
            "project",
            "project_name_en",
            "project_name_ar",
            "developer",
            "developer_id",
            "developer_name_en",
            "developer_name_ar",
            "unit_type",
            "is_resale",
            "purchase_type",
            "title_en",
            "title_ar",
            "description_en",
            "description_ar",
            "area_sqm",
            "bedrooms",
            "bathrooms",
            "parking_slots",
            "original_price",
            "has_offer",
            "offer_percentage",
            "offer_price",
            "down_payment",
            "installment",
            "maintenance",
            "finishing_status",
            "delivery_year",
            "delivery_type",
            "cover_image",
            "video_url",
            "features",
            "meta",
            "status",
            "rejection_comment",
            "is_active",
            "view_count",
            "created_by",
            "approved_by",
            "approved_at",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "status",
            "rejection_comment",
            "is_active",
            "view_count",
            "created_by",
            "approved_by",
            "approved_at",
            "created_at",
            "updated_at",
        ]

    def get_features(self, obj: Unit) -> list[dict]:
        return [
            {
                "id": feature.id,
                "name_en": feature.name_en,
                "name_ar": feature.name_ar,
            }
            for feature in obj.features.all()
        ]

    def to_representation(self, instance):
        data = super().to_representation(instance)
        data.pop("view_count", None)
        request = self.context.get("request")
        user = getattr(request, "user", None)
        if user is None or not user.is_authenticated:
            data.pop("approved_by", None)
            data.pop("approved_at", None)
            return data

        if user.role not in {UserRoles.STAFF, UserRoles.MANAGER, UserRoles.SUPERUSER}:
            data.pop("approved_by", None)
            data.pop("approved_at", None)

        return data


class UnitListSerializer(UnitBaseSerializer):
    """Public/unit list serializer: cover image only (no gallery)."""

    class Meta(UnitBaseSerializer.Meta):
        fields = UnitBaseSerializer.Meta.fields


class UnitDetailSerializer(UnitBaseSerializer):
    images = UnitImageSerializer(many=True, read_only=True)

    class Meta(UnitBaseSerializer.Meta):
        fields = UnitBaseSerializer.Meta.fields + ["images"]


class UnitReviewSerializer(serializers.Serializer):
    approve = serializers.BooleanField()
    rejection_comment = serializers.CharField(allow_blank=True, required=False)


class UnitWriteSerializer(UnitBaseSerializer):
    images = UnitImageSerializer(many=True, required=False, write_only=True)
    feature_ids = serializers.PrimaryKeyRelatedField(
        source="features",
        many=True,
        queryset=Feature.objects.all(),
        required=False,
        write_only=True,
    )

    class Meta(UnitBaseSerializer.Meta):
        fields = UnitBaseSerializer.Meta.fields + ["images", "feature_ids"]

    def validate(self, attrs):
        attrs = super().validate(attrs)
        project = attrs.get("project") or getattr(self.instance, "project", None)
        developer = attrs.get("developer") or getattr(self.instance, "developer", None)
        request = self.context.get("request")
        user = getattr(request, "user", None)

        if project is None or developer is None:
            return attrs

        if project.developer_id != developer.id:
            raise serializers.ValidationError({"developer": "Developer must match project developer."})

        if project.status != ProjectStatus.APPROVED or not project.is_active:
            raise serializers.ValidationError({"project": "Project must be approved and active."})

        if user is not None and user.is_authenticated and user.role == UserRoles.DEVELOPER:
            if user.developer_id != developer.id:
                raise serializers.ValidationError({"developer": "Invalid developer for current user."})

        return attrs

    def _resolve_status(self, user) -> str:
        if user.role in {UserRoles.STAFF, UserRoles.MANAGER, UserRoles.SUPERUSER}:
            return UnitStatus.APPROVED
        return UnitStatus.PENDING

    @transaction.atomic
    def create(self, validated_data):
        request = self.context.get("request")
        user = getattr(request, "user", None)
        images = validated_data.pop("images", [])

        if user is not None and user.is_authenticated:
            validated_data["created_by"] = user
            status = self._resolve_status(user)
            validated_data["status"] = status
            if status == UnitStatus.APPROVED and user.role in {
                UserRoles.STAFF,
                UserRoles.MANAGER,
                UserRoles.SUPERUSER,
            }:
                validated_data["approved_by"] = user
                validated_data["approved_at"] = timezone.now()

        unit = super().create(validated_data)

        if images:
            UnitImage.objects.bulk_create(
                [UnitImage(unit=unit, **image) for image in images]
            )

        return unit

    @transaction.atomic
    def update(self, instance: Unit, validated_data):
        request = self.context.get("request")
        user = getattr(request, "user", None)
        images = validated_data.pop("images", None)

        if user is not None and user.is_authenticated and user.role == UserRoles.DEVELOPER:
            validated_data["status"] = UnitStatus.PENDING
            validated_data["rejection_comment"] = None
            validated_data["approved_by"] = None
            validated_data["approved_at"] = None

        unit = super().update(instance, validated_data)

        if images is not None:
            UnitImage.objects.filter(unit=unit).delete()
            if images:
                UnitImage.objects.bulk_create(
                    [UnitImage(unit=unit, **image) for image in images]
                )

        return unit
