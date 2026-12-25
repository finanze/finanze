from pathlib import Path
from unittest.mock import AsyncMock

import pytest

from domain.exception.exceptions import CryptoAssetsUnavailable
from infrastructure.controller.config import quart
from infrastructure.controller.routes.search_crypto_assets import search_crypto_assets


@pytest.mark.asyncio
async def test_unavailable_list_maps_to_503():
    use_case = AsyncMock()
    use_case.execute.side_effect = CryptoAssetsUnavailable()
    app = quart(Path("."))

    @app.route("/assets/crypto")
    async def route():
        return await search_crypto_assets(use_case)

    response = await app.test_client().get("/assets/crypto?symbol=BTC")

    assert response.status_code == 503
    assert (await response.get_json())["code"] == "CRYPTO_ASSETS_UNAVAILABLE"
