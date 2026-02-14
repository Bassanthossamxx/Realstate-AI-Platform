from django.contrib import admin
from django.utils import timezone

from .models import (
    ChatMessage,
    ChatSession,
    CustomerRecommendationSnapshot,
    EventLog,
    SearchHistory,
)
from .recommendations import refresh_customer_recommendation_snapshot


@admin.register(SearchHistory)
class SearchHistoryAdmin(admin.ModelAdmin):
    list_display = ("id", "user", "query", "created_at")
    list_filter = ("created_at",)
    search_fields = ("query", "user__email")


@admin.register(EventLog)
class EventLogAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "event_type",
        "entity_type",
        "entity_id",
        "user",
        "created_at",
    )
    list_filter = ("event_type", "entity_type", "created_at")
    search_fields = ("user__email",)


@admin.register(CustomerRecommendationSnapshot)
class CustomerRecommendationSnapshotAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "user",
        "recommendation_count",
        "is_expired",
        "refreshed_at",
        "valid_until",
        "updated_at",
    )
    list_filter = ("refreshed_at", "valid_until", "updated_at")
    search_fields = ("user__email", "user__full_name")
    list_select_related = ("user",)
    readonly_fields = (
        "created_at",
        "updated_at",
        "refreshed_at",
        "valid_until",
        "recommendation_count",
        "is_expired",
    )
    fields = (
        "user",
        "recommendation_count",
        "is_expired",
        "recommendation_unit_ids",
        "profile_summary",
        "chatbot_context",
        "refreshed_at",
        "valid_until",
        "created_at",
        "updated_at",
    )
    actions = ("force_refresh_snapshots",)

    @admin.display(description="Recommendations")
    def recommendation_count(self, obj: CustomerRecommendationSnapshot) -> int:
        ids = obj.recommendation_unit_ids or []
        if isinstance(ids, list):
            return len(ids)
        return 0

    @admin.display(boolean=True, description="Expired")
    def is_expired(self, obj: CustomerRecommendationSnapshot) -> bool:
        if obj.valid_until is None:
            return True
        return obj.valid_until <= timezone.now()

    @admin.action(description="Force refresh selected recommendation snapshots")
    def force_refresh_snapshots(self, request, queryset):
        refreshed = 0
        for snapshot in queryset.select_related("user"):
            refreshed_snapshot = refresh_customer_recommendation_snapshot(snapshot.user, force=True)
            if refreshed_snapshot is not None:
                refreshed += 1
        self.message_user(request, f"Refreshed {refreshed} snapshot(s).")


@admin.register(ChatSession)
class ChatSessionAdmin(admin.ModelAdmin):
    list_display = ("id", "user", "language", "is_active", "created_at", "updated_at")
    list_filter = ("language", "is_active", "created_at", "updated_at")
    search_fields = ("user__email", "user__full_name", "title")
    list_select_related = ("user",)


@admin.register(ChatMessage)
class ChatMessageAdmin(admin.ModelAdmin):
    list_display = ("id", "session", "role", "intent", "latency_ms", "created_at")
    list_filter = ("role", "intent", "created_at")
    search_fields = ("session__user__email", "content")
    list_select_related = ("session", "session__user")
