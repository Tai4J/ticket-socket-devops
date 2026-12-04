import hashlib
import hmac
import json
import logging
import os
from pathlib import Path

import flags

# Demo only. A real system stores users and roles in a database.
# TICKET_USERS_FILE points to another file (tests use a temporary one).
USERS_FILE = Path(__file__).with_name("users.json")
USERS_FILE_ENV = "TICKET_USERS_FILE"

# Password hashing: PBKDF2-HMAC-SHA256, a random salt per user, 100,000 rounds.
# users.json keeps only the salt and the hash, never the password itself.
HASH_NAME = "sha256"
ITERATIONS = 100_000
SALT_BYTES = 16

logger = logging.getLogger(__name__)


def users_file():
    """The users file to read: $TICKET_USERS_FILE if set, else users.json."""
    return Path(os.environ.get(USERS_FILE_ENV) or USERS_FILE)


def load_users(path=None):
    """Read users.json and return {username: {"role": ..., ...}}.

    Fail closed: if the file is missing or malformed, log a warning and
    return {} (no users), so every permission check is rejected.
    """
    path = users_file() if path is None else path
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        users = data["users"]
        for name, info in users.items():
            info["role"]  # every entry needs a role
        return users
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
        logger.warning("cannot load users from %s: %s", path, e)
        return {}


def load_roles(path=None):
    """Return {username: role}."""
    return {name: info["role"] for name, info in load_users(path).items()}


def hash_password(password, salt=None):
    """Return (salt_hex, hash_hex) for password. A new random salt by default."""
    salt = os.urandom(SALT_BYTES) if salt is None else salt
    digest = hashlib.pbkdf2_hmac(HASH_NAME, password.encode("utf-8"), salt, ITERATIONS)
    return salt.hex(), digest.hex()


def verify_login(user, password):
    """True only if user exists in users.json and password matches its hash."""
    info = load_users().get(user)
    if info is None:
        return False
    try:
        salt = bytes.fromhex(info["salt"])
        expected = bytes.fromhex(info["password_hash"])
    except (KeyError, TypeError, ValueError) as e:
        # No password set, or a broken entry: nobody can log in as this user
        logger.warning("no usable password for user %r: %s", user, e)
        return False
    _, actual = hash_password(password, salt)
    # compare_digest takes the same time wherever the first difference is,
    # so response timing does not leak how much of the hash matched
    return hmac.compare_digest(bytes.fromhex(actual), expected)


def _check_login(user, roles):
    if user is None or user not in roles:
        raise PermissionError("login required")
    return user


def require_login(user):
    return _check_login(user, load_roles())


def require_admin(user):
    # Read users.json once, then use the same roles for both checks
    roles = load_roles()
    _check_login(user, roles)
    if roles[user] != "admin":
        raise PermissionError("admin role required")


def set_flag(actor, flag_name, enabled, path=flags.FLAG_FILE):
    # Server-side check: the UI hiding a button is not access control
    require_admin(actor)
    data = flags.load_flags(path)
    if flag_name not in data:
        raise KeyError(flag_name)
    data[flag_name]["enabled"] = enabled
    flags.save_flags(data, path)
