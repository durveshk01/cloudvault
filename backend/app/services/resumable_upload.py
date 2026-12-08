"""Owner-bound resumable uploads, with durable offsets and verified immutable parts."""

import asyncio
import hashlib
import tempfile
import uuid
from datetime import UTC, datetime, timedelta

from fastapi import HTTPException, Request, UploadFile
from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session
from starlette.datastructures import Headers

from app.core.config import settings
from app.models.file import File
from app.models.upload import UploadPart, UploadSession
from app.models.user import User
from app.schemas.file import ResumableUploadRequest, ResumableUploadState
from app.services.file_service import (
    FileService,
    cleanup_failed_upload,
    validate_folder,
)
from app.services.storage_cleanup import enqueue_deletion, publish_object, stage_object
from app.storage import get_storage_provider
from app.utils.file_utils import (
    determine_mime_type,
    generate_storage_key,
    sanitize_filename,
)

CHUNK_BYTES = 4 * 1024 * 1024


def completed_id(owner: uuid.UUID, session_id: uuid.UUID):
    return uuid.uuid5(owner, f"upload:{session_id}")


def begin(db: Session, user: User, receipt: uuid.UUID, req: ResumableUploadRequest):
    owner = user.id
    db.scalar(select(User.id).where(User.id == owner).with_for_update())
    sid = uuid.uuid5(owner, f"resumable:{receipt}")
    name = sanitize_filename(req.filename)
    existing = db.get(UploadSession, sid)
    if existing:
        if existing.completed:
            file = db.get(File, completed_id(owner, sid))
            if file is None or file.is_trashed:
                raise HTTPException(410, "The completed file was removed. Start a new upload.")
        if (existing.manifest_checksum, existing.filename, existing.folder_id, existing.size_bytes) != (
            req.manifest_checksum, name, req.folder_id, req.size_bytes,
        ):
            raise HTTPException(409, "This transfer belongs to a different selection.")
        if not existing.completed and not db.scalar(select(UploadSession.id).where(
            UploadSession.id == sid, UploadSession.expires_at > datetime.now(UTC),
        )):
            raise HTTPException(410, "The saved transfer expired. Retry to start again.")
    else:
        validate_folder(db, req.folder_id, owner)
        if req.size_bytes > settings.max_file_size_bytes:
            raise HTTPException(413, "File exceeds the configured upload limit.")
        count, reserved = db.execute(select(func.count(), func.coalesce(func.sum(UploadSession.size_bytes), 0)).where(
            UploadSession.owner_id == owner, UploadSession.completed.is_(False), UploadSession.expires_at > datetime.now(UTC),
        )).one()
        if count >= 20 or user.storage_used_bytes + reserved + req.size_bytes > user.storage_quota_bytes:
            raise HTTPException(409, "Pending transfers exceed the available storage or transfer limit.")
        existing = UploadSession(id=sid, owner_id=owner, folder_id=req.folder_id, filename=name,
                                 storage_key=f"users/{owner}/temp/{sid.hex}", size_bytes=req.size_bytes,
                                 mime_type=determine_mime_type(name, req.mime_type), manifest_checksum=req.manifest_checksum,
                                 expires_at=datetime.now(UTC) + timedelta(days=1))
        db.add(existing)
        db.commit()
    return ResumableUploadState(received_bytes=existing.received_bytes, chunk_bytes=CHUNK_BYTES,
                                file_id=completed_id(owner, sid) if existing.completed else None)


def get_session(db: Session, owner: uuid.UUID, receipt: uuid.UUID):
    sid = uuid.uuid5(owner, f"resumable:{receipt}")
    session = db.scalar(select(UploadSession).where(
        UploadSession.id == sid, UploadSession.owner_id == owner, UploadSession.manifest_checksum.is_not(None),
        UploadSession.expires_at > datetime.now(UTC),
    ))
    if session is None:
        raise HTTPException(410, "Transfer expired or unavailable. Start a new upload.")
    return session


async def append(db: Session, user: User, receipt: uuid.UUID, offset: int, checksum: str, request: Request):
    owner = user.id
    session = get_session(db, owner, receipt)
    if session.completed or session.received_bytes != offset or offset >= session.size_bytes:
        raise HTTPException(409, "Upload offset changed. Resume to read the latest offset.")
    sid = session.id
    expected = min(CHUNK_BYTES, session.size_bytes - offset)
    data = bytearray()
    async for block in request.stream():
        if len(data) + len(block) > expected:
            raise HTTPException(413, "Part exceeds its expected size.")
        data.extend(block)
    if len(data) != expected or hashlib.sha256(data).hexdigest() != checksum:
        raise HTTPException(422, "Part size or checksum mismatch.")
    key = generate_storage_key(owner, session.filename)
    stage_object(db, key)
    try:
        await get_storage_provider().save_file(key, bytes(data))
        result = db.execute(update(UploadSession).where(
            UploadSession.id == sid, UploadSession.received_bytes == offset, UploadSession.completed.is_(False),
            UploadSession.expires_at > datetime.now(UTC),
        ).values(received_bytes=offset + expected, expires_at=datetime.now(UTC) + timedelta(days=1)))
        if result.rowcount != 1:
            raise HTTPException(409, "The transfer changed. Resume with its current offset.")
        publish_object(db, key)
        db.add(UploadPart(upload_id=sid, offset=offset, storage_key=key, checksum=checksum, size_bytes=expected))
        db.commit()
    except Exception:
        await cleanup_failed_upload(db, key)
        raise
    return ResumableUploadState(received_bytes=offset + expected, chunk_bytes=CHUNK_BYTES)


async def finish(db: Session, user: User, receipt: uuid.UUID):
    owner = user.id
    session = get_session(db, owner, receipt)
    sid = session.id
    if session.completed:
        existing = db.get(File, completed_id(owner, sid))
        if existing is None or existing.is_trashed:
            raise HTTPException(409, "The completed file was removed.")
        return existing
    if session.received_bytes != session.size_bytes:
        raise HTTPException(409, "There are missing parts. Resume the upload.")
    parts = db.execute(select(UploadPart.storage_key, UploadPart.checksum, UploadPart.size_bytes)
                       .where(UploadPart.upload_id == sid).order_by(UploadPart.offset)).all()
    manifest = hashlib.sha256(b"".join(bytes.fromhex(part.checksum) for part in parts)).hexdigest()
    if manifest != session.manifest_checksum:
        raise HTTPException(422, "The uploaded parts do not match the selected file.")
    filename, mime, folder = session.filename, session.mime_type, session.folder_id
    db.commit()
    storage = get_storage_provider()
    with tempfile.TemporaryFile() as spool:
        def assemble():
            for key, checksum, expected in parts:
                size = 0
                digest = hashlib.sha256()
                for chunk in storage.get_file_stream(key):
                    size += len(chunk)
                    if size > expected:
                        raise HTTPException(409, "Stored part size changed.")
                    digest.update(chunk)
                    spool.write(chunk)
                if size != expected or digest.hexdigest() != checksum:
                    raise HTTPException(409, "Stored part integrity verification failed.")
            spool.seek(0)

        try:
            await asyncio.to_thread(assemble)
        except FileNotFoundError as exc:
            raise HTTPException(409, "A stored part is unavailable. Check transfer status and retry.") from exc

        def claim():
            updated = db.execute(update(UploadSession).where(
                UploadSession.id == sid, UploadSession.completed.is_(False), UploadSession.expires_at > datetime.now(UTC),
            ).values(completed=True))
            if updated.rowcount != 1:
                raise HTTPException(409, "The transfer changed during completion.")
            enqueue_deletion(db, [part.storage_key for part in parts])
            db.execute(delete(UploadPart).where(UploadPart.upload_id == sid))

        upload = UploadFile(file=spool, filename=filename, headers=Headers({"content-type": mime}))
        return await FileService.upload_file(db, user, upload, folder, request_id=sid, before_commit=claim)
