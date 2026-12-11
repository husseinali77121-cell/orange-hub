"""Review 2026-12-11: a dropped connection is a GitHubError (pages show a message, no traceback),
and the data repo refuses writes while GitHub reports it public (patient data)."""
import pytest
import requests

from hub.github_store import GitHubError, PublicRepoError, Repo


class _Resp:
    def __init__(self, code, body):
        self.status_code, self._b = code, body

    def json(self):
        return self._b


class _Down:
    def get(self, *a, **k):
        raise requests.ConnectionError("no internet")

    put = get


class _Repo:
    """GET /repos/x -> private flag; GET contents -> 404; PUT -> 201 (records the write)."""

    def __init__(self, private):
        self.private, self.puts = private, []

    def get(self, url, **k):
        if url.endswith("/repos/o/data"):
            return _Resp(200, {"private": self.private})
        return _Resp(404, {})

    def put(self, url, **k):
        self.puts.append(url)
        return _Resp(201, {"content": {"sha": "s1"}})


def test_offline_read_and_write_raise_githuberror_not_requests_errors():
    r = Repo("t", "o/data", session=_Down())
    with pytest.raises(GitHubError):
        r.read("orders/2026-12.json", [])
    with pytest.raises(GitHubError):
        r.write("orders/2026-12.json", [], "m", None)


def test_public_data_repo_refuses_every_write():
    s = _Repo(private=False)
    r = Repo("t", "o/data", session=s, refuse_public_writes=True)
    with pytest.raises(PublicRepoError):
        r.write("orders/2026-12.json", [{"patient": "x"}], "m", None)
    with pytest.raises(PublicRepoError):
        r.write_bytes("results/x.pdf", b"%PDF", "m")
    assert s.puts == []


def test_private_data_repo_saves():
    s = _Repo(private=True)
    r = Repo("t", "o/data", session=s, refuse_public_writes=True)
    r.write("orders/2026-12.json", [{"patient": "x"}], "m", None)
    assert len(s.puts) == 1


def test_source_repos_are_not_guarded():
    s = _Repo(private=False)
    Repo("t", "o/data", session=s).write("x.json", [], "m", None)
    assert len(s.puts) == 1
