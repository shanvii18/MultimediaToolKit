"""Anonymous visit counting (D59): one random id per browser, no personal data."""

from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.deps import resolve_user
from app.api.v1.auth import _throttle, client_ip
from app.core.database import get_db
from app.services import guests

router = APIRouter(prefix="/api/v1", tags=["MultimediaToolKit API v1"])


class Visit(BaseModel):
    visitor_id: str = Field(..., max_length=64)


@router.post("/visits", status_code=204)
def record_visit(
    body: Visit,
    request: Request,
    authorization: str | None = Header(None),
    user_agent: str | None = Header(None),
    db: Session = Depends(get_db),
) -> Response:
    """Count a visit of this browser (sent once per browser session). Bots are not counted."""
    _throttle(f"visit:{client_ip(request)}", 120, 3600)
    try:
        user = resolve_user(db, authorization, None) if authorization else None
    except HTTPException:
        user = None  # an expired token must not lose the visit
    guests.record_visit(db, body.visitor_id, client_ip(request), user_agent, user)
    return Response(status_code=204)
