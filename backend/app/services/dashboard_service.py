"""Dashboard analytics and statistics service."""

from datetime import UTC, datetime

from sqlalchemy import case, desc, func, or_, select
from sqlalchemy.orm import Session, joinedload

from app.models.activity import ActivityLog
from app.models.file import File
from app.models.folder import Folder
from app.models.share import FileShare, ShareLink
from app.models.user import User
from app.schemas.activity import ActivityResponse
from app.schemas.dashboard import (
    DashboardStatsResponse,
    FileTypeStat,
    StorageUsageResponse,
)
from app.schemas.file import FileResponse
from app.services.file_service import category_condition
from app.utils.file_utils import CATEGORY_MAP


class DashboardService:
    @staticmethod
    def get_dashboard_stats(db: Session, user: User) -> DashboardStatsResponse:
        # File counts
        total_files = db.scalar(
            select(func.count(File.id)).where(
                File.owner_id == user.id,
                File.is_trashed.is_(False),
            )
        ) or 0

        # Folder counts
        total_folders = db.scalar(
            select(func.count(Folder.id)).where(
                Folder.owner_id == user.id,
                Folder.is_trashed.is_(False),
            )
        ) or 0

        # Starred files count
        starred_files_count = db.scalar(
            select(func.count(File.id)).where(
                File.owner_id == user.id,
                File.is_starred.is_(True),
                File.is_trashed.is_(False),
            )
        ) or 0

        # Trash files count
        trash_files_count = db.scalar(
            select(func.count(File.id)).where(
                File.owner_id == user.id,
                File.is_trashed.is_(True),
            )
        ) or 0

        # Shared files count
        valid_link = select(ShareLink.id).where(
            ShareLink.file_id == File.id, ShareLink.is_revoked.is_(False),
            or_(ShareLink.expires_at.is_(None), ShareLink.expires_at > datetime.now(UTC)),
            or_(ShareLink.max_downloads.is_(None), ShareLink.download_count < ShareLink.max_downloads),
        ).exists()
        shared_files_count = db.scalar(select(func.count(File.id)).where(
            File.owner_id == user.id, File.is_trashed.is_(False),
            or_(select(FileShare.id).where(FileShare.file_id == File.id).exists(), valid_link),
        )) or 0

        category = case(*[(category_condition(name), name) for name in CATEGORY_MAP], else_="other").label("category")
        grouped = select(category, func.count(), func.sum(File.size_bytes)).where(
            File.owner_id == user.id, File.is_trashed.is_(False),
        ).group_by("category")
        file_type_distribution = [
            FileTypeStat(category=name, count=count, size_bytes=size) for name, count, size in db.execute(grouped)
        ]

        # Recent files
        recent_files_query = (
            select(File)
            .options(joinedload(File.file_tags))
            .where(File.owner_id == user.id, File.is_trashed.is_(False))
            .order_by(desc(File.created_at))
            .limit(5)
        )
        recent_files_models = list(db.scalars(recent_files_query).unique().all())
        recent_files = [FileResponse.model_validate(f) for f in recent_files_models]

        # Recent activities
        recent_act_query = (
            select(ActivityLog)
            .where(ActivityLog.user_id == user.id)
            .order_by(desc(ActivityLog.created_at))
            .limit(8)
        )
        recent_act_models = list(db.scalars(recent_act_query).all())
        recent_activities = [ActivityResponse.model_validate(a) for a in recent_act_models]

        return DashboardStatsResponse(
            total_files=total_files,
            total_folders=total_folders,
            storage_used_bytes=user.storage_used_bytes,
            storage_quota_bytes=user.storage_quota_bytes,
            shared_files_count=shared_files_count,
            starred_files_count=starred_files_count,
            trash_files_count=trash_files_count,
            file_type_distribution=file_type_distribution,
            recent_files=recent_files,
            recent_activities=recent_activities,
        )

    @staticmethod
    def get_storage_usage(user: User) -> StorageUsageResponse:
        quota = user.storage_quota_bytes
        used = user.storage_used_bytes
        avail = max(0, quota - used)
        pct = round((used / quota * 100), 2) if quota > 0 else 100.0
        return StorageUsageResponse(
            quota_bytes=quota,
            used_bytes=used,
            available_bytes=avail,
            used_percentage=pct,
        )
