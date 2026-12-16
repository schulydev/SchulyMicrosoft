"""Moodle's app sign-in (`admin/tool/mobile/launch.php`) on a site whose login is Microsoft.

launch.php sends the browser through the site's OAuth 2 login to Microsoft. Entrance signs in there with the
stored Microsoft session (no password, no prompt) and stops at Microsoft's redirect back to the site. The site
then finishes its login and redirects to `moodlemobile://token=...`, which carries the app token. The Moodle
hops stay on the site's own origin; only Entrance talks to Microsoft.
"""

import asyncio
import base64
import binascii
import hashlib
import ipaddress
import logging
import secrets
import socket
from urllib.parse import urlencode, urljoin, urlsplit

import entrance
import httpx

from src.application.abstractions.i_moodle_sign_in import IMoodleSignIn, MoodleSignInResult
from src.domain.errors.service_error import ServiceError
from src.domain.sign_in.session_cookies import SessionCookies
from src.infrastructure.logging_config import LoggerNames

log = logging.getLogger(LoggerNames.SERVICE)


class MoodleSignInClient(IMoodleSignIn):
    APP_SCHEME = "moodlemobile://"
    MAX_HOPS = 10
    TIMEOUT = 20.0
    USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"

    async def sign_in(self, site: str, session_cookies: list[dict[str, str]]) -> MoodleSignInResult:
        return await asyncio.to_thread(self._sign_in, site, session_cookies)

    def _sign_in(self, site: str, session_cookies: list[dict[str, str]]) -> MoodleSignInResult:
        self._require_public_host(urlsplit(site).hostname or "")
        seed = [c for c in SessionCookies.sign_in_only(session_cookies) if not c["name"].startswith("esctx-")]
        if not seed:
            raise ServiceError(401, "No Microsoft session to sign in with. Reconnect the Microsoft account.")
        passport = str(secrets.randbelow(10**12))
        launch = f"{site}/admin/tool/mobile/launch.php?" + urlencode({"service": "moodle_mobile_app", "passport": passport, "urlscheme": "moodlemobile", "oauthsso": "1"})
        with httpx.Client(timeout=self.TIMEOUT, follow_redirects=False, headers={"User-Agent": self.USER_AGENT}) as http:
            microsoft = self._follow(http, site, launch, lambda loc: (urlsplit(loc).hostname or "").lower() in SessionCookies.SIGN_IN_HOSTS, leaves_site=422)
            try:
                result = entrance.login(microsoft, ms_redirect=True, cookies=seed)
            except entrance.LoginFailed:
                raise ServiceError(401, "The Microsoft session has expired. Reconnect the Microsoft account.") from None
            except Exception as e:
                log.warning("Moodle sign-in: the Microsoft step failed (%s)", type(e).__name__)
                raise ServiceError(502, "The Microsoft sign-in for Moodle failed.") from None
            back = str(result.get("redirect_url") or "")
            if not self._same_origin(back, site):
                raise ServiceError(502, "Microsoft did not return to the Moodle site.")
            app_url = self._follow(http, site, back, lambda loc: loc.startswith(self.APP_SCHEME), leaves_site=502)
        token, private_token = self._read_token(app_url, site, passport)
        return MoodleSignInResult(token=token, private_token=private_token, session_cookies=SessionCookies.sign_in_only(result.get("session_cookies")))

    def _follow(self, http: httpx.Client, site: str, url: str, stop, leaves_site: int) -> str:
        """Follows the site's redirects until `stop(location)`; every other hop must stay on the site's origin."""
        for _ in range(self.MAX_HOPS):
            try:
                response = http.get(url)
            except httpx.HTTPError as e:
                log.warning("Moodle sign-in: the site did not answer (%s)", type(e).__name__)
                raise ServiceError(502, "The Moodle site did not answer.") from None
            location = response.headers.get("location")
            if not response.is_redirect or not location:
                break
            if stop(location):
                return location
            url = urljoin(url, location)
            if stop(url):
                return url
            if not self._same_origin(url, site):
                break
        if leaves_site == 422:
            raise ServiceError(422, "This Moodle site does not sign in through Microsoft.")
        raise ServiceError(502, "The Moodle site did not finish the sign-in.")

    def _read_token(self, app_url: str, site: str, passport: str) -> tuple[str, str | None]:
        """`moodlemobile://token=BASE64(md5(site + passport):::token[:::private token])`."""
        try:
            payload = base64.b64decode(app_url.split("token=", 1)[1]).decode()
        except (IndexError, ValueError, binascii.Error):
            raise ServiceError(502, "The Moodle site sent an unreadable app token.") from None
        parts = payload.split(":::")
        if len(parts) < 2 or not parts[1]:
            raise ServiceError(502, "The Moodle site sent an unreadable app token.")
        if not secrets.compare_digest(parts[0], hashlib.md5((site + passport).encode()).hexdigest()):
            raise ServiceError(502, "The Moodle app token is not signed for this sign-in.")
        return parts[1], (parts[2] if len(parts) > 2 and parts[2] else None)

    @staticmethod
    def _same_origin(url: str, site: str) -> bool:
        a, b = urlsplit(url), urlsplit(site)
        return a.scheme == "https" and (a.hostname or "").lower() == b.hostname and a.port in (None, 443)

    @staticmethod
    def _require_public_host(host: str) -> None:
        try:
            infos = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
        except OSError:
            raise ServiceError(422, "The Moodle site could not be found.") from None
        if not infos or not all(ipaddress.ip_address(info[4][0]).is_global for info in infos):
            raise ServiceError(422, "The Moodle site is not a public address.")
