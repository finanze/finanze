"""Splits of hand-kept stocks and ETFs that their shares do not show: found with
a provider's list, confirmed and applied through the real use cases on a
migrated database."""

from datetime import date
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
import pytest_asyncio

from application.use_cases.apply_manual_split import ApplyManualSplitImpl
from application.use_cases.discard_manual_split import DiscardManualSplitImpl
from application.use_cases.find_manual_dividends import FindManualDividendsImpl
from application.use_cases.find_manual_splits import FindManualSplitsImpl
from application.use_cases.manual_historic_common import load_manual_position
from domain.dezimal import Dezimal
from domain.dividends import FindManualDividendsRequest
from domain.exception.exceptions import ManualInvestmentNotFound
from domain.global_position import ProductType, UpdatePositionRequest
from domain.instrument import InstrumentDataRequest, InstrumentType
from domain.instrument_history import (
    InstrumentDividend,
    InstrumentDividends,
    InstrumentSplit,
)
from domain.manual_holdings import (
    CompleteManualHistoryRequest,
    InvalidManualTrade,
    InvalidManualTradeReason,
    ManualHoldingRequest,
    ManualPurchase,
)
from domain.splits import (
    ApplyManualSplitRequest,
    DiscardManualSplitRequest,
    ShareSplit,
)
from domain.transactions import (
    AddManualTransactionRequest,
    TxType,
    UpdateManualTransactionRequest,
)
from infrastructure.controller.mappers.manual_position_mapper import (
    map_manual_products,
)
from infrastructure.controller.mappers.transaction_mapper import (
    map_manual_transaction,
)
from infrastructure.repository.settings.settings_repository import SettingsRepository
from infrastructure.repository.suggestion.discarded_suggestion_repository import (
    DiscardedSuggestionRepository,
)
from infrastructure.tax.bundled_dividend_withholding_rules import (
    BundledDividendWithholdingRules,
)
from tests.integration.use_cases.test_manual_holding_flow import (  # noqa: F401
    ISIN,
    _by_day,
    _fund,
    _purchase,
    _reconciled,
    _stock,
    env,
)

D = Dezimal
STOCK = ProductType.STOCK_ETF
SPLIT_DAY = date(2024, 6, 10)


class _Provider:
    def __init__(self):
        self.splits = [InstrumentSplit(date=SPLIT_DAY, ratio=D(10))]
        self.dividends = []
        self.asked = []

    async def get_splits(self, request, from_date, to_date, symbol=None, source=None):
        self.asked.append(request)
        return self.splits

    async def get_dividends(self, request, from_date, symbol=None, source=None):
        return InstrumentDividends(self.dividends, "yfinance", "SYM")


@pytest_asyncio.fixture
async def splits(env):  # noqa: F811
    provider = _Provider()
    discarded = DiscardedSuggestionRepository(env.db)
    find = FindManualSplitsImpl(
        env.holdings, env.positions, discarded, provider, env.prices
    )
    apply = ApplyManualSplitImpl(
        env.holdings,
        env.update,
        env.positions,
        env.imports,
        env.networth,
        env.handler,
    )
    discard = DiscardManualSplitImpl(env.holdings, discarded)
    find_dividends = FindManualDividendsImpl(
        env.holdings,
        env.transactions,
        discarded,
        provider,
        env.prices,
        None,
        BundledDividendWithholdingRules(AsyncMock()),
        SettingsRepository(env.db, AsyncMock()),
    )

    async def search(entity_id):
        entry = await env.entry(entity_id)
        found = await find.execute(ManualHoldingRequest(entity_id, STOCK, entry.id))
        return found.suggestions

    async def confirm(entity_id, day=SPLIT_DAY, new=10, old=1):
        entry = await env.entry(entity_id)
        return await apply.execute(
            ApplyManualSplitRequest(entity_id, STOCK, entry.id, day, new, old)
        )

    async def set_discarded(entity_id, value=True):
        entry = await env.entry(entity_id)
        await discard.execute(
            DiscardManualSplitRequest(entity_id, STOCK, entry.id, SPLIT_DAY, value)
        )

    async def dividends(entity_id):
        entry = await env.entry(entity_id)
        found = await find_dividends.execute(
            FindManualDividendsRequest(entity_id, STOCK, entry.id)
        )
        return [(item.ex_date.isoformat(), item.shares) for item in found.suggestions]

    async def saves(entity_id):
        return [
            (save.day.isoformat(), save.shares, save.market_value)
            for save in await env.positions.get_manual_stock_saves(entity_id, ISIN)
        ]

    yield type(
        "Splits",
        (),
        dict(
            provider=provider,
            search=staticmethod(search),
            confirm=staticmethod(confirm),
            discard=staticmethod(set_discarded),
            dividends=staticmethod(dividends),
            saves=staticmethod(saves),
        ),
    )


async def _held_since(env, day="2024-01-05", shares="10", purchases=None, **extra):  # noqa: F811
    env.at(day)
    options = {"purchases": purchases} if purchases else None
    created = await env.save(
        {"STOCK_ETF": [_stock(shares, "10000", "12000", tx_options=options)], **extra}
    )
    return created.entity_id


async def _save_again(env, entity_id, day, shares, value):  # noqa: F811
    env.at(day)
    entry = await env.entry(entity_id)
    await env.save(
        {"STOCK_ETF": [_stock(shares, "10000", value, entry_id=entry.id)]}, entity_id
    )


async def _entry_ids(env, entity_id):  # noqa: F811
    position = await load_manual_position(env.imports, env.positions, entity_id)
    return [entry.id for entry in position.products[STOCK].entries]


async def _another_entity_saves(env, day):  # noqa: F811
    env.at(day)
    await env.update.execute(
        UpdatePositionRequest(
            products=map_manual_products({"FUND": [_fund("5", "50", "60")]}),
            new_entity_name=f"Other {day}",
        )
    )


class TestFinding:
    @pytest.mark.asyncio
    async def test_one_its_shares_do_not_show(self, env, splits):  # noqa: F811
        entity_id = await _held_since(env)
        await _save_again(env, entity_id, "2024-06-12", "10", "1210")
        env.at("2024-07-01")

        [found] = await splits.search(entity_id)

        assert found.split == ShareSplit(SPLIT_DAY, 10, 1)
        assert (found.shares, found.shares_after) == (D(10), D(100))
        # it was worked out with the price after the split
        assert (found.market_value, found.market_value_after) == (D(1210), D(12100))
        assert found.currency == "EUR"
        assert found.discarded is False

    @pytest.mark.asyncio
    async def test_is_looked_up_by_its_isin_and_ticker(self, env, splits):  # noqa: F811
        env.at("2024-01-05")
        stock = {**_stock("10", "10000", "12000", name="Acme"), "ticker": "ACME"}
        created = await env.save({"STOCK_ETF": [stock]})
        env.at("2024-07-01")

        await splits.search(created.entity_id)

        assert splits.provider.asked == [
            InstrumentDataRequest(type=InstrumentType.ETF, isin=ISIN, ticker="ACME")
        ]

    @pytest.mark.asyncio
    async def test_not_the_ones_that_gave_no_shares(self, env, splits):  # noqa: F811
        entity_id = await _held_since(env)
        await _save_again(env, entity_id, "2024-06-12", "10", "11000")
        splits.provider.splits = [InstrumentSplit(date=SPLIT_DAY, ratio=D("1.046"))]

        assert await splits.search(entity_id) == []

    @pytest.mark.asyncio
    async def test_not_the_ones_already_there(self, env, splits):  # noqa: F811
        entity_id = await _held_since(env)
        await _save_again(env, entity_id, "2024-06-12", "100", "12100")

        assert await splits.search(entity_id) == []

    @pytest.mark.asyncio
    async def test_one_entered_as_a_transaction_only(self, env, splits):  # noqa: F811
        entity_id = await _held_since(env)
        await _save_again(env, entity_id, "2024-06-12", "10", "1210")
        await env.add_tx.execute(
            AddManualTransactionRequest(
                txs=[
                    map_manual_transaction(
                        {
                            "ref": f"manual-{uuid4()}",
                            "name": "Manual ETF",
                            "currency": "EUR",
                            "type": "SPLIT",
                            "date": "2024-06-07",
                            "entity_id": str(entity_id),
                            "product_type": "STOCK_ETF",
                            "split_ratio": 10,
                            "isin": ISIN,
                        }
                    )
                ]
            )
        )

        [found] = await splits.search(entity_id)
        assert found.split == ShareSplit(date(2024, 6, 7), 10, 1)
        result = await splits.confirm(entity_id, found.split.day)

        assert (await env.entry(entity_id)).shares == D(100)
        assert result.transactions.created == []
        assert len(await env.manual_txs(entity_id)) == 1
        assert await splits.search(entity_id) == []

    @pytest.mark.asyncio
    async def test_not_the_ones_before_it_was_held(self, env, splits):  # noqa: F811
        entity_id = await _held_since(env, "2024-06-20")
        env.at("2024-07-01")

        assert await splits.search(entity_id) == []

    @pytest.mark.asyncio
    async def test_a_purchase_before_it_tells_as_much_as_a_save(self, env, splits):  # noqa: F811
        entity_id = await _held_since(
            env, "2024-06-20", purchases=[_purchase("2024-02-01", 10, 1000)]
        )
        env.at("2024-07-01")

        [found] = await splits.search(entity_id)

        assert (found.shares, found.shares_after) == (D(10), D(100))
        assert found.market_value_after == D(12000)

    @pytest.mark.asyncio
    async def test_one_since_which_nothing_was_saved(self, env, splits):  # noqa: F811
        entity_id = await _held_since(env)
        env.at("2024-07-01")

        [found] = await splits.search(entity_id)

        assert (found.shares, found.shares_after) == (D(10), D(100))
        assert found.market_value_after == D(12000)

    @pytest.mark.asyncio
    async def test_one_said_not_to_concern_it_comes_marked(self, env, splits):  # noqa: F811
        entity_id = await _held_since(env)
        await _save_again(env, entity_id, "2024-06-12", "10", "1210")

        await splits.discard(entity_id)
        assert [found.discarded for found in await splits.search(entity_id)] == [True]
        await splits.discard(entity_id, False)
        assert [found.discarded for found in await splits.search(entity_id)] == [False]


class TestApplying:
    @pytest.mark.asyncio
    async def test_corrects_every_save_since_and_records_it(self, env, splits):  # noqa: F811
        entity_id = await _held_since(
            env, purchases=[_purchase("2024-01-05", 10, 1000)]
        )
        await _save_again(env, entity_id, "2024-06-12", "10", "1210")
        await _save_again(env, entity_id, "2024-06-20", "10", "1300")
        env.at("2024-07-01")
        before = await env.entry(entity_id)

        result = await splits.confirm(entity_id)

        entry = await env.entry(entity_id)
        assert result.entry_ids == {before.id: entry.id}
        assert (entry.shares, entry.market_value) == (D(100), D(13000))
        assert (entry.initial_investment, entry.average_buy_price) == (D(10000), D(100))
        assert await splits.saves(entity_id) == [
            ("2024-01-05", D(10), D(12000)),
            ("2024-06-12", D(100), D(12100)),
            ("2024-06-20", D(100), D(13000)),
            ("2024-07-01", D(100), D(13000)),
        ]
        assert [tx[:3] for tx in await env.manual_txs(entity_id)] == [
            (TxType.BUY, date(2024, 1, 5), D(10)),
            (TxType.SPLIT, SPLIT_DAY, None),
        ]
        assert len(result.transactions.created) == 1
        assert await splits.search(entity_id) == []

        timeline = await env.timeline(entity_id)
        by_day = _by_day(timeline)
        for day, gain in (("2024-06-12", 2100), ("2024-06-20", 3000)):
            metrics = by_day[date.fromisoformat(day)]
            assert metrics.net_contributions == D(10000)
            assert metrics.gain == D(gain)
        _reconciled(timeline)

    @pytest.mark.asyncio
    async def test_when_nothing_was_saved_since(self, env, splits):  # noqa: F811
        entity_id = await _held_since(env)
        env.at("2024-07-01")

        result = await splits.confirm(entity_id)

        assert await splits.saves(entity_id) == [
            ("2024-01-05", D(10), D(12000)),
            ("2024-07-01", D(100), D(12000)),
        ]
        assert len(result.transactions.created) == 1
        assert await splits.search(entity_id) == []

    @pytest.mark.asyncio
    async def test_saves_of_days_it_did_not_change_get_a_position_of_their_own(
        self,
        env,  # noqa: F811
        splits,
    ):
        entity_id = await _held_since(env, FUND=[_fund("5", "50", "60")])
        await _another_entity_saves(env, "2024-03-01")
        await _another_entity_saves(env, "2024-06-12")
        await _another_entity_saves(env, "2024-06-20")
        env.at("2024-07-01")

        await splits.confirm(entity_id)

        assert await splits.saves(entity_id) == [
            ("2024-01-05", D(10), D(12000)),
            ("2024-03-01", D(10), D(12000)),
            ("2024-06-12", D(100), D(12000)),
            ("2024-06-20", D(100), D(12000)),
            ("2024-07-01", D(100), D(12000)),
        ]
        by_day = _by_day(await env.timeline(entity_id))
        for metrics in by_day.values():
            assert metrics.net_contributions == D(10000)
            assert metrics.gain == D(2000)
        # what else the entity holds is in every save still
        funds = _by_day(await env.timeline(entity_id, ProductType.FUND))
        assert {metrics.value for metrics in funds.values()} == {D(60)}

    @pytest.mark.asyncio
    async def test_on_a_day_it_was_saved_already(self, env, splits):  # noqa: F811
        entity_id = await _held_since(env)
        await _save_again(env, entity_id, "2024-07-01", "10", "1210")

        await splits.confirm(entity_id)

        assert await splits.saves(entity_id) == [
            ("2024-01-05", D(10), D(12000)),
            ("2024-07-01", D(100), D(12100)),
        ]

    @pytest.mark.asyncio
    async def test_twice_does_it_once(self, env, splits):  # noqa: F811
        entity_id = await _held_since(env)
        await _save_again(env, entity_id, "2024-06-12", "10", "1210")
        await splits.confirm(entity_id)

        again = await splits.confirm(entity_id)

        assert again.entry_ids == {}
        assert again.transactions.created == []
        assert (await env.entry(entity_id)).shares == D(100)
        assert len(await env.manual_txs(entity_id)) == 1

    @pytest.mark.asyncio
    async def test_one_after_another(self, env, splits):  # noqa: F811
        later = date(2025, 1, 15)
        splits.provider.splits.append(InstrumentSplit(date=later, ratio=D("0.5")))
        entity_id = await _held_since(env)
        await _save_again(env, entity_id, "2024-06-12", "10", "1210")
        await _save_again(env, entity_id, "2025-01-20", "10", "2400")

        assert [
            (found.split.day, found.shares_after)
            for found in await splits.search(entity_id)
        ] == [(SPLIT_DAY, D(100)), (later, D(5))]
        await splits.confirm(entity_id)
        [left] = await splits.search(entity_id)
        assert (left.split.day, left.shares, left.shares_after) == (
            later,
            D(100),
            D(50),
        )
        await splits.confirm(entity_id, later, 1, 2)

        assert [save[:2] for save in await splits.saves(entity_id)] == [
            ("2024-01-05", D(10)),
            ("2024-06-12", D(100)),
            ("2025-01-20", D(50)),
        ]
        assert await splits.search(entity_id) == []

    @pytest.mark.asyncio
    async def test_the_same_asset_kept_twice(self, env, splits):  # noqa: F811
        env.at("2024-01-05")
        created = await env.save(
            {
                "STOCK_ETF": [
                    _stock("10", "10000", "12000"),
                    _stock("30", "30000", "36000", name="Same one"),
                ]
            }
        )
        entity_id = created.entity_id
        await _another_entity_saves(env, "2024-06-12")
        env.at("2024-07-01")

        [found] = await splits.search(entity_id)
        assert (found.shares, found.shares_after) == (D(10), D(100))
        before = await _entry_ids(env, entity_id)
        result = await splits.confirm(entity_id)

        # whoever shows them can follow both
        after = await _entry_ids(env, entity_id)
        assert result.entry_ids == dict(zip(before, after))
        assert not set(before) & set(after)
        assert [save[1] for save in await splits.saves(entity_id)] == [
            D(10),
            D(30),
            D(100),
            D(300),
            D(100),
            D(300),
        ]

    @pytest.mark.asyncio
    async def test_dividends_are_paid_for_the_shares_it_left(self, env, splits):  # noqa: F811
        splits.provider.dividends = [
            InstrumentDividend(ex_date=date(2024, 3, 7), amount=D(1), currency="EUR"),
            InstrumentDividend(ex_date=date(2024, 6, 15), amount=D(1), currency="EUR"),
        ]
        entity_id = await _held_since(env)
        await _save_again(env, entity_id, "2024-06-12", "10", "1210")
        env.at("2024-07-01")

        await splits.confirm(entity_id)

        assert await splits.dividends(entity_id) == [
            ("2024-03-07", D(10)),
            ("2024-06-15", D(100)),
        ]

    @pytest.mark.asyncio
    async def test_dividends_follow_what_was_said_of_a_split(self, env, splits):  # noqa: F811
        splits.provider.dividends = [
            InstrumentDividend(ex_date=date(2024, 6, 15), amount=D(1), currency="EUR"),
        ]
        entity_id = await _held_since(env)
        env.at("2024-07-01")

        await splits.discard(entity_id)
        assert await splits.dividends(entity_id) == [("2024-06-15", D(10))]
        await splits.confirm(entity_id)
        assert await splits.dividends(entity_id) == [("2024-06-15", D(100))]

    @pytest.mark.asyncio
    async def test_dividends_between_a_split_and_its_correction_by_hand(
        self,
        env,  # noqa: F811
        splits,
    ):
        splits.provider.dividends = [
            InstrumentDividend(ex_date=date(2024, 6, 11), amount=D(1), currency="EUR"),
        ]
        entity_id = await _held_since(env)
        for day in ("2024-06-09", "2024-06-10", "2024-06-11"):
            await _save_again(env, entity_id, day, "10", "1210")
        await _save_again(env, entity_id, "2024-06-20", "100", "12100")

        assert await splits.search(entity_id) == []
        assert await splits.dividends(entity_id) == [("2024-06-11", D(100))]

    @pytest.mark.asyncio
    async def test_the_net_worth_is_worked_out_again(self, env, splits, monkeypatch):  # noqa: F811
        calls = []

        async def invalidate():
            calls.append(True)

        entity_id = await _held_since(env)
        await _save_again(env, entity_id, "2024-06-12", "10", "1210")
        monkeypatch.setattr(env.networth, "invalidate", invalidate)

        await splits.confirm(entity_id)

        assert calls == [True]

    @pytest.mark.asyncio
    async def test_all_or_nothing(self, env, splits, monkeypatch):  # noqa: F811
        entity_id = await _held_since(env)
        await _save_again(env, entity_id, "2024-06-12", "10", "1210")
        before = await splits.saves(entity_id)

        async def fail(*args):
            raise RuntimeError("no space left")

        monkeypatch.setattr(env.transactions, "save", fail)
        env.at("2024-07-01")
        with pytest.raises(RuntimeError):
            await splits.confirm(entity_id)

        assert await splits.saves(entity_id) == before
        assert await env.manual_txs(entity_id) == []

    @pytest.mark.asyncio
    async def test_refuses_what_makes_no_sense(self, env, splits):  # noqa: F811
        entity_id = await _held_since(env)
        env.at("2024-07-01")

        for arguments, reason in (
            ((SPLIT_DAY, 0, 1), InvalidManualTradeReason.NOT_POSITIVE),
            ((SPLIT_DAY, 2, 2), InvalidManualTradeReason.NOT_POSITIVE),
            ((date(2024, 7, 2), 10, 1), InvalidManualTradeReason.IN_FUTURE),
            ((date(2023, 7, 2), 10, 1), InvalidManualTradeReason.NOT_HELD),
        ):
            with pytest.raises(InvalidManualTrade) as error:
                await splits.confirm(entity_id, *arguments)
            assert error.value.reason == reason
        assert (await env.entry(entity_id)).shares == D(10)

    @pytest.mark.asyncio
    async def test_needs_a_holding(self, env, splits):  # noqa: F811
        entity_id = await _held_since(env)
        find = FindManualSplitsImpl(
            env.holdings, env.positions, None, splits.provider, env.prices
        )

        with pytest.raises(ManualInvestmentNotFound):
            await find.execute(ManualHoldingRequest(entity_id, STOCK, uuid4()))
        with pytest.raises(ValueError):
            await find.execute(
                ManualHoldingRequest(entity_id, ProductType.FUND, uuid4())
            )


def _bought(entity_id, shares, tx_id=None):
    return map_manual_transaction(
        {
            "ref": f"manual-{uuid4()}",
            "name": "Manual ETF",
            "currency": "EUR",
            "type": "BUY",
            "date": "2024-02-01T00:00:00",
            "entity_id": str(entity_id),
            "product_type": "STOCK_ETF",
            "amount": str(shares * 100),
            "shares": str(shares),
            "price": "100",
            "fees": "0",
            "isin": ISIN,
        },
        tx_id=tx_id,
    )


class TestPurchasesBeforeASplit:
    """A holding first saved after a split shows what was bought before it
    either with the split applied or without."""

    async def _complete(self, env, entity_id, *purchases):  # noqa: F811
        entry = await env.entry(entity_id)
        return await env.history.execute(
            CompleteManualHistoryRequest(
                entity_id=entity_id,
                product_type=STOCK,
                entry_id=entry.id,
                purchases=[
                    ManualPurchase(date.fromisoformat(day), D(shares), D(100))
                    for day, shares in purchases
                ],
            )
        )

    async def _reported_since(self, env, splits):  # noqa: F811
        entity_id = await _held_since(env, "2024-07-01", "20")
        splits.provider.splits = [InstrumentSplit(date=SPLIT_DAY, ratio=D(2))]
        await env.prices.save_splits(ISIN, splits.provider.splits)
        return entity_id

    @pytest.mark.asyncio
    async def test_shares_the_split_already_changed(self, env, splits):  # noqa: F811
        entity_id = await self._reported_since(env, splits)

        result = await self._complete(env, entity_id, ("2024-02-01", 10))

        assert result.explains_everything
        assert await splits.search(entity_id) == []

    @pytest.mark.asyncio
    async def test_shares_it_was_never_applied_to(self, env, splits):  # noqa: F811
        entity_id = await self._reported_since(env, splits)

        result = await self._complete(
            env, entity_id, ("2024-02-01", 12), ("2024-03-01", 8)
        )

        assert result.explains_everything
        [found] = await splits.search(entity_id)
        assert (found.shares, found.shares_after) == (D(20), D(40))

    @pytest.mark.asyncio
    async def test_recorded_and_edited_as_transactions(self, env, splits):  # noqa: F811
        entity_id = await self._reported_since(env, splits)

        # ten became the twenty it shows
        tx_id = await env.add_tx.execute(
            AddManualTransactionRequest(txs=[_bought(entity_id, 10)])
        )
        assert await splits.search(entity_id) == []

        await env.update_tx.execute(
            UpdateManualTransactionRequest(tx=_bought(entity_id, 20, tx_id))
        )
        [found] = await splits.search(entity_id)
        assert (found.shares, found.shares_after) == (D(20), D(40))

        with pytest.raises(InvalidManualTrade) as error:
            await env.update_tx.execute(
                UpdateManualTransactionRequest(tx=_bought(entity_id, 25, tx_id))
            )
        assert error.value.reason == InvalidManualTradeReason.EXCEEDS_HISTORY
        assert (await env.entry(entity_id)).shares == D(20)

    @pytest.mark.asyncio
    async def test_added_as_they_were(self, env, splits):  # noqa: F811
        entity_id = await self._reported_since(env, splits)

        await env.add_tx.execute(
            AddManualTransactionRequest(txs=[_bought(entity_id, 20)])
        )

        assert len(await splits.search(entity_id)) == 1

    @pytest.mark.asyncio
    async def test_more_shares_than_there_are_either_way(self, env, splits):  # noqa: F811
        entity_id = await self._reported_since(env, splits)

        for shares in (15, 25):
            with pytest.raises(InvalidManualTrade) as error:
                await self._complete(env, entity_id, ("2024-02-01", shares))
            assert error.value.reason == InvalidManualTradeReason.EXCEEDS_HISTORY
            assert error.value.limit == D(20)
