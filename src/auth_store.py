"""本地账户：PBKDF2 存储密码，默认管理员 admin / admin123。"""

from __future__ import annotations

import hashlib
import json
import os
import secrets
from dataclasses import dataclass
from pathlib import Path
from typing import Any

PBKDF2_ITER = 200_000


def _users_path() -> Path:
    base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    d = Path(base) / "PaperReaderApp"
    d.mkdir(parents=True, exist_ok=True)
    return d / "users.json"


def _hash_password(password: str, salt: bytes) -> bytes:
    return hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, PBKDF2_ITER)


@dataclass(frozen=True)
class User:
    username: str
    role: str  # "admin" | "user"


def load_store() -> dict[str, Any]:
    path = _users_path()
    if not path.is_file():
        return {"users": []}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {"users": []}


def save_store(data: dict[str, Any]) -> None:
    path = _users_path()
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def ensure_default_admin() -> None:
    """无用户文件或用户列表为空时，创建默认管理员 admin / admin123。"""
    data = load_store()
    users = data.get("users") or []
    if users:
        return
    salt = secrets.token_bytes(16)
    data["users"] = [
        {
            "username": "admin",
            "salt_hex": salt.hex(),
            "password_hash_hex": _hash_password("admin123", salt).hex(),
            "role": "admin",
        }
    ]
    save_store(data)


def verify_password(stored: dict[str, Any], password: str) -> bool:
    salt = bytes.fromhex(stored["salt_hex"])
    expected = bytes.fromhex(stored["password_hash_hex"])
    return secrets.compare_digest(_hash_password(password, salt), expected)


def login(username: str, password: str) -> User | None:
    ensure_default_admin()
    data = load_store()
    name = username.strip()
    for u in data.get("users") or []:
        if u.get("username") == name:
            if verify_password(u, password):
                role = u.get("role") or "user"
                if role not in ("admin", "user"):
                    role = "user"
                return User(username=name, role=role)
    return None


def add_user(username: str, password: str, role: str = "user") -> tuple[bool, str]:
    ensure_default_admin()
    data = load_store()
    users: list = list(data.get("users") or [])
    name = username.strip()
    if not name or len(name) > 64:
        return False, "用户名无效（1～64 字符）。"
    if any(u.get("username") == name for u in users):
        return False, "该用户名已存在。"
    if len(password) < 6:
        return False, "密码至少 6 位。"
    if role not in ("admin", "user"):
        role = "user"
    salt = secrets.token_bytes(16)
    users.append(
        {
            "username": name,
            "salt_hex": salt.hex(),
            "password_hash_hex": _hash_password(password, salt).hex(),
            "role": role,
        }
    )
    data["users"] = users
    save_store(data)
    return True, ""


def delete_user(username: str) -> tuple[bool, str]:
    data = load_store()
    users: list = list(data.get("users") or [])
    admins = [u for u in users if u.get("role") == "admin"]
    target = next((u for u in users if u.get("username") == username), None)
    if not target:
        return False, "用户不存在。"
    if target.get("role") == "admin" and len(admins) <= 1:
        return False, "不能删除最后一个管理员账户。"
    data["users"] = [u for u in users if u.get("username") != username]
    save_store(data)
    return True, ""


def list_users() -> list[dict[str, str]]:
    ensure_default_admin()
    data = load_store()
    out: list[dict[str, str]] = []
    for u in data.get("users") or []:
        out.append(
            {
                "username": str(u.get("username", "")),
                "role": str(u.get("role", "user")),
            }
        )
    return out
