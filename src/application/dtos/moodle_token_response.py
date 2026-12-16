from pydantic import BaseModel, Field

from src.application.dtos.session_cookie import SessionCookie


class MoodleTokenResponse(BaseModel):
    token: str = Field(..., description="The Moodle mobile web service token (wstoken). A credential: store it encrypted, never log it.")
    private_token: str | None = Field(None, description="Moodle's private token, when the site issues one. A credential.")
    session_cookies: list[SessionCookie] = Field(..., description="The rotated Microsoft sign-in session, to store in place of the one sent.")
