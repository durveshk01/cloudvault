"""Regression coverage for resumable transfers, durable cleanup, history and scoped search."""

import asyncio
import hashlib
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select

from app.core.config import settings
from app.models.file import File
from app.models.upload import StorageCleanup, UploadPart
from app.scripts.maintenance import sweep
from app.services import resumable_upload
from app.storage import get_storage_provider


def upload(client, headers, name="note.txt", content=b"original", folder=None):
    response = client.post("/api/files/upload", params={"folder_id": folder} if folder else {}, headers=headers,
                           files={"file": (name, content, "text/plain")})
    assert response.status_code == 201, response.text
    return response.json()


def test_resumable_reconnect_and_checksum(client, auth_headers, second_user_headers, db_session, monkeypatch):
    monkeypatch.setattr(resumable_upload, "CHUNK_BYTES", 4)
    blocks = [b"abcd", b"efg"]
    hashes = [hashlib.sha256(block).digest() for block in blocks]
    spec = {"filename": "parts.txt", "size_bytes": 7, "manifest_checksum": hashlib.sha256(b"".join(hashes)).hexdigest()}
    endpoint = f"/api/files/upload/resumable/{uuid.uuid4()}"
    assert client.post(endpoint, headers=auth_headers, json=spec).json()["received_bytes"] == 0
    assert client.post(endpoint + "/complete", headers=auth_headers).status_code == 409
    def put(headers, offset, digest, block):
        return client.put(endpoint, params={"offset": offset}, headers={**headers, "X-Part-SHA256": digest}, content=block)
    assert put(second_user_headers, 0, hashes[0].hex(), blocks[0]).status_code == 410
    assert put(auth_headers, 0, hashes[1].hex(), blocks[0]).status_code == 422
    assert put(auth_headers, 0, hashes[0].hex(), blocks[0]).json()["received_bytes"] == 4
    assert client.post(endpoint, headers=auth_headers, json=spec).json()["received_bytes"] == 4
    assert put(auth_headers, 4, hashes[1].hex(), blocks[1]).json()["received_bytes"] == 7
    result = client.post(endpoint + "/complete", headers=auth_headers)
    assert result.status_code == 200, result.text
    file = result.json()
    assert client.post(endpoint + "/complete", headers=auth_headers).json()["id"] == file["id"]
    assert client.post(endpoint, headers=auth_headers, json=spec).json()["file_id"] == file["id"]
    assert client.get("/api/files/" + file["id"] + "/download", headers=auth_headers).content == b"abcdefg"
    assert file["checksum"] == hashlib.sha256(b"abcdefg").hexdigest()
    asyncio.run(sweep(db_session))
    assert db_session.scalar(select(func.count()).select_from(UploadPart)) == 0
    assert db_session.scalar(select(func.count()).select_from(StorageCleanup)) == 0
    assert client.get("/api/auth/me", headers=auth_headers).json()["storage_used_bytes"] == 7


def test_version_download_delete_and_receipt(client, auth_headers, second_user_headers):
    receipt = {**auth_headers, "Idempotency-Key": str(uuid.uuid4())}
    file = upload(client, receipt)
    versions = "/api/files/" + file["id"] + "/versions"
    first = client.get(versions, headers=auth_headers).json()[0]
    second = client.post(versions, headers=auth_headers, files={"file": ("note.txt", b"updated")}).json()
    history = versions + "/" + first["id"]
    restored_bytes = client.get(history + "/download", headers=auth_headers)
    assert restored_bytes.content == b"original"
    assert restored_bytes.headers["X-Content-SHA256"] == hashlib.sha256(b"original").hexdigest()
    assert client.get(history + "/download", headers=second_user_headers).status_code in (403, 404)
    assert client.delete(history, headers=second_user_headers).status_code == 404
    assert client.delete(versions + "/" + second["id"], headers=auth_headers).status_code == 409
    assert client.delete(history, headers=auth_headers).status_code == 200
    assert client.get(history + "/download", headers=auth_headers).status_code == 404
    assert client.post(history + "/restore", headers=auth_headers).status_code == 404
    assert client.get("/api/auth/me", headers=auth_headers).json()["storage_used_bytes"] == len(b"updated")
    assert upload(client, receipt)["id"] == file["id"]
    assert [version["id"] for version in client.get(versions, headers=auth_headers).json()] == [second["id"]]


def test_cleanup_survives_provider_outage(client, auth_headers, db_session, monkeypatch):
    file = upload(client, auth_headers)
    provider = get_storage_provider()
    async def unavailable(_):
        raise OSError("unavailable")
    with monkeypatch.context() as patch:
        patch.setattr(provider, "delete_file", unavailable)
        assert client.delete("/api/files/" + file["id"], headers=auth_headers).status_code == 200
        assert client.delete("/api/trash/" + file["id"] + "/permanent", headers=auth_headers).status_code == 200
    assert client.get("/api/files/" + file["id"], headers=auth_headers).status_code == 404
    intent = db_session.get(StorageCleanup, file["storage_key"])
    assert intent is not None
    intent.due_at = datetime.now(UTC) - timedelta(seconds=1)
    db_session.commit()
    asyncio.run(sweep(db_session))
    assert db_session.get(StorageCleanup, file["storage_key"]) is None
    assert not asyncio.run(provider.file_exists(file["storage_key"]))


def test_retention_preserves_newer_trash_and_active_files(client, auth_headers, db_session):
    files = [upload(client, auth_headers, name=n) for n in ("old.txt", "new.txt", "active.txt")]
    for file in files[:2]:
        assert client.delete("/api/files/" + file["id"], headers=auth_headers).status_code == 200
    old = db_session.get(File, uuid.UUID(files[0]["id"]))
    old.trashed_at = datetime.now(UTC) - timedelta(days=settings.TRASH_RETENTION_DAYS + 1)
    db_session.commit()
    asyncio.run(sweep(db_session))
    assert client.get("/api/trash", headers=auth_headers).json()["total"] == 1
    assert client.get("/api/files", headers=auth_headers).json()["total"] == 1
    assert not asyncio.run(get_storage_provider().file_exists(files[0]["storage_key"]))


def test_nested_search_and_scoped_duplicates(client, auth_headers, second_user_headers, db_session):
    folder = client.post("/api/folders", headers=auth_headers, json={"name": "Reports"}).json()["id"]
    original = upload(client, auth_headers, name="Archive.TXT", folder=folder)
    duplicate = upload(client, auth_headers, name="Root.txt")
    assert duplicate["duplicate_of"] == original["id"]
    assert upload(client, second_user_headers)["duplicate_of"] is None
    old = db_session.get(File, uuid.UUID(original["id"]))
    old.updated_at = datetime(2025, 4, 2, 23, 59, tzinfo=UTC)
    db_session.commit()
    params = {"folder_id": folder, "search": "Archive", "extension": ".txt", "modified_from": "2025-04-02",
              "modified_to": "2025-04-02", "sort_by": "updated_at"}
    assert [f["id"] for f in client.get("/api/files", headers=auth_headers, params=params).json()["items"]] == [original["id"]]
    assert client.get("/api/files", headers=second_user_headers, params=params).json()["total"] == 0
    assert client.get("/api/files", headers=auth_headers, params={**params, "modified_to": "2025-04-01"}).status_code == 422
    assert original["id"] in [f["id"] for f in client.get("/api/dashboard/recent", headers=auth_headers).json()]
    stats = client.get("/api/dashboard/stats", headers=auth_headers).json()
    assert stats["file_type_distribution"] == [{"category": "document", "count": 2, "size_bytes": 16}]


def test_account_deletion_scopes_objects_and_revokes_sessions(client, auth_headers, second_user_headers):
    removed = upload(client, auth_headers)
    retained = upload(client, second_user_headers)
    url = "/api/users/me"
    assert client.request("DELETE", url, headers=auth_headers, json={"current_password": "wrong"}).status_code == 400
    assert client.request("DELETE", url, headers=auth_headers, json={"current_password": "Password123!"}).status_code == 200
    assert client.get("/api/auth/me", headers=auth_headers).status_code == 401
    assert not asyncio.run(get_storage_provider().file_exists(removed["storage_key"]))
    assert client.get("/api/files/" + retained["id"] + "/download", headers=second_user_headers).content == b"original"


def test_profile_and_transfer_limit_agree(client, auth_headers, monkeypatch):
    monkeypatch.setattr(settings, "MAX_FILE_SIZE_MB", 1)
    assert client.get("/api/auth/me", headers=auth_headers).json()["max_upload_bytes"] == 1024 * 1024
    response = client.post("/api/files/upload", headers=auth_headers, files={"file": ("large.bin", bytes(2 * 1024 * 1024))})
    assert response.status_code == 413
    assert client.get("/api/files", headers=auth_headers).json()["total"] == 0
