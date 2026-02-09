from django.contrib import admin

from .models import EventLog, SearchHistory


@admin.register(SearchHistory)
class SearchHistoryAdmin(admin.ModelAdmin):
    list_display = ("id", "user", "query", "ip_address", "created_at")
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
        "ip_address",
        "created_at",
    )
    list_filter = ("event_type", "entity_type", "created_at")
    search_fields = ("user__email", "ip_address")
