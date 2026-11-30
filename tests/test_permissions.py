import pytest

from issue_fix_bot.permissions import has_write_permission


@pytest.mark.parametrize("permission", ["admin", "maintain", "write", "WRITE"])
def test_write_permissions_are_allowed(permission: str) -> None:
    assert has_write_permission(permission)


@pytest.mark.parametrize("permission", [None, "", "read", "triage", "none"])
def test_non_write_permissions_are_rejected(permission: str | None) -> None:
    assert not has_write_permission(permission)
