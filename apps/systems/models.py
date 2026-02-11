from django.conf import settings
from django.db import models

from apps.core.choices import EventType, EntityType, UserRoles


class SearchHistory(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name="search_history",
        blank=True,
        null=True,
    )
    ip_address = models.CharField(max_length=45, blank=True)
    query = models.CharField(max_length=255)
    filters = models.JSONField(blank=True, null=True)
    results_units = models.PositiveIntegerField(default=0)
    results_projects = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"Search '{self.query}'"


class EventLog(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name="event_logs",
        blank=True,
        null=True,
    )
    role = models.CharField(max_length=20, choices=UserRoles.choices)
    ip_address = models.CharField(max_length=45, blank=True)
    user_agent = models.CharField(max_length=255, blank=True)
    event_type = models.CharField(max_length=30, choices=EventType.choices)
    entity_type = models.CharField(max_length=30, choices=EntityType.choices)
    entity_id = models.PositiveBigIntegerField(blank=True, null=True)
    metadata = models.JSONField(blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["event_type", "created_at"]),
            models.Index(fields=["entity_type", "entity_id"]),
            models.Index(fields=["user", "created_at"]),
            models.Index(fields=["ip_address", "created_at"]),
        ]

    def __str__(self) -> str:
        return f"{self.event_type} ({self.entity_type}:{self.entity_id})"


class CustomerRecommendationSnapshot(models.Model):
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="recommendation_snapshot",
    )
    recommendation_unit_ids = models.JSONField(default=list, blank=True)
    profile_summary = models.JSONField(blank=True, null=True)
    chatbot_context = models.JSONField(blank=True, null=True)
    refreshed_at = models.DateTimeField(blank=True, null=True)
    valid_until = models.DateTimeField(blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-updated_at"]
        indexes = [
            models.Index(fields=["valid_until"]),
            models.Index(fields=["refreshed_at"]),
        ]

    def __str__(self) -> str:
        return f"Recommendation snapshot for user {self.user_id}"
