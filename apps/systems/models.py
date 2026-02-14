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


class ChatSession(models.Model):
    LANGUAGE_EN = "en"
    LANGUAGE_AR = "ar"
    LANGUAGE_CHOICES = [
        (LANGUAGE_EN, "English"),
        (LANGUAGE_AR, "Arabic"),
    ]

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="chat_sessions",
    )
    language = models.CharField(max_length=2, choices=LANGUAGE_CHOICES, blank=True)
    title = models.CharField(max_length=255, blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-updated_at"]
        indexes = [
            models.Index(fields=["user", "updated_at"]),
            models.Index(fields=["user", "created_at"]),
        ]

    def __str__(self) -> str:
        return f"Chat session {self.id} for user {self.user_id}"


class ChatMessage(models.Model):
    ROLE_USER = "user"
    ROLE_ASSISTANT = "assistant"
    ROLE_SYSTEM = "system"
    ROLE_CHOICES = [
        (ROLE_USER, "User"),
        (ROLE_ASSISTANT, "Assistant"),
        (ROLE_SYSTEM, "System"),
    ]

    session = models.ForeignKey(
        ChatSession,
        on_delete=models.CASCADE,
        related_name="messages",
    )
    role = models.CharField(max_length=20, choices=ROLE_CHOICES)
    content = models.TextField()
    intent = models.CharField(max_length=50, blank=True)
    filters = models.JSONField(blank=True, null=True)
    metadata = models.JSONField(blank=True, null=True)
    latency_ms = models.PositiveIntegerField(blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at"]
        indexes = [
            models.Index(fields=["session", "created_at"]),
            models.Index(fields=["role", "created_at"]),
            models.Index(fields=["intent", "created_at"]),
        ]

    def __str__(self) -> str:
        return f"{self.role} message {self.id} in session {self.session_id}"
