"""Coins kept by hand through the real use cases, on a migrated database: which
coin an entry is, what it is worth while it has no price and how the gains
timeline reads its cost and its transactions."""

from datetime import date, datetime
from uuid import uuid4

import pytest
from dateutil.tz import tzlocal

from domain.crypto import CryptoAsset, CryptoAssetDetails, CryptoCurrencyType
from domain.dezimal import Dezimal
from domain.external_integration import ExternalIntegrationId
from domain.fetch_record import DataSource
from domain.gains_timeline import GainsWarning
from domain.global_position import ProductType
from domain.transactions import CryptoCurrencyTx, Transactions, TxType
from tests.integration.use_cases.test_manual_holding_flow import (  # noqa: F401
    _by_day,
    env,
)

D = Dezimal
CONTRACT = "0x6982508145454Ce325dDbE47a25d4ec3d2311933"


def _coin(
    amount,
    value,
    cost=None,
    *,
    symbol="BTC",
    provider_id="bitcoin",
    provider="COINGECKO",
    currency="EUR",
    cost_currency="EUR",
    contract=None,
):
    return {
        "symbol": symbol,
        "name": symbol.title(),
        "amount": amount,
        "type": "TOKEN" if contract else "NATIVE",
        "market_value": value,
        "currency": currency,
        "contract_address": contract,
        "initial_investment": cost,
        "investment_currency": cost_currency if cost is not None else None,
        "crypto_asset": {
            "name": symbol.title(),
            "symbol": symbol,
            "icon_urls": ["https://icons.test/coin.png"],
            "external_ids": {provider: provider_id},
        },
    }


async def _save(env, day, *coins, entity_id=None):  # noqa: F811
    env.at(day)
    result = await env.save(
        {"CRYPTO": [{"assets": list(coins)}] if coins else []}, entity_id=entity_id
    )
    return result.entity_id


async def _coins(env, entity_id):  # noqa: F811
    wallet = await env.entry(entity_id, ProductType.CRYPTO)
    return wallet.assets


async def _timeline(env, entity_id, **query):  # noqa: F811
    return await env.timeline(entity_id, ProductType.CRYPTO, **query)


async def _record(env, entity_id, *txs):  # noqa: F811
    entity = await env.entities.get_by_id(entity_id)
    await env.transactions.save(
        Transactions(
            investment=[
                CryptoCurrencyTx(
                    id=uuid4(),
                    ref=f"tx-{index}-{day}",
                    name="Bitcoin",
                    amount=D(amount),
                    currency="EUR",
                    type=kind,
                    date=datetime.fromisoformat(f"{day}T12:00:00").replace(
                        tzinfo=tzlocal()
                    ),
                    entity=entity,
                    source=DataSource.MANUAL,
                    product_type=ProductType.CRYPTO,
                    currency_amount=D(quantity),
                    symbol=symbol,
                    price=D(amount) / D(quantity),
                    fees=D(0),
                    contract_address=contract,
                )
                for index, (kind, day, quantity, amount, symbol, contract) in enumerate(
                    txs
                )
            ]
        )
    )


@pytest.fixture(autouse=True)
def _details(env):  # noqa: F811
    async def details(provider_id, currencies, provider):
        return CryptoAssetDetails(
            name=f"{provider_id} details",
            symbol="PEPE" if "pepe" in provider_id else "BTC",
            platforms=[],
            provider=provider,
            provider_id=provider_id,
            price={},
            type=CryptoCurrencyType.NATIVE,
            icon_url=None,
        )

    env.crypto_info.get_asset_details.side_effect = details


class TestWhichCoinItIs:
    @pytest.mark.asyncio
    async def test_coins_sharing_a_symbol_are_told_apart(self, env):  # noqa: F811
        entity_id = await _save(
            env,
            "2025-03-01",
            _coin("10", "1", symbol="PEPE", provider_id="pepe"),
            _coin("10", "2", symbol="PEPE", provider_id="based-pepe"),
        )

        assert [
            asset.crypto_asset.external_ids for asset in await _coins(env, entity_id)
        ] == [{"COINGECKO": "pepe"}, {"COINGECKO": "based-pepe"}]

    @pytest.mark.asyncio
    async def test_a_coin_is_recorded_once(self, env):  # noqa: F811
        entity_id = await _save(env, "2025-03-01", _coin("1", "50000"))
        first = (await _coins(env, entity_id))[0].crypto_asset.id
        await _save(env, "2025-03-02", _coin("2", "100000"), entity_id=entity_id)

        assert (await _coins(env, entity_id))[0].crypto_asset.id == first

    @pytest.mark.asyncio
    async def test_the_same_id_of_another_provider_is_another_coin(
        self,
        env,  # noqa: F811
    ):
        entity_id = await _save(
            env,
            "2025-03-01",
            _coin("1", "1", symbol="AAA", provider_id="1", provider="COINMARKETCAP"),
            _coin("1", "1", symbol="AAA", provider_id="1"),
        )

        one, other = await _coins(env, entity_id)
        assert one.crypto_asset.external_ids == {"COINMARKETCAP": "1"}
        assert other.crypto_asset.external_ids == {"COINGECKO": "1"}

    @pytest.mark.asyncio
    async def test_a_coin_that_changed_its_symbol_keeps_the_record_of_each(
        self,
        env,  # noqa: F811
    ):
        for symbol in ("TON", "GRAM"):
            await env.crypto_assets.save(
                CryptoAsset(
                    id=uuid4(),
                    name=symbol,
                    symbol=symbol,
                    icon_urls=[],
                    external_ids={"COINGECKO": "the-open-network"},
                )
            )

        async def found(symbol):
            asset = await env.crypto_assets.get_by_external_id(
                ExternalIntegrationId.COINGECKO, "the-open-network", symbol
            )
            return asset.symbol

        assert await found("GRAM") == "GRAM"
        assert await found("TON") == "TON"
        assert await found("OTHER") == "TON"

    @pytest.mark.asyncio
    async def test_is_saved_while_its_provider_does_not_answer(
        self,
        env,  # noqa: F811
    ):
        env.crypto_info.get_asset_details.side_effect = TimeoutError()
        entity_id = await _save(
            env, "2025-03-01", _coin("1", "50", symbol="PEPE", provider_id="pepe")
        )

        coin = (await _coins(env, entity_id))[0].crypto_asset
        assert coin.external_ids == {"COINGECKO": "pepe"}
        assert coin.symbol == "PEPE"
        assert coin.icon_urls == ["https://icons.test/coin.png"]


class TestWithoutPrice:
    @pytest.mark.asyncio
    async def test_the_last_price_is_kept(self, env):  # noqa: F811
        entity_id = await _save(env, "2025-03-01", _coin("1", "50000", "40000"))
        await _save(
            env,
            "2025-03-05",
            _coin("2", None, "90000", currency=None),
            entity_id=entity_id,
        )

        coin = (await _coins(env, entity_id))[0]
        assert coin.market_value == D(100000)
        assert coin.currency == "EUR"
        by_day = _by_day(await _timeline(env, entity_id))
        assert by_day[date(2025, 3, 4)].value == D(50000)
        assert by_day[date(2025, 3, 5)].value == D(100000)

    @pytest.mark.asyncio
    async def test_it_lasts_over_several_saves(self, env):  # noqa: F811
        entity_id = await _save(env, "2025-03-01", _coin("1", "50000"))
        for day in ("2025-03-02", "2025-03-03", "2025-03-03"):
            await _save(env, day, _coin("3", None), entity_id=entity_id)

        assert (await _coins(env, entity_id))[0].market_value == D(150000)

    @pytest.mark.asyncio
    async def test_another_coin_with_its_symbol_lends_no_price(
        self,
        env,  # noqa: F811
    ):
        entity_id = await _save(
            env, "2025-03-01", _coin("10", "100", symbol="PEPE", provider_id="pepe")
        )
        await _save(
            env,
            "2025-03-02",
            _coin("10", None, symbol="PEPE", provider_id="based-pepe"),
            entity_id=entity_id,
        )

        assert (await _coins(env, entity_id))[0].market_value is None

    @pytest.mark.asyncio
    async def test_a_coin_that_never_had_one_stays_out(self, env):  # noqa: F811
        entity_id = await _save(
            env,
            "2025-03-01",
            _coin("1", "50000", "40000"),
            _coin("5", None, "10", symbol="PEPE", provider_id="pepe"),
        )

        last = (await _timeline(env, entity_id)).points[-1].metrics
        assert last.value == D(50000)
        assert last.net_contributions == D(40000)

    @pytest.mark.asyncio
    async def test_a_value_of_zero_is_respected(self, env):  # noqa: F811
        entity_id = await _save(env, "2025-03-01", _coin("1", "50000"))
        await _save(env, "2025-03-02", _coin("1", "0"), entity_id=entity_id)

        assert (await _coins(env, entity_id))[0].market_value == D(0)


class TestCostInAnotherCurrency:
    @pytest.mark.asyncio
    async def test_is_converted_from_its_own(self, env):  # noqa: F811
        # 1 EUR = 1.25 USD
        env.rates["EUR"] = {"USD": D("1.25")}
        entity_id = await _save(
            env,
            "2025-03-01",
            _coin("1", "75000", "50000", currency="USD", cost_currency="EUR"),
        )

        last = (await _timeline(env, entity_id)).points[-1].metrics
        assert last.value == D(60000)
        assert last.cost_basis == D(50000)
        assert last.net_contributions == D(50000)
        assert last.gain == D(10000)

    @pytest.mark.asyncio
    async def test_costs_of_one_coin_in_two_currencies_add_up(
        self,
        env,  # noqa: F811
    ):
        env.rates["EUR"] = {"USD": D("1.25")}
        entity_id = await _save(
            env,
            "2025-03-01",
            _coin("1", "60000", "50000"),
            _coin("1", "60000", "50000", cost_currency="USD"),
        )

        last = (await _timeline(env, entity_id)).points[-1].metrics
        assert last.value == D(120000)
        assert last.cost_basis == D(90000)
        assert last.net_contributions == D(90000)

    @pytest.mark.asyncio
    async def test_more_of_it_bought_later_contributes_its_cost(
        self,
        env,  # noqa: F811
    ):
        env.rates["EUR"] = {"USD": D("1.25")}
        entity_id = await _save(
            env, "2025-03-01", _coin("1", "50000", "50000", cost_currency="USD")
        )
        await _save(
            env,
            "2025-03-10",
            _coin("2", "100000", "112500", cost_currency="USD"),
            entity_id=entity_id,
        )
        await _record(
            env, entity_id, (TxType.BUY, "2025-03-10", "1", "50000", "BTC", None)
        )

        by_day = _by_day(await _timeline(env, entity_id))
        assert by_day[date(2025, 3, 9)].net_contributions == D(40000)
        assert by_day[date(2025, 3, 10)].net_contributions == D(90000)
        assert by_day[date(2025, 3, 10)].cost_basis == D(90000)


class TestSmallQuantities:
    @pytest.mark.asyncio
    async def test_a_purchase_recorded_twice_is_not_booked_twice(
        self,
        env,  # noqa: F811
    ):
        entity_id = await _save(env, "2025-03-01", _coin("0.1", "4000", "4000"))
        await _save(
            env, "2025-03-10", _coin("0.11", "4400", "4400"), entity_id=entity_id
        )
        buy = (TxType.BUY, "2025-03-10", "0.01", "400", "BTC", None)
        await _record(env, entity_id, buy, buy)

        result = await _timeline(env, entity_id)
        last = result.points[-1].metrics
        assert last.net_contributions == D(4400)
        assert last.gain == D(0)
        assert GainsWarning.UNRECONCILED_FLOWS in result.warnings


class TestKeysOfTheSameCoin:
    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "symbol,contract,tx_symbol,tx_contract",
        [
            ("BTC", None, "btc", None),
            ("PEPE", CONTRACT, "PEPE", CONTRACT.lower()),
            ("PEPE", CONTRACT.lower(), "PEPE", CONTRACT),
        ],
    )
    async def test_letter_case_does_not_split_it(
        self,
        env,  # noqa: F811
        symbol,
        contract,
        tx_symbol,
        tx_contract,
    ):
        entity_id = await _save(
            env,
            "2025-03-01",
            _coin("10", "500", "500", symbol=symbol, contract=contract),
        )
        await _record(
            env,
            entity_id,
            (TxType.BUY, "2025-02-01", "10", "500", tx_symbol, tx_contract),
        )

        result = await _timeline(env, entity_id)
        last = result.points[-1].metrics
        assert last.value == D(500)
        assert last.net_contributions == D(500)
        assert GainsWarning.UNRECONCILED_FLOWS not in result.warnings
