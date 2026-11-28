import json
import logging
from pathlib import Path

import flags

# Demo only. A real system stores users and roles in a database.
USERS_FILE = Path(__file__).with_name("users.json")

logger = logging.getLogger(__name__)


def load_roles(path=None):
    """Read users.json and return {username: role}.

    Fail closed: if the file is missing or malformed, log a warning and
    return {} (no users), so every permission check is rejected.
    """
    path = USERS_FILE if path is None else path
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        return {name: info["role"] for name, info in data["users"].items()}
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
        logger.warning("cannot load users from %s: %s", path, e)
        return {}


def require_login(user):
    if user is None or user not in load_roles():
        raise PermissionError("login required")
    return user


def require_admin(user):
    require_login(user)
    if load_roles().get(user) != "admin":
        raise PermissionError("admin role required")


def set_flag(actor, flag_name, enabled, path=flags.FLAG_FILE):
    # Server-side check: the UI hiding a button is not access control
    require_admin(actor)
    data = flags.load_flags(path)
    if flag_name not in data:
        raise KeyError(flag_name)
    data[flag_name]["enabled"] = enabled
    flags.save_flags(data, path)
