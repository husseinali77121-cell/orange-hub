"""Read and write JSON files in a GitHub repo through the Contents API (same way as the other Orange apps)."""
from __future__ import annotations

import base64
import json
from typing import Any

import requests

API = "https://api.github.com"
TIMEOUT = 20


class GitHubError(RuntimeError):
    pass


class Conflict(GitHubError):
    """Someone else saved the file first (stale sha)."""


class Repo:
    def __init__(self, token: str, repo: str, branch: str = "main", session=None):
        if not token or not repo:
            raise GitHubError("token أو repo ناقص في الـ Secrets")
        self.token, self.repo, self.branch = token, repo.strip("/"), branch or "main"
        self.http = session or requests.Session()

    def _h(self) -> dict:
        return {"Authorization": f"Bearer {self.token}", "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2022-11-28"}

    def read(self, path: str, default: Any = None) -> tuple[Any, str | None]:
        """Returns (data, sha). Missing file -> (default, None). Handles files over 1 MB via the blob API."""
        r = self.http.get(f"{API}/repos/{self.repo}/contents/{path}", headers=self._h(),
                          params={"ref": self.branch}, timeout=TIMEOUT)
        if r.status_code == 404:
            return default, None
        if r.status_code != 200:
            raise GitHubError(f"قراءة {self.repo}/{path} فشلت ({r.status_code})")
        meta = r.json()
        raw = meta.get("content") or ""
        if not raw and meta.get("sha"):
            b = self.http.get(f"{API}/repos/{self.repo}/git/blobs/{meta['sha']}", headers=self._h(), timeout=TIMEOUT)
            if b.status_code != 200:
                raise GitHubError(f"قراءة {path} الكبير فشلت ({b.status_code})")
            raw = b.json().get("content", "")
        text = base64.b64decode(raw).decode("utf-8") if raw else ""
        return (json.loads(text) if text.strip() else default), meta.get("sha")

    def write(self, path: str, data: Any, message: str, sha: str | None) -> str:
        body = {"message": message, "branch": self.branch,
                "content": base64.b64encode(json.dumps(data, ensure_ascii=False, indent=1).encode("utf-8")).decode()}
        if sha:
            body["sha"] = sha
        r = self.http.put(f"{API}/repos/{self.repo}/contents/{path}", headers=self._h(), json=body, timeout=TIMEOUT)
        if r.status_code in (409, 422) and sha is not None:
            raise Conflict(f"{path} اتعدل من مكان تاني")
        if r.status_code not in (200, 201):
            raise GitHubError(f"حفظ {path} فشل ({r.status_code})")
        return r.json()["content"]["sha"]

    def update(self, path: str, mutate, message: str, default: Any, retries: int = 3) -> Any:
        """Read -> mutate -> write, retrying when another branch saved in between."""
        for _ in range(retries):
            data, sha = self.read(path, default)
            new = mutate(data)
            try:
                self.write(path, new, message, sha)
                return new
            except Conflict:
                continue
        raise GitHubError(f"مقدرتش أحفظ {path} بعد {retries} محاولات")

    def read_bytes(self, path: str) -> bytes | None:
        """A binary file (e.g. a result PDF). Missing -> None."""
        r = self.http.get(f"{API}/repos/{self.repo}/contents/{path}", headers=self._h(),
                          params={"ref": self.branch}, timeout=TIMEOUT)
        if r.status_code == 404:
            return None
        if r.status_code != 200:
            raise GitHubError(f"قراءة {path} فشلت ({r.status_code})")
        meta = r.json()
        raw = meta.get("content") or ""
        if not raw and meta.get("sha"):
            b = self.http.get(f"{API}/repos/{self.repo}/git/blobs/{meta['sha']}", headers=self._h(), timeout=TIMEOUT)
            if b.status_code != 200:
                raise GitHubError(f"قراءة {path} الكبير فشلت ({b.status_code})")
            raw = b.json().get("content", "")
        return base64.b64decode(raw)

    def write_bytes(self, path: str, blob: bytes, message: str) -> None:
        """Creates or replaces a binary file."""
        r = self.http.get(f"{API}/repos/{self.repo}/contents/{path}", headers=self._h(),
                          params={"ref": self.branch}, timeout=TIMEOUT)
        body = {"message": message, "branch": self.branch, "content": base64.b64encode(blob).decode()}
        if r.status_code == 200:
            body["sha"] = r.json().get("sha")
        w = self.http.put(f"{API}/repos/{self.repo}/contents/{path}", headers=self._h(), json=body, timeout=TIMEOUT)
        if w.status_code not in (200, 201):
            raise GitHubError(f"رفع {path} فشل ({w.status_code})")

    def is_public(self) -> bool | None:
        """True if GitHub says this repo is public, False if private, None if it could not be read.
        Read-only (GET /repos/{repo}); never raises."""
        try:
            r = self.http.get(f"{API}/repos/{self.repo}", headers=self._h(), timeout=TIMEOUT)
            if r.status_code != 200:
                return None
            private = r.json().get("private")
        except Exception:  # noqa: BLE001 – a warning banner must never break the app
            return None
        return None if private is None else (not bool(private))
