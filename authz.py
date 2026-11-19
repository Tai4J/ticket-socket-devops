import flags

# Demo only. A real system stores users and roles in a database.
ROLES = {"alice": "user", "bob": "admin"}


def require_login(user):
    if user is None or user not in ROLES:
        raise PermissionError("login required")
    return user


def require_admin(user):
    require_login(user)
    if ROLES[user] != "admin":
        raise PermissionError("admin role required")


def set_flag(actor, flag_name, enabled, path=flags.FLAG_FILE):
    # Server-side check: the UI hiding a button is not access control
    require_admin(actor)
    data = flags.load_flags(path)
    if flag_name not in data:
        raise KeyError(flag_name)
    data[flag_name]["enabled"] = enabled
    flags.save_flags(data, path)
