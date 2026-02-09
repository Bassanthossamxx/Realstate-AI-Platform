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
            "ip_address",
            "user_agent",
            "event_type",
            "entity_type",
            "entity_id",
            "metadata",
            "created_at",
        ]
