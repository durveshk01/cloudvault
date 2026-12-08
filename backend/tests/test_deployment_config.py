"""A replacement API instance must receive an explicit, durable storage configuration."""

from pathlib import Path
from tempfile import gettempdir

import pytest
from pydantic import ValidationError

from app.core.config import Settings


def production(**overrides):
    return Settings(_env_file=None, ENVIRONMENT="production", COOKIE_SECURE=True,
                    APP_SECRET="config-test-" * 4, FRONTEND_URL="https://web.example.test",
                    BACKEND_URL="https://api.example.test", **overrides)


def test_missing_production_database_never_opens_a_new_vault(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    with pytest.raises(ValidationError, match="Set DATABASE_URL") as error:
        production(STORAGE_BACKEND="s3")
    assert "config-test-" not in str(error.value)


@pytest.mark.parametrize("url", [
    "sqlite:///:memory:", "sqlite:///./vault.db",
    "sqlite:///" + (Path(gettempdir()) / "vault.db").as_posix(),
    "sqlite:///file:volatile?mode=memory&uri=true",
])
def test_rejects_transient_production_metadata(url):
    with pytest.raises(ValidationError, match="persistent mount"):
        production(DATABASE_URL=url, STORAGE_BACKEND="s3")


@pytest.mark.parametrize("directory", ["./storage_data", gettempdir()])
def test_rejects_transient_production_objects(directory):
    with pytest.raises(ValidationError, match="persistent mount"):
        production(DATABASE_URL="postgresql://db/cloudvault", STORAGE_BACKEND="local", LOCAL_STORAGE_PATH=directory)


def test_managed_postgres_and_object_storage_config():
    config = production(DATABASE_URL="postgresql://vault@db.example.test/cloudvault?sslmode=require",
                        STORAGE_BACKEND="s3")
    assert config.S3_CREATE_BUCKET is False


def test_explicit_persistent_mount_supports_self_hosted_vaults():
    mount = Path(Path.cwd().anchor) / "cloudvault-data"
    config = production(DATABASE_URL="sqlite:///" + (mount / "metadata.db").as_posix(),
                        STORAGE_BACKEND="local", LOCAL_STORAGE_PATH=str(mount / "objects"))
    assert Path(config.LOCAL_STORAGE_PATH) == mount / "objects"
