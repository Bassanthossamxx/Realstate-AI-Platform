from rest_framework import serializers

from apps.projects.serializers import ProjectListSerializer
from apps.units.serializers import UnitListSerializer
from .models import EventLog


class SearchQuerySerializer(serializers.Serializer):
    query = serializers.CharField()
    limit = serializers.IntegerField(min_value=1, max_value=100, required=False, default=20)

    def validate_query(self, value: str) -> str:
        value = value.strip()
        if not value:
            raise serializers.ValidationError("Query is required.")
        return value


class SearchResponseSerializer(serializers.Serializer):
    units = UnitListSerializer(many=True)
    projects = ProjectListSerializer(many=True)


class SearchHistorySerializer(serializers.Serializer):
    id = serializers.IntegerField()
    query = serializers.CharField()
    filters = serializers.JSONField(allow_null=True)
    results_units = serializers.IntegerField()
    results_projects = serializers.IntegerField()
    created_at = serializers.DateTimeField()


class EventLogSerializer(serializers.ModelSerializer):
    user_id = serializers.IntegerField(source="user.id", read_only=True)

    class Meta:
        model = EventLog
        fields = [
            "id",
            "user_id",
            "role",
            "user_agent",
            "event_type",
            "entity_type",
            "entity_id",
            "metadata",
            "created_at",
        ]


# ===============================
# CUSTOMER CHAT
# ===============================

class ChatRequestSerializer(serializers.Serializer):
    message = serializers.CharField(max_length=4000)
    session_id = serializers.IntegerField(
        required=False,
        allow_null=True,
        min_value=1,
    )

    def validate_message(self, value):
        cleaned = value.strip()
        if not cleaned:
            raise serializers.ValidationError("Message is required.")
        return cleaned


class ChatResponseSerializer(serializers.Serializer):
    message = serializers.CharField()
    intent = serializers.CharField()
    data = serializers.JSONField()
    meta = serializers.JSONField()


# ===============================
# DASHBOARD
# ===============================

class DashboardChatMessageSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    role = serializers.ChoiceField(choices=["customer", "ai"])
    original_role = serializers.CharField()
    content = serializers.CharField()
    intent = serializers.CharField(allow_blank=True, allow_null=True)
    created_at = serializers.DateTimeField()


class DashboardChatSessionHistorySerializer(serializers.Serializer):
    session_id = serializers.IntegerField()
    user_id = serializers.IntegerField()
    user_full_name = serializers.CharField()
    user_email = serializers.EmailField()
    language = serializers.CharField()
    created_at = serializers.DateTimeField()
    updated_at = serializers.DateTimeField()
    total_messages = serializers.IntegerField()
    returned_messages = serializers.IntegerField()
    messages = DashboardChatMessageSerializer(many=True)
