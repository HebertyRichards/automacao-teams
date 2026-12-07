"""Shared fixtures (ADR-0012).

Every test runs offline, in an empty temp dir, with no environment variable
of the project set. `requests.get` and `requests.post` go to `FakeHttp`; a
URL with no fake route fails the test. The log of every test is checked for
webhook URLs, tokens and emails (AGENTS.md, BR-012).

Read the log through the `out` fixture, never `capsys` directly: `out`
keeps what it read so the final check still sees it.
"""

import json
import os
import re
import sys
from datetime import datetime, timezone
from typing import Any, NamedTuple

import pytest
import requests
import yaml

import main as main_module
import mapping
import routines

# Fake secrets. They must never show up in a log.
CHANNEL = "https://flow.example.com/channel?sig=channel-secret"
DM = "https://flow.example.com/dm?sig=dm-secret"
DEPLOY = "https://flow.example.com/deploy?sig=deploy-secret"
GITHUB_TOKEN = "ghs_fake_github_token"
APP_TOKEN = "ghs_fake_app_token"

API = "https://api.github.com"
GRAPHQL = "https://api.github.com/graphql"

# Wednesday 2026-12-09 15:00 UTC, 12:00 in America/Sao_Paulo.
NOW = datetime(2026, 12, 9, 15, 0, tzinfo=timezone.utc)

_FORBIDDEN = [CHANNEL, DM, DEPLOY, "flow.example.com", "sig=", GITHUB_TOKEN,
              APP_TOKEN]
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(\.[\w-]+)+")

# Variables the scripts read (src/settings.py and os.environ in src/main.py).
_PREFIXES = ("GITHUB_", "TEAMS_", "DEPLOY_", "GIT_")
_NAMES = {"SSO_TOKEN", "USER_MAP_PATH", "REPOS_PATH", "NOTIFY_MODE",
          "BUILD_URL"}


# --- fake HTTP ---------------------------------------------------------------

class Call(NamedTuple):
    method: str
    url: str
    params: dict
    json: Any
    headers: dict


class _Route(NamedTuple):
    method: str
    url: str
    status: int
    body: Any
    error: Exception | None


def _response(url: str, status: int, body: Any) -> requests.Response:
    resp = requests.Response()
    resp.status_code = status
    resp.reason = "Fake"
    resp.url = url
    resp._content = json.dumps(body).encode() if body is not None else b""
    resp.headers["Content-Type"] = "application/json"
    return resp


class FakeHttp:
    """Answers `requests.get` and `requests.post` from registered routes.

    A route matches the method and the URL without its query string; a POST
    to a flow matches the full URL. The last route added for a URL wins.

    `body` may be:
    - a list: one page. A request with `page` > 1 gets `[]`, so the paging
      loops of `github_pr` stop;
    - `pages=[[...], [...]]`: page N gets the Nth list, then `[]`;
    - a dict or any JSON value: the same answer for every request;
    - a callable `body(call) -> (status, body)`.
    `error`: an exception to raise instead of answering, such as
    `requests.ConnectionError()`.
    """

    def __init__(self) -> None:
        self.routes: list[_Route] = []
        self.calls: list[Call] = []
        self.unexpected: list[str] = []

    def add(self, method: str, url: str, body: Any = None, status: int = 200,
            *, pages: list | None = None, error: Exception | None = None):
        if pages is not None:
            body = _paged(pages)
        self.routes.append(_Route(method.upper(), url, status, body, error))

    def _handle(self, method: str, url: str, params=None, json=None,
                headers=None, **_kw) -> requests.Response:
        call = Call(method, url, dict(params or {}), json, dict(headers or {}))
        self.calls.append(call)
        for route in reversed(self.routes):
            if route.method != method:
                continue
            if route.url != url and route.url != url.split("?", 1)[0]:
                continue
            if route.error is not None:
                raise route.error
            status, body = route.status, route.body
            if callable(body):
                status, body = body(call)
            elif isinstance(body, list) and int(call.params.get("page", 1)) > 1:
                body = []
            return _response(url, status, body)
        self.unexpected.append(f"{method} {url.split('?', 1)[0]}")
        # No URL in the message: the scripts log only the class anyway.
        raise requests.ConnectionError("no fake route")

    # requests.get(url, ...) and requests.post(url, ...)
    def get(self, url, **kw):
        return self._handle("GET", url, **kw)

    def post(self, url, **kw):
        return self._handle("POST", url, **kw)

    # --- what the test inspects ---
    def posts(self, url: str | None = None) -> list[Call]:
        return [c for c in self.calls
                if c.method == "POST" and (url is None or c.url == url)]

    def gets(self, prefix: str = "") -> list[Call]:
        return [c for c in self.calls
                if c.method == "GET" and c.url.startswith(prefix)]

    def cards(self, url: str) -> list[dict]:
        """Cards posted to one flow, in order."""
        return [c.json["card"] for c in self.posts(url)]

    def dms(self) -> list[tuple[str, dict]]:
        """(recipient email, card) of every DM posted."""
        return [(c.json["recipient"], c.json["card"]) for c in self.posts(DM)]


def _paged(pages: list):
    def answer(call: Call):
        page = int(call.params.get("page", 1))
        return 200, pages[page - 1] if page <= len(pages) else []
    return answer


def card_text(card: dict) -> str:
    """Every string of a card joined, to assert on what a person reads."""
    parts: list[str] = []

    def walk(node):
        if isinstance(node, dict):
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)
        elif isinstance(node, str):
            parts.append(node)

    walk(card)
    return "\n".join(parts)


# --- log check -----------------------------------------------------------------

class Output:
    """Captured stdout and stderr of the test, cumulative."""

    def __init__(self, capsys) -> None:
        self._capsys = capsys
        self._seen = ""

    def text(self) -> str:
        captured = self._capsys.readouterr()
        self._seen += captured.out + captured.err
        return self._seen


@pytest.fixture(autouse=True)
def out(capsys, tmp_path_factory):
    output = Output(capsys)
    yield output
    log = output.text()
    # A logged file path may hold the local user name, which can look like
    # an email (user@domain); the path itself is not a leak.
    for local in (str(tmp_path_factory.getbasetemp().parent),
                  os.path.expanduser("~")):
        log = log.replace(local, "<path>")
    leaked = [s for s in _FORBIDDEN if s in log]
    assert not leaked, f"secret in the log: {leaked}"
    email = _EMAIL.search(log)
    assert not email, f"email in the log: {email.group(0)}"


# --- isolation -----------------------------------------------------------------

@pytest.fixture(autouse=True)
def _isolated(tmp_path, monkeypatch):
    """Empty cwd (no .env, no config/), no project variable, fresh caches."""
    for name in list(os.environ):
        if name.startswith(_PREFIXES) or name in _NAMES:
            monkeypatch.delenv(name, raising=False)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, "argv", ["main.py"])
    mapping.load.cache_clear()
    yield
    mapping.load.cache_clear()


@pytest.fixture(autouse=True)
def http(monkeypatch):
    fake = FakeHttp()
    for url in (CHANNEL, DM, DEPLOY):
        fake.add("POST", url, status=202)
    monkeypatch.setattr(requests, "get", fake.get)
    monkeypatch.setattr(requests, "post", fake.post)
    yield fake
    assert not fake.unexpected, f"real HTTP call attempted: {fake.unexpected}"


# --- helpers -------------------------------------------------------------------

@pytest.fixture
def env(monkeypatch):
    """env(TEAMS_CHANNEL_WEBHOOK=CHANNEL, ...) sets variables for this test."""
    def set_env(**values: str) -> None:
        for name, value in values.items():
            monkeypatch.setenv(name, value)
    return set_env


@pytest.fixture
def webhooks(env):
    """Channel and DM flows set, as in a project repo with both secrets."""
    env(TEAMS_CHANNEL_WEBHOOK=CHANNEL, TEAMS_DM_WEBHOOK=DM)


@pytest.fixture
def event(tmp_path, env):
    """event("pull_request", payload) writes the payload GitHub would send."""
    def write(name: str, payload: dict) -> None:
        path = tmp_path / "event.json"
        path.write_text(json.dumps(payload), encoding="utf-8")
        env(GITHUB_EVENT_NAME=name, GITHUB_EVENT_PATH=str(path))
    return write


@pytest.fixture
def user_map(tmp_path, env):
    """user_map({...}) writes config/user-map.yml and sets USER_MAP_PATH."""
    def write(data: dict) -> str:
        path = tmp_path / "user-map.yml"
        path.write_text(yaml.safe_dump(data), encoding="utf-8")
        env(USER_MAP_PATH=str(path))
        return str(path)
    return write


@pytest.fixture
def registry_file(tmp_path, env):
    """registry_file({...}) writes config/repos.yml and sets REPOS_PATH."""
    def write(data: Any) -> str:
        path = tmp_path / "repos.yml"
        path.write_text(yaml.safe_dump(data), encoding="utf-8")
        env(REPOS_PATH=str(path))
        return str(path)
    return write


@pytest.fixture
def clock(monkeypatch):
    """Fixes routines._now at NOW, or at clock(other_datetime)."""
    def set_now(now: datetime = NOW) -> datetime:
        monkeypatch.setattr(routines, "_now", lambda: now)
        return now
    set_now()
    return set_now


@pytest.fixture
def run_main():
    """Runs src/main.py main() and returns the exit code (0 when it returns)."""
    def run() -> int:
        try:
            main_module.main()
        except SystemExit as exc:
            code = exc.code
            return code if isinstance(code, int) else (0 if code is None else 1)
        return 0
    return run


# --- payload factories (BR-015: neutral data only) -----------------------------

def iso(moment: datetime | None) -> str | None:
    return moment.isoformat().replace("+00:00", "Z") if moment else None


def user(login: str = "jane", kind: str = "User") -> dict:
    return {"login": login, "type": kind}


def pr(number: int = 1, title: str = "Add login page", author: str = "jane",
       author_type: str = "User", draft: bool = False, merged: bool = False,
       head: str = "feature/login", base: str = "main", repo: str = "org/repo",
       created_at: datetime | None = None, updated_at: datetime | None = None,
       merged_at: datetime | None = None) -> dict:
    """A pull request as the REST API and the webhooks send it."""
    return {
        "number": number,
        "title": title,
        "html_url": f"https://github.com/{repo}/pull/{number}",
        "draft": draft,
        "merged": merged,
        "user": user(author, author_type),
        "head": {"ref": head},
        "base": {"ref": base, "repo": {"full_name": repo}},
        "created_at": iso(created_at),
        "updated_at": iso(updated_at),
        "merged_at": iso(merged_at),
    }
