"""Тарифы подписки для клиник: Старт, Про, Бизнес.

Возможности системы включаются по тарифу клиники (``tenants.plan``).
Чтобы проверить доступ в коде: ``has_feature(tenant, "photo_consult")``.
"""

from __future__ import annotations

PLANS: dict[str, dict] = {
    "start": {
        "name_ru": "Старт", "name_kk": "Старт", "price_kzt": 29_000,
        "features": {"site", "booking", "cabinet", "admin_panel"},
        "limits": {"doctors": 3, "staff_users": 3},
    },
    "pro": {
        "name_ru": "Про", "name_kk": "Про", "price_kzt": 69_000,
        "features": {"site", "booking", "cabinet", "admin_panel",
                     "photo_consult", "ai_assistant", "recovery", "documents"},
        "limits": {"doctors": 10, "staff_users": 15},
    },
    "business": {
        "name_ru": "Бизнес", "name_kk": "Бизнес", "price_kzt": 149_000,
        "features": {"site", "booking", "cabinet", "admin_panel",
                     "photo_consult", "ai_assistant", "recovery", "documents", "custom_domain",
                     "analytics", "api_access"},
        "limits": {"doctors": None, "staff_users": None},  # None = без ограничений
    },
}


def plan_of(tenant: dict) -> dict:
    return PLANS.get(tenant.get("plan") or "start", PLANS["start"])


def has_feature(tenant: dict, feature: str) -> bool:
    return feature in plan_of(tenant)["features"]


def limit(tenant: dict, name: str) -> int | None:
    return plan_of(tenant)["limits"].get(name)
