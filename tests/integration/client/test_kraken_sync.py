import json
from uuid import uuid4

import httpx
import pytest
import pytest_asyncio

from domain.dezimal import Dezimal
from domain.entity_login import EntityLoginParams, LoginResultCode
from domain.fetch_pointer import FetchPointerContext
from domain.fetch_result import FetchOptions
from domain.global_position import ProductType
from domain.native_entities import KRAKEN, get_native_by_id
from domain.public_keychain import PublicKeychain
from domain.transactions import TxType
from infrastructure.client.entity.exchange.kraken import kraken_client
from infrastructure.client.entity.exchange.kraken.kraken_client import KrakenClient
from infrastructure.client.entity.exchange.kraken.kraken_fetcher import KrakenFetcher
from infrastructure.client.http.http_session import HttpSession

TRADE = {
    "pair": "XBTEUR",
    "time": 1767312000.1234,
    "type": "buy",
    "price": "40000",
    "cost": "400",
    "fee": "1",
    "vol": "0.01",
}


@pytest_asyncio.fixture
async def public_cache():
    yield
    for read in (
        KrakenClient.get_assets,
        KrakenClient.get_pairs,
        KrakenClient.get_tickers,
    ):
        await read.cache.clear()


@pytest.mark.asyncio
async def test_kraken_spot_sync_and_incremental_refresh(monkeypatch, public_cache):
    metadata = {
        "Assets": {"XXBT": {"altname": "XBT"}, "ZEUR": {"altname": "EUR"}},
        "AssetPairs": {
            "XXBTZEUR": {"base": "XXBT", "quote": "ZEUR", "altname": "XBTEUR"}
        },
        "Ticker": {"XXBTZEUR": {"c": ["50000"]}},
    }
    history_requests = []

    def handle(request):
        endpoint = request.url.path.rsplit("/", 1)[-1]
        if endpoint in metadata:
            return httpx.Response(200, json={"error": [], "result": metadata[endpoint]})
        body = json.loads(request.content)
        if endpoint == "Balance":
            result = {"XXBT": "0.02", "XXBT.F": "0.01", "ZEUR": "100", "UNKNOWN": "1"}
        elif endpoint == "TradesHistory":
            history_requests.append(body)
            assert body["with_cursor"]
            if body.get("cursor") == "trade-page-2":
                result = {"trades": {"old": {**TRADE, "type": "sell"}}}
            else:
                result = {"trades": {"new": TRADE}, "cursor": {"next": "trade-page-2"}}
        else:
            assert endpoint == "Ledgers"
            history_requests.append(body)
            assert body["type"] == "deposit,withdrawal"
            result = {
                "ledger": {
                    "fiat-in": {
                        "type": "deposit",
                        "asset": "ZEUR",
                        "amount": "500",
                        "fee": "2",
                        "time": 1767312000,
                    },
                    "crypto-out": {
                        "type": "withdrawal",
                        "asset": "XXBT",
                        "amount": "-0.01",
                        "fee": "0.0001",
                        "time": 1767312000,
                    },
                }
            }
        return httpx.Response(200, json={"error": [], "result": result})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as http:
        monkeypatch.setattr(
            kraken_client, "get_http_session", lambda: HttpSession(http)
        )
        fetcher = KrakenFetcher()
        login = await fetcher.login(
            EntityLoginParams(
                credentials={"apiKey": "test-key", "secretKey": "c2VjcmV0"},
                keychain=PublicKeychain({}),
            )
        )
        assert login.code == LoginResultCode.CREATED
        position = await fetcher.global_position()
        assert position.entity == get_native_by_id(KRAKEN.id, KRAKEN.type)
        btc, unknown = position.products[ProductType.CRYPTO].entries[0].assets
        assert (btc.symbol, btc.amount, btc.market_value, btc.currency) == (
            "BTC",
            Dezimal("0.03"),
            Dezimal("1500"),
            "EUR",
        )
        assert unknown.market_value is None
        assert position.products[ProductType.ACCOUNT].entries[0].total == Dezimal("100")

        options = FetchOptions(pointer_context=FetchPointerContext(KRAKEN.id, uuid4()))
        txs = await fetcher.transactions(set(), options)
        buy, sell, withdrawal = txs.investment
        assert (buy.type, buy.symbol, buy.fees, buy.net_amount) == (
            TxType.BUY,
            "BTC",
            Dezimal("1"),
            Dezimal("401"),
        )
        assert buy.date.microsecond == 123400 and buy.date.utcoffset() is not None
        assert sell.type == TxType.SELL and sell.net_amount == Dezimal("399")
        assert withdrawal.type == TxType.TRANSFER_OUT
        assert withdrawal.currency_amount == Dezimal("0.0101")
        deposit = txs.account[0]
        assert deposit.type == TxType.INFLOW and deposit.net_amount == Dezimal("498")
        assert len(history_requests) == 3
        assert all("start" not in request for request in history_requests)

        refs = {tx.ref for tx in txs.account + txs.investment}
        incremental = await fetcher.transactions(refs, options)
        assert not incremental.investment and not incremental.account
        assert all(request["start"] > 0 for request in history_requests[3:])
