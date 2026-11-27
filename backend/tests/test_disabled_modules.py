"""EMS_DISABLED_MODULES switches a module off for everyone (owner request 2026-11-27)."""

import pytest

from app.core.config import get_settings
from app.modules.identity.rules import MODULE_PERMISSIONS, disabled_permissions
from tests.factories import RoleGrant, actor, make_edition


def test_module_names_are_checked() -> None:
    assert disabled_permissions("") == frozenset()
    assert "booth.manage" in disabled_permissions(" exhibitors ")
    assert "exhibitor_order.review" in MODULE_PERMISSIONS["exhibitors"]
    assert not any(p.startswith("email_marketing") for p in MODULE_PERMISSIONS["exhibitors"])
    with pytest.raises(ValueError, match="exhibitor"):
        disabled_permissions("exhibitor")


async def test_disabled_exhibitors_hide_menus_and_api(monkeypatch: pytest.MonkeyPatch) -> None:
    edition = await make_edition()
    _, admin = await actor(RoleGrant("SUPER_ADMIN"))
    leads = {"edition_id": str(edition.id)}
    assert (await admin.get("/api/v1/exhibitor-leads", params=leads)).status_code == 200

    monkeypatch.setattr(get_settings(), "disabled_modules", "exhibitors")
    me = (await admin.get("/api/v1/auth/me")).json()
    assert "exhibitor_lead.read" not in me["permissions"]
    assert "email_marketing.access" in me["global_permissions"]
    assert "visitor.read" in me["permissions"]
    assert (await admin.get("/api/v1/exhibitor-leads", params=leads)).status_code == 403
    assert (await admin.get("/api/v1/email-marketing/workspaces")).status_code == 200
