from abc import ABC, abstractmethod
from dataclasses import dataclass, field


@dataclass
class MoodleSignInResult:
    token: str = field(repr=False)
    private_token: str | None = field(repr=False)
    session_cookies: list[dict[str, str]] = field(repr=False)


class IMoodleSignIn(ABC):
    """Signs in to a Moodle site whose login goes through Microsoft, with the stored Microsoft sign-in session."""

    @abstractmethod
    async def sign_in(self, site: str, session_cookies: list[dict[str, str]]) -> MoodleSignInResult: ...
