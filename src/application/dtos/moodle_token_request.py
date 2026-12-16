from pydantic import BaseModel, Field

from src.application.dtos.session_cookie import SessionCookie


class MoodleTokenRequest(BaseModel):
    site: str = Field(..., min_length=10, max_length=200, description="The Moodle site, for example https://lms.example.ch.")
    session_cookies: list[SessionCookie] = Field(..., min_length=1, max_length=100, description="The stored Microsoft sign-in session. A credential: never logged.")
