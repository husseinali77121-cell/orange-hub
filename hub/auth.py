"""One login for the hub. Users live in Streamlit Secrets, passwords are PBKDF2 hashes.

[users.hussein]
name = "د. حسين علي"
role = "admin"            # admin | reviewer | staff | doctor
branch = ""               # "" = both branches, or "La Cite" / "Diamond"
phone = ""                # doctor only: WhatsApp number to tell them a result is ready
clinic = ""               # doctor only: clinic name shown on orders
password = "..."          # plain password: simplest, Streamlit Secrets are private to the app owner
# or, instead of password:
password_hash = "pbkdf2_sha256$200000$<salt hex>$<hash hex>"   # python -m hub.auth

If both are given, password_hash wins.
"""
from __future__ import annotations

import hashlib
import hmac
import secrets as _secrets
import time
from dataclasses import dataclass

ROLES = ("admin", "reviewer", "staff", "doctor")
MAX_FAILS = 5
LOCK_SECONDS = 60
_ITER = 200_000


@dataclass(frozen=True)
class User:
    username: str
    name: str
    role: str
    branch: str  # "" = both
    phone: str = ""
    clinic: str = ""

    @property
    def can_review(self) -> bool:
        return self.role in ("admin", "reviewer")

    @property
    def is_admin(self) -> bool:
        return self.role == "admin"

    @property
    def is_doctor(self) -> bool:
        """A referring doctor or clinic: sees only their own orders and results."""
        return self.role == "doctor"

    def sees(self, branch: str) -> bool:
        return not self.branch or self.branch == branch


def hash_password(password: str, salt: str | None = None, iterations: int = _ITER) -> str:
    salt = salt or _secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), bytes.fromhex(salt), iterations)
    return f"pbkdf2_sha256${iterations}${salt}${dk.hex()}"


def verify_password(password: str, stored: str) -> bool:
    """stored = a pbkdf2 hash, or "plain:<password>" for a password typed as-is in Secrets."""
    if isinstance(stored, str) and stored.startswith("plain:"):
        want = stored[len("plain:"):]
        return bool(want) and hmac.compare_digest(password.encode("utf-8"), want.encode("utf-8"))
    try:
        algo, iters, salt, want = stored.split("$")
        if algo != "pbkdf2_sha256":
            return False
        got = hash_password(password, salt, int(iters)).split("$")[3]
    except (ValueError, AttributeError):
        return False
    return hmac.compare_digest(got, want)


def load_users(users_cfg: dict) -> dict[str, tuple[User, str]]:
    from .branches import normalize
    out = {}
    for username, cfg in (users_cfg or {}).items():
        role = str(cfg.get("role", "staff")).strip().lower()
        if role not in ROLES:
            role = "staff"
        u = User(username=str(username).strip().lower(), name=str(cfg.get("name") or username),
                 role=role, branch=normalize(cfg.get("branch", "")),
                 phone=str(cfg.get("phone", "")).strip(), clinic=str(cfg.get("clinic", "")).strip())
        h = str(cfg.get("password_hash", "") or "").strip()
        plain = str(cfg.get("password", "") or "")
        out[u.username] = (u, h if h else (f"plain:{plain}" if plain else ""))
    return out


class LoginGuard:
    """Counts failed attempts in one browser session and locks for a minute after 5."""

    def __init__(self, state: dict, now=time.time):
        self.s, self.now = state, now
        self.s.setdefault("fails", 0)
        self.s.setdefault("locked_until", 0.0)

    def locked_for(self) -> int:
        return max(0, int(self.s["locked_until"] - self.now() + 0.999))

    def attempt(self, users: dict, username: str, password: str) -> User | None:
        if self.locked_for():
            return None
        rec = users.get((username or "").strip().lower())
        if rec and rec[1] and verify_password(password or "", rec[1]):
            self.s["fails"] = 0
            return rec[0]
        self.s["fails"] += 1
        if self.s["fails"] >= MAX_FAILS:
            self.s["fails"] = 0
            self.s["locked_until"] = self.now() + LOCK_SECONDS
        return None


if __name__ == "__main__":
    import getpass
    pw = getpass.getpass("كلمة السر الجديدة: ")
    print(hash_password(pw))
