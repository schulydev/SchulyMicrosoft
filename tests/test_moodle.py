"""Moodle app sign-in over the stored Microsoft session: the site's redirects are faked with an httpx mock, Entrance with a stub."""

import base64
import hashlib
from urllib.parse import parse_qs, urlsplit

import entrance
import httpx
import pytest
from fastapi.testclient import TestClient

import src.infrastructure.moodle.moodle_sign_in_client as client_module
from src.api.app import app

KEY = "test-service-key"
HEADERS = {"X-Schuly-Service-Key": KEY, "X-Schuly-User-Id": "schuly-user-1"}
SITE = "https://lms.example.ch"
COOKIES = [
    {"domain": "login.microsoftonline.com", "name": "ESTSAUTHPERSISTENT", "path": "/", "value": "seed"},
    {"domain": "login.microsoftonline.com", "name": "esctx-abc", "path": "/", "value": "transient"},
]
AUTHORIZE = "https://login.microsoftonline.com/tenant/oauth2/v2.0/authorize?client_id=x"


def app_url(site: str, passport: str, token="ws-token", private="private-token") -> str:
    signature = hashlib.md5((site + passport).encode()).hexdigest()
    return "moodlemobile://token=" + base64.b64encode(f"{signature}:::{token}:::{private}".encode()).decode()


class FakeSite:
    """launch.php -> oauth2 login -> Microsoft; oauth2callback -> launch.php -> moodlemobile://."""

    def __init__(self, sso=True, signature_site=SITE, escape_to=None):
        self.sso, self.signature_site, self.escape_to = sso, signature_site, escape_to
        self.passport = None
        self.paths = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        url = request.url
        self.paths.append(url.path)
        if url.path == "/admin/tool/mobile/launch.php" and "passport" in url.params:
            self.passport = url.params["passport"]
            return httpx.Response(303, headers={"location": "/auth/oauth2/login.php?id=1" if self.sso else "/login/index.php"})
        if url.path == "/auth/oauth2/login.php":
            return httpx.Response(303, headers={"location": AUTHORIZE})
        if url.path == "/login/index.php":
            return httpx.Response(200, text="login form")
        if url.path == "/admin/oauth2callback.php":
            return httpx.Response(303, headers={"location": self.escape_to or "/admin/tool/mobile/launch.php?confirmed=1"})
        if url.path == "/admin/tool/mobile/launch.php":
            return httpx.Response(303, headers={"location": app_url(self.signature_site, self.passport)})
        return httpx.Response(404)


@pytest.fixture
def site(monkeypatch):
    fake = FakeSite()
    real_client = httpx.Client
    monkeypatch.setenv("SCHULY_SERVICE_KEY", KEY)
    monkeypatch.setattr(client_module.httpx, "Client", lambda **kw: real_client(transport=httpx.MockTransport(lambda r: fake(r)), **kw))
    monkeypatch.setattr(client_module.socket, "getaddrinfo", lambda host, port, type=0: [(2, 1, 6, "", ("203.0.113.10" if host != "lms.example.ch" else "8.8.8.8", port))])
    return fake


@pytest.fixture
def microsoft(monkeypatch):
    seen = {}

    def login(authorize_url, ms_redirect=False, cookies=None, **kw):
        seen.update(url=authorize_url, ms_redirect=ms_redirect, cookies=cookies)
        if seen.get("expired"):
            raise entrance.LoginFailed("No saved session and nothing to sign in with.")
        return {"redirect_url": f"{SITE}/admin/oauth2callback.php?code=c&state=s", "session_cookies": [{"domain": "login.microsoftonline.com", "name": "ESTSAUTHPERSISTENT", "path": "/", "value": "rotated"}, {"domain": "lms.example.ch", "name": "MoodleSession", "path": "/", "value": "x"}]}

    monkeypatch.setattr(client_module.entrance, "login", login)
    return seen


def post(body, headers=HEADERS):
    return TestClient(app, headers=headers).post("/api/moodle/token", json=body)


def test_returns_the_app_token_and_the_rotated_session(site, microsoft):
    r = post({"site": SITE + "/", "session_cookies": COOKIES})

    assert r.status_code == 200
    body = r.json()
    assert body["token"] == "ws-token"
    assert body["private_token"] == "private-token"
    assert body["session_cookies"] == [{"domain": "login.microsoftonline.com", "name": "ESTSAUTHPERSISTENT", "path": "/", "value": "rotated"}]
    assert microsoft["url"] == AUTHORIZE and microsoft["ms_redirect"] is True
    assert [c["name"] for c in microsoft["cookies"]] == ["ESTSAUTHPERSISTENT"]
    assert parse_qs(urlsplit(AUTHORIZE).query)


def test_an_expired_session_is_401(site, microsoft):
    microsoft["expired"] = True
    r = post({"site": SITE, "session_cookies": COOKIES})
    assert r.status_code == 401
    assert "Reconnect" in r.json()["detail"]


def test_a_site_without_microsoft_sign_in_is_422(site, microsoft):
    site.sso = False
    r = post({"site": SITE, "session_cookies": COOKIES})
    assert r.status_code == 422
    assert "url" not in microsoft


def test_a_token_signed_for_another_site_is_refused(site, microsoft):
    site.signature_site = "https://other.example.ch"
    assert post({"site": SITE, "session_cookies": COOKIES}).status_code == 502


def test_a_redirect_off_the_site_is_not_followed(site, microsoft):
    site.escape_to = "https://evil.example.net/steal"
    assert post({"site": SITE, "session_cookies": COOKIES}).status_code == 502
    assert "/steal" not in site.paths


@pytest.mark.parametrize("bad", ["http://lms.example.ch", "https://10.0.0.5", "https://user:pw@lms.example.ch", "https://lms.example.ch:8443", "https://lms.example.ch/?x=1", "https://localhost"])
def test_invalid_sites_are_refused(site, microsoft, bad):
    assert post({"site": bad, "session_cookies": COOKIES}).status_code == 400


def test_a_host_resolving_to_a_private_address_is_refused(site, microsoft, monkeypatch):
    monkeypatch.setattr(client_module.socket, "getaddrinfo", lambda host, port, type=0: [(2, 1, 6, "", ("10.0.0.5", port))])
    assert post({"site": SITE, "session_cookies": COOKIES}).status_code == 422
    assert "url" not in microsoft


def test_needs_the_service_key(site, microsoft):
    assert post({"site": SITE, "session_cookies": COOKIES}, headers={"X-Schuly-User-Id": "u"}).status_code == 401


def test_a_rejected_body_does_not_echo_the_cookies(site, microsoft):
    r = post({"site": 5, "session_cookies": COOKIES})
    assert r.status_code == 422
    assert "seed" not in r.text
