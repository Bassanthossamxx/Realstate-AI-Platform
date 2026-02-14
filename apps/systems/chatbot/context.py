from apps.systems.models import ChatMessage, EventLog, SearchHistory
from apps.systems.recommendations import refresh_customer_recommendation_snapshot


class ConversationContextManager:

    def __init__(self, *, user, session):
        self.user = user
        self.session = session

    def recent_messages(self, limit=6):
        rows = (
            self.session.messages
            .order_by("-created_at")[:limit]
        )
        rows = list(rows)[::-1]

        result = []
        for r in rows:
            result.append({
                "role": r.role,
                "content": r.content[:500],
            })
        return result

    def user_profile_summary(self):
        return {
            "user_id": self.user.id,
            "is_authenticated": self.user.is_authenticated,
            "phone": getattr(self.user, "phone", None),
        }

    def recent_searches(self, limit=5):
        if not self.user.is_authenticated:
            return []
        rows = list(
            SearchHistory.objects.filter(user=self.user)
            .order_by("-created_at")[:limit]
        )
        return [
            {
                "query": row.query,
                "filters": row.filters,
                "created_at": row.created_at.isoformat() if row.created_at else None,
            }
            for row in rows
        ]

    def recent_events(self, limit=5):
        if not self.user.is_authenticated:
            return []
        rows = list(
            EventLog.objects.filter(user=self.user)
            .order_by("-created_at")[:limit]
        )
        return [
            {
                "event_type": row.event_type,
                "entity_type": row.entity_type,
                "entity_id": row.entity_id,
                "created_at": row.created_at.isoformat() if row.created_at else None,
            }
            for row in rows
        ]

    def recommendation_context(self):
        if not self.user.is_authenticated:
            return {}
        snapshot = refresh_customer_recommendation_snapshot(self.user)
        return snapshot.chatbot_context if snapshot and snapshot.chatbot_context else {}
