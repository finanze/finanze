import json
import uuid
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock

import jwt
import pytest
import pytest_asyncio

from application.use_cases.get_cloud_auth import GetCloudAuthImpl
from application.use_cases.handle_cloud_auth import HandleCloudAuthImpl
from domain.backup import (
    BackupFileType,
    BackupInfo,
    BackupMode,
    BackupPieces,
    BackupProcessResult,
    BackupSettings,
    BackupsInfo,
    BackupTransferPiece,
    SyncStatus,
)
from domain.cloud_auth import (
    CloudAuthData,
    CloudAuthToken,
    CloudAuthTokenData,
    CloudUserRole,
)
from domain.data_init import MigrationAheadOfTime
from domain.exception.exceptions import (
    BackupTransferFailed,
    CloudAccessBlocked,
    UnsupportedBackupProtocol,
    UnsupportedBackupVersion,
)
from domain.exception.reporting import is_reportable
from domain.user import User
from infrastructure.cloud import cloud_data_register
from infrastructure.cloud.cloud_data_register import CloudDataRegister
from infrastructure.controller.config import quart
from infrastructure.controller.routes.get_cloud_auth import get_cloud_auth
from infrastructure.controller.routes.handle_cloud_auth import handle_cloud_auth

GET_BACKUPS_URL = "/api/v1/cloud/backup"
UPLOAD_URL = "/api/v1/cloud/backup/upload"
IMPORT_URL = "/api/v1/cloud/backup/import"

SIGNUP_URL = "/api/v1/signup"
SETTINGS_URL = "/api/v1/settings"

USERNAME = "testuser"
PASSWORD = "securePass123"

ALL_PERMISSIONS = [
    "backup.info",
    "backup.create",
    "backup.import",
    "backup.erase",
]


def _auth():
    return CloudAuthData(
        role=CloudUserRole.PLUS,
        permissions=ALL_PERMISSIONS,
        token=CloudAuthToken(
            access_token="tok",
            refresh_token="ref",
            token_type="Bearer",
            expires_at=9999999999,
        ),
        email="test@example.com",
    )


def _backup_info(
    bkg_type=BackupFileType.DATA,
    dt=None,
    bkg_id=None,
    size=100,
    schema_revision=None,
    schema_hash=None,
):
    return BackupInfo(
        id=bkg_id or uuid.uuid4(),
        protocol=1,
        date=dt or datetime.now(timezone.utc),
        type=bkg_type,
        size=size,
        schema_revision=schema_revision,
        schema_hash=schema_hash,
    )


@pytest_asyncio.fixture
async def cloud_auth_storage(tmp_path):
    static_dir = tmp_path / "static"
    static_dir.mkdir()
    user = User(
        id=uuid.uuid4(),
        username=USERNAME,
        path=tmp_path / "profile",
        last_login=None,
    )
    register = CloudDataRegister()
    await register.connect(user)
    app = quart(static_dir)
    get_auth_uc = GetCloudAuthImpl(register)
    handle_auth_uc = HandleCloudAuthImpl(register)

    @app.route("/api/v1/cloud/auth", methods=["GET"])
    async def get_auth_route():
        return await get_cloud_auth(get_auth_uc)

    @app.route("/api/v1/cloud/auth", methods=["POST"])
    async def handle_auth_route():
        return await handle_cloud_auth(handle_auth_uc)

    token = {
        "access_token": jwt.encode(
            {
                "email": "test@example.com",
                "user_role": "PLUS",
                "permissions": ALL_PERMISSIONS,
            },
            "test-secret-key-that-is-at-least-32-bytes!",
            algorithm="HS256",
        ),
        "refresh_token": "original-refresh-token",
        "token_type": "Bearer",
        "expires_at": 9999999999,
    }

    try:
        yield app.test_client(), register, user, token
    finally:
        await register.disconnect()
        await register.decode_token.cache.clear()


class TestCloudAuthPersistence:
    @pytest.mark.asyncio
    async def test_auth_survives_reconnect_and_preserves_backup_metadata(
        self, cloud_auth_storage
    ):
        client, register, user, token = cloud_auth_storage
        backup = _backup_info(dt=datetime.now().astimezone())
        settings = BackupSettings(mode=BackupMode.AUTO)
        await register.insert([backup])
        await register.save_backup_settings(settings)

        response = await client.get("/api/v1/cloud/auth")
        assert response.status_code == 204

        response = await client.post("/api/v1/cloud/auth", json={"token": token})
        assert response.status_code == 200
        assert await response.get_json() == {
            "role": "PLUS",
            "permissions": ALL_PERMISSIONS,
        }

        await register.disconnect()
        await register.connect(user)

        response = await client.get("/api/v1/cloud/auth")
        assert response.status_code == 200
        assert await response.get_json() == {
            "email": "test@example.com",
            "role": "PLUS",
            "permissions": ALL_PERMISSIONS,
            "token": token,
        }

        response = await client.post("/api/v1/cloud/auth", json={"token": None})
        assert response.status_code == 200
        assert await response.get_json() == {"role": None, "permissions": []}

        await register.disconnect()
        await register.connect(user)

        response = await client.get("/api/v1/cloud/auth")
        assert response.status_code == 204
        assert (await register.get_info()).pieces == {backup.type: backup}
        assert await register.get_backup_settings() == settings
        assert list(user.path.iterdir()) == [user.path / "cloud.json"]

    @pytest.mark.asyncio
    async def test_failed_replacement_preserves_previous_auth(
        self, cloud_auth_storage, monkeypatch
    ):
        client, register, user, token = cloud_auth_storage
        response = await client.post("/api/v1/cloud/auth", json={"token": token})
        assert response.status_code == 200
        cloud_file = user.path / "cloud.json"
        original = cloud_file.read_bytes()

        def fail_replace(*args, **kwargs):
            raise OSError("Simulated storage failure")

        with monkeypatch.context() as patch:
            patch.setattr(cloud_data_register.os, "replace", fail_replace)
            response = await client.post(
                "/api/v1/cloud/auth",
                json={"token": {**token, "refresh_token": "replacement-refresh-token"}},
            )

        assert response.status_code == 500
        assert (await response.get_json())["code"] == "UNEXPECTED_ERROR"
        assert cloud_file.read_bytes() == original
        assert list(user.path.iterdir()) == [cloud_file]

        await register.disconnect()
        await register.connect(user)

        response = await client.get("/api/v1/cloud/auth")
        assert response.status_code == 200
        assert (await response.get_json())["token"] == token


class TestGetBackupsRouteValidation:
    @pytest.mark.asyncio
    async def test_returns_401_when_no_cloud_auth(self, client, cloud_register):
        cloud_register.get_auth = AsyncMock(return_value=None)
        response = await client.get(GET_BACKUPS_URL)
        assert response.status_code == 401

    @pytest.mark.asyncio
    async def test_returns_403_when_no_permission(self, client, cloud_register):
        auth = _auth()
        auth.permissions = ["some.other.permission"]
        cloud_register.get_auth = AsyncMock(return_value=auth)
        response = await client.get(GET_BACKUPS_URL)
        assert response.status_code == 403


class TestGetBackups:
    @pytest.mark.asyncio
    async def test_returns_200_with_pieces(
        self,
        client,
        cloud_register,
        backup_local_registry,
        backup_repository,
        backupable_ports,
    ):
        cloud_register.get_auth = AsyncMock(return_value=_auth())
        local_info = _backup_info(BackupFileType.DATA)
        backup_local_registry.get_info = AsyncMock(
            return_value=BackupsInfo(pieces={BackupFileType.DATA: local_info})
        )
        backup_repository.get_info = AsyncMock(return_value=BackupsInfo(pieces={}))
        last_update = datetime.now(timezone.utc)
        backupable_ports[BackupFileType.DATA].get_last_updated = AsyncMock(
            return_value=last_update
        )

        response = await client.get(GET_BACKUPS_URL)
        assert response.status_code == 200
        body = await response.get_json()
        assert "pieces" in body
        assert "DATA" in body["pieces"]
        assert "CONFIG" not in body["pieces"]

    @pytest.mark.asyncio
    async def test_sync_status_when_local_matches_remote(
        self,
        client,
        cloud_register,
        backup_local_registry,
        backup_repository,
        backupable_ports,
    ):
        cloud_register.get_auth = AsyncMock(return_value=_auth())
        shared_id = uuid.uuid4()
        dt = datetime.now(timezone.utc) - timedelta(hours=1)
        local_info = _backup_info(BackupFileType.DATA, dt=dt, bkg_id=shared_id)
        remote_info = _backup_info(BackupFileType.DATA, dt=dt, bkg_id=shared_id)

        backup_local_registry.get_info = AsyncMock(
            return_value=BackupsInfo(pieces={BackupFileType.DATA: local_info})
        )
        backup_repository.get_info = AsyncMock(
            return_value=BackupsInfo(pieces={BackupFileType.DATA: remote_info})
        )
        backupable_ports[BackupFileType.DATA].get_last_updated = AsyncMock(
            return_value=dt - timedelta(minutes=10)
        )

        response = await client.get(GET_BACKUPS_URL)
        body = await response.get_json()
        data_piece = body["pieces"]["DATA"]
        assert data_piece["status"] == SyncStatus.SYNC.value
        assert data_piece["has_local_changes"] is False

    @pytest.mark.asyncio
    async def test_pending_status_when_local_changed(
        self,
        client,
        cloud_register,
        backup_local_registry,
        backup_repository,
        backupable_ports,
    ):
        cloud_register.get_auth = AsyncMock(return_value=_auth())
        shared_id = uuid.uuid4()
        dt = datetime.now(timezone.utc) - timedelta(hours=2)
        local_info = _backup_info(BackupFileType.DATA, dt=dt, bkg_id=shared_id)

        backup_local_registry.get_info = AsyncMock(
            return_value=BackupsInfo(pieces={BackupFileType.DATA: local_info})
        )
        backup_repository.get_info = AsyncMock(
            return_value=BackupsInfo(pieces={BackupFileType.DATA: local_info})
        )
        backupable_ports[BackupFileType.DATA].get_last_updated = AsyncMock(
            return_value=datetime.now(timezone.utc)
        )

        response = await client.get(GET_BACKUPS_URL)
        body = await response.get_json()
        data_piece = body["pieces"]["DATA"]
        assert data_piece["status"] == SyncStatus.PENDING.value
        assert data_piece["has_local_changes"] is True

    @pytest.mark.asyncio
    async def test_only_local_skips_remote(
        self,
        client,
        cloud_register,
        backup_local_registry,
        backup_repository,
        backupable_ports,
    ):
        cloud_register.get_auth = AsyncMock(return_value=_auth())
        dt = datetime.now(timezone.utc) - timedelta(hours=1)
        local_info = _backup_info(BackupFileType.DATA, dt=dt)

        backup_local_registry.get_info = AsyncMock(
            return_value=BackupsInfo(pieces={BackupFileType.DATA: local_info})
        )
        backupable_ports[BackupFileType.DATA].get_last_updated = AsyncMock(
            return_value=dt - timedelta(minutes=10)
        )

        response = await client.get(f"{GET_BACKUPS_URL}?only_local=true")
        assert response.status_code == 200
        body = await response.get_json()
        data_piece = body["pieces"]["DATA"]
        assert data_piece["remote"] is None
        assert data_piece["status"] is None
        backup_repository.get_info.assert_not_awaited()


class TestUploadBackupRouteValidation:
    @pytest.mark.asyncio
    async def test_returns_400_when_types_missing(self, client):
        response = await client.post(UPLOAD_URL, json={})
        assert response.status_code == 400

    @pytest.mark.asyncio
    async def test_returns_401_when_no_cloud_auth(
        self,
        client,
        cloud_register,
        backup_local_registry,
    ):
        cloud_register.get_auth = AsyncMock(return_value=None)
        backup_local_registry.get_info = AsyncMock(return_value=BackupsInfo(pieces={}))
        response = await client.post(
            UPLOAD_URL,
            json={"types": ["DATA"]},
        )
        assert response.status_code == 401


class TestUploadBackup:
    @pytest.mark.asyncio
    async def test_returns_200_on_success(
        self,
        client,
        cloud_register,
        backup_local_registry,
        backup_repository,
        backup_processor,
        backupable_ports,
        data_initiator,
    ):
        cloud_register.get_auth = AsyncMock(return_value=_auth())
        backup_local_registry.get_info = AsyncMock(return_value=BackupsInfo(pieces={}))
        backup_repository.get_info = AsyncMock(return_value=BackupsInfo(pieces={}))
        dt = datetime.now(timezone.utc)
        backupable_ports[BackupFileType.DATA].get_last_updated = AsyncMock(
            return_value=dt
        )
        backupable_ports[BackupFileType.DATA].export = AsyncMock(
            return_value=b"database-export-data"
        )
        backup_processor.compile = AsyncMock(
            return_value=BackupProcessResult(payload=b"encrypted", size=9)
        )

        upload_piece = BackupTransferPiece(
            id=uuid.uuid4(),
            protocol=1,
            date=dt,
            type=BackupFileType.DATA,
            payload=b"encrypted",
            size=9,
        )
        backup_repository.upload = AsyncMock(
            return_value=BackupPieces(pieces=[upload_piece])
        )

        response = await client.post(
            UPLOAD_URL,
            json={"types": ["DATA"]},
        )
        assert response.status_code == 200
        body = await response.get_json()
        assert "DATA" in body["pieces"]
        assert body["pieces"]["DATA"]["status"] == SyncStatus.SYNC.value

    @pytest.mark.asyncio
    async def test_export_called_on_backupable(
        self,
        client,
        cloud_register,
        backup_local_registry,
        backup_repository,
        backup_processor,
        backupable_ports,
        data_initiator,
    ):
        cloud_register.get_auth = AsyncMock(return_value=_auth())
        backup_local_registry.get_info = AsyncMock(return_value=BackupsInfo(pieces={}))
        backup_repository.get_info = AsyncMock(return_value=BackupsInfo(pieces={}))
        dt = datetime.now(timezone.utc)
        backupable_ports[BackupFileType.DATA].get_last_updated = AsyncMock(
            return_value=dt
        )
        backupable_ports[BackupFileType.DATA].export = AsyncMock(return_value=b"data")
        backup_processor.compile = AsyncMock(
            return_value=BackupProcessResult(payload=b"enc", size=3)
        )
        upload_piece = BackupTransferPiece(
            id=uuid.uuid4(),
            protocol=1,
            date=dt,
            type=BackupFileType.DATA,
            payload=b"enc",
            size=3,
        )
        backup_repository.upload = AsyncMock(
            return_value=BackupPieces(pieces=[upload_piece])
        )

        await client.post(UPLOAD_URL, json={"types": ["DATA"]})
        backupable_ports[BackupFileType.DATA].export.assert_awaited_once()
        backup_processor.compile.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_local_registry_updated_after_upload(
        self,
        client,
        cloud_register,
        backup_local_registry,
        backup_repository,
        backup_processor,
        backupable_ports,
        data_initiator,
    ):
        cloud_register.get_auth = AsyncMock(return_value=_auth())
        backup_local_registry.get_info = AsyncMock(return_value=BackupsInfo(pieces={}))
        backup_repository.get_info = AsyncMock(return_value=BackupsInfo(pieces={}))
        dt = datetime.now(timezone.utc)
        backupable_ports[BackupFileType.DATA].get_last_updated = AsyncMock(
            return_value=dt
        )
        backupable_ports[BackupFileType.DATA].export = AsyncMock(return_value=b"data")
        backup_processor.compile = AsyncMock(
            return_value=BackupProcessResult(payload=b"enc", size=3)
        )
        piece_id = uuid.uuid4()
        upload_piece = BackupTransferPiece(
            id=piece_id,
            protocol=1,
            date=dt,
            type=BackupFileType.DATA,
            payload=b"enc",
            size=3,
        )
        backup_repository.upload = AsyncMock(
            return_value=BackupPieces(pieces=[upload_piece])
        )

        await client.post(UPLOAD_URL, json={"types": ["DATA"]})
        backup_local_registry.insert.assert_awaited_once()
        inserted = backup_local_registry.insert.await_args[0][0]
        assert len(inserted) == 1
        assert inserted[0].id == piece_id

    @pytest.mark.asyncio
    async def test_returns_429_on_cooldown(
        self,
        client,
        cloud_register,
        backup_local_registry,
    ):
        cloud_register.get_auth = AsyncMock(return_value=_auth())
        recent_info = _backup_info(BackupFileType.DATA, dt=datetime.now(timezone.utc))
        backup_local_registry.get_info = AsyncMock(
            return_value=BackupsInfo(pieces={BackupFileType.DATA: recent_info})
        )

        response = await client.post(
            UPLOAD_URL,
            json={"types": ["DATA"]},
        )
        assert response.status_code == 429

    @pytest.mark.asyncio
    async def test_returns_409_on_conflict(
        self,
        client,
        cloud_register,
        backup_local_registry,
        backup_repository,
        backupable_ports,
        data_initiator,
    ):
        cloud_register.get_auth = AsyncMock(return_value=_auth())
        old_dt = datetime.now(timezone.utc) - timedelta(hours=2)
        local_info = _backup_info(BackupFileType.DATA, dt=old_dt)
        remote_info = _backup_info(
            BackupFileType.DATA,
            dt=datetime.now(timezone.utc) - timedelta(minutes=30),
        )
        backup_local_registry.get_info = AsyncMock(
            return_value=BackupsInfo(pieces={BackupFileType.DATA: local_info})
        )
        backup_repository.get_info = AsyncMock(
            return_value=BackupsInfo(pieces={BackupFileType.DATA: remote_info})
        )
        backupable_ports[BackupFileType.DATA].get_last_updated = AsyncMock(
            return_value=datetime.now(timezone.utc)
        )

        response = await client.post(
            UPLOAD_URL,
            json={"types": ["DATA"]},
        )
        assert response.status_code == 409
        body = await response.get_json()
        assert body["code"] == "BACKUP_CONFLICT"


class TestImportBackupRouteValidation:
    @pytest.mark.asyncio
    async def test_returns_400_when_types_missing(self, client):
        response = await client.post(IMPORT_URL, json={})
        assert response.status_code == 400

    @pytest.mark.asyncio
    async def test_returns_401_when_no_cloud_auth(
        self,
        client,
        cloud_register,
        backup_local_registry,
    ):
        cloud_register.get_auth = AsyncMock(return_value=None)
        backup_local_registry.get_info = AsyncMock(return_value=BackupsInfo(pieces={}))
        response = await client.post(
            IMPORT_URL,
            json={"types": ["DATA"]},
        )
        assert response.status_code == 401


class TestImportBackup:
    @pytest.mark.asyncio
    async def test_returns_200_on_success(
        self,
        client,
        cloud_register,
        backup_local_registry,
        backup_repository,
        backup_processor,
        backupable_ports,
        data_initiator,
    ):
        cloud_register.get_auth = AsyncMock(return_value=_auth())
        local_dt = datetime.now(timezone.utc) - timedelta(hours=3)
        remote_dt = datetime.now(timezone.utc) - timedelta(hours=1)
        local_info = _backup_info(BackupFileType.DATA, dt=local_dt)
        remote_info = _backup_info(BackupFileType.DATA, dt=remote_dt)
        backup_local_registry.get_info = AsyncMock(
            return_value=BackupsInfo(pieces={BackupFileType.DATA: local_info})
        )
        backup_repository.get_info = AsyncMock(
            return_value=BackupsInfo(pieces={BackupFileType.DATA: remote_info})
        )
        backupable_ports[BackupFileType.DATA].get_last_updated = AsyncMock(
            return_value=local_dt - timedelta(minutes=10)
        )
        downloaded_piece = BackupTransferPiece(
            id=remote_info.id,
            protocol=1,
            date=remote_dt,
            type=BackupFileType.DATA,
            payload=b"encrypted-data",
            size=14,
        )
        backup_repository.download = AsyncMock(
            return_value=BackupPieces(pieces=[downloaded_piece])
        )
        backup_processor.decompile = AsyncMock(
            return_value=BackupProcessResult(payload=b"decrypted-data", size=14)
        )

        response = await client.post(
            IMPORT_URL,
            json={"types": ["DATA"]},
        )
        assert response.status_code == 200
        body = await response.get_json()
        assert "DATA" in body["pieces"]
        assert body["pieces"]["DATA"]["status"] == SyncStatus.SYNC.value

    @pytest.mark.asyncio
    async def test_import_data_called_on_backupable(
        self,
        client,
        cloud_register,
        backup_local_registry,
        backup_repository,
        backup_processor,
        backupable_ports,
        data_initiator,
    ):
        cloud_register.get_auth = AsyncMock(return_value=_auth())
        local_dt = datetime.now(timezone.utc) - timedelta(hours=3)
        remote_dt = datetime.now(timezone.utc) - timedelta(hours=1)
        local_info = _backup_info(BackupFileType.DATA, dt=local_dt)
        remote_info = _backup_info(BackupFileType.DATA, dt=remote_dt)
        backup_local_registry.get_info = AsyncMock(
            return_value=BackupsInfo(pieces={BackupFileType.DATA: local_info})
        )
        backup_repository.get_info = AsyncMock(
            return_value=BackupsInfo(pieces={BackupFileType.DATA: remote_info})
        )
        backupable_ports[BackupFileType.DATA].get_last_updated = AsyncMock(
            return_value=local_dt - timedelta(minutes=10)
        )
        downloaded_piece = BackupTransferPiece(
            id=remote_info.id,
            protocol=1,
            date=remote_dt,
            type=BackupFileType.DATA,
            payload=b"encrypted",
            size=9,
        )
        backup_repository.download = AsyncMock(
            return_value=BackupPieces(pieces=[downloaded_piece])
        )
        backup_processor.decompile = AsyncMock(
            return_value=BackupProcessResult(payload=b"raw-data", size=8)
        )

        await client.post(IMPORT_URL, json={"types": ["DATA"]})
        backupable_ports[BackupFileType.DATA].import_data.assert_awaited_once()
        call_args = backupable_ports[BackupFileType.DATA].import_data.call_args
        assert call_args[0][0] == b"raw-data"
        assert call_args[1]["initialize"] is False

    @pytest.mark.asyncio
    async def test_local_registry_updated_after_import(
        self,
        client,
        cloud_register,
        backup_local_registry,
        backup_repository,
        backup_processor,
        backupable_ports,
        data_initiator,
    ):
        cloud_register.get_auth = AsyncMock(return_value=_auth())
        local_dt = datetime.now(timezone.utc) - timedelta(hours=3)
        remote_dt = datetime.now(timezone.utc) - timedelta(hours=1)
        local_info = _backup_info(BackupFileType.DATA, dt=local_dt)
        remote_info = _backup_info(BackupFileType.DATA, dt=remote_dt)
        backup_local_registry.get_info = AsyncMock(
            return_value=BackupsInfo(pieces={BackupFileType.DATA: local_info})
        )
        backup_repository.get_info = AsyncMock(
            return_value=BackupsInfo(pieces={BackupFileType.DATA: remote_info})
        )
        backupable_ports[BackupFileType.DATA].get_last_updated = AsyncMock(
            return_value=local_dt - timedelta(minutes=10)
        )
        downloaded_piece = BackupTransferPiece(
            id=remote_info.id,
            protocol=1,
            date=remote_dt,
            type=BackupFileType.DATA,
            payload=b"enc",
            size=3,
        )
        backup_repository.download = AsyncMock(
            return_value=BackupPieces(pieces=[downloaded_piece])
        )
        backup_processor.decompile = AsyncMock(
            return_value=BackupProcessResult(payload=b"raw", size=3)
        )

        await client.post(IMPORT_URL, json={"types": ["DATA"]})
        backup_local_registry.insert.assert_awaited_once()
        inserted = backup_local_registry.insert.await_args[0][0]
        assert len(inserted) == 1
        assert inserted[0].id == remote_info.id

    @pytest.mark.asyncio
    async def test_returns_429_on_cooldown(
        self,
        client,
        cloud_register,
        backup_local_registry,
    ):
        cloud_register.get_auth = AsyncMock(return_value=_auth())
        recent_info = _backup_info(BackupFileType.DATA, dt=datetime.now(timezone.utc))
        backup_local_registry.get_info = AsyncMock(
            return_value=BackupsInfo(pieces={BackupFileType.DATA: recent_info})
        )

        response = await client.post(
            IMPORT_URL,
            json={"types": ["DATA"]},
        )
        assert response.status_code == 429

    @pytest.mark.asyncio
    async def test_returns_401_on_invalid_backup_password(
        self,
        client,
        cloud_register,
        backup_local_registry,
        backup_repository,
        backup_processor,
        backupable_ports,
        data_initiator,
    ):
        from domain.exception.exceptions import InvalidBackupCredentials

        cloud_register.get_auth = AsyncMock(return_value=_auth())
        local_dt = datetime.now(timezone.utc) - timedelta(hours=3)
        remote_dt = datetime.now(timezone.utc) - timedelta(hours=1)
        local_info = _backup_info(BackupFileType.DATA, dt=local_dt)
        remote_info = _backup_info(BackupFileType.DATA, dt=remote_dt)
        backup_local_registry.get_info = AsyncMock(
            return_value=BackupsInfo(pieces={BackupFileType.DATA: local_info})
        )
        backup_repository.get_info = AsyncMock(
            return_value=BackupsInfo(pieces={BackupFileType.DATA: remote_info})
        )
        backupable_ports[BackupFileType.DATA].get_last_updated = AsyncMock(
            return_value=local_dt - timedelta(minutes=10)
        )
        downloaded_piece = BackupTransferPiece(
            id=remote_info.id,
            protocol=1,
            date=remote_dt,
            type=BackupFileType.DATA,
            payload=b"enc",
            size=3,
        )
        backup_repository.download = AsyncMock(
            return_value=BackupPieces(pieces=[downloaded_piece])
        )
        backup_processor.decompile = AsyncMock(
            side_effect=InvalidBackupCredentials("wrong password")
        )

        response = await client.post(
            IMPORT_URL,
            json={"types": ["DATA"], "password": "wrong-password"},
        )
        assert response.status_code == 401

    @pytest.mark.asyncio
    async def test_skips_already_synced_piece(
        self,
        client,
        cloud_register,
        backup_local_registry,
        backup_repository,
        backupable_ports,
        data_initiator,
    ):
        cloud_register.get_auth = AsyncMock(return_value=_auth())
        shared_id = uuid.uuid4()
        dt = datetime.now(timezone.utc) - timedelta(hours=1)
        local_info = _backup_info(BackupFileType.DATA, dt=dt, bkg_id=shared_id)
        remote_info = _backup_info(BackupFileType.DATA, dt=dt, bkg_id=shared_id)

        backup_local_registry.get_info = AsyncMock(
            return_value=BackupsInfo(pieces={BackupFileType.DATA: local_info})
        )
        backup_repository.get_info = AsyncMock(
            return_value=BackupsInfo(pieces={BackupFileType.DATA: remote_info})
        )
        backupable_ports[BackupFileType.DATA].get_last_updated = AsyncMock(
            return_value=dt - timedelta(minutes=10)
        )
        backup_repository.download = AsyncMock(return_value=BackupPieces(pieces=[]))

        response = await client.post(
            IMPORT_URL,
            json={"types": ["DATA"]},
        )
        assert response.status_code == 200
        body = await response.get_json()
        assert body["pieces"] == {}

    @pytest.mark.asyncio
    async def test_returns_409_on_conflict_with_local_changes(
        self,
        client,
        cloud_register,
        backup_local_registry,
        backup_repository,
        backupable_ports,
        data_initiator,
    ):
        cloud_register.get_auth = AsyncMock(return_value=_auth())
        old_dt = datetime.now(timezone.utc) - timedelta(hours=2)
        local_info = _backup_info(BackupFileType.DATA, dt=old_dt)
        remote_info = _backup_info(
            BackupFileType.DATA,
            dt=datetime.now(timezone.utc) - timedelta(minutes=30),
        )
        backup_local_registry.get_info = AsyncMock(
            return_value=BackupsInfo(pieces={BackupFileType.DATA: local_info})
        )
        backup_repository.get_info = AsyncMock(
            return_value=BackupsInfo(pieces={BackupFileType.DATA: remote_info})
        )
        backupable_ports[BackupFileType.DATA].get_last_updated = AsyncMock(
            return_value=datetime.now(timezone.utc)
        )

        response = await client.post(
            IMPORT_URL,
            json={"types": ["DATA"]},
        )
        assert response.status_code == 409
        body = await response.get_json()
        assert body["code"] == "BACKUP_CONFLICT"


class TestUploadMultipleTypes:
    @pytest.mark.asyncio
    async def test_upload_ignores_legacy_config_type(
        self,
        client,
        cloud_register,
        backup_local_registry,
        backup_repository,
        backup_processor,
        backupable_ports,
        data_initiator,
    ):
        cloud_register.get_auth = AsyncMock(return_value=_auth())
        backup_local_registry.get_info = AsyncMock(return_value=BackupsInfo(pieces={}))
        backup_repository.get_info = AsyncMock(return_value=BackupsInfo(pieces={}))
        dt = datetime.now(timezone.utc)
        for port in backupable_ports.values():
            port.get_last_updated = AsyncMock(return_value=dt)
            port.export = AsyncMock(return_value=b"export-bytes")

        backup_processor.compile = AsyncMock(
            return_value=BackupProcessResult(payload=b"enc", size=3)
        )
        data_piece = BackupTransferPiece(
            id=uuid.uuid4(),
            protocol=1,
            date=dt,
            type=BackupFileType.DATA,
            payload=b"enc",
            size=3,
        )
        backup_repository.upload = AsyncMock(
            return_value=BackupPieces(pieces=[data_piece])
        )

        response = await client.post(
            UPLOAD_URL,
            json={"types": ["DATA", "CONFIG"]},
        )
        assert response.status_code == 200
        body = await response.get_json()
        assert set(body["pieces"]) == {"DATA"}
        assert body["pieces"]["DATA"]["status"] == SyncStatus.SYNC.value
        upload_params = backup_repository.upload.call_args[0][0]
        assert [p.type for p in upload_params.pieces.pieces] == [BackupFileType.DATA]


class TestCloudAccessBlocked:
    @pytest.mark.asyncio
    async def test_blocked_connection_is_told_apart_from_an_unexpected_error(
        self, client, cloud_register, backup_local_registry, backup_repository
    ):
        cloud_register.get_auth = AsyncMock(return_value=_auth())
        backup_local_registry.get_info = AsyncMock(return_value=BackupsInfo(pieces={}))
        error = CloudAccessBlocked("blocked")
        backup_repository.get_info = AsyncMock(side_effect=error)

        response = await client.get(GET_BACKUPS_URL)

        assert response.status_code == 403
        assert (await response.get_json())["code"] == "CLOUD_ACCESS_BLOCKED"
        assert not is_reportable(error)


class TestBackupTransferFailed:
    @pytest.mark.asyncio
    async def test_import_returns_502_when_download_fails(
        self,
        client,
        cloud_register,
        backup_local_registry,
        backup_repository,
        backupable_ports,
    ):
        cloud_register.get_auth = AsyncMock(return_value=_auth())
        local_dt = datetime.now(timezone.utc) - timedelta(hours=3)
        remote_dt = datetime.now(timezone.utc) - timedelta(hours=1)
        local_info = _backup_info(BackupFileType.DATA, dt=local_dt)
        remote_info = _backup_info(BackupFileType.DATA, dt=remote_dt)
        backup_local_registry.get_info = AsyncMock(
            return_value=BackupsInfo(pieces={BackupFileType.DATA: local_info})
        )
        backup_repository.get_info = AsyncMock(
            return_value=BackupsInfo(pieces={BackupFileType.DATA: remote_info})
        )
        backupable_ports[BackupFileType.DATA].get_last_updated = AsyncMock(
            return_value=local_dt - timedelta(minutes=10)
        )
        backup_repository.download = AsyncMock(
            side_effect=BackupTransferFailed("Failed to download backup piece DATA")
        )

        response = await client.post(IMPORT_URL, json={"types": ["DATA"]})
        assert response.status_code == 502
        body = await response.get_json()
        assert body["code"] == "BACKUP_TRANSFER_FAILED"

    @pytest.mark.asyncio
    async def test_upload_returns_502_when_upload_fails(
        self,
        client,
        cloud_register,
        backup_local_registry,
        backup_repository,
        backup_processor,
        backupable_ports,
        data_initiator,
    ):
        cloud_register.get_auth = AsyncMock(return_value=_auth())
        backup_local_registry.get_info = AsyncMock(return_value=BackupsInfo(pieces={}))
        backup_repository.get_info = AsyncMock(return_value=BackupsInfo(pieces={}))
        dt = datetime.now(timezone.utc)
        backupable_ports[BackupFileType.DATA].get_last_updated = AsyncMock(
            return_value=dt
        )
        backupable_ports[BackupFileType.DATA].export = AsyncMock(
            return_value=b"export-bytes"
        )
        backup_processor.compile = AsyncMock(
            return_value=BackupProcessResult(payload=b"enc", size=3)
        )
        backup_repository.upload = AsyncMock(
            side_effect=BackupTransferFailed("Failed to upload backup piece DATA")
        )

        response = await client.post(UPLOAD_URL, json={"types": ["DATA"]})
        assert response.status_code == 502
        body = await response.get_json()
        assert body["code"] == "BACKUP_TRANSFER_FAILED"


class TestBackupSchemaRevisionFlow:
    @pytest.mark.asyncio
    async def test_cloud_data_register_persists_schema_revision_and_ignores_legacy_version(
        self, cloud_auth_storage
    ):
        _, register, user, _ = cloud_auth_storage
        dt = datetime.now().astimezone()
        versioned = _backup_info(dt=dt, schema_revision=95, schema_hash="hash_95")
        await register.insert([versioned])

        raw = json.loads((user.path / "cloud.json").read_text())
        assert raw["backup"]["backups"]["DATA"]["schema_revision"] == 95
        assert raw["backup"]["backups"]["DATA"]["schema_hash"] == "hash_95"

        await register.disconnect()
        await register.connect(user)

        loaded = await register.get_info()
        assert loaded.pieces[BackupFileType.DATA] == versioned
        assert loaded.pieces[BackupFileType.DATA].schema_revision == 95
        assert loaded.pieces[BackupFileType.DATA].schema_hash == "hash_95"

        legacy = _backup_info(dt=dt, schema_revision=None)
        await register.insert([legacy])

        raw_legacy = json.loads((user.path / "cloud.json").read_text())
        assert "schema_revision" not in raw_legacy["backup"]["backups"]["DATA"]
        assert "schema_hash" not in raw_legacy["backup"]["backups"]["DATA"]
        raw_legacy["backup"]["backups"]["DATA"]["version"] = 120005
        (user.path / "cloud.json").write_text(json.dumps(raw_legacy))

        await register.disconnect()
        await register.connect(user)
        loaded_legacy = await register.get_info()
        assert loaded_legacy.pieces[BackupFileType.DATA].schema_revision is None

    @pytest.mark.asyncio
    async def test_get_backups_serializes_version_and_outdated_app_status(
        self,
        client,
        cloud_register,
        backup_local_registry,
        backup_repository,
        backupable_ports,
    ):
        cloud_register.get_auth = AsyncMock(return_value=_auth())
        dt = datetime.now(timezone.utc) - timedelta(hours=1)
        local_info = _backup_info(BackupFileType.DATA, dt=dt, schema_revision=95)
        remote_info = _backup_info(BackupFileType.DATA, dt=dt, schema_revision=96)
        backup_local_registry.get_info = AsyncMock(
            return_value=BackupsInfo(pieces={BackupFileType.DATA: local_info})
        )
        backup_repository.get_info = AsyncMock(
            return_value=BackupsInfo(pieces={BackupFileType.DATA: remote_info})
        )
        backupable_ports[BackupFileType.DATA].get_last_updated = AsyncMock(
            return_value=dt - timedelta(minutes=5)
        )

        response = await client.get(GET_BACKUPS_URL)
        assert response.status_code == 200
        body = await response.get_json()
        data_piece = body["pieces"]["DATA"]
        assert data_piece["local"]["schema_revision"] == 95
        assert data_piece["remote"]["schema_revision"] == 96
        assert data_piece["status"] == SyncStatus.OUTDATED_APP.value

        cloud_register.decode_token = AsyncMock(
            return_value=CloudAuthTokenData(
                role=CloudUserRole.PLUS,
                email="test@example.com",
                permissions=ALL_PERMISSIONS,
            )
        )
        token_response = await client.get(
            GET_BACKUPS_URL,
            headers={"Cloud-Authorization": "Bearer onboarding-token"},
        )
        assert token_response.status_code == 200
        token_body = await token_response.get_json()
        assert token_body["pieces"]["DATA"]["remote"]["schema_revision"] == 96
        assert token_body["pieces"]["DATA"]["status"] == SyncStatus.OUTDATED_APP.value

    @pytest.mark.asyncio
    async def test_upload_serializes_version_in_response(
        self,
        client,
        cloud_register,
        backup_local_registry,
        backup_repository,
        backup_processor,
        backupable_ports,
    ):
        cloud_register.get_auth = AsyncMock(return_value=_auth())
        backup_local_registry.get_info = AsyncMock(return_value=BackupsInfo(pieces={}))
        backup_repository.get_info = AsyncMock(return_value=BackupsInfo(pieces={}))
        dt = datetime.now(timezone.utc)
        backupable_ports[BackupFileType.DATA].get_last_updated = AsyncMock(
            return_value=dt
        )
        backupable_ports[BackupFileType.DATA].export = AsyncMock(
            return_value=b"database-bytes"
        )
        backup_processor.compile = AsyncMock(
            return_value=BackupProcessResult(payload=b"encrypted", size=9)
        )
        backup_repository.upload = AsyncMock(side_effect=lambda params: params.pieces)

        response = await client.post(UPLOAD_URL, json={"types": ["DATA"]})
        assert response.status_code == 200
        body = await response.get_json()
        data_piece = body["pieces"]["DATA"]
        assert data_piece["local"]["schema_revision"] == 95
        assert data_piece["local"]["schema_hash"] == "hash_95"
        assert data_piece["remote"]["schema_revision"] == 95
        assert data_piece["remote"]["schema_hash"] == "hash_95"

    @pytest.mark.asyncio
    async def test_import_serializes_version_in_response(
        self,
        client,
        cloud_register,
        backup_local_registry,
        backup_repository,
        backup_processor,
        backupable_ports,
    ):
        cloud_register.get_auth = AsyncMock(return_value=_auth())
        local_dt = datetime.now(timezone.utc) - timedelta(hours=3)
        remote_dt = datetime.now(timezone.utc) - timedelta(hours=1)
        local_info = _backup_info(BackupFileType.DATA, dt=local_dt, schema_revision=90)
        remote_info = _backup_info(
            BackupFileType.DATA, dt=remote_dt, schema_revision=95
        )
        backup_local_registry.get_info = AsyncMock(
            return_value=BackupsInfo(pieces={BackupFileType.DATA: local_info})
        )
        backup_repository.get_info = AsyncMock(
            return_value=BackupsInfo(pieces={BackupFileType.DATA: remote_info})
        )
        backupable_ports[BackupFileType.DATA].get_last_updated = AsyncMock(
            return_value=local_dt - timedelta(minutes=10)
        )
        downloaded_piece = BackupTransferPiece(
            id=remote_info.id,
            protocol=1,
            date=remote_dt,
            type=BackupFileType.DATA,
            payload=b"encrypted",
            size=9,
            schema_revision=95,
        )
        backup_repository.download = AsyncMock(
            return_value=BackupPieces(pieces=[downloaded_piece])
        )
        backup_processor.decompile = AsyncMock(
            return_value=BackupProcessResult(payload=b"decrypted", size=9)
        )
        backupable_ports[BackupFileType.DATA].import_data = AsyncMock()

        response = await client.post(IMPORT_URL, json={"types": ["DATA"]})
        assert response.status_code == 200
        body = await response.get_json()
        data_piece = body["pieces"]["DATA"]
        assert data_piece["local"]["schema_revision"] == 95
        assert data_piece["remote"]["schema_revision"] == 95

    @pytest.mark.asyncio
    async def test_import_returns_409_with_details_when_remote_version_ahead(
        self,
        client,
        cloud_register,
        backup_local_registry,
        backup_repository,
        backupable_ports,
    ):
        cloud_register.get_auth = AsyncMock(return_value=_auth())
        local_dt = datetime.now(timezone.utc) - timedelta(hours=3)
        remote_dt = datetime.now(timezone.utc) - timedelta(hours=1)
        local_info = _backup_info(BackupFileType.DATA, dt=local_dt, schema_revision=95)
        remote_info = _backup_info(
            BackupFileType.DATA, dt=remote_dt, schema_revision=96
        )
        backup_local_registry.get_info = AsyncMock(
            return_value=BackupsInfo(pieces={BackupFileType.DATA: local_info})
        )
        backup_repository.get_info = AsyncMock(
            return_value=BackupsInfo(pieces={BackupFileType.DATA: remote_info})
        )
        backup_repository.download.reset_mock()

        response = await client.post(
            IMPORT_URL, json={"types": ["DATA"], "force": True}
        )
        assert response.status_code == 409
        body = await response.get_json()
        assert body["code"] == "UNSUPPORTED_BACKUP_VERSION"
        assert body["details"] == {
            "remote_schema_revision": 96,
        }
        backup_repository.download.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_import_returns_409_when_equal_revision_has_different_schema_hash(
        self,
        client,
        cloud_register,
        backup_local_registry,
        backup_repository,
    ):
        cloud_register.get_auth = AsyncMock(return_value=_auth())
        local_dt = datetime.now(timezone.utc) - timedelta(hours=3)
        remote_dt = datetime.now(timezone.utc) - timedelta(hours=1)
        local_info = _backup_info(
            BackupFileType.DATA, dt=local_dt, schema_revision=95, schema_hash="hash_95"
        )
        remote_info = _backup_info(
            BackupFileType.DATA,
            dt=remote_dt,
            schema_revision=95,
            schema_hash="hash_hotfix",
        )
        backup_local_registry.get_info = AsyncMock(
            return_value=BackupsInfo(pieces={BackupFileType.DATA: local_info})
        )
        backup_repository.get_info = AsyncMock(
            return_value=BackupsInfo(pieces={BackupFileType.DATA: remote_info})
        )
        backup_repository.download.reset_mock()

        response = await client.post(
            IMPORT_URL, json={"types": ["DATA"], "force": True}
        )
        assert response.status_code == 409
        body = await response.get_json()
        assert body["code"] == "UNSUPPORTED_BACKUP_VERSION"
        assert body["details"] == {
            "remote_schema_revision": 95,
            "remote_schema_hash": "hash_hotfix",
        }
        backup_repository.download.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_import_returns_503_when_backupable_raises_migration_ahead_of_time(
        self,
        client,
        cloud_register,
        backup_local_registry,
        backup_repository,
        backup_processor,
        backupable_ports,
    ):
        cloud_register.get_auth = AsyncMock(return_value=_auth())
        local_dt = datetime.now(timezone.utc) - timedelta(hours=3)
        remote_dt = datetime.now(timezone.utc) - timedelta(hours=1)
        local_info = _backup_info(BackupFileType.DATA, dt=local_dt)
        remote_info = _backup_info(BackupFileType.DATA, dt=remote_dt)
        backup_local_registry.get_info = AsyncMock(
            return_value=BackupsInfo(pieces={BackupFileType.DATA: local_info})
        )
        backup_repository.get_info = AsyncMock(
            return_value=BackupsInfo(pieces={BackupFileType.DATA: remote_info})
        )
        backupable_ports[BackupFileType.DATA].get_last_updated = AsyncMock(
            return_value=local_dt - timedelta(minutes=10)
        )
        downloaded_piece = BackupTransferPiece(
            id=remote_info.id,
            protocol=1,
            date=remote_dt,
            type=BackupFileType.DATA,
            payload=b"encrypted",
            size=9,
        )
        backup_repository.download = AsyncMock(
            return_value=BackupPieces(pieces=[downloaded_piece])
        )
        backup_processor.decompile = AsyncMock(
            return_value=BackupProcessResult(payload=b"decrypted", size=9)
        )
        backupable_ports[BackupFileType.DATA].import_data = AsyncMock(
            side_effect=MigrationAheadOfTime(
                "Database has migrations not present in this version: v99.0.0:0_future"
            )
        )

        response = await client.post(IMPORT_URL, json={"types": ["DATA"]})
        assert response.status_code == 503
        body = await response.get_json()
        assert body["code"] == "UNSUPPORTED_BACKUP_VERSION"
        assert "v99.0.0:0_future" in body["message"]

    @pytest.mark.asyncio
    async def test_import_returns_409_when_decompile_raises_unsupported_protocol(
        self,
        client,
        cloud_register,
        backup_local_registry,
        backup_repository,
        backup_processor,
        backupable_ports,
    ):
        cloud_register.get_auth = AsyncMock(return_value=_auth())
        local_dt = datetime.now(timezone.utc) - timedelta(hours=3)
        remote_dt = datetime.now(timezone.utc) - timedelta(hours=1)
        local_info = _backup_info(BackupFileType.DATA, dt=local_dt)
        remote_info = _backup_info(BackupFileType.DATA, dt=remote_dt)
        backup_local_registry.get_info = AsyncMock(
            return_value=BackupsInfo(pieces={BackupFileType.DATA: local_info})
        )
        backup_repository.get_info = AsyncMock(
            return_value=BackupsInfo(pieces={BackupFileType.DATA: remote_info})
        )
        backupable_ports[BackupFileType.DATA].get_last_updated = AsyncMock(
            return_value=local_dt - timedelta(minutes=10)
        )
        downloaded_piece = BackupTransferPiece(
            id=remote_info.id,
            protocol=99,
            date=remote_dt,
            type=BackupFileType.DATA,
            payload=b"encrypted",
            size=9,
        )
        backup_repository.download = AsyncMock(
            return_value=BackupPieces(pieces=[downloaded_piece])
        )
        backup_processor.decompile = AsyncMock(
            side_effect=UnsupportedBackupProtocol(99)
        )

        response = await client.post(IMPORT_URL, json={"types": ["DATA"]})
        assert response.status_code == 409
        body = await response.get_json()
        assert body["code"] == "UNSUPPORTED_BACKUP_PROTOCOL"


class TestBackupExceptionReporting:
    @pytest.mark.parametrize(
        "exc",
        [
            UnsupportedBackupVersion(remote_schema_revision=96),
            MigrationAheadOfTime("v99.0.0:0_future"),
            UnsupportedBackupProtocol(99),
        ],
    )
    def test_backup_version_and_protocol_exceptions_are_not_reportable(self, exc):
        assert is_reportable(exc) is False
