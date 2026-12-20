"""The transactions of coins kept by hand: purchases, sales and units received
without paying, through the real use cases on a migrated database."""

from datetime import date, timedelta
from random import Random
from unittest.mock import AsyncMock

import pytest
from dateutil.tz import tzlocal

from domain.dezimal import Dezimal
from domain.exchange_rate import HistoricExchangeRates, HistoricExchangeRateSeries
from domain.fetch_record import DataSource
from domain.gains_timeline import GainsQuality, GainsWarning
from domain.global_position import ProductType
from domain.manual_entry_options import ManualPurchase
from domain.manual_holdings import (
    CompleteManualHistoryRequest,
    InvalidManualTrade,
    InvalidManualTradeReason,
    ManualHoldingRequest,
    TradeManualPositionRequest,
)
from domain.transactions import (
    AddManualTransactionRequest,
    HoldingTransactionsFilter,
    TransactionQueryRequest,
    TxType,
    UpdateManualTransactionRequest,
)
from infrastructure.controller.mappers.transaction_mapper import (
    map_manual_transaction,
)
from tests.integration.use_cases.test_manual_crypto_flow import (  # noqa: F401
    CONTRACT,
    _coin,
    _coins,
    _details,
    _timeline,
)
from tests.integration.use_cases.test_manual_holding_flow import (  # noqa: F401
    _stock,
    env,
)

D = Dezimal
CRYPTO = ProductType.CRYPTO


def _day(value):
    return date.fromisoformat(value) if isinstance(value, str) else value


async def _save(env, day, *coins, entity_id=None, **extra):  # noqa: F811
    env.at(str(day))
    return await env.save(
        {"CRYPTO": [{"assets": list(coins)}]}, entity_id=entity_id, **extra
    )


async def _txs(env, entity_id):  # noqa: F811
    stored = await env.transactions.get_by_entity_and_source(
        entity_id, DataSource.MANUAL
    )
    return sorted(stored.investment, key=lambda tx: tx.date)


def _brief(txs):
    return [
        (
            tx.type,
            tx.date.astimezone(tzlocal()).date().isoformat(),
            tx.currency_amount,
            tx.amount,
            tx.currency,
        )
        for tx in txs
    ]


async def _trade(
    env,  # noqa: F811
    entity_id,
    kind,
    day,
    shares,
    price="0",
    *,
    fees="0",
    preview=False,
    index=0,
    amount=None,
):
    entry = (await _coins(env, entity_id))[index]
    return await env.trade.execute(
        TradeManualPositionRequest(
            entity_id=entity_id,
            product_type=CRYPTO,
            entry_id=entry.id,
            kind=kind,
            date=_day(day),
            shares=D(shares),
            price=D(price),
            fees=D(fees),
            preview=preview,
            amount=D(amount) if amount is not None else None,
        )
    )


async def _last(env, entity_id, day):  # noqa: F811
    result = await _timeline(env, entity_id, to_date=_day(day))
    assert GainsWarning.UNRECONCILED_FLOWS not in result.warnings
    assert GainsWarning.ORPHAN_SELLS not in result.warnings
    assert result.quality != GainsQuality.DEGRADED
    return result.points[-1].metrics


def _rates(usd_per_eur):
    provider = AsyncMock()
    days = sorted(_day(day) for day in usd_per_eur)
    provider.get_historic_rates.return_value = HistoricExchangeRates(
        series={
            "USD": HistoricExchangeRateSeries(
                days=tuple(days),
                units_per_eur=tuple(D(usd_per_eur[str(day)]) for day in days),
            )
        }
    )
    return provider


def _figures(entry):
    return entry.amount, entry.initial_investment, entry.market_value


class TestAddingACoin:
    @pytest.mark.asyncio
    async def test_with_purchases_and_units_received(self, env):  # noqa: F811
        created = await _save(
            env,
            "2025-03-01",
            {
                **_coin("1.5", "120000", "60010"),
                "tx_options": {
                    "purchases": [
                        {
                            "date": "2025-01-10",
                            "shares": "1",
                            "price": "60000",
                            "fees": "10",
                        },
                        {"date": "2025-02-10", "shares": "0.5", "received": True},
                    ]
                },
            },
        )

        assert len(created.transactions.created) == 2
        assert _brief(await _txs(env, created.entity_id)) == [
            (TxType.BUY, "2025-01-10", D(1), D(60000), "EUR"),
            (TxType.REWARD, "2025-02-10", D("0.5"), D(0), "EUR"),
        ]
        last = await _last(env, created.entity_id, "2025-03-01")
        assert last.value == D(120000)
        assert last.net_contributions == D(60010)
        assert last.gain == D(59990)

    @pytest.mark.asyncio
    async def test_paid_in_dollars_and_valued_in_euros(self, env):  # noqa: F811
        env.rates.update({"EUR": {"USD": D(2)}, "USD": {"EUR": D("0.5")}})
        created = await _save(
            env,
            "2025-03-01",
            {
                **_coin("1", "60000", "100000", cost_currency="USD"),
                "tx_options": {
                    "purchases": [
                        {"date": "2025-01-10", "shares": "1", "price": "100000"}
                    ]
                },
            },
        )

        assert _brief(await _txs(env, created.entity_id)) == [
            (TxType.BUY, "2025-01-10", D(1), D(100000), "USD")
        ]
        last = await _last(env, created.entity_id, "2025-03-01")
        assert (last.value, last.net_contributions) == (D(60000), D(50000))

    @pytest.mark.asyncio
    async def test_purchases_cannot_add_up_to_more_than_it_has(self, env):  # noqa: F811
        with pytest.raises(InvalidManualTrade) as error:
            await _save(
                env,
                "2025-03-01",
                {
                    **_coin("0.00000001", "1", "1"),
                    "tx_options": {
                        "purchases": [
                            {"date": "2025-01-10", "shares": "0.00000002", "price": "1"}
                        ]
                    },
                },
            )
        assert error.value.reason == InvalidManualTradeReason.PURCHASES_EXCEED_SHARES

    @pytest.mark.asyncio
    async def test_without_purchases_records_nothing(self, env):  # noqa: F811
        created = await _save(env, "2025-03-01", _coin("1", "60000", "50000"))
        assert await _txs(env, created.entity_id) == []

    @pytest.mark.asyncio
    async def test_a_token_is_followed_by_its_contract(self, env):  # noqa: F811
        created = await _save(
            env,
            "2025-03-01",
            {
                **_coin("100", "10", "5", symbol="PEPE", contract=CONTRACT),
                "tx_options": {
                    "purchases": [
                        {"date": "2025-01-10", "shares": "100", "price": "0.05"}
                    ]
                },
            },
        )
        assert (await _last(env, created.entity_id, "2025-03-01")).gain == D(5)
        found = await env.transactions.get_by_filters(
            TransactionQueryRequest(
                holding=HoldingTransactionsFilter(CRYPTO, CONTRACT.lower())
            )
        )
        assert len(found) == 1


class TestTrading:
    async def _bought(self, env):  # noqa: F811
        created = await _save(
            env,
            "2025-03-01",
            {
                **_coin("2", "100000", "60000"),
                "tx_options": {
                    "purchases": [
                        {"date": "2025-01-10", "shares": "1", "price": "20000"},
                        {"date": "2025-02-10", "shares": "1", "price": "40000"},
                    ]
                },
            },
        )
        return created.entity_id

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "kind,shares,price,fees,expected",
        [
            (TxType.BUY, "0.5", "50000", "25", (D("2.5"), D(85025), D(125000))),
            (TxType.SELL, "1.5", "50000", "10", (D("0.5"), D(20000), D(25000))),
            (TxType.REWARD, "0.001", "50000", "0", (D("2.001"), D(60000), D(100050))),
        ],
    )
    async def test_the_save_does_what_the_preview_said(
        self,
        env,  # noqa: F811
        kind,
        shares,
        price,
        fees,
        expected,
    ):
        entity_id = await self._bought(env)
        env.at("2025-03-10")
        preview = await _trade(
            env, entity_id, kind, "2025-03-10", shares, price, fees=fees, preview=True
        )
        assert len(await _txs(env, entity_id)) == 2

        saved = await _trade(
            env, entity_id, kind, "2025-03-10", shares, price, fees=fees
        )

        entry = (await _coins(env, entity_id))[0]
        assert _figures(entry) == expected
        for result in (preview, saved):
            assert (
                result.shares,
                result.initial_investment,
                result.market_value,
            ) == expected
        assert saved.entry_id == entry.id
        assert len(await _txs(env, entity_id)) == 3

    @pytest.mark.asyncio
    async def test_selling_takes_the_oldest_units_first(self, env):  # noqa: F811
        entity_id = await self._bought(env)
        env.at("2025-03-10")
        sold = await _trade(
            env, entity_id, TxType.SELL, "2025-03-10", "1", "50000", fees="10"
        )
        assert (sold.cost_sold, sold.proceeds, sold.realized_gain) == (
            D(20000),
            D(49990),
            D(29990),
        )

    @pytest.mark.asyncio
    async def test_what_was_received_cost_nothing_when_sold(self, env):  # noqa: F811
        created = await _save(
            env,
            "2025-03-01",
            {
                **_coin("1", "50000", "0"),
                "tx_options": {
                    "purchases": [
                        {"date": "2025-02-10", "shares": "1", "received": True}
                    ]
                },
            },
        )
        env.at("2025-03-10")
        sold = await _trade(
            env, created.entity_id, TxType.SELL, "2025-03-10", "0.5", "50000"
        )
        assert (sold.cost_sold, sold.realized_gain) == (D(0), D(25000))
        last = await _last(env, created.entity_id, "2025-03-10")
        assert (last.net_contributions, last.gain) == (D(-25000), D(50000))

    @pytest.mark.asyncio
    async def test_selling_all_of_it_closes_the_holding(self, env):  # noqa: F811
        entity_id = await self._bought(env)
        env.at("2025-03-10")
        sold = await _trade(env, entity_id, TxType.SELL, "2025-03-10", "2", "50000")

        assert sold.closes_position and sold.entry_id is None
        assert await env.entry(entity_id, CRYPTO) is None
        assert (await _last(env, entity_id, "2025-03-10")).gain == D(40000)

    @pytest.mark.asyncio
    async def test_a_satoshi_more_than_held_cannot_be_sold(
        self,
        env,  # noqa: F811
    ):
        entity_id = await self._bought(env)
        env.at("2025-03-10")
        with pytest.raises(InvalidManualTrade) as error:
            await _trade(
                env, entity_id, TxType.SELL, "2025-03-10", "2.00000001", "50000"
            )
        assert error.value.reason == InvalidManualTradeReason.MORE_THAN_HELD

    @pytest.mark.asyncio
    async def test_a_trade_keeps_the_quote_the_coin_had(self, env):  # noqa: F811
        entity_id = await self._bought(env)
        env.at("2025-03-10")
        bought = await _trade(env, entity_id, TxType.BUY, "2025-03-10", "2", "90000")
        assert bought.market_value == D(200000)

    @pytest.mark.asyncio
    async def test_unknown_cost_stays_unknown(self, env):  # noqa: F811
        created = await _save(env, "2025-03-01", _coin("1", "50000"))
        env.at("2025-03-10")
        for kind, price in (
            (TxType.BUY, "50000"),
            (TxType.REWARD, "0"),
            (TxType.SELL, "50000"),
        ):
            await _trade(env, created.entity_id, kind, "2025-03-10", "0.5", price)
            entry = (await _coins(env, created.entity_id))[0]
            assert entry.initial_investment is None
            assert entry.average_buy_price is None
        sale = await _trade(
            env,
            created.entity_id,
            TxType.SELL,
            "2025-03-10",
            "0.1",
            "50000",
            preview=True,
        )
        assert sale.realized_gain is None and sale.cost_sold is None
        assert sale.proceeds == D(5000)

    @pytest.mark.asyncio
    async def test_a_coin_without_any_currency_asks_for_one(self, env):  # noqa: F811
        created = await _save(
            env, "2025-03-01", _coin("1", None, currency=None, symbol="NOPE")
        )
        env.at("2025-03-10")
        with pytest.raises(InvalidManualTrade) as error:
            await _trade(
                env, created.entity_id, TxType.BUY, "2025-03-10", "1", "5", index=0
            )
        assert error.value.reason == InvalidManualTradeReason.MISSING_CURRENCY

    @pytest.mark.asyncio
    async def test_the_same_coin_kept_twice_moves_only_the_one_traded(
        self,
        env,  # noqa: F811
    ):
        created = await _save(
            env,
            "2025-03-01",
            _coin("1", "50000", "10000"),
            _coin("3", "150000", "90000"),
        )
        entity_id = created.entity_id
        env.at("2025-03-10")
        await _trade(env, entity_id, TxType.SELL, "2025-03-10", "1", "50000", index=1)
        await _trade(env, entity_id, TxType.REWARD, "2025-03-10", "0.5", index=0)

        assert [_figures(entry) for entry in await _coins(env, entity_id)] == [
            (D("1.5"), D(10000), D(75000)),
            (D(2), D(60000), D(100000)),
        ]
        last = await _last(env, entity_id, "2025-03-10")
        assert last.value == D(175000)
        # 200000 at the start, as what nothing explains enters at its cost
        assert last.net_contributions == D(50000)

    @pytest.mark.asyncio
    async def test_only_coins_are_received(self, env):  # noqa: F811
        env.at("2025-03-01")
        created = await env.save({"STOCK_ETF": [_stock("1", "50", "50")]})
        env.at("2025-03-10")
        entry = await env.entry(created.entity_id)
        with pytest.raises(InvalidManualTrade) as error:
            await env.trade.execute(
                TradeManualPositionRequest(
                    entity_id=created.entity_id,
                    product_type=ProductType.STOCK_ETF,
                    entry_id=entry.id,
                    kind=TxType.REWARD,
                    date=date(2025, 3, 10),
                    shares=D(1),
                    price=D(0),
                )
            )
        assert error.value.reason == InvalidManualTradeReason.REWARD_NOT_ALLOWED


class TestChangingTheAmount:
    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "change,amount,expected",
        [
            ({"kind": "REWARD", "date": "2025-03-05"}, "1.2", (TxType.REWARD, D(0))),
            (
                {"kind": "TRADE", "date": "2025-03-05", "price": "50000"},
                "1.2",
                (TxType.BUY, D(10000)),
            ),
            (
                {"kind": "TRADE", "date": "2025-03-05", "price": "50000"},
                "0.8",
                (TxType.SELL, D(10000)),
            ),
            ({"kind": "CORRECTION"}, "1.2", None),
        ],
    )
    async def test_records_what_it_was(self, env, change, amount, expected):  # noqa: F811
        created = await _save(env, "2025-03-01", _coin("1", "50000", "50000"))
        entry = (await _coins(env, created.entity_id))[0]
        await _save(
            env,
            "2025-03-10",
            {
                **_coin(amount, "50000", "50000"),
                "id": str(entry.id),
                "tx_options": {"share_change": change},
            },
            entity_id=created.entity_id,
        )

        txs = await _txs(env, created.entity_id)
        assert [(tx.type, tx.amount) for tx in txs] == ([expected] if expected else [])
        await _last(env, created.entity_id, "2025-03-10")

    @pytest.mark.asyncio
    async def test_fewer_units_are_never_a_reward(self, env):  # noqa: F811
        created = await _save(env, "2025-03-01", _coin("1", "50000", "50000"))
        entry = (await _coins(env, created.entity_id))[0]
        with pytest.raises(InvalidManualTrade) as error:
            await _save(
                env,
                "2025-03-10",
                {
                    **_coin("0.5", "25000", "50000"),
                    "id": str(entry.id),
                    "tx_options": {
                        "share_change": {"kind": "REWARD", "date": "2025-03-05"}
                    },
                },
                entity_id=created.entity_id,
            )
        assert error.value.reason == InvalidManualTradeReason.REWARD_NOT_ALLOWED


class TestCompletingTheHistory:
    @pytest.mark.asyncio
    async def test_with_purchases_and_rewards_that_explain_all_of_it(
        self,
        env,  # noqa: F811
    ):
        created = await _save(env, "2025-03-01", _coin("1", "50000"))
        entity_id = created.entity_id
        env.at("2025-03-10")
        entry = (await _coins(env, entity_id))[0]
        request = dict(
            entity_id=entity_id,
            product_type=CRYPTO,
            entry_id=entry.id,
            purchases=[
                ManualPurchase(date(2025, 1, 10), D("0.9"), D(30000), D(5)),
                ManualPurchase(date(2025, 2, 10), D("0.1"), D(40000), received=True),
            ],
            update_cost=True,
        )
        preview = await env.history.execute(
            CompleteManualHistoryRequest(**request, preview=True)
        )
        assert preview.explains_everything and preview.can_update_cost
        assert (preview.cost, preview.current_cost) == (D(27005), None)

        await env.history.execute(CompleteManualHistoryRequest(**request))

        assert _figures((await _coins(env, entity_id))[0]) == (
            D(1),
            D(27005),
            D(50000),
        )
        last = await _last(env, entity_id, "2025-03-10")
        assert (last.net_contributions, last.gain) == (D(27005), D(22995))

    @pytest.mark.asyncio
    async def test_the_lots_tell_what_was_received(self, env):  # noqa: F811
        created = await _save(env, "2025-03-01", _coin("1", "50000", "30000"))
        env.at("2025-03-10")
        entity_id = created.entity_id
        await _trade(env, entity_id, TxType.REWARD, "2025-03-10", "0.5", "50000")
        entry = (await _coins(env, entity_id))[0]
        lots = await env.lots.execute(ManualHoldingRequest(entity_id, CRYPTO, entry.id))
        assert [(lot.shares, lot.cost, lot.received) for lot in lots.lots] == [
            (D(1), D(30000), False),
            (D("0.5"), D(0), True),
        ]
        (summary,) = await env.summary.execute(CRYPTO)
        assert summary.can_complete_history
        assert len(summary.transaction_ids) == 1


class TestEditingTransactions:
    def _body(self, entity_id, kind, day, quantity, price, currency="EUR"):
        return {
            "ref": "typed",
            "name": "Bitcoin",
            "symbol": "btc",
            "currency": currency,
            "type": kind,
            "date": f"{day}T12:00:00",
            "entity_id": str(entity_id),
            "product_type": "CRYPTO",
            "currency_amount": quantity,
            "price": price,
            "amount": str(D(quantity) * D(price)),
            "fees": "0",
        }

    @pytest.mark.asyncio
    async def test_deleting_everything_added_leaves_it_as_it_was(
        self,
        env,  # noqa: F811
    ):
        created = await _save(env, "2025-03-01", _coin("1", "50000", "30000"))
        entity_id = created.entity_id
        before = _figures((await _coins(env, entity_id))[0])
        env.at("2025-03-10")
        ids = []
        for kind, shares, price in (
            (TxType.REWARD, "0.25", "50000"),
            (TxType.BUY, "0.75", "48000"),
            (TxType.REWARD, "0.00000123", "0"),
        ):
            result = await _trade(env, entity_id, kind, "2025-03-10", shares, price)
            ids.extend(result.transactions.created)

        for tx_id in (ids[1], ids[0], ids[2]):
            await env.delete_tx.execute(tx_id, adjust_position=True)

        assert await _txs(env, entity_id) == []
        assert _figures((await _coins(env, entity_id))[0]) == before

    @pytest.mark.asyncio
    async def test_a_purchase_that_turns_out_to_be_a_reward(self, env):  # noqa: F811
        created = await _save(env, "2025-03-01", _coin("1", "50000", "30000"))
        entity_id = created.entity_id
        env.at("2025-03-10")
        bought = await _trade(env, entity_id, TxType.BUY, "2025-03-10", "1", "50000")
        tx_id = bought.transactions.created[0]

        await env.update_tx.execute(
            UpdateManualTransactionRequest(
                tx=map_manual_transaction(
                    self._body(entity_id, "REWARD", "2025-03-10", "1", "50000"), tx_id
                )
            )
        )

        assert _figures((await _coins(env, entity_id))[0]) == (
            D(2),
            D(30000),
            D(100000),
        )
        (tx,) = await _txs(env, entity_id)
        assert (tx.type, tx.amount, tx.price) == (TxType.REWARD, D(0), D(50000))
        assert (await _last(env, entity_id, "2025-03-10")).gain == D(70000)

    @pytest.mark.asyncio
    async def test_one_typed_in_another_currency_counts_at_the_rate_of_its_day(
        self,
        env,  # noqa: F811
    ):
        env.holdings._fx = _rates({"2025-03-10": "1.25"})
        created = await _save(env, "2025-03-01", _coin("1", "50000", "30000"))
        entity_id = created.entity_id
        env.at("2025-03-10")
        await env.add_tx.execute(
            AddManualTransactionRequest(
                txs=[
                    map_manual_transaction(
                        self._body(entity_id, "BUY", "2025-03-10", "1", "50000", "USD")
                    )
                ],
                update_position=True,
            )
        )
        assert _figures((await _coins(env, entity_id))[0]) == (
            D(2),
            D(70000),
            D(100000),
        )

    @pytest.mark.asyncio
    async def test_without_a_rate_for_it_nothing_is_saved(self, env):  # noqa: F811
        created = await _save(env, "2025-03-01", _coin("1", "50000", "30000"))
        entity_id = created.entity_id
        env.at("2025-03-10")
        with pytest.raises(InvalidManualTrade) as error:
            await env.add_tx.execute(
                AddManualTransactionRequest(
                    txs=[
                        map_manual_transaction(
                            self._body(
                                entity_id, "BUY", "2025-03-10", "1", "50000", "USD"
                            )
                        )
                    ],
                    update_position=True,
                )
            )
        assert error.value.reason == InvalidManualTradeReason.RATE_UNAVAILABLE
        assert await _txs(env, entity_id) == []
        assert (await _coins(env, entity_id))[0].amount == D(1)

    @pytest.mark.asyncio
    async def test_old_transactions_no_save_showed_do_not_block_new_ones(
        self,
        env,  # noqa: F811
    ):
        created = await _save(env, "2025-03-01", _coin("1", "50000", "30000"))
        entity_id = created.entity_id
        await _save(
            env,
            "2025-03-05",
            _coin("1", "50000", "30000"),
            entity_id=entity_id,
        )
        for quantity in ("7", "0.1"):
            tx = map_manual_transaction(
                self._body(entity_id, "BUY", "2025-03-03", quantity, "50000")
            )
            if quantity == "7":
                # typed before this was checked
                env.add_tx._holding_ledger, ledger = None, env.add_tx._holding_ledger
            await env.add_tx.execute(
                AddManualTransactionRequest(txs=[tx], update_position=False)
            )
            env.add_tx._holding_ledger = ledger

        assert len(await _txs(env, entity_id)) == 2


class TestRemovingACoin:
    @pytest.mark.asyncio
    async def test_added_by_mistake_leaves_no_trace(self, env):  # noqa: F811
        created = await _save(
            env,
            "2025-03-01",
            {
                **_coin("1", "50000", "30000"),
                "tx_options": {
                    "purchases": [
                        {"date": "2025-02-10", "shares": "1", "price": "30000"}
                    ]
                },
            },
            _coin("10", "20000", "10000", symbol="ETH", provider_id="ethereum"),
        )
        entity_id = created.entity_id
        coins = await _coins(env, entity_id)
        await _save(
            env,
            "2025-03-10",
            {
                **_coin("10", "20000", "10000", symbol="ETH", provider_id="ethereum"),
                "id": str(coins[1].id),
            },
            entity_id=entity_id,
            discard_transactions_of=[coins[0].id],
            entries_added_by_mistake=[coins[0].id],
        )

        assert await _txs(env, entity_id) == []
        result = await _timeline(env, entity_id)
        assert {point.metrics.value for point in result.points} == {D(20000)}


class TestAnySequence:
    """The same operations done with plain additions, apart from the app."""

    @pytest.mark.asyncio
    @pytest.mark.parametrize("seed", range(25))
    async def test_the_holding_and_its_gain_are_what_the_operations_add_up_to(
        self,
        env,  # noqa: F811
        seed,
    ):
        rng = Random(seed)
        day = date(2025, 3, 1)
        unit = D(rng.choice(["50000", "3000", "1.5"]))
        size = D(rng.choice(["0.00001", "0.01", "1"])) * (
            D(100) if unit < D(10) else D(1)
        )
        lots = [[size * D(1000), (size * D(1000) * unit).__round__(2)]]
        held = lots[0][0]
        created = await _save(
            env,
            day,
            {
                **_coin(str(held), str(round(held * unit, 2)), str(lots[0][1])),
                "tx_options": {
                    "purchases": [
                        {
                            "date": "2025-01-10",
                            "shares": str(held),
                            "price": str(unit),
                            "amount": str(lots[0][1]),
                        }
                    ]
                },
            },
        )
        entity_id = created.entity_id
        net_paid = lots[0][1]
        for _ in range(8):
            day += timedelta(days=rng.randint(1, 10))
            env.at(str(day))
            kind = rng.choice([TxType.BUY, TxType.SELL, TxType.REWARD])
            moved = size * D(rng.randint(1, 400))
            if kind == TxType.SELL and moved >= held:
                continue
            amount = round(moved * unit, 2)
            await _trade(env, entity_id, kind, day, str(moved), str(unit))
            if kind == TxType.SELL:
                left = moved
                while left > 0:
                    quantity, cost = lots[0]
                    taken = min(quantity, left)
                    lots[0] = [quantity - taken, cost - cost * taken / quantity]
                    if lots[0][0] <= D(0):
                        lots.pop(0)
                    left -= taken
                held -= moved
                net_paid -= amount
            else:
                paid = amount if kind == TxType.BUY else D(0)
                lots.append([moved, paid])
                held += moved
                net_paid += paid

        entry = (await _coins(env, entity_id))[0]
        cents = D("0.06")
        assert entry.amount == held
        assert abs(entry.initial_investment - sum((c for _, c in lots), D(0))) < cents
        assert abs(entry.market_value - held * unit) < cents
        last = await _last(env, entity_id, day)
        assert abs(last.net_contributions - net_paid) < cents
        assert abs(last.gain - (entry.market_value - net_paid)) < cents
