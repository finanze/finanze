import json
from contextlib import asynccontextmanager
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
        elif "with_cursor" not in body:
            result = {}  # the check of the permissions of the key
        elif endpoint == "TradesHistory":
            history_requests.append(body)
            if body.get("cursor") == "trade-page-2":
                result = {"trades": {"old": {**TRADE, "type": "sell"}}}
            else:
                result = {"trades": {"new": TRADE}, "cursor": {"next": "trade-page-2"}}
        else:
            assert endpoint == "Ledgers"
            history_requests.append(body)
            assert body["type"] == "deposit,withdrawal,sale"
            assert body["quote"] == {"asset": "EUR", "aclass": "currency"}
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
                        "quoted_amount": "-400",
                        "quoted_fee": "4",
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
        assert (withdrawal.currency, withdrawal.price) == ("EUR", Dezimal("40000"))
        assert (withdrawal.amount, withdrawal.fees, withdrawal.net_amount) == (
            Dezimal("404"),
            Dezimal("4"),
            Dezimal("400"),
        )
        deposit = txs.account[0]
        assert deposit.type == TxType.INFLOW and deposit.net_amount == Dezimal("498")
        assert len(history_requests) == 3
        assert all("start" not in request for request in history_requests)

        refs = {tx.ref for tx in txs.account + txs.investment}
        incremental = await fetcher.transactions(refs, options)
        assert not incremental.investment and not incremental.account
        assert all(request["start"] > 0 for request in history_requests[3:])


ASSETS = {
    code: {"altname": altname}
    for code, altname in {
        "XXBT": "XBT",
        "XETH": "ETH",
        "ETH2": "ETH2",
        "DOT": "DOT",
        "SOL": "SOL",
        "MATIC": "MATIC",
        "GAL": "GAL",
        "GALA": "GALA",
        "USDT": "USDT",
        "AUSD": "AUSD",
        "KFEE": "FEE",
        "ZEUR": "EUR",
        "ZUSD": "USD",
    }.items()
}
PAIRS = {
    "XXBTZEUR": {"base": "XXBT", "quote": "ZEUR", "altname": "XBTEUR"},
    "XETHZEUR": {"base": "XETH", "quote": "ZEUR", "altname": "ETHEUR"},
    "DOTEUR": {"base": "DOT", "quote": "ZEUR", "altname": "DOTEUR"},
    "SOLUSD": {"base": "SOL", "quote": "ZUSD", "altname": "SOLUSD"},
    "USDTAUSD": {"base": "USDT", "quote": "AUSD", "altname": "USDTAUSD"},
}
TOKENIZED_PAIRS = {"AAPLxUSD": {"base": "AAPLx", "quote": "ZUSD"}}


@pytest.fixture
def connect(monkeypatch, public_cache):
    """A logged in fetcher for an account with this content."""

    @asynccontextmanager
    async def connected(balances=None, trades=None, ledger=None):
        def handle(request):
            endpoint = request.url.path.rsplit("/", 1)[-1]
            tokenized = "tokenized_asset" in request.url.params.values()
            if endpoint == "Assets":
                result = {"AAPLx": {"altname": "AAPLx"}} if tokenized else ASSETS
            elif endpoint == "AssetPairs":
                result = TOKENIZED_PAIRS if tokenized else PAIRS
            elif endpoint == "Ticker":
                pairs = TOKENIZED_PAIRS if tokenized else PAIRS
                result = {pair: {"c": ["10"]} for pair in pairs}
            elif endpoint == "Balance":
                result = balances or {}
            elif endpoint == "TradesHistory":
                result = {"trades": trades or {}}
            else:
                result = {
                    "ledger": {
                        key: {"time": 1767312000, "refid": key, "fee": "0", **entry}
                        for key, entry in (ledger or {}).items()
                    }
                }
            return httpx.Response(200, json={"error": [], "result": result})

        async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as http:
            monkeypatch.setattr(
                kraken_client, "get_http_session", lambda: HttpSession(http)
            )
            fetcher = KrakenFetcher()
            await fetcher.login(
                EntityLoginParams(
                    credentials={"apiKey": "test-key", "secretKey": "c2VjcmV0"},
                    keychain=PublicKeychain({}),
                )
            )
            yield fetcher

    return connected


def _brief(tx):
    return (
        tx.type,
        tx.symbol,
        tx.currency_amount,
        tx.amount,
        tx.fees,
        tx.net_amount,
        tx.currency,
    )


@pytest.mark.asyncio
async def test_reads_trades_of_pairs_no_longer_listed(connect, caplog):
    names = ["MATICEUR", "XBTEUR.d", "GALAUSD", "AAPLxUSD", "GONEEUR"]
    trades = {name: {**TRADE, "pair": name} for name in names}

    async with connect(trades=trades) as fetcher:
        txs = await fetcher.transactions(set(), FetchOptions())

    assert [(tx.ref, tx.name) for tx in txs.investment] == [
        ("trade:MATICEUR", "MATIC/EUR"),
        ("trade:XBTEUR.d", "BTC/EUR"),
        ("trade:GALAUSD", "GALA/USD"),
        ("trade:AAPLxUSD", "AAPLx/USD"),
    ]
    assert "unrecognized pairs: GONEEUR" in caplog.text


@pytest.mark.asyncio
async def test_reads_what_is_bought_and_sold_in_the_app(connect):
    ledger = {
        # 500 EUR and 5 of fee for 0.01 BTC
        "s1": {"type": "spend", "asset": "ZEUR", "amount": "-500", "fee": "5"},
        "r1": {"type": "receive", "asset": "XXBT", "amount": "0.01"},
        # 2 ETH and 0.02 of fee for 6000 USD
        "s2": {"type": "spend", "asset": "XETH", "amount": "-2", "fee": "0.02"},
        "r2": {"type": "receive", "asset": "ZUSD", "amount": "6000", "fee": "10"},
        "s3": {"type": "spend", "asset": "ZEUR", "amount": "-100"},
        "r3": {"type": "receive", "asset": "ZUSD", "amount": "110"},
    }
    for key, entry in ledger.items():
        entry["refid"] = key[1]

    async with connect(ledger=ledger) as fetcher:
        txs = await fetcher.transactions(set(), FetchOptions())
        again = await fetcher.transactions({"ledger:r1", "ledger:s2"}, FetchOptions())

    assert [(tx.ref, tx.name, *_brief(tx)) for tx in txs.investment] == [
        (
            "ledger:r1",
            "BTC/EUR",
            TxType.BUY,
            "BTC",
            Dezimal("0.01"),
            Dezimal("500"),
            Dezimal("5"),
            Dezimal("505"),
            "EUR",
        ),
        (
            "ledger:s2",
            "ETH/USD",
            TxType.SELL,
            "ETH",
            Dezimal("2.02"),
            Dezimal("6060"),
            Dezimal("70"),
            Dezimal("5990"),
            "USD",
        ),
    ]
    assert not txs.account
    assert not again.investment


@pytest.mark.asyncio
async def test_values_each_side_of_a_change_between_coins(connect):
    ledger = {
        "s1": {"type": "spend", "asset": "USDT", "amount": "-1000"},
        "r1": {"type": "receive", "asset": "XXBT", "amount": "0.02"},
        # small balances swept into one coin
        "s2": {"type": "spend", "asset": "DOT", "amount": "-1"},
        "s3": {"type": "spend", "asset": "SOL", "amount": "-1"},
        "r2": {"type": "receive", "asset": "XXBT", "amount": "0.001"},
    }
    values = {"s1": "-900", "r1": "890", "s2": "-5", "s3": "-40", "r2": "44"}
    for key, entry in ledger.items():
        entry.update(refid="1" if key[1] == "1" else "2", quoted_amount=values[key])

    async with connect(ledger=ledger) as fetcher:
        txs = await fetcher.transactions(set(), FetchOptions())

    assert [
        (tx.type, tx.symbol, tx.currency_amount, tx.amount, tx.currency)
        for tx in txs.investment
    ] == [
        (TxType.SELL, "USDT", Dezimal("1000"), Dezimal("900"), "EUR"),
        (TxType.BUY, "BTC", Dezimal("0.02"), Dezimal("890"), "EUR"),
        (TxType.SELL, "DOT", Dezimal("1"), Dezimal("5"), "EUR"),
        (TxType.SELL, "SOL", Dezimal("1"), Dezimal("40"), "EUR"),
        (TxType.BUY, "BTC", Dezimal("0.001"), Dezimal("44"), "EUR"),
    ]


@pytest.mark.asyncio
async def test_moves_coins_without_a_known_value(connect):
    ledger = {
        "in": {"type": "deposit", "asset": "MATIC", "amount": "10"},
        "spent": {"type": "spend", "asset": "MATIC", "amount": "-10", "refid": "1"},
        "got": {"type": "receive", "asset": "GAL", "amount": "3", "refid": "1"},
        "credits": {"type": "deposit", "asset": "KFEE", "amount": "500"},
    }

    async with connect(ledger=ledger) as fetcher:
        txs = await fetcher.transactions(set(), FetchOptions())

    assert [(tx.name, tx.type, tx.currency_amount) for tx in txs.investment] == [
        ("Kraken deposit", TxType.TRANSFER_IN, Dezimal("10")),
        ("Kraken spend", TxType.TRANSFER_OUT, Dezimal("10")),
        ("Kraken receive", TxType.TRANSFER_IN, Dezimal("3")),
    ]
    assert {(tx.amount, tx.price, tx.currency) for tx in txs.investment} == {
        (Dezimal(0), Dezimal(0), "EUR")
    }


@pytest.mark.asyncio
@pytest.mark.parametrize("already_synced", [set(), {"ledger:out", "ledger:cash-in"}])
async def test_a_failed_transfer_is_undone(connect, already_synced):
    ledger = {
        "out": {
            "type": "withdrawal",
            "asset": "XXBT",
            "amount": "-0.5",
            "fee": "0.001",
            "quoted_amount": "-20000",
        },
        "back": {
            "type": "withdrawal",
            "asset": "XXBT",
            "amount": "0.5",
            "fee": "-0.001",
            "quoted_amount": "20000",
        },
        "cash-in": {"type": "deposit", "asset": "ZEUR", "amount": "300"},
        "cash-back": {"type": "deposit", "asset": "ZEUR", "amount": "-300"},
    }

    async with connect(ledger=ledger) as fetcher:
        txs = await fetcher.transactions(already_synced, FetchOptions())

    coins, cash = txs.investment, txs.account
    back, refund = coins[-1], cash[-1]
    assert (back.name, back.type) == ("Kraken withdrawal returned", TxType.TRANSFER_IN)
    assert (refund.name, refund.type) == ("Kraken deposit returned", TxType.OUTFLOW)
    assert (back.currency_amount, back.net_amount) == (
        Dezimal("0.501"),
        Dezimal("20000"),
    )
    assert refund.net_amount == Dezimal("300")
    if already_synced:
        assert len(coins) == len(cash) == 1
    else:
        assert coins[0].currency_amount == back.currency_amount
        assert coins[0].net_amount == back.net_amount
        assert cash[0].net_amount == refund.net_amount


@pytest.mark.asyncio
async def test_joins_the_balances_of_an_asset(connect):
    balances = {
        "ZEUR": "100",
        "EUR.HOLD": "50",
        "EUR.M": "5",
        "DOT": "1",
        "DOT.S": "2",
        "DOT28.S": "3",
        "DOT.P": "4",
        "XETH": "1",
        "ETH2.S": "2",
        "XBT.F": "1",
        "KFEE": "5000",
        "AAPLx.T": "2",
        "SOL": "0",
    }

    async with connect(balances=balances) as fetcher:
        position = await fetcher.global_position()

    (cash,) = position.products[ProductType.ACCOUNT].entries
    assert (cash.currency, cash.total) == ("EUR", Dezimal("155"))
    assets = position.products[ProductType.CRYPTO].entries[0].assets
    assert [(a.symbol, a.amount, a.market_value, a.currency) for a in assets] == [
        ("DOT", Dezimal("10"), Dezimal("100"), "EUR"),
        ("ETH", Dezimal("3"), Dezimal("30"), "EUR"),
        ("BTC", Dezimal("1"), Dezimal("10"), "EUR"),
        ("AAPLx", Dezimal("2"), Dezimal("20"), "USD"),
    ]
