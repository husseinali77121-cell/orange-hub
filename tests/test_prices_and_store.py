import base64
import json

import pytest

from hub import prices as P
from hub.github_store import Conflict, GitHubError, Repo


def test_price_list_loaded():
    data = P.load()
    names = P.by_name(data)
    assert len(data["tests"]) > 800
    assert names["CBC"]["price"] == 400 and names["HbA1C"]["price"] == 400
    assert {t["name"] for t in P.search(data, "vitamin d3")} >= {"Vitamin D3(25 Hydroxy Cholecal.)"}
    # 16 rows are 0 L.E. in the PDF itself (calculated parts like HOMA2 or Bilirubin Indirect)
    assert sum(t["price"] == 0 for t in data["tests"]) < 20


class FakeResp:
    def __init__(self, code, body=None):
        self.status_code, self._b = code, body or {}

    def json(self):
        return self._b


class FakeHTTP:
    """Minimal in-memory GitHub Contents API."""

    def __init__(self):
        self.files, self.n, self.conflict_once = {}, 0, False

    def get(self, url, headers=None, params=None, timeout=None):
        path = url.split("/contents/")[1]
        if path not in self.files:
            return FakeResp(404)
        data, sha = self.files[path]
        return FakeResp(200, {"sha": sha, "content": base64.b64encode(json.dumps(data).encode()).decode()})

    def put(self, url, headers=None, json=None, timeout=None):
        path = url.split("/contents/")[1]
        if self.conflict_once:
            self.conflict_once = False
            self.files[path] = ([{"by": "other branch"}], "zzz")
            return FakeResp(409)
        cur = self.files.get(path, (None, None))[1]
        if json.get("sha") != cur:
            return FakeResp(409)
        self.n += 1
        new = (__import__("json").loads(base64.b64decode(json["content"])), f"s{self.n}")
        self.files[path] = new
        return FakeResp(201, {"content": {"sha": new[1]}})


def test_repo_read_write_and_retry_on_conflict():
    http = FakeHTTP()
    r = Repo("t", "o/r", session=http)
    assert r.read("reports/2026-12.json", []) == ([], None)
    r.update("reports/2026-12.json", lambda d: d + [1], "m", [])
    http.conflict_once = True
    out = r.update("reports/2026-12.json", lambda d: d + [2], "m", [])
    assert out == [{"by": "other branch"}, 2]  # the other branch's save was kept, not overwritten


def test_repo_needs_config_and_reports_errors():
    with pytest.raises(GitHubError):
        Repo("", "o/r")
    class Bad(FakeHTTP):
        def get(self, *a, **k):
            return FakeResp(500)
    with pytest.raises(GitHubError):
        Repo("t", "o/r", session=Bad()).read("x.json")


def test_pdf_bytes_roundtrip():
    class Bin(FakeHTTP):
        def get(self, url, headers=None, params=None, timeout=None):
            path = url.split("/contents/")[1]
            if path not in self.files:
                return FakeResp(404)
            return FakeResp(200, {"sha": self.files[path][1], "content": self.files[path][0]})

        def put(self, url, headers=None, json=None, timeout=None):
            path = url.split("/contents/")[1]
            if json.get("sha") != self.files.get(path, (None, None))[1]:
                return FakeResp(409)
            self.n += 1
            self.files[path] = (json["content"], f"s{self.n}")
            return FakeResp(201, {"content": {"sha": f"s{self.n}"}})
    r = Repo("t", "o/r", session=Bin())
    assert r.read_bytes("results/x.pdf") is None
    r.write_bytes("results/x.pdf", b"%PDF-1", "m")
    r.write_bytes("results/x.pdf", b"%PDF-2", "m")  # replace keeps working (sends the sha)
    assert r.read_bytes("results/x.pdf") == b"%PDF-2"
