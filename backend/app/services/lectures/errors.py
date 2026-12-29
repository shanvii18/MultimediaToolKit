"""Errors with a stable ``reason`` code, turned into clear messages by the API and the /study page."""


class LectureError(Exception):
    """Something the user can understand and act on (bad link, private video, quota used up...)."""

    def __init__(self, reason: str, message: str, status_code: int = 400) -> None:
        super().__init__(message)
        self.reason = reason
        self.message = message
        self.status_code = status_code


# Messages shown to students. Kept here so the API, the worker and the tests use the same words.
INVALID_LINK = "That doesn't look like a YouTube video link. Paste a link like https://www.youtube.com/watch?v=…"
PRIVATE = "This video is private. Only public YouTube videos can be read; private ones can't."
UNLISTED = "This video is unlisted. Gemini can only read public YouTube videos, so please use a public link."
UNAVAILABLE = "This video isn't available (it may have been removed, or the link is wrong)."
LIVE = "Live streams and premieres can't be read yet. Try again after the stream ends."
NO_SPEECH = "We couldn't find any speech in this lecture, so there is nothing to make notes from."
AI_OFF = "Lecture notes aren't switched on on this server yet (no Gemini API key)."
AI_QUOTA = "Google's free Gemini allowance is used up for now. Your finished parts are saved; try again later."


def too_long(minutes: int, limit_minutes: int) -> str:
    return f"This lecture is {minutes} minutes long. For now lectures can be up to {limit_minutes} minutes."


def user_quota(minutes_left: int) -> str:
    return (
        f"You have {minutes_left} minutes of new lecture left today. Lectures someone already made open free. "
        "Your finished parts are saved, so 'Try again' tomorrow continues where it stopped."
    )


PROJECT_QUOTA = (
    "Today's free lecture allowance for the whole site is used up. It resets at 13:30 IST. "
    "Your finished parts are saved, so 'Try again' later continues where it stopped."
)
