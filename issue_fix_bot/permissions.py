WRITE_PERMISSIONS = {"admin", "maintain", "write"}


def has_write_permission(permission: str | None) -> bool:
    return bool(permission and permission.lower() in WRITE_PERMISSIONS)
