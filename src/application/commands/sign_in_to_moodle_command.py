from dataclasses import dataclass, field

from mediatorx import ICommand, ICommandHandler

from src.application.abstractions.i_moodle_sign_in import IMoodleSignIn
from src.application.dtos.moodle_token_response import MoodleTokenResponse
from src.domain.validation.moodle_site import MoodleSite


@dataclass
class SignInToMoodleCommand(ICommand[MoodleTokenResponse]):
    site: str
    session_cookies: list[dict[str, str]] = field(repr=False)


class SignInToMoodleHandler(ICommandHandler[SignInToMoodleCommand, MoodleTokenResponse]):
    def __init__(self, moodle: IMoodleSignIn):
        self._moodle = moodle

    async def handle(self, command: SignInToMoodleCommand) -> MoodleTokenResponse:
        result = await self._moodle.sign_in(MoodleSite.normalize(command.site), command.session_cookies)
        return MoodleTokenResponse(token=result.token, private_token=result.private_token, session_cookies=result.session_cookies)
