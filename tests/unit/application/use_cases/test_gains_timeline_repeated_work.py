"""What the gains timeline does only once: a day in which nothing happens repeats
the last one worked out, and the prices kept of every instrument are read at once.
Whatever is held, the answer has to be the one doing it all again gives."""

from datetime import date, datetime, timedelta
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from application.ports.gains_timeline_port import GainsTimelinePort
from application.use_cases import get_gains_timeline as gains_module
from application.use_cases.get_gains_timeline import GetGainsTimelineImpl
from domain.dezimal import Dezimal
from domain.exchange_rate import HistoricExchangeRates, HistoricExchangeRateSeries
from domain.gains_timeline import (
    AssetSnapshot,
    AssetValuation,
    FixedIncomeAccrual,
    GainsAssetFilter,
    GainsCalculationMode,
    GainsFlow,
    GainsSettlement,
    GainsTimelineQuery,
)
from domain.global_position import EquityType, ProductType
from domain.instrument_history import InstrumentPricePoint, InstrumentSplit
from domain.transactions import TxType
from tests.unit.application.use_cases.instrument_history_fakes import (
    FakeHistoryProvider,
    MemoryPriceHistory,
)

D = Dezimal
# four weeks from a Monday, recent because every day until yesterday is worked out
FIRST = date.today() - timedelta(days=date.today().weekday() + 35)
LAST = FIRST + timedelta(days=27)
STOCK = "US0378331005"
FUND = "IE00B03HCZ61"
OTHER_FUND = "IE0032126645"


def _day(offset):
    return FIRST + timedelta(days=offset)


def _at(offset):
    return datetime.combine(_day(offset), datetime.min.time().replace(hour=12))


def _flow(offset, tx_type, amount, quantity=None, **fields):
    return GainsFlow(
        **{
            "holder": "broker",
            "product_type": ProductType.STOCK_ETF,
            "asset_key": STOCK,
            "moment": _at(offset),
            "amount": D(amount),
            "currency": "EUR",
            "quantity": D(quantity) if quantity is not None else None,
            "transaction_type": tx_type,
            "equity_type": EquityType.STOCK
            if fields.get("product_type", ProductType.STOCK_ETF)
            == ProductType.STOCK_ETF
            else None,
            **fields,
        }
    )


def _snapshot(offset, *valuations, **fields):
    return AssetSnapshot(
        **{
            "holder": "broker",
            "moment": _at(offset),
            "valuations": [
                AssetValuation(
                    **{
                        "product_type": ProductType.STOCK_ETF,
                        "asset_key": STOCK,
                        "currency": "EUR",
                        "equity_type": EquityType.STOCK,
                        **valuation,
                    }
                )
                for valuation in valuations
            ],
            **fields,
        }
    )


def _weekday_prices(price_on=lambda offset: 100 + offset, currency="EUR"):
    return [
        InstrumentPricePoint(
            date=_day(offset), price=D(price_on(offset)), currency=currency
        )
        for offset in range(-7, 28)
        if _day(offset).weekday() < 5
    ]


def _dollars(units_on):
    offsets = [offset for offset in range(-7, 28) if _day(offset).weekday() < 5]
    return HistoricExchangeRates(
        series={
            "USD": HistoricExchangeRateSeries(
                days=tuple(_day(offset) for offset in offsets),
                units_per_eur=tuple(D(units_on(offset)) for offset in offsets),
            )
        }
    )


async def _timeline(
    snapshots=(),
    flows=(),
    settlements=(),
    prices=(),
    splits=(),
    fx=None,
    storage=None,
    accrue=FixedIncomeAccrual.NONE,
    product_types=(ProductType.STOCK_ETF, ProductType.FUND),
):
    port = AsyncMock(spec=GainsTimelinePort)
    port.get_data_version.return_value = "1"
    port.get_asset_snapshots.return_value = list(snapshots)
    port.get_flows.return_value = list(flows)
    port.get_settlements.return_value = list(settlements)
    port.get_split_ratios.return_value = []
    exchange = AsyncMock()
    exchange.get.return_value = {"EUR": {"USD": D("1.25")}}
    entity = AsyncMock()
    entity.get_disabled_entities.return_value = []
    entity.get_all.return_value = []
    metal = AsyncMock()
    metal.get_price_history.return_value = None
    historic = AsyncMock()
    historic.get_historic_rates.return_value = fx
    return await GetGainsTimelineImpl(
        port,
        exchange,
        entity,
        metal,
        FakeHistoryProvider(prices, splits=splits),
        storage or MemoryPriceHistory(),
        historic if fx else None,
    ).execute(
        GainsTimelineQuery(
            assets=[GainsAssetFilter(product_type=kind) for kind in product_types],
            entities=[uuid4()],
            from_date=FIRST,
            to_date=LAST,
            accrue_fixed_income=accrue,
            calculation_mode=GainsCalculationMode.HYBRID,
        )
    )


@pytest.fixture
def both_ways(monkeypatch):
    """The timeline and the days it repeated, once checked against the one that
    works out every day and adds everything up again in each."""

    async def ask(**scenario):
        repeated = []
        repeat_on = gains_module._StillDay.repeat_on

        def counted(still, day):
            # it works until yesterday and only then cuts the range asked for
            if day <= LAST:
                repeated.append(day)
            return repeat_on(still, day)

        with monkeypatch.context() as patch:
            patch.setattr(gains_module._StillDay, "repeat_on", counted)
            timeline = await _timeline(**scenario)
        with monkeypatch.context() as patch:
            patch.setattr(gains_module._StillDay, "is_same_on", lambda *_: False)
            patch.setattr(
                gains_module._Ledger, "by_type", GetGainsTimelineImpl._sum_by_type
            )
            assert await _timeline(**scenario) == timeline
        assert [point.date for point in timeline.points] == sorted(
            {point.date for point in timeline.points}
        )
        ask.timeline = timeline
        return {point.date: point.metrics for point in timeline.points}, repeated

    return ask


def _weekends():
    return [_day(offset) for offset in range(28) if _day(offset).weekday() >= 5]


class TestStillDays:
    @pytest.mark.asyncio
    async def test_only_days_without_a_new_price_are_repeated(self, both_ways):
        metrics, repeated = await both_ways(
            flows=[_flow(0, TxType.BUY, 1000, 10)], prices=_weekday_prices()
        )

        assert repeated == _weekends()
        assert metrics[_day(4)].value == D(1040)
        assert metrics[_day(5)].value == metrics[_day(6)].value == D(1040)
        assert metrics[_day(4)].period_return > 0
        assert metrics[_day(5)].period_return == D(0)
        assert metrics[_day(7)].value == D(1070)
        assert len(metrics) == 28

    @pytest.mark.asyncio
    async def test_a_movement_on_a_day_without_prices_counts_that_day(self, both_ways):
        metrics, repeated = await both_ways(
            flows=[_flow(0, TxType.BUY, 1000, 10), _flow(5, TxType.SELL, 520, 5)],
            prices=_weekday_prices(),
        )

        assert _day(5) not in repeated
        assert _day(6) in repeated
        assert metrics[_day(5)].value == metrics[_day(6)].value == D(520)

    @pytest.mark.asyncio
    async def test_what_was_sold_holds_no_day_back(self, both_ways):
        metrics, repeated = await both_ways(
            flows=[_flow(0, TxType.BUY, 1000, 10), _flow(2, TxType.SELL, 1020, 10)],
            prices=_weekday_prices(),
        )

        assert repeated == [_day(offset) for offset in range(3, 28)]
        assert metrics[LAST].value == D(0)
        assert metrics[LAST].gain == D(20)

    @pytest.mark.asyncio
    async def test_an_exchange_rate_alone_makes_a_day_different(self, both_ways):
        metrics, repeated = await both_ways(
            flows=[_flow(0, TxType.BUY, 1000, 10, currency="USD")],
            prices=_weekday_prices(lambda _: 100, currency="USD"),
            fx=_dollars(lambda offset: "1.25" if offset < 9 else "1"),
        )

        assert _day(9) not in repeated
        assert metrics[_day(8)].value == D(800)
        assert metrics[_day(9)].value == metrics[_day(10)].value == D(1000)
        assert _day(10) in repeated

    @pytest.mark.asyncio
    async def test_a_purchase_without_units_follows_the_price_of_the_snapshot(
        self, both_ways
    ):
        metrics, repeated = await both_ways(
            snapshots=[_snapshot(-3, {"quantity": D(10), "market_value": D(970)})],
            flows=[_flow(1, TxType.BUY, 100)],
            prices=_weekday_prices(),
        )

        assert repeated == _weekends()
        assert metrics[_day(2)].value == D(1020)
        assert metrics[_day(7)].value == D(1070)

    @pytest.mark.asyncio
    async def test_a_snapshot_followed_by_movements(self, both_ways):
        metrics, repeated = await both_ways(
            snapshots=[
                _snapshot(0, {"quantity": D(10), "market_value": D(1000)}),
                _snapshot(12, {"quantity": D(15), "market_value": D(1700)}),
            ],
            flows=[_flow(3, TxType.BUY, 515, 5)],
            prices=_weekday_prices(),
        )

        assert _day(5) in repeated and _day(12) not in repeated
        assert metrics[_day(12)].value == D(1700)

    @pytest.mark.asyncio
    async def test_a_fund_whose_currency_has_no_rate_is_in_the_breakdown(
        self, both_ways
    ):
        fund = {"product_type": ProductType.FUND, "asset_key": FUND, "currency": "CHF"}
        stock = {"quantity": D(10), "market_value": D(1040), "cost_basis": D(1000)}
        held = {"quantity": D(5), "market_value": D(510), "cost_basis": D(500)}
        await both_ways(
            snapshots=[_snapshot(4, stock, {**held, **fund, "equity_type": None})],
            flows=[
                _flow(0, TxType.BUY, 1000, 10),
                _flow(1, TxType.SUBSCRIPTION, 500, 5, **fund),
            ],
            prices=_weekday_prices(),
        )

        breakdown = {point.date: point.breakdown for point in both_ways.timeline.points}
        assert set(breakdown[_day(3)]) == {"STOCK_ETF"}
        assert set(breakdown[_day(4)]) == {"STOCK_ETF", "FUND"}
        assert breakdown[_day(4)]["FUND"].value == D(0)

    @pytest.mark.asyncio
    async def test_a_split_is_followed_on_its_day(self, both_ways):
        split = _day(5)
        metrics, _ = await both_ways(
            flows=[_flow(0, TxType.BUY, 1000, 10)],
            prices=_weekday_prices(lambda _: 50),
            splits=[InstrumentSplit(date=split, ratio=D(2))],
        )

        assert metrics[_day(4)].value == metrics[split].value == metrics[LAST].value

    @pytest.mark.asyncio
    async def test_a_deleted_account_stops_counting_on_its_day(self, both_ways):
        metrics, repeated = await both_ways(
            snapshots=[
                _snapshot(0, {"quantity": D(1), "market_value": D(100)}),
                _snapshot(
                    0,
                    {"quantity": D(2), "market_value": D(200)},
                    holder="closed",
                    holder_deleted_at=_day(10),
                ),
            ],
            flows=[_flow(0, TxType.BUY, 10, 1, asset_key="US5949181045")],
            prices=_weekday_prices(lambda _: 100),
        )

        assert metrics[_day(9)].value - metrics[_day(10)].value == D(200)
        assert repeated and _day(10) not in repeated

    @pytest.mark.asyncio
    async def test_money_on_its_way_to_another_fund(self, both_ways):
        fund = {"product_type": ProductType.FUND, "currency": "EUR"}
        metrics, repeated = await both_ways(
            flows=[
                _flow(0, TxType.BUY, 1000, 10, asset_key=FUND, **fund),
                _flow(8, TxType.TRANSFER_OUT, 1100, 10, asset_key=FUND, **fund),
                _flow(11, TxType.TRANSFER_IN, 1100, 11, asset_key=OTHER_FUND, **fund),
            ],
            prices=_weekday_prices(lambda _: 100),
        )

        assert not {_day(offset) for offset in range(8, 12)} & set(repeated)
        assert metrics[_day(9)].value == metrics[_day(10)].value == D(1100)
        assert _day(13) in repeated

    @pytest.mark.asyncio
    async def test_deposits_that_earn_every_day_are_never_repeated(self, both_ways):
        deposit = {
            "product_type": ProductType.DEPOSIT,
            "asset_key": "deposit",
            "equity_type": None,
            "market_value": D(1000),
            "cost_basis": D(1000),
            "interest_rate": D("0.0365"),
            "start_date": FIRST,
            "maturity": LAST + timedelta(days=60),
        }
        scenario = {
            "snapshots": [_snapshot(0, deposit), _snapshot(27, deposit)],
            "product_types": (ProductType.DEPOSIT,),
        }

        metrics, repeated = await both_ways(accrue=FixedIncomeAccrual.GROSS, **scenario)
        assert repeated == []
        assert metrics[_day(20)].value > metrics[_day(10)].value

    @pytest.mark.asyncio
    async def test_a_settled_holding(self, both_ways):
        metrics, _ = await both_ways(
            flows=[_flow(0, TxType.BUY, 1000, 10)],
            settlements=[
                GainsSettlement(
                    holder="broker",
                    product_type=ProductType.STOCK_ETF,
                    asset_key=STOCK,
                    moment=_at(12),
                    net_proceeds=D(1050),
                    currency="EUR",
                )
            ],
            prices=_weekday_prices(),
        )

        assert metrics[LAST].value == D(0)


class _CountedPriceHistory(MemoryPriceHistory):
    def __init__(self):
        super().__init__()
        self.at_once = 0
        self.one_by_one = 0

    async def get_known(self, instrument_keys):
        known = await super().get_known(instrument_keys)
        self.at_once += 1
        self.one_by_one = 0
        return known

    async def get_history(self, *args):
        self.one_by_one += 1
        return await super().get_history(*args)

    async def get_empty_gap_days(self, *args):
        self.one_by_one += 1
        return await super().get_empty_gap_days(*args)

    async def is_splits_checked(self, *args):
        self.one_by_one += 1
        return await super().is_splits_checked(*args)


@pytest.mark.asyncio
async def test_prices_already_kept_are_read_at_once():
    storage = _CountedPriceHistory()
    scenario = {
        "flows": [
            _flow(offset, TxType.BUY, 1000, 10, asset_key=f"STOCK {offset}")
            for offset in range(12)
        ],
        "prices": _weekday_prices(),
        "storage": storage,
    }
    first = await _timeline(**scenario)
    assert len(storage.points) == 12

    storage.at_once = 0
    assert await _timeline(**scenario) == first
    assert (storage.at_once, storage.one_by_one) == (1, 0)
