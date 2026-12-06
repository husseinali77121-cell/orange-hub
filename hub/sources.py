"""Reads the other apps' data straight from their GitHub repos. Read only: the hub never writes there."""
from __future__ import annotations

from datetime import date, timedelta

from .github_store import Repo
from .metrics import month_keys


def _repo(cfg: dict, default_token: str = "") -> Repo:
    return Repo(cfg.get("token") or default_token, cfg.get("repo", ""), cfg.get("branch", "main"))


def load_visits(cfg: dict, day: date, token: str = "") -> list[dict]:
    r = _repo(cfg, token)
    mdir = cfg.get("monthly_dir", "visits")
    months = sorted(set(month_keys(day, 1) + month_keys(day + timedelta(days=1), 0)))
    rows, found = {}, False
    for m in months:
        data, sha = r.read(f"{mdir}/{m}.json", None)
        if sha:
            found = True
        for v in (data or {}).get("visits", []):
            rows[v.get("id")] = v
    if not found:  # monthly files not there yet -> the single legacy file
        data, _ = r.read(cfg.get("legacy_path", "Visits.json"), {"visits": []})
        for v in (data or {}).get("visits", []):
            rows[v.get("id")] = v
    return list(rows.values())


def load_quote_events(cfg: dict, day: date, token: str = "") -> list[dict]:
    r = _repo(cfg, token)
    data, _ = r.read(f"{cfg.get('events_dir', 'events')}/{day:%Y-%m}.json", [])
    return data if isinstance(data, list) else (data or {}).get("events", [])


def load_qc_records(cfg: dict, day: date, token: str = "") -> list[dict]:
    r = _repo(cfg, token)
    out = []
    for m in month_keys(day, 1):
        data, _ = r.read(f"{cfg.get('records_dir', 'data')}/qc_records_{m}.json", [])
        out += data if isinstance(data, list) else (data or {}).get("records", [])
    return out


def load_inventory(cfg: dict, token: str = "") -> dict:
    data, _ = _repo(cfg, token).read(cfg.get("path", "data/inventory_db.json"), {})
    return data or {}
