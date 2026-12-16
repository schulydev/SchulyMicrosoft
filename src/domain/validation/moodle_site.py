import ipaddress
from urllib.parse import urlsplit

from src.domain.errors.service_error import ServiceError


class MoodleSite:
    """The one validator for a Moodle site address: https, a host name (no IP literal, no credentials, port 443 only), an optional path."""

    MAX_LENGTH = 200

    @classmethod
    def normalize(cls, value: str) -> str:
        """The site as `https://host[/path]` without a trailing slash, the form Moodle signs its app tokens with."""
        if not isinstance(value, str) or len(value) > cls.MAX_LENGTH:
            raise ServiceError(400, "Invalid Moodle site.")
        try:
            parts = urlsplit(value.strip())
            port = parts.port
        except ValueError:
            raise ServiceError(400, "Invalid Moodle site.") from None
        host = (parts.hostname or "").lower()
        if parts.scheme != "https" or not host or "." not in host or parts.username or parts.password or parts.query or parts.fragment or port not in (None, 443) or cls._is_ip(host):
            raise ServiceError(400, "Invalid Moodle site.")
        path = parts.path.rstrip("/")
        if ".." in path or "\\" in path:
            raise ServiceError(400, "Invalid Moodle site.")
        return f"https://{host}{path}"

    @staticmethod
    def _is_ip(host: str) -> bool:
        try:
            ipaddress.ip_address(host.strip("[]"))
            return True
        except ValueError:
            return False
