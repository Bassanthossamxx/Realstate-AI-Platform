from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models

from apps.core.choices import (
    DeliveryType,
    FinishingStatus,
    PurchaseType,
    UnitStatus,
)
from apps.core.models import Feature
from apps.core.validation import (
    validate_arabic_text,
    validate_english_text,
    validate_http_https_url,
    validate_image_is_webp,
    validate_image_webp_only,
    validate_plan_amount_json,
)

class UnitType(models.Model):
    name_en = models.CharField(max_length=100, unique=True, validators=[validate_english_text])
    name_ar = models.CharField(max_length=100, unique=True, validators=[validate_arabic_text])

    def __str__(self):
        return self.name_en


class Unit(models.Model):
    project = models.ForeignKey(
        "projects.Project",
        on_delete=models.CASCADE,
        related_name="units",
    )
    developer = models.ForeignKey(
        "developers.Developer",
        on_delete=models.CASCADE,
        related_name="units",
    )
    unit_type = models.ForeignKey(
        UnitType,
        on_delete=models.CASCADE,
        related_name="units",
    )

    is_resale = models.BooleanField(default=False)
    purchase_type = models.CharField(max_length=20, choices=PurchaseType.choices)

    title_en = models.CharField(max_length=255, validators=[validate_english_text])
    title_ar = models.CharField(max_length=255, validators=[validate_arabic_text])
    description_en = models.TextField(validators=[validate_english_text])
    description_ar = models.TextField(validators=[validate_arabic_text])

    area_sqm = models.DecimalField(max_digits=12, decimal_places=2)
    bedrooms = models.PositiveSmallIntegerField(blank=True, null=True)
    bathrooms = models.PositiveSmallIntegerField(blank=True, null=True)
    parking_slots = models.PositiveSmallIntegerField(blank=True, null=True)

    original_price = models.DecimalField(max_digits=12, decimal_places=2)
    has_offer = models.BooleanField(default=False)
    offer_percentage = models.PositiveSmallIntegerField(blank=True, null=True)
    offer_price = models.DecimalField(max_digits=12, decimal_places=2, blank=True, null=True)
    offer_start_at = models.DateTimeField(blank=True, null=True)
    offer_end_at = models.DateTimeField(blank=True, null=True)
    down_payment = models.DecimalField(max_digits=12, decimal_places=2, blank=True, null=True)

    installment = models.JSONField(validators=[validate_plan_amount_json])
    maintenance = models.JSONField(blank=True, null=True, validators=[validate_plan_amount_json])

    finishing_status = models.CharField(max_length=20, choices=FinishingStatus.choices)
    delivery_year = models.PositiveSmallIntegerField(blank=True, null=True)
    delivery_type = models.CharField(max_length=20, choices=DeliveryType.choices, blank=True, null=True)

    cover_image = models.ImageField(
        upload_to="units/covers/",
        validators=[validate_image_webp_only, validate_image_is_webp],
    )
    video_url = models.CharField(max_length=500, blank=True, validators=[validate_http_https_url])

    features = models.ManyToManyField(Feature, blank=True, related_name="units")
    meta = models.JSONField(blank=True, null=True)
    rejection_comment = models.TextField(blank=True, null=True)

    status = models.CharField(
        max_length=20,
        choices=UnitStatus.choices,
        default=UnitStatus.PENDING,
    )
    is_active = models.BooleanField(default=True)
    view_count = models.PositiveIntegerField(default=0)

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name="created_units",
        blank=True,
        null=True,
    )
    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name="approved_units",
        blank=True,
        null=True,
    )
    approved_at = models.DateTimeField(blank=True, null=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

    def clean(self) -> None:
        super().clean()
        if self.finishing_status == FinishingStatus.FINISHED and self.delivery_year is not None:
            raise ValidationError({"delivery_year": "Delivery year must be empty when finished."})
        if self.has_offer is False and (self.offer_percentage or self.offer_price):
            raise ValidationError({"has_offer": "Offer fields require has_offer=true."})
        if self.offer_percentage is not None and self.offer_percentage > 100:
            raise ValidationError({"offer_percentage": "Offer percentage must be between 0 and 100."})
        if self.offer_start_at and self.offer_end_at and self.offer_end_at <= self.offer_start_at:
            raise ValidationError({"offer_end_at": "Offer end time must be after start time."})

    def __str__(self) -> str:
        return self.title_en


class UnitImage(models.Model):
    unit = models.ForeignKey(
        Unit,
        on_delete=models.CASCADE,
        related_name="images",
    )
    image = models.ImageField(
        upload_to="units/images/",
        validators=[validate_image_webp_only, validate_image_is_webp],
    )

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["id"]

    def __str__(self) -> str:
        return f"UnitImage {self.id} for {self.unit_id}"
