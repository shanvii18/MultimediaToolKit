import os
from typing import Any

from fastapi import APIRouter, Depends, File, Form, Header, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse, RedirectResponse, Response
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from app.api.deps import get_current_user, is_owner, owned_by, resolve_user
from app.core.clock import utcnow
from app.core.config import settings
from app.core.database import get_db
from app.core.media_types import mime_type_for
from app.core.security import verify_download_signature
from app.engines.registry import get_spec, list_conversions, validate_job_request
from app.models.entities import Asset, Job, JobOutput, Project, User
from app.schemas.schemas import AssetResponse, JobCreate, JobResponse, ProjectCreate, ProjectResponse
from app.services import guests, result_cache
from app.services.job_queue import notify_new_job
from app.services.storage_service import storage_service

router = APIRouter(prefix="/api/v1", tags=["MultimediaToolKit API v1"])

# Headers that stop a downloaded file from ever being interpreted as active content
# on the API origin, regardless of what was uploaded.
SAFE_DOWNLOAD_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "Content-Security-Policy": "default-src 'none'; sandbox",
    "Cross-Origin-Resource-Policy": "cross-origin",
    "Cache-Control": "private, max-age=0, no-store",
}


def _get_owned_project(db: Session, project_id: str, user: User) -> Project:
    project = db.query(Project).filter(Project.id == project_id).first()
    if not project or not is_owner(project.owner_id, user):
        raise HTTPException(status_code=404, detail="Project not found")
    return project


def _get_owned_asset(db: Session, asset_id: str, user: User) -> Asset:
    asset = db.query(Asset).filter(Asset.id == asset_id).first()
    if not asset or not is_owner(asset.owner_id, user):
        raise HTTPException(status_code=404, detail="Asset not found")
    return asset


# ---------------- Current user ----------------
@router.get("/me")
def me(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict[str, Any]:
    """Who am I? Used by the frontend to validate the session and show the signed-in user.

    Guests (role "guest") also get ``guest``: conversions used and the limit."""
    out: dict[str, Any] = {
        "id": user.id,
        "email": "" if guests.is_guest(user) else user.email,
        "role": user.role,
        "auth_mode": settings.effective_auth_mode,
    }
    if guests.is_guest(user):
        out["guest"] = guests.usage(db, user)
    return out


# ---------------- Projects ----------------
@router.post("/projects", response_model=ProjectResponse)
def create_project(
    payload: ProjectCreate, db: Session = Depends(get_db), user: User = Depends(get_current_user)
) -> Project:
    if guests.is_guest(user):
        raise guests.GuestPolicyError("guest_account_needed", "Sign up free to create projects.")
    project = Project(title=payload.title.strip(), description=payload.description, owner_id=user.id)
    db.add(project)
    db.commit()
    db.refresh(project)
    return project


@router.get("/projects", response_model=list[ProjectResponse])
def list_projects(db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> list[Project]:
    return db.query(Project).filter(owned_by(Project.owner_id, user)).order_by(Project.created_at.desc()).all()


@router.get("/projects/{project_id}", response_model=ProjectResponse)
def get_project(project_id: str, db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> Project:
    return _get_owned_project(db, project_id, user)


@router.get("/projects/{project_id}/assets", response_model=list[AssetResponse])
def get_project_assets(
    project_id: str, db: Session = Depends(get_db), user: User = Depends(get_current_user)
) -> list[Asset]:
    _get_owned_project(db, project_id, user)
    return (
        db.query(Asset)
        .filter(Asset.project_id == project_id, owned_by(Asset.owner_id, user))
        .order_by(Asset.created_at.desc())
        .all()
    )


# ---------------- Media / Assets ----------------
@router.post("/media", response_model=AssetResponse)
def upload_media(
    file: UploadFile = File(...),
    project_id: str | None = Form(None),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> Asset:
    """Upload one file (allow-listed extension, size-capped) and register it as the caller's asset."""
    if not file or not file.filename:
        raise HTTPException(status_code=400, detail="No file uploaded or filename is empty.")
    guests.check_upload(user, file.filename, file.size)

    if project_id:
        proj = db.query(Project).filter(Project.id == project_id).first()
        if not proj or not is_owner(proj.owner_id, user):
            raise HTTPException(status_code=404, detail=f"Project '{project_id}' not found.")

    try:
        storage_key, size, checksum = storage_service.save_upload(file)
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve)) from ve

    if guests.is_guest(user) and size > settings.GUEST_MAX_UPLOAD_BYTES:
        storage_service.delete(storage_key)  # no Content-Length was sent: the size is only known now
        guests.check_upload(user, file.filename, size)
    safe_filename = os.path.basename(file.filename)
    asset = Asset(
        project_id=project_id,
        owner_id=user.id,
        filename=safe_filename,
        storage_key=storage_key,
        # Never trust the client-supplied Content-Type; derive it from the allow-listed extension.
        media_type=mime_type_for(storage_key),
        size=size,
        checksum=checksum,
        metadata_json={"original_name": safe_filename},
    )
    db.add(asset)
    db.commit()
    db.refresh(asset)
    return asset


@router.get("/assets", response_model=list[AssetResponse])
def list_assets(db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> list[Asset]:
    return db.query(Asset).filter(owned_by(Asset.owner_id, user)).order_by(Asset.created_at.desc()).all()


@router.get("/assets/{asset_id}", response_model=AssetResponse)
def get_asset(asset_id: str, db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> Asset:
    return _get_owned_asset(db, asset_id, user)


@router.delete("/assets/{asset_id}", status_code=204)
def delete_asset(asset_id: str, db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> Response:
    """Delete one of the caller's files (database row, job-output links and stored object)."""
    asset = _get_owned_asset(db, asset_id, user)
    storage_key = asset.storage_key
    db.delete(asset)
    db.commit()
    try:
        storage_service.delete(storage_key)
    except Exception:  # noqa: S110 - the row is gone; a leftover object is harmless and not addressable
        pass
    return Response(status_code=204)


@router.get("/assets/{asset_id}/thumbnail")
def asset_thumbnail(
    asset_id: str, db: Session = Depends(get_db), user: User = Depends(get_current_user)
) -> dict[str, str]:
    """Short-lived URL of the asset's thumbnail (made asynchronously by the S3 -> SQS -> Lambda pipeline).

    404 while it does not exist yet, for non-images, and when storage is not S3. Returned as JSON (not a redirect)
    so a page can fetch it with its Bearer token and then use the URL in an ``<img>``.
    """
    asset = _get_owned_asset(db, asset_id, user)
    backend = storage_service.backend
    finder = getattr(backend, "thumbnail_url", None)
    url = finder(asset.storage_key, settings.S3_PRESIGN_TTL_SECONDS) if finder else None
    if not url:
        raise HTTPException(status_code=404, detail="No thumbnail for this asset (yet).")
    return {"url": url}


@router.get("/assets/{asset_id}/download")
def download_asset(
    asset_id: str,
    expires: int | None = Query(None),
    signature: str | None = Query(None),
    db: Session = Depends(get_db),
    authorization: str | None = Header(None),
    x_access_key: str | None = Header(None),
) -> Response:
    """
    Download an asset. Authorised by either:
      - a valid short-lived signed URL (``expires`` + ``signature``, as returned in ``download_url``), or
      - the owner's session token (``Authorization: Bearer <token>``), or the local dev user in development.
    """
    if signature is not None or expires is not None:
        if not verify_download_signature(asset_id, expires, signature):
            raise HTTPException(status_code=403, detail="Download link is invalid or has expired.")
        asset = db.query(Asset).filter(Asset.id == asset_id).first()
        if not asset:
            raise HTTPException(status_code=404, detail="Asset not found")
    else:
        user = resolve_user(db, authorization, x_access_key)
        if user is None:
            raise HTTPException(status_code=401, detail="Please sign in to download this file.")
        asset = _get_owned_asset(db, asset_id, user)

    gone = HTTPException(
        status_code=410,
        detail="This file is no longer available (temporary storage was reset). Please re-upload or re-run the job.",
    )
    # Server-derived type: ignores any (possibly attacker-supplied) value stored in the DB.
    content_type = mime_type_for(asset.storage_key)
    backend = storage_service.backend

    try:
        file_path = backend.local_path(asset.storage_key)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Invalid storage path") from exc

    if file_path is not None:
        if not os.path.exists(file_path):
            raise gone
        return FileResponse(
            path=file_path,
            filename=asset.filename,
            media_type=content_type,
            content_disposition_type="attachment",
            headers=SAFE_DOWNLOAD_HEADERS,
        )

    # Remote object storage: authorise here, then redirect to a short-lived presigned URL
    # (the bucket enforces the same content type + attachment disposition).
    if not backend.exists(asset.storage_key):
        raise gone
    url = backend.presigned_url(asset.storage_key, asset.filename, content_type, settings.S3_PRESIGN_TTL_SECONDS)
    if url is None:  # a backend that can neither serve a local path nor presign cannot serve the file
        raise gone
    return RedirectResponse(url=url, status_code=307, headers={"Cache-Control": "no-store"})


# ---------------- Conversions catalogue ----------------
@router.get("/conversions")
def conversions() -> list[dict[str, Any]]:
    """Public catalogue of the 20 conversions with live engine availability on this server."""
    return list_conversions()


# ---------------- Jobs ----------------
@router.post("/jobs", response_model=JobResponse)
def create_job(
    payload: JobCreate,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    idempotency_key: str | None = Header(None, alias="Idempotency-Key"),
    cache_control: str | None = Header(None, alias="Cache-Control"),
) -> Job:
    """Validate a conversion request and queue it durably. A worker picks it up; nothing runs in this request.

    With the result cache on, an identical earlier request (same user, conversion, options and input file
    contents) is answered at once with an already-succeeded job (`cached_from` set). Send
    `Cache-Control: no-cache` to force a fresh conversion.
    """
    key = (idempotency_key or "").strip()[:64] or None
    if key:
        # A retried submission (e.g. the first response was lost on a flaky network) returns the
        # job created by the first attempt instead of starting a duplicate conversion.
        existing = (
            db.query(Job)
            .options(joinedload(Job.outputs).joinedload(JobOutput.asset))
            .filter(Job.user_id == user.id, Job.idempotency_key == key)
            .first()
        )
        if existing:
            return existing
    if not payload.tool or not payload.tool.strip():
        raise HTTPException(status_code=400, detail="Tool parameter cannot be empty.")

    if payload.project_id:
        proj = db.query(Project).filter(Project.id == payload.project_id).first()
        if not proj or not is_owner(proj.owner_id, user):
            raise HTTPException(status_code=404, detail=f"Project '{payload.project_id}' not found.")

    # Every referenced input asset must belong to the caller
    inputs = []
    for input_id in payload.input_asset_ids:
        input_asset = db.query(Asset).filter(Asset.id == input_id).first()
        if not input_asset or not is_owner(input_asset.owner_id, user):
            raise HTTPException(status_code=404, detail=f"Input asset '{input_id}' not found.")
        inputs.append(input_asset)

    spec = get_spec(payload.tool)
    if spec is None:
        raise HTTPException(status_code=400, detail=f"Unknown conversion '{payload.tool}'.")
    if spec.category == "study":  # lectures have their own checks and limits (D61)
        raise HTTPException(status_code=400, detail="Start lecture notes from /api/v1/study/lectures.")
    guest_ip_hash = None
    if guests.is_guest(user):
        from app.api.v1.auth import client_ip

        guest_ip_hash = guests.check_job(
            db, user, spec, (payload.params_json or {}).get("mode"), inputs, client_ip(request)
        )
    try:
        cleaned_params = validate_job_request(spec, payload.params_json or {}, inputs)
    except NotImplementedError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except LookupError as e:
        raise HTTPException(status_code=503, detail=str(e)) from e

    job = Job(
        project_id=payload.project_id,
        user_id=user.id,
        tool=payload.tool.strip(),
        input_asset_ids=payload.input_asset_ids,
        params_json=cleaned_params,
        status="queued",
        progress=0,
        idempotency_key=key,
        client_ip_hash=guest_ip_hash,
    )
    if settings.result_cache_enabled:
        job.cache_key = result_cache.cache_key(user.id, job.tool, cleaned_params, [a.checksum for a in inputs])
        if job.cache_key and "no-cache" in (cache_control or "").lower():
            result_cache.record("bypass")
        elif job.cache_key:
            _apply_cached_result(db, job, user)
    db.add(job)
    try:
        db.commit()
    except IntegrityError:
        # Two retries raced: the other one won, return its job.
        db.rollback()
        return db.query(Job).filter(Job.user_id == user.id, Job.idempotency_key == key).one()
    db.refresh(job)

    # The job is now durably queued in the database; a worker (embedded or standalone)
    # claims it. Nothing runs inside this request, so restarts cannot lose it.
    if job.status == "queued":
        notify_new_job(job.id)
    return job


def _apply_cached_result(db: Session, job: Job, user: User) -> None:
    """Turn ``job`` into an already-succeeded copy of a cached result, if a usable one exists."""
    assert job.cache_key
    source_id = result_cache.find(db, job.cache_key, user.id)
    if source_id is None:
        result_cache.record("miss")
        return
    source = (
        db.query(Job).options(joinedload(Job.outputs).joinedload(JobOutput.asset)).filter(Job.id == source_id).first()
    )
    usable = (
        source is not None
        and source.status == "succeeded"
        and source.user_id == user.id
        and bool(source.outputs)
        and all(storage_service.exists(o.asset.storage_key) for o in source.outputs)
    )
    if not usable or source is None:
        # The earlier job or one of its files was deleted: drop the entry and convert normally.
        result_cache.forget(job.cache_key)
        result_cache.record("stale")
        return
    now = utcnow()
    job.status = "succeeded"
    job.progress = 100
    job.progress_message = "Completed (cached result)"
    job.started_at = job.completed_at = now
    job.cached_from = source.id
    job.outputs = [JobOutput(asset_id=o.asset_id, output_type=o.output_type) for o in source.outputs]
    result_cache.record("hit")


@router.get("/jobs", response_model=list[JobResponse])
def list_jobs(db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> list[Job]:
    return (
        db.query(Job)
        .options(joinedload(Job.outputs).joinedload(JobOutput.asset))
        .filter(owned_by(Job.user_id, user), Job.tool != "lecture_to_notes")  # lectures live in /study
        .order_by(Job.created_at.desc())
        .all()
    )


@router.get("/jobs/{job_id}", response_model=JobResponse)
def get_job(job_id: str, db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> Job:
    job = db.query(Job).options(joinedload(Job.outputs).joinedload(JobOutput.asset)).filter(Job.id == job_id).first()
    if not job or not is_owner(job.user_id, user):
        raise HTTPException(status_code=404, detail="Job not found")
    if job.status == "queued":
        # Shown as "N conversions ahead of yours" so a busy single worker never looks like a hang.
        job.jobs_ahead = (  # type: ignore[attr-defined]  # response-only attribute, not a column
            db.query(Job)
            .filter((Job.status == "running") | ((Job.status == "queued") & (Job.created_at < job.created_at)))
            .count()
        )
    return job
