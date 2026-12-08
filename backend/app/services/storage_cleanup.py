"""Record object ownership transitions in the same transaction as file metadata."""

import logging
from datetime import UTC, datetime, timedelta

from botocore.exceptions import BotoCoreError, ClientError
from fastapi import HTTPException
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.models.upload import StorageCleanup
from app.storage import get_storage_provider

logger = logging.getLogger(__name__)


def stage_object(db: Session, key: str) -> None:
    # A process that dies during upload leaves a durable, time-bounded lease.
    db.add(StorageCleanup(storage_key=key, due_at=datetime.now(UTC) + timedelta(days=1)))
    db.commit()


def publish_object(db: Session, key: str) -> None:
    result = db.execute(delete(StorageCleanup).where(StorageCleanup.storage_key == key))
    if result.rowcount != 1:
        raise HTTPException(409, "The upload expired. Please retry.")


def enqueue_deletion(db: Session, keys, *, due_at: datetime | None = None) -> None:
    when = due_at or datetime.now(UTC)
    for key in set(keys):
        db.add(StorageCleanup(storage_key=key, due_at=when))


async def purge_object(db: Session, key: str, *, failed_upload: bool = False) -> None:
    query = select(StorageCleanup).where(StorageCleanup.storage_key == key)
    if not failed_upload:
        query = query.where(StorageCleanup.due_at <= datetime.now(UTC))
    entry = db.scalar(query.with_for_update(skip_locked=True))
    if entry is None:
        db.rollback()
        return
    try:
        await get_storage_provider().delete_file(key)
    except (OSError, BotoCoreError, ClientError, RuntimeError):
        # A provider outage leaves the cleanup intent available after restart.
        entry.due_at = datetime.now(UTC) + timedelta(minutes=5)
        logger.warning("Object deletion deferred after storage failure")
    else:
        db.delete(entry)
    db.commit()
