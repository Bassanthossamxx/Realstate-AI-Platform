from __future__ import annotations

from collections import Counter
from datetime import timedelta
from decimal import Decimal, InvalidOperation

from django.db.models import Q
from django.utils import timezone

from apps.core.choices import EntityType, EventType, ProjectStatus, UnitStatus, UserRoles
from apps.projects.models import Project
from apps.units.models import Unit
from apps.users.models import CustomerInquiry, Favorite

from .models import CustomerRecommendationSnapshot, EventLog, SearchHistory

RECOMMENDATION_MIN_LIMIT = 10
RECOMMENDATION_MAX_LIMIT = 30
RECOMMENDATION_DEFAULT_LIMIT = 10
RECOMMENDATION_WEEKLY_TTL_DAYS = 7
RECOMMENDATION_STORAGE_SIZE = 30


def _json_safe(value):
    if isinstance(value, dict):
        return {key: _json_safe(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_json_safe(item) for item in value]
    if hasattr(value, "isoformat"):
        try:
            return value.isoformat()
        except Exception:
            return value
    return value


def clamp_recommendation_limit(raw_limit: str | None) -> int:
    try:
        limit = int(raw_limit) if raw_limit is not None else RECOMMENDATION_DEFAULT_LIMIT
    except (TypeError, ValueError):
        limit = RECOMMENDATION_DEFAULT_LIMIT
    return min(RECOMMENDATION_MAX_LIMIT, max(RECOMMENDATION_MIN_LIMIT, limit))


def _to_decimal(value) -> Decimal | None:
    if value is None:
        return None
    try:
        return Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        return None


def _score_distance(value: Decimal | None, target: Decimal | None) -> float:
    if value is None or target is None:
        return 0.0
    denominator = max(abs(float(target)), 1.0)
    diff_ratio = abs(float(value - target)) / denominator
    return max(0.0, 1.0 - diff_ratio)


def _score_with_range(value: Decimal | None, minimum: Decimal | None, maximum: Decimal | None) -> float:
    if value is None:
        return 0.0
    if minimum is not None and value < minimum:
        delta = minimum - value
        denominator = max(abs(float(minimum)), 1.0)
        return max(0.0, 1.0 - (float(delta) / denominator))
    if maximum is not None and value > maximum:
        delta = value - maximum
        denominator = max(abs(float(maximum)), 1.0)
        return max(0.0, 1.0 - (float(delta) / denominator))
    return 1.0 if minimum is not None or maximum is not None else 0.0


def _score_year_distance(value: int | None, target: float | None) -> float:
    if value is None or target is None:
        return 0.0
    diff = abs(float(value) - target)
    return max(0.0, 1.0 - (diff / 10.0))


def _extract_customer_preferences(user) -> dict:
    now = timezone.now()
    since = now - timedelta(days=60)

    weight_map = {
        EventType.FAVORITE_ADD: 5,
        EventType.INQUIRY: 4,
        EventType.COMPARE: 3,
        EventType.UNIT_VIEW: 2,
    }

    unit_ids: set[int] = set()
    developer_weights: Counter[int] = Counter()
    project_weights: Counter[int] = Counter()
    feature_weights: Counter[int] = Counter()
    interacted_unit_ids: set[int] = set()

    weighted_price_sum = Decimal("0")
    weighted_area_sum = Decimal("0")
    total_value_weight = Decimal("0")
    weighted_delivery_year_sum = 0.0
    total_delivery_weight = 0.0

    price_mins: list[Decimal] = []
    price_maxs: list[Decimal] = []
    area_mins: list[Decimal] = []
    area_maxs: list[Decimal] = []

    events = list(
        EventLog.objects.filter(
            user=user,
            created_at__gte=since,
            event_type__in=[
                EventType.UNIT_VIEW,
                EventType.FAVORITE_ADD,
                EventType.INQUIRY,
                EventType.COMPARE,
            ],
        ).order_by("-created_at")[:500]
    )

    for event in events:
        weight = weight_map.get(event.event_type, 1)
        metadata = event.metadata or {}

        if event.entity_type == EntityType.UNIT and event.entity_id:
            unit_ids.add(event.entity_id)
            interacted_unit_ids.add(event.entity_id)

        if event.entity_type == EntityType.PROJECT and event.entity_id:
            project_weights[event.entity_id] += weight

        project_id = metadata.get("project_id")
        if isinstance(project_id, int):
            project_weights[project_id] += weight

        developer_id = metadata.get("developer_id")
        if isinstance(developer_id, int):
            developer_weights[developer_id] += weight

        unit_id = metadata.get("unit_id")
        if isinstance(unit_id, int):
            unit_ids.add(unit_id)
            interacted_unit_ids.add(unit_id)

        left_id = metadata.get("left_id")
        if isinstance(left_id, int):
            unit_ids.add(left_id)
            interacted_unit_ids.add(left_id)

        right_id = metadata.get("right_id")
        if isinstance(right_id, int):
            unit_ids.add(right_id)
            interacted_unit_ids.add(right_id)

    favorites = list(
        Favorite.objects.filter(user=user).select_related("unit", "project").order_by("-created_at")[:200]
    )
    for favorite in favorites:
        if favorite.unit_id:
            unit_ids.add(favorite.unit_id)
            interacted_unit_ids.add(favorite.unit_id)
        if favorite.project_id:
            project_weights[favorite.project_id] += 5

    seed_units = list(
        Unit.objects.filter(id__in=unit_ids, status=UnitStatus.APPROVED, is_active=True)
        .prefetch_related("features")
        .only("id", "project_id", "developer_id", "original_price", "area_sqm", "delivery_year")
    )

    for unit in seed_units:
        developer_weights[unit.developer_id] += 1
        project_weights[unit.project_id] += 1
        for feature in unit.features.all():
            feature_weights[feature.id] += 1

        price = _to_decimal(unit.original_price)
        area = _to_decimal(unit.area_sqm)
        if price is not None:
            weighted_price_sum += price
            total_value_weight += Decimal("1")
        if area is not None:
            weighted_area_sum += area
        if unit.delivery_year is not None:
            weighted_delivery_year_sum += float(unit.delivery_year)
            total_delivery_weight += 1.0

    search_rows = list(SearchHistory.objects.filter(user=user, created_at__gte=since).order_by("-created_at")[:200])
    for row in search_rows:
        filters = row.filters or {}

        feature_ids_raw = filters.get("features")
        if isinstance(feature_ids_raw, str):
            for item in feature_ids_raw.split(","):
                item = item.strip()
                if item.isdigit():
                    feature_weights[int(item)] += 2

        developer_raw = filters.get("developer")
        if isinstance(developer_raw, str) and developer_raw.isdigit():
            developer_weights[int(developer_raw)] += 2

        project_raw = filters.get("project")
        if isinstance(project_raw, str) and project_raw.isdigit():
            project_weights[int(project_raw)] += 2

        min_price = _to_decimal(filters.get("min_price"))
        max_price = _to_decimal(filters.get("max_price"))
        min_area = _to_decimal(filters.get("min_area"))
        max_area = _to_decimal(filters.get("max_area"))

        if min_price is not None:
            price_mins.append(min_price)
        if max_price is not None:
            price_maxs.append(max_price)
        if min_area is not None:
            area_mins.append(min_area)
        if max_area is not None:
            area_maxs.append(max_area)

    target_price = None
    target_area = None
    target_delivery_year = None
    if total_value_weight > 0:
        target_price = weighted_price_sum / total_value_weight
        target_area = weighted_area_sum / total_value_weight
    if total_delivery_weight > 0:
        target_delivery_year = weighted_delivery_year_sum / total_delivery_weight

    return {
        "interacted_unit_ids": interacted_unit_ids,
        "feature_weights": feature_weights,
        "developer_weights": developer_weights,
        "project_weights": project_weights,
        "target_price": target_price,
        "target_area": target_area,
        "target_delivery_year": target_delivery_year,
        "price_min": max(price_mins) if price_mins else None,
        "price_max": min(price_maxs) if price_maxs else None,
        "area_min": max(area_mins) if area_mins else None,
        "area_max": min(area_maxs) if area_maxs else None,
    }


def _score_unit_recommendation(unit: Unit, profile: dict) -> float:
    feature_weights: Counter[int] = profile["feature_weights"]
    developer_weights: Counter[int] = profile["developer_weights"]
    project_weights: Counter[int] = profile["project_weights"]
    target_price: Decimal | None = profile["target_price"]
    target_area: Decimal | None = profile["target_area"]
    target_delivery_year: float | None = profile["target_delivery_year"]

    total_feature_pref = sum(feature_weights.values())
    if total_feature_pref > 0:
        match_weight = sum(feature_weights.get(feature.id, 0) for feature in unit.features.all())
        feature_score = min(1.0, match_weight / total_feature_pref)
    else:
        feature_score = 0.0

    price_score = _score_distance(_to_decimal(unit.original_price), target_price)
    area_score = _score_distance(_to_decimal(unit.area_sqm), target_area)
    delivery_year_score = _score_year_distance(unit.delivery_year, target_delivery_year)

    range_price_score = _score_with_range(
        _to_decimal(unit.original_price),
        profile["price_min"],
        profile["price_max"],
    )
    range_area_score = _score_with_range(
        _to_decimal(unit.area_sqm),
        profile["area_min"],
        profile["area_max"],
    )

    if range_price_score > 0:
        price_score = (price_score * 0.7) + (range_price_score * 0.3)
    if range_area_score > 0:
        area_score = (area_score * 0.7) + (range_area_score * 0.3)

    max_dev_weight = max(developer_weights.values()) if developer_weights else 0
    max_proj_weight = max(project_weights.values()) if project_weights else 0

    developer_score = (
        (developer_weights.get(unit.developer_id, 0) / max_dev_weight)
        if max_dev_weight
        else 0.0
    )
    project_score = (
        (project_weights.get(unit.project_id, 0) / max_proj_weight)
        if max_proj_weight
        else 0.0
    )

    return (
        (feature_score * 0.35)
        + (price_score * 0.15)
        + (area_score * 0.15)
        + (delivery_year_score * 0.15)
        + (developer_score * 0.1)
        + (project_score * 0.1)
    )


def _build_recommendation_unit_ids(user, limit: int) -> tuple[list[int], dict]:
    base_qs = (
        Unit.objects.select_related("developer", "project", "unit_type")
        .prefetch_related("features")
        .filter(status=UnitStatus.APPROVED, is_active=True)
    )

    profile = _extract_customer_preferences(user)
    interacted_unit_ids: set[int] = profile["interacted_unit_ids"]

    has_personal_signal = any(
        [
            bool(profile["feature_weights"]),
            bool(profile["developer_weights"]),
            bool(profile["project_weights"]),
            profile["target_price"] is not None,
            profile["target_area"] is not None,
            profile["target_delivery_year"] is not None,
        ]
    )

    result_ids: list[int] = []
    seen_ids: set[int] = set()

    if has_personal_signal:
        candidate_filter = Q()
        top_features = [feature_id for feature_id, _ in profile["feature_weights"].most_common(15)]
        top_developers = [dev_id for dev_id, _ in profile["developer_weights"].most_common(10)]
        top_projects = [project_id for project_id, _ in profile["project_weights"].most_common(10)]

        if top_features:
            candidate_filter |= Q(features__id__in=top_features)
        if top_developers:
            candidate_filter |= Q(developer_id__in=top_developers)
        if top_projects:
            candidate_filter |= Q(project_id__in=top_projects)

        if candidate_filter:
            candidates = list(
                base_qs.filter(candidate_filter)
                .exclude(id__in=interacted_unit_ids)
                .distinct()[:500]
            )
            scored = sorted(
                candidates,
                key=lambda unit: (_score_unit_recommendation(unit, profile), unit.view_count, unit.created_at),
                reverse=True,
            )
            for unit in scored:
                if unit.id in seen_ids:
                    continue
                result_ids.append(unit.id)
                seen_ids.add(unit.id)
                if len(result_ids) >= limit:
                    break

    if len(result_ids) < limit:
        trending_fill = list(
            base_qs.exclude(id__in=seen_ids)
            .exclude(id__in=interacted_unit_ids)
            .order_by("-view_count", "-created_at")[: (limit * 3)]
        )
        for unit in trending_fill:
            if unit.id in seen_ids:
                continue
            result_ids.append(unit.id)
            seen_ids.add(unit.id)
            if len(result_ids) >= limit:
                break

    profile_summary = {
        "target_price": str(profile["target_price"]) if profile["target_price"] is not None else None,
        "target_area": str(profile["target_area"]) if profile["target_area"] is not None else None,
        "target_delivery_year": profile["target_delivery_year"],
        "top_feature_ids": [feature_id for feature_id, _ in profile["feature_weights"].most_common(10)],
        "top_developer_ids": [developer_id for developer_id, _ in profile["developer_weights"].most_common(10)],
        "top_project_ids": [project_id for project_id, _ in profile["project_weights"].most_common(10)],
    }

    return result_ids[:limit], profile_summary


def _build_chatbot_context(user, recommendation_unit_ids: list[int], profile_summary: dict) -> dict:
    recent_searches = list(
        SearchHistory.objects.filter(user=user)
        .values("id", "query", "filters", "results_units", "results_projects", "created_at")
        .order_by("-created_at")[:20]
    )
    recent_events = list(
        EventLog.objects.filter(user=user)
        .values("id", "event_type", "entity_type", "entity_id", "metadata", "created_at")
        .order_by("-created_at")[:50]
    )
    recent_favorites = list(
        Favorite.objects.filter(user=user)
        .values("id", "project_id", "unit_id", "created_at")
        .order_by("-created_at")[:50]
    )
    recent_inquiries = list(
        CustomerInquiry.objects.filter(customer=user)
        .values("id", "project_id", "unit_id", "interested_in_id", "is_contacted", "created_at")
        .order_by("-created_at")[:20]
    )

    approved_units_count = Unit.objects.filter(status=UnitStatus.APPROVED, is_active=True).count()
    approved_projects_count = Project.objects.filter(status=ProjectStatus.APPROVED, is_active=True).count()

    payload = {
        "generated_at": timezone.now().isoformat(),
        "recommendation_unit_ids": recommendation_unit_ids,
        "profile_summary": profile_summary,
        "recent_searches": recent_searches,
        "recent_events": recent_events,
        "recent_favorites": recent_favorites,
        "recent_inquiries": recent_inquiries,
        "db_snapshot": {
            "approved_units_count": approved_units_count,
            "approved_projects_count": approved_projects_count,
        },
    }
    return _json_safe(payload)


def refresh_customer_recommendation_snapshot(user, *, force: bool = False) -> CustomerRecommendationSnapshot | None:
    if user is None or not user.is_authenticated or user.role != UserRoles.CUSTOMER:
        return None

    snapshot, _created = CustomerRecommendationSnapshot.objects.get_or_create(user=user)
    now = timezone.now()

    should_refresh = force
    if snapshot.valid_until is None or snapshot.valid_until <= now:
        should_refresh = True
    if not snapshot.recommendation_unit_ids:
        should_refresh = True

    if not should_refresh:
        return snapshot

    recommendation_unit_ids, profile_summary = _build_recommendation_unit_ids(
        user, RECOMMENDATION_STORAGE_SIZE
    )
    chatbot_context = _build_chatbot_context(user, recommendation_unit_ids, profile_summary)

    snapshot.recommendation_unit_ids = recommendation_unit_ids
    snapshot.profile_summary = profile_summary
    snapshot.chatbot_context = chatbot_context
    snapshot.refreshed_at = now
    snapshot.valid_until = now + timedelta(days=RECOMMENDATION_WEEKLY_TTL_DAYS)
    snapshot.save(
        update_fields=[
            "recommendation_unit_ids",
            "profile_summary",
            "chatbot_context",
            "refreshed_at",
            "valid_until",
            "updated_at",
        ]
    )
    return snapshot


def trigger_weekly_recommendation_refresh_for_request(request) -> None:
    user = getattr(request, "user", None)
    refresh_customer_recommendation_snapshot(user)
