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
import threading
import time
from dataclasses import dataclass

ROLES = ("admin", "reviewer", "staff", "doctor")
MAX_FAILS = 5
LOCK_SECONDS = 60
FAIL_WINDOW = 15 * 60      # failures older than this are forgotten
_MAX_TRACKED = 5000        # names kept in the shared store before old ones are dropped
_LOCK = threading.Lock()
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
    """Counts failed attempts PER USERNAME and locks that name for a minute after 5 failures in 15 minutes.

    `store` is shared by every visitor of the app (app.py passes a dict from st.cache_resource), so
    refreshing the page or opening a new tab does not reset the count (before Dec 2026 it lived in
    st.session_state, which a refresh wipes). The store maps username -> {"fails": [times],
    "locked_until": time}."""

    def __init__(self, store: dict, now=time.time):
        self.store, self.now = store, now
        self._last = ""

    @staticmethod
    def _key(username: str | None) -> str:
        return (username or "").strip().lower()

    def locked_for(self, username: str | None = None) -> int:
        """Seconds left on the lock for this username (default: the last name tried here)."""
        key = self._key(username) if username is not None else self._last
        with _LOCK:
            rec = self.store.get(key)
            return max(0, int(rec["locked_until"] - self.now() + 0.999)) if rec else 0

    def attempt(self, users: dict, username: str, password: str) -> User | None:
        key = self._last = self._key(username)
        if self.locked_for(key):
            return None
        rec = users.get(key)
        ok = bool(rec and rec[1] and verify_password(password or "", rec[1]))
        t = self.now()
        with _LOCK:
            if ok:
                self.store.pop(key, None)
                return rec[0]
            entry = self.store.setdefault(key, {"fails": [], "locked_until": 0.0})
            entry["fails"] = [x for x in entry["fails"] if t - x < FAIL_WINDOW] + [t]
            if len(entry["fails"]) >= MAX_FAILS:
                entry["fails"] = []
                entry["locked_until"] = t + LOCK_SECONDS
            self._prune(t)
        return None

    def _prune(self, t: float) -> None:
        if len(self.store) <= _MAX_TRACKED:
            return
        for k in [k for k, e in self.store.items()
                  if e["locked_until"] <= t and all(t - x >= FAIL_WINDOW for x in e["fails"])]:
            self.store.pop(k, None)


if __name__ == "__main__":
    import getpass
    pw = getpass.getpass("كلمة السر الجديدة: ")
    print(hash_password(pw))
