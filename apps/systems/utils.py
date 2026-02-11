from __future__ import annotations

from typing import Any

from apps.core.choices import EventType, EntityType, UserRoles
from .models import EventLog


def log_event(
    *,
    user,
    user_agent: str,
    event_type: str,
    entity_type: str | None = None,
    entity_id: int | None = None,
    metadata: dict[str, Any] | None = None,
) -> None:
    if user is None or not user.is_authenticated:
        return

    if user.role != UserRoles.CUSTOMER:
        return

    role = user.role

    EventLog.objects.create(
        user=user,
        role=role,
        user_agent=user_agent or "",
        event_type=event_type,
        entity_type=entity_type or EntityType.NONE,
        entity_id=entity_id,
        metadata=metadata or None,
    )
