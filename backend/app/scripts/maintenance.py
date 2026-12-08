"""Expire old trash and upload sessions, then retry pending storage deletions."""

import asyncio
import logging
from datetime import UTC, datetime, timedelta

from fastapi import HTTPException
from sqlalchemy import delete, select
from sqlalchemy.orm import Session, aliased

from app.core.config import settings
from app.core.database import SessionLocal
from app.models.file import File
from app.models.folder import Folder
from app.models.upload import StorageCleanup, UploadPart, UploadSession
from app.services.file_service import FileService
from app.services.storage_cleanup import enqueue_deletion, purge_object

logger = logging.getLogger(__name__)
BATCH_SIZE = 100


async def sweep(db: Session) -> None:
    now = datetime.now(UTC)
    cutoff = now - timedelta(days=settings.TRASH_RETENTION_DAYS)
    files = db.execute(select(File.id, File.owner_id).where(
        File.is_trashed.is_(True), File.trashed_at <= cutoff,
    ).order_by(File.trashed_at).limit(BATCH_SIZE)).all()
    for file_id, owner_id in files:
        try:
            await FileService.permanent_delete_file(db, file_id, owner_id, expired_before=cutoff)
        except HTTPException as exc:
            db.rollback()
            if exc.status_code != 404:
                raise

    # Only empty leaves can expire. A newer or restored child keeps its own retention period.
    child = aliased(Folder)
    empty_expired = (
        Folder.is_trashed.is_(True), Folder.trashed_at <= cutoff,
        ~select(child.id).where(child.parent_id == Folder.id).exists(),
        ~select(File.id).where(File.folder_id == Folder.id).exists(),
    )
    leaf_ids = list(db.scalars(select(Folder.id).where(*empty_expired).limit(BATCH_SIZE)))
    if leaf_ids:
        db.execute(delete(Folder).where(Folder.id.in_(leaf_ids), *empty_expired),
                   execution_options={"synchronize_session": False})
    # The URL may outlive successful completion. Sweep its key again after PUTs have expired.
    sessions = db.scalars(select(UploadSession).where(UploadSession.expires_at < now - timedelta(hours=1))
                          .order_by(UploadSession.expires_at).limit(BATCH_SIZE).with_for_update(skip_locked=True)).all()
    for session in sessions:
        keys = list(db.scalars(select(UploadPart.storage_key).where(UploadPart.upload_id == session.id)))
        if session.manifest_checksum is None:
            keys.append(session.storage_key)
        enqueue_deletion(db, keys)
        db.delete(session)
    db.commit()

    keys = list(db.scalars(select(StorageCleanup.storage_key).where(StorageCleanup.due_at <= now)
                           .order_by(StorageCleanup.due_at).limit(BATCH_SIZE)))
    for key in keys:
        await purge_object(db, key)


def run_once():
    with SessionLocal() as db:
        asyncio.run(sweep(db))


async def run_periodically():
    while True:
        await asyncio.sleep(settings.MAINTENANCE_INTERVAL_SECONDS)
        try:
            await asyncio.to_thread(run_once)
        except Exception:
            logger.exception("Storage maintenance failed and will retry")


if __name__ == "__main__":
    run_once()
