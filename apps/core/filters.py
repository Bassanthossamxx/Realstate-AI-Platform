from __future__ import annotations

from typing import Iterable

from django.db.models import Q

from apps.core.choices import ProjectStatus, UnitStatus


def parse_bool_param(value: str | None) -> bool | None:
    if value is None:
        return None

    value = value.strip().lower()
    if value in {"true", "1", "yes", "y", "t"}:
        return True
    if value in {"false", "0", "no", "n", "f"}:
        return False
    return None


def parse_csv_ints(value: str | None) -> list[int]:
    if not value:
        return []

    items: Iterable[str] = (part.strip() for part in value.split(","))
    ints: list[int] = []
    for item in items:
        if not item:
            continue
        try:
            ints.append(int(item))
        except ValueError:
            continue
    return ints


def apply_project_filters(qs, params):
    developer_id = params.get("developer")
    if developer_id:
        qs = qs.filter(developer_id=developer_id)

    country_id = params.get("country")
    if country_id:
        qs = qs.filter(country_id=country_id)

    city_id = params.get("city")
    if city_id:
        qs = qs.filter(city_id=city_id)

    status = params.get("status")
    if status in {choice[0] for choice in ProjectStatus.choices}:
        qs = qs.filter(status=status)

    is_active = parse_bool_param(params.get("is_active"))
    if is_active is not None:
        qs = qs.filter(is_active=is_active)

    feature_ids = parse_csv_ints(params.get("features"))
    if feature_ids:
        qs = qs.filter(features__id__in=feature_ids)

    developer_name = params.get("developer_name")
    if developer_name:
        qs = qs.filter(
            Q(developer__name_en__icontains=developer_name)
            | Q(developer__name_ar__icontains=developer_name)
        )

    country_name = params.get("country_name")
    if country_name:
        qs = qs.filter(
            Q(country__name_en__icontains=country_name)
            | Q(country__name_ar__icontains=country_name)
        )

    city_name = params.get("city_name")
    if city_name:
        qs = qs.filter(
            Q(city__name_en__icontains=city_name)
            | Q(city__name_ar__icontains=city_name)
        )

    feature_name = params.get("feature_name")
    if feature_name:
        qs = qs.filter(
            Q(features__name_en__icontains=feature_name)
            | Q(features__name_ar__icontains=feature_name)
        )

    return qs.distinct()


def apply_unit_filters(qs, params):
    project_id = params.get("project")
    if project_id:
        qs = qs.filter(project_id=project_id)

    developer_id = params.get("developer")
    if developer_id:
        qs = qs.filter(developer_id=developer_id)

    unit_type_id = params.get("unit_type")
    if unit_type_id:
        qs = qs.filter(unit_type_id=unit_type_id)

    status = params.get("status")
    if status in {choice[0] for choice in UnitStatus.choices}:
        qs = qs.filter(status=status)

    is_active = parse_bool_param(params.get("is_active"))
    if is_active is not None:
        qs = qs.filter(is_active=is_active)

    feature_ids = parse_csv_ints(params.get("features"))
    if feature_ids:
        qs = qs.filter(features__id__in=feature_ids)

    has_offer = parse_bool_param(params.get("has_offer"))
    if has_offer is not None:
        qs = qs.filter(has_offer=has_offer)

    is_resale = parse_bool_param(params.get("is_resale"))
    if is_resale is not None:
        qs = qs.filter(is_resale=is_resale)

    min_price = params.get("min_price")
    if min_price:
        qs = qs.filter(original_price__gte=min_price)

    max_price = params.get("max_price")
    if max_price:
        qs = qs.filter(original_price__lte=max_price)

    min_area = params.get("min_area")
    if min_area:
        qs = qs.filter(area_sqm__gte=min_area)

    max_area = params.get("max_area")
    if max_area:
        qs = qs.filter(area_sqm__lte=max_area)

    return qs.distinct()
