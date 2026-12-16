from fastapi import APIRouter, Depends
from mediatorx import Mediator

from src.api.controller import controller
from src.api.dependencies import get_mediator, get_password_caller
from src.application.commands.sign_in_to_moodle_command import SignInToMoodleCommand
from src.application.dtos.moodle_token_request import MoodleTokenRequest
from src.application.dtos.moodle_token_response import MoodleTokenResponse

router = APIRouter(prefix="/api/moodle")


@controller(router)
class MoodleController:
    mediator: Mediator = Depends(get_mediator)

    @router.post("/token", tags=["Moodle"], response_model=MoodleTokenResponse, response_model_exclude_none=True)
    async def moodle_token(self, body: MoodleTokenRequest, _: str = Depends(get_password_caller)):
        """Sign in to a Moodle site whose login is Microsoft with the stored Microsoft session and return the
        app token plus the rotated session. 401: the session has expired; 422: the site does not sign in through Microsoft."""
        return await self.mediator.send(SignInToMoodleCommand(body.site, [c.model_dump() for c in body.session_cookies]))
