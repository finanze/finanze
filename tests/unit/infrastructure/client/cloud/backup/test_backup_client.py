from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import httpx
import pytest
import pytest_asyncio

from domain.backup import (
    BackupDownloadParams,
    BackupFileType,
    BackupInfoParams,
    BackupPieces,
    BackupTransferPiece,
    BackupUploadParams,
)
from domain.cloud_auth import CloudAuthData, CloudAuthToken, CloudUserRole
from domain.exception.exceptions import (
    CloudAccessBlocked,
    PermissionDenied,
    TooManyRequests,
)
from infrastructure.client.cloud.backup.backup_client import BackupClient
from infrastructure.client.http.http_response import HttpResponse

AUTH = CloudAuthData(
    role=CloudUserRole.PLUS,
    permissions=[],
    token=CloudAuthToken("access", "refresh", "Bearer", 0),
    email="user@example.com",
)
BLOCK_PAGE = (
    "<html><body>Sorry, you have been blocked. Your IP: 203.0.113.7</body></html>"
)


@pytest_asyncio.fixture(autouse=True)
async def _clear_cache():
    await BackupClient.get_info.cache.clear()
    yield
    await BackupClient.get_info.cache.clear()


async def _upload(client):
    piece = BackupTransferPiece(
        id=uuid4(),
        protocol=1,
        date=datetime(2026, 1, 1, tzinfo=timezone.utc),
        type=BackupFileType.DATA,
        payload=b"data",
        size=4,
    )
    await client.upload(BackupUploadParams(pieces=BackupPieces([piece]), auth=AUTH))


async def _download(client):
    await client.download(BackupDownloadParams(types=[BackupFileType.DATA], auth=AUTH))


async def _get_info(client):
    await client.get_info(BackupInfoParams(auth=AUTH))


def _client(status, **response):
    http_response = HttpResponse(
        httpx.Response(
            status, request=httpx.Request("GET", "https://cloud.test"), **response
        )
    )
    client = BackupClient(MagicMock())
    client._session = MagicMock(
        get=AsyncMock(return_value=http_response),
        post=AsyncMock(return_value=http_response),
    )
    return client


@pytest.mark.parametrize("operation", [_upload, _download, _get_info])
class TestRejectedRequests:
    @pytest.mark.asyncio
    async def test_block_page_means_the_connection_was_rejected(
        self, operation, caplog
    ):
        client = _client(403, text=BLOCK_PAGE, headers={"CF-RAY": "ray-1-MAD"})

        with pytest.raises(CloudAccessBlocked):
            await operation(client)

        assert "ray-1-MAD" in caplog.text
        assert "203.0.113.7" not in caplog.text

    @pytest.mark.asyncio
    async def test_api_answer_means_the_user_lacks_permission(self, operation):
        with pytest.raises(PermissionDenied):
            await operation(_client(403, json={"error": "forbidden"}))

    @pytest.mark.asyncio
    async def test_rate_limit(self, operation):
        with pytest.raises(TooManyRequests):
            await operation(_client(429))

    @pytest.mark.asyncio
    async def test_other_failures_are_kept(self, operation):
        with pytest.raises(httpx.HTTPStatusError):
            await operation(_client(500))
