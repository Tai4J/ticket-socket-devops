import hashlib
import json
from pathlib import Path

FLAG_FILE = Path(__file__).with_name("flags.json")


def load_flags(path=FLAG_FILE):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def save_flags(flags, path=FLAG_FILE):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(flags, f, indent=2)


def bucket(flag_name, user_id):
    # Same user + same flag always lands in the same bucket (0-99)
    digest = hashlib.sha256(f"{flag_name}:{user_id}".encode()).hexdigest()
    return int(digest[:8], 16) % 100


def is_enabled(flag_name, user_id, flags=None):
    flags = flags if flags is not None else load_flags()
    flag = flags.get(flag_name)
    if not flag or not flag["enabled"]:  # kill switch; missing flag = OFF
        return False
    return bucket(flag_name, user_id) < flag.get("rollout", 0)
