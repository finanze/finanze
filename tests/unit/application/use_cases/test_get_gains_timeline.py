from datetime import date, datetime, timedelta
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from application.ports.gains_timeline_port import GainsTimelinePort
from application.use_cases.get_gains_timeline import GetGainsTimelineImpl
from domain.commodity import COMMODITY_HISTORIC_CUTOFF, CommodityType, WeightUnit
from domain.dezimal import Dezimal
from domain.exchange_rate import (
    HistoricExchangeRates,
    HistoricExchangeRateSeries,
    HistoricMetalRates,
)
from domain.fetch_record import DataSource
from domain.gains_timeline import (
    AssetSnapshot,
    AssetValuation,
    FixedIncomeAccrual,
    GainsAssetFilter,
    GainsBasis,
    GainsBasisStatus,
    GainsCalculationMode,
    GainsFlow,
    GainsMethod,
    GainsNotApplicableReason,
    GainsQuality,
    GainsSplit,
    GainsSettlement,
    GainsTimelineQuery,
    GainsWarning,
)
from domain.global_position import EquityType, ProductType
from domain.instrument import InstrumentDataRequest, InstrumentType
from domain.instrument_history import InstrumentPricePoint, InstrumentSplit
from domain.transactions import TxType


def _valuation(quantity, market_value, cost_basis=None):
    return AssetValuation(
        product_type=ProductType.CRYPTO,
        asset_key="BTC",
        currency="EUR",
        quantity=Dezimal(quantity),
        market_value=Dezimal(market_value),
        cost_basis=Dezimal(cost_basis) if cost_basis is not None else None,
    )


def _snapshot(day, quantity, market_value, cost_basis=None):
    return AssetSnapshot(
        holder="wallet",
        moment=datetime(day.year, day.month, day.day, 12),
        valuations=[_valuation(quantity, market_value, cost_basis)],
    )


def _flow(day, transaction_type, amount, quantity=None, fees="0"):
    return GainsFlow(
        holder="wallet",
        product_type=ProductType.CRYPTO,
        asset_key="BTC",
        moment=datetime(day.year, day.month, day.day, 12),
        amount=Dezimal(amount),
        currency="EUR",
        quantity=Dezimal(quantity) if quantity is not None else None,
        fees=Dezimal(fees),
        transaction_type=transaction_type,
    )


def _build(
    snapshots,
    flows=None,
    rates=None,
    settlements=None,
    metal=None,
    history_provider=None,
    history_storage=None,
    fx_provider=None,
):
    port = AsyncMock(spec=GainsTimelinePort)
    port.get_data_version.return_value = "1"
    port.get_asset_snapshots.return_value = snapshots
    port.get_flows.return_value = flows or []
    port.get_settlements.return_value = settlements or []

    exchange = AsyncMock()
    exchange.get.return_value = rates or {}

    entity = AsyncMock()
    entity.get_disabled_entities.return_value = []
    entity.get_all.return_value = []

    if metal is None:
        metal = AsyncMock()
        metal.get_price_history.return_value = None

    return (
        GetGainsTimelineImpl(
            port,
            exchange,
            entity,
            metal,
            history_provider,
            history_storage,
            fx_provider,
        ),
        port,
    )


def _query():
    return GainsTimelineQuery(
        assets=[GainsAssetFilter(product_type=ProductType.CRYPTO)],
        entities=[uuid4()],
    )


class TestGetGainsTimeline:
    def test_allows_wallet_filters_for_crypto(self):
        wallet_id = uuid4()

        asset_filter = GainsAssetFilter(
            product_type=ProductType.CRYPTO,
            wallet_ids=[wallet_id],
        )

        assert asset_filter.wallet_ids == [wallet_id]

    def test_rejects_wallet_filters_for_non_crypto_products(self):
        with pytest.raises(
            ValueError, match="Wallet filters are only supported for crypto"
        ):
            GainsAssetFilter(
                product_type=ProductType.FUND,
                wallet_ids=[uuid4()],
            )

    @pytest.mark.asyncio
    async def test_retains_same_market_asset_in_multiple_currencies(self):
        day = date(2025, 1, 1)
        use_case, _ = _build(
            [
                AssetSnapshot(
                    holder="broker",
                    moment=datetime(2025, 1, 1, 12),
                    valuations=[
                        AssetValuation(
                            product_type=ProductType.FUND,
                            asset_key="IE00TEST0001",
                            currency="EUR",
                            market_value=Dezimal(100),
                            quantity=Dezimal(1),
                            cost_basis=Dezimal(100),
                        ),
                        AssetValuation(
                            product_type=ProductType.FUND,
                            asset_key="IE00TEST0001",
                            currency="USD",
                            market_value=Dezimal(110),
                            quantity=Dezimal(1),
                            cost_basis=Dezimal(110),
                        ),
                    ],
                )
            ],
            rates={"EUR": {"USD": Dezimal("1.1")}},
        )
        query = GainsTimelineQuery(
            assets=[GainsAssetFilter(product_type=ProductType.FUND)],
            entities=[uuid4()],
        )

        result = await use_case.execute(query)

        assert result.points[0].date == day
        assert result.points[0].metrics.value == Dezimal(200)

    @pytest.mark.asyncio
    async def test_restated_quantity_does_not_infer_an_oversized_withdrawal(self):
        first = date(2025, 1, 1)
        second = date(2025, 1, 2)
        use_case, _ = _build(
            [
                _snapshot(first, "500", "6600", "6200"),
                _snapshot(second, "10", "650", "600"),
            ]
        )

        result = await use_case.execute(_query())

        point = next(point for point in result.points if point.date == second)
        assert point.metrics.net_contributions == Dezimal(600)
        assert point.metrics.gain == Dezimal(50)

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        ("product_type", "sold", "kept"),
        [
            (
                ProductType.FUND,
                {"portfolio_name": "Large"},
                {"portfolio_name": "Small"},
            ),
            (ProductType.FUND, {"portfolio_name": "Large"}, {}),
            (
                ProductType.STOCK_ETF,
                {"equity_type": EquityType.ETF},
                {"equity_type": EquityType.STOCK},
            ),
        ],
    )
    @pytest.mark.parametrize("sold_first", [True, False])
    async def test_an_unrecorded_sale_is_told_apart_from_the_same_asset_held_twice(
        self, product_type, sold, kept, sold_first
    ):
        def snapshot(day, quantity):
            valuations = [
                AssetValuation(
                    product_type=product_type,
                    asset_key="IE00TWICE001",
                    currency="EUR",
                    market_value=Dezimal(10 * quantity),
                    quantity=Dezimal(quantity),
                    cost_basis=Dezimal(6 * quantity),
                    **sold,
                ),
                AssetValuation(
                    product_type=product_type,
                    asset_key="IE00TWICE001",
                    currency="EUR",
                    market_value=Dezimal(10),
                    quantity=Dezimal(1),
                    cost_basis=Dezimal(8),
                    **kept,
                ),
            ]
            return AssetSnapshot(
                holder="broker",
                moment=datetime(2025, 1, day, 12),
                valuations=valuations if sold_first else valuations[::-1],
            )

        use_case, _ = _build([snapshot(1, 10), snapshot(2, 5)])

        result = await use_case.execute(
            GainsTimelineQuery(
                assets=[GainsAssetFilter(product_type=product_type)],
                entities=[uuid4()],
            )
        )

        assert [
            (point.metrics.value, point.metrics.net_contributions, point.metrics.gain)
            for point in result.points
        ] == [
            (Dezimal(110), Dezimal(68), Dezimal(42)),
            (Dezimal(60), Dezimal(18), Dezimal(42)),
        ]

    @pytest.mark.asyncio
    async def test_work_grows_with_the_assets_that_changed_and_not_faster(
        self, monkeypatch
    ):
        calls = 0
        identity_key = GetGainsTimelineImpl._identity_key

        def counted(identity):
            nonlocal calls
            calls += 1
            return identity_key(identity)

        monkeypatch.setattr(
            GetGainsTimelineImpl, "_identity_key", staticmethod(counted)
        )

        async def work(assets):
            nonlocal calls
            calls = 0
            use_case, _ = _build(
                [
                    AssetSnapshot(
                        holder="broker",
                        moment=datetime(2025, 1, day, 12),
                        valuations=[
                            AssetValuation(
                                product_type=ProductType.FUND,
                                asset_key=f"FUND{index}",
                                currency="EUR",
                                market_value=Dezimal(day * 100),
                                quantity=Dezimal(day),
                            )
                            for index in range(assets)
                        ],
                    )
                    for day in (1, 2, 3)
                ]
            )
            result = await use_case.execute(
                GainsTimelineQuery(
                    assets=[GainsAssetFilter(product_type=ProductType.FUND)],
                    entities=[uuid4()],
                )
            )
            assert result.points[-1].metrics.value == Dezimal(300 * assets)
            return calls

        assert await work(40) < 3 * await work(20)

    @pytest.mark.asyncio
    async def test_filters_values_and_flows_by_fund_portfolio_and_equity_type(self):
        moment = datetime(2025, 1, 1, 12)
        use_case, _ = _build(
            [
                AssetSnapshot(
                    holder="broker",
                    moment=moment,
                    valuations=[
                        AssetValuation(
                            product_type=ProductType.FUND,
                            asset_key="IE00RETIREMENT",
                            currency="EUR",
                            market_value=Dezimal(100),
                            quantity=Dezimal(1),
                            portfolio_name="Retirement",
                        ),
                        AssetValuation(
                            product_type=ProductType.FUND,
                            asset_key="IE00BROKERAGE",
                            currency="EUR",
                            market_value=Dezimal(200),
                            quantity=Dezimal(1),
                            portfolio_name="Brokerage",
                        ),
                        AssetValuation(
                            product_type=ProductType.STOCK_ETF,
                            asset_key="ETF",
                            currency="EUR",
                            market_value=Dezimal(300),
                            quantity=Dezimal(1),
                            equity_type=EquityType.ETF,
                        ),
                        AssetValuation(
                            product_type=ProductType.STOCK_ETF,
                            asset_key="STOCK",
                            currency="EUR",
                            market_value=Dezimal(400),
                            quantity=Dezimal(1),
                            equity_type=EquityType.STOCK,
                        ),
                    ],
                )
            ],
            flows=[
                GainsFlow(
                    holder="broker",
                    product_type=ProductType.FUND,
                    asset_key="IE00RETIREMENT",
                    moment=moment,
                    amount=Dezimal(100),
                    currency="EUR",
                    quantity=Dezimal(1),
                    portfolio_name="Retirement",
                    transaction_type=TxType.BUY,
                ),
                GainsFlow(
                    holder="broker",
                    product_type=ProductType.FUND,
                    asset_key="IE00BROKERAGE",
                    moment=moment,
                    amount=Dezimal(200),
                    currency="EUR",
                    quantity=Dezimal(1),
                    portfolio_name="Brokerage",
                    transaction_type=TxType.BUY,
                ),
                GainsFlow(
                    holder="broker",
                    product_type=ProductType.STOCK_ETF,
                    asset_key="ETF",
                    moment=moment,
                    amount=Dezimal(300),
                    currency="EUR",
                    quantity=Dezimal(1),
                    equity_type=EquityType.ETF,
                    transaction_type=TxType.BUY,
                ),
                GainsFlow(
                    holder="broker",
                    product_type=ProductType.STOCK_ETF,
                    asset_key="STOCK",
                    moment=moment,
                    amount=Dezimal(400),
                    currency="EUR",
                    quantity=Dezimal(1),
                    equity_type=EquityType.STOCK,
                    transaction_type=TxType.BUY,
                ),
            ],
        )

        result = await use_case.execute(
            GainsTimelineQuery(
                assets=[
                    GainsAssetFilter(
                        product_type=ProductType.FUND,
                        portfolio_names=["Retirement"],
                    ),
                    GainsAssetFilter(
                        product_type=ProductType.STOCK_ETF,
                        equity_types=[EquityType.ETF],
                    ),
                ],
                entities=[uuid4()],
            )
        )

        metrics = result.points[0].metrics
        assert metrics.value == Dezimal(400)
        assert metrics.net_contributions == Dezimal(400)
        assert metrics.gain == Dezimal(0)

    @pytest.mark.asyncio
    async def test_filters_crypto_values_and_flows_by_wallet(self):
        wallet_id = uuid4()
        other_wallet_id = uuid4()
        moment = datetime(2025, 1, 1, 12)
        use_case, _ = _build(
            [
                AssetSnapshot(
                    holder="wallets",
                    moment=moment,
                    valuations=[
                        AssetValuation(
                            product_type=ProductType.CRYPTO,
                            asset_key="BTC",
                            currency="EUR",
                            market_value=Dezimal(100),
                            quantity=Dezimal(1),
                            wallet_id=wallet_id,
                        ),
                        AssetValuation(
                            product_type=ProductType.CRYPTO,
                            asset_key="ETH",
                            currency="EUR",
                            market_value=Dezimal(200),
                            quantity=Dezimal(2),
                            wallet_id=other_wallet_id,
                        ),
                    ],
                )
            ],
            flows=[
                GainsFlow(
                    holder="wallets",
                    product_type=ProductType.CRYPTO,
                    asset_key="BTC",
                    moment=moment,
                    amount=Dezimal(100),
                    currency="EUR",
                    quantity=Dezimal(1),
                    transaction_type=TxType.BUY,
                    wallet_id=wallet_id,
                ),
                GainsFlow(
                    holder="wallets",
                    product_type=ProductType.CRYPTO,
                    asset_key="BTC",
                    moment=moment,
                    amount=Dezimal(50),
                    currency="EUR",
                    quantity=Dezimal("0.5"),
                    transaction_type=TxType.BUY,
                ),
            ],
        )

        result = await use_case.execute(
            GainsTimelineQuery(
                assets=[
                    GainsAssetFilter(
                        product_type=ProductType.CRYPTO,
                        wallet_ids=[wallet_id],
                    )
                ],
                entities=[uuid4()],
            )
        )

        metrics = result.points[0].metrics
        assert metrics.value == Dezimal(100)
        assert metrics.net_contributions == Dezimal(100)
        assert metrics.gain == Dezimal(0)

    @pytest.mark.asyncio
    async def test_sums_values_per_holder_in_networth_order(self):
        first_holder_values = (
            "1534.3740",
            "475.7239",
            "927.2671",
            "2243.7967",
            "683.2371",
            "7617.2161",
            "1901.6370",
        )
        second_holder_values = (
            ("GBP", "5500.0"),
            ("USD", "110.0"),
            ("EUR", "900.0"),
            ("EUR", "500.0"),
        )
        first_holder = [
            AssetValuation(
                product_type=ProductType.FUND,
                asset_key=f"first-{index}",
                currency="EUR",
                market_value=Dezimal(value),
            )
            for index, value in enumerate(first_holder_values)
        ]
        second_holder = [
            AssetValuation(
                product_type=ProductType.FUND,
                asset_key=f"second-{index}",
                currency=currency,
                market_value=Dezimal(value),
            )
            for index, (currency, value) in enumerate(second_holder_values)
        ]
        rates = {
            "EUR": {
                "GBP": Dezimal("0.85650695"),
                "USD": Dezimal("1.15232445"),
            }
        }
        use_case, _ = _build(
            [
                AssetSnapshot(
                    holder="first",
                    moment=datetime(2025, 1, 1, 12),
                    valuations=first_holder,
                ),
                AssetSnapshot(
                    holder="second",
                    moment=datetime(2025, 1, 1, 12),
                    valuations=second_holder,
                ),
            ],
            rates=rates,
        )
        query = GainsTimelineQuery(
            assets=[GainsAssetFilter(product_type=ProductType.FUND)],
            entities=[uuid4()],
        )

        result = await use_case.execute(query)

        first_total = sum(
            (valuation.market_value for valuation in first_holder), Dezimal(0)
        )
        second_total = sum(
            (
                valuation.market_value
                if valuation.currency == "EUR"
                else valuation.market_value / rates["EUR"][valuation.currency]
                for valuation in second_holder
            ),
            Dezimal(0),
        )
        flat_total = sum(
            (
                valuation.market_value
                if valuation.currency == "EUR"
                else valuation.market_value / rates["EUR"][valuation.currency]
                for valuation in [*first_holder, *second_holder]
            ),
            Dezimal(0),
        )

        assert first_total + second_total != flat_total
        assert result.points[0].metrics.value == first_total + second_total

    @pytest.mark.asyncio
    async def test_revalues_historic_commodity_values_without_transactions(self):
        first_day = date(2025, 1, 1)
        second_day = date(2025, 1, 2)
        metal = AsyncMock()
        metal.get_price_history.return_value = HistoricMetalRates(
            unit=WeightUnit.TROY_OUNCE,
            days=(first_day, second_day),
            prices={"EUR": (Dezimal(100), Dezimal(110))},
        )
        use_case, _ = _build(
            [
                AssetSnapshot(
                    holder="commodity-holder",
                    moment=datetime(2025, 1, 1, 12),
                    valuations=[
                        AssetValuation(
                            product_type=ProductType.COMMODITY,
                            asset_key="GOLD:Gold Coins",
                            currency="EUR",
                            market_value=Dezimal(100),
                            quantity=Dezimal(1),
                            cost_basis=Dezimal(100),
                            commodity_type=CommodityType.GOLD,
                            weight=Dezimal(1),
                            weight_unit=WeightUnit.TROY_OUNCE,
                        )
                    ],
                )
            ],
            metal=metal,
        )
        query = GainsTimelineQuery(
            assets=[GainsAssetFilter(product_type=ProductType.COMMODITY)],
            entities=[uuid4()],
        )

        result = await use_case.execute(query)

        by_day = {point.date: point.metrics for point in result.points}
        assert by_day[first_day].value == Dezimal(100)
        assert by_day[second_day].value == Dezimal(110)
        assert by_day[second_day].net_contributions == Dezimal(100)
        assert by_day[second_day].gain == Dezimal(10)
        metal.get_price_history.assert_awaited_once_with(CommodityType.GOLD)

    @pytest.mark.asyncio
    async def test_skips_historic_metal_request_without_affected_commodity(self):
        metal = AsyncMock()
        use_case, _ = _build(
            [
                AssetSnapshot(
                    holder="commodity-holder",
                    moment=datetime.combine(
                        COMMODITY_HISTORIC_CUTOFF, datetime.min.time()
                    ),
                    valuations=[
                        AssetValuation(
                            product_type=ProductType.COMMODITY,
                            asset_key="GOLD:Gold Coins",
                            currency="EUR",
                            market_value=Dezimal(100),
                            quantity=Dezimal(1),
                            cost_basis=Dezimal(100),
                            commodity_type=CommodityType.GOLD,
                            weight=Dezimal(1),
                            weight_unit=WeightUnit.TROY_OUNCE,
                        )
                    ],
                )
            ],
            metal=metal,
        )
        query = GainsTimelineQuery(
            assets=[GainsAssetFilter(product_type=ProductType.COMMODITY)],
            entities=[uuid4()],
        )

        await use_case.execute(query)

        metal.get_price_history.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_infers_crypto_contribution_from_quantity_without_transactions(self):
        first_day = date(2025, 1, 1)
        second_day = date(2025, 1, 2)
        use_case, _ = _build(
            [
                _snapshot(first_day, "1", "100"),
                _snapshot(second_day, "2", "250"),
            ]
        )

        result = await use_case.execute(_query())

        by_day = {point.date: point.metrics for point in result.points}
        assert by_day[first_day].net_contributions == Dezimal(100)
        assert by_day[second_day].net_contributions == Dezimal(225)
        assert by_day[second_day].gain == Dezimal(25)
        assert by_day[second_day].period_return == Dezimal(
            "0.111111111111111111111111111"
        )
        assert by_day[second_day].index == Dezimal("111.1111111111111111111111111")

    @pytest.mark.asyncio
    async def test_uses_crypto_buy_transaction_without_double_counting_quantity(self):
        first_day = date(2025, 1, 1)
        second_day = date(2025, 1, 2)
        use_case, _ = _build(
            [
                _snapshot(first_day, "1", "100"),
                _snapshot(second_day, "2", "250"),
            ],
            [_flow(second_day, TxType.BUY, "125", quantity="1")],
        )

        result = await use_case.execute(_query())

        metrics = result.points[-1].metrics
        assert metrics.net_contributions == Dezimal(225)
        assert metrics.gain == Dezimal(25)
        assert metrics.period_return == Dezimal("0.111111111111111111111111111")
        assert metrics.index == Dezimal("111.1111111111111111111111111")

    @pytest.mark.asyncio
    async def test_treats_dividend_as_withdrawal_for_time_weighted_return(self):
        first_day = date(2025, 1, 1)
        second_day = date(2025, 1, 2)
        use_case, _ = _build(
            [
                _snapshot(first_day, "1", "100"),
                _snapshot(second_day, "1", "95"),
            ],
            [_flow(second_day, TxType.DIVIDEND, "5")],
        )

        result = await use_case.execute(_query())

        metrics = result.points[-1].metrics
        assert metrics.net_contributions == Dezimal(95)
        assert metrics.gain == Dezimal(0)
        assert metrics.period_return == Dezimal(0)
        assert metrics.index == Dezimal(100)

    @pytest.mark.asyncio
    async def test_dividend_credits_gain_net_of_withholding_tax(self):
        first_day = date(2025, 1, 1)
        second_day = date(2025, 1, 2)
        dividend = GainsFlow(
            holder="wallet",
            product_type=ProductType.CRYPTO,
            asset_key="BTC",
            moment=datetime(second_day.year, second_day.month, second_day.day, 12),
            amount=Dezimal(5),
            currency="EUR",
            retentions=Dezimal(1),
            transaction_type=TxType.DIVIDEND,
        )
        use_case, _ = _build(
            [
                _snapshot(first_day, "1", "100"),
                _snapshot(second_day, "1", "100"),
            ],
            [dividend],
        )

        result = await use_case.execute(_query())

        metrics = result.points[-1].metrics
        assert metrics.net_contributions == Dezimal(96)
        assert metrics.gain == Dezimal(4)

    @pytest.mark.asyncio
    async def test_accrues_deposit_interest_between_position_snapshots(self):
        first_day = date(2025, 1, 1)
        second_day = date(2025, 1, 2)
        snapshot = AssetSnapshot(
            holder="deposit-holder",
            moment=datetime(first_day.year, first_day.month, first_day.day, 12),
            valuations=[
                AssetValuation(
                    product_type=ProductType.DEPOSIT,
                    asset_key="deposit",
                    currency="EUR",
                    market_value=Dezimal(100),
                    cost_basis=Dezimal(100),
                    interest_rate=Dezimal("0.365"),
                    start_date=first_day,
                    maturity=date(2025, 1, 10),
                )
            ],
        )
        use_case, _ = _build([snapshot])
        query = GainsTimelineQuery(
            assets=[GainsAssetFilter(product_type=ProductType.DEPOSIT)],
            entities=[uuid4()],
            to_date=second_day,
            accrue_fixed_income=FixedIncomeAccrual.GROSS,
        )

        result = await use_case.execute(query)

        metrics = result.points[-1].metrics
        assert metrics.value == Dezimal("100.1")
        assert metrics.gain == Dezimal("0.1")
        assert metrics.period_return == Dezimal("0.001")
        assert metrics.index == Dezimal("100.1")

    @pytest.mark.asyncio
    async def test_defaults_to_no_fixed_income_accrual(self):
        first_day = date(2025, 1, 1)
        second_day = date(2025, 1, 2)
        snapshot = AssetSnapshot(
            holder="deposit-holder",
            moment=datetime(first_day.year, first_day.month, first_day.day, 12),
            valuations=[
                AssetValuation(
                    product_type=ProductType.DEPOSIT,
                    asset_key="deposit",
                    currency="EUR",
                    market_value=Dezimal(100),
                    cost_basis=Dezimal(100),
                    interest_rate=Dezimal("0.365"),
                    start_date=first_day,
                    maturity=date(2025, 1, 10),
                )
            ],
        )
        use_case, _ = _build([snapshot])
        query = GainsTimelineQuery(
            assets=[GainsAssetFilter(product_type=ProductType.DEPOSIT)],
            entities=[uuid4()],
            to_date=second_day,
        )

        result = await use_case.execute(query)

        assert [point.date for point in result.points] == [first_day]
        assert result.points[0].metrics.value == Dezimal(100)
        assert result.points[0].metrics.gain == Dezimal(0)

    @pytest.mark.asyncio
    async def test_accrues_matured_deposit_from_known_net_interest(self):
        first_day = date(2025, 1, 1)
        before_maturity = date(2025, 1, 4)
        maturity_day = date(2025, 1, 5)
        valuation = AssetValuation(
            product_type=ProductType.DEPOSIT,
            asset_key="deposit",
            currency="EUR",
            market_value=Dezimal(100),
            cost_basis=Dezimal(100),
            interest_rate=Dezimal("0.365"),
            start_date=first_day,
            maturity=maturity_day,
        )

        def snapshot(day, valuations):
            return AssetSnapshot(
                holder="deposit-holder",
                moment=datetime(day.year, day.month, day.day, 12),
                valuations=valuations,
            )

        def flow(day, transaction_type, amount, retentions="0", net_amount=None):
            return GainsFlow(
                holder="deposit-holder",
                product_type=ProductType.DEPOSIT,
                asset_key="deposit",
                moment=datetime(day.year, day.month, day.day, 12),
                amount=Dezimal(amount),
                currency="EUR",
                retentions=Dezimal(retentions),
                net_amount=Dezimal(net_amount) if net_amount is not None else None,
                transaction_type=transaction_type,
            )

        use_case, _ = _build(
            [
                snapshot(first_day, [valuation]),
                snapshot(before_maturity, [valuation]),
                snapshot(maturity_day, []),
            ],
            [
                flow(first_day, TxType.INVESTMENT, "100"),
                flow(maturity_day, TxType.REPAYMENT, "100"),
                flow(maturity_day, TxType.INTEREST, "0.4", "0.08", "0.32"),
            ],
        )
        query = GainsTimelineQuery(
            assets=[GainsAssetFilter(product_type=ProductType.DEPOSIT)],
            entities=[uuid4()],
            to_date=maturity_day,
            accrue_fixed_income=FixedIncomeAccrual.NET,
        )

        result = await use_case.execute(query)

        by_day = {point.date: point.metrics for point in result.points}
        assert by_day[before_maturity].gain == Dezimal("0.24")
        assert by_day[maturity_day].gain == Dezimal("0.32")

    @pytest.mark.asyncio
    async def test_does_not_double_count_opening_cost_basis_and_buy_transaction(self):
        first_day = date(2025, 1, 1)
        use_case, _ = _build(
            [_snapshot(first_day, "1", "100", cost_basis="100")],
            [_flow(first_day, TxType.BUY, "100", quantity="1")],
        )

        result = await use_case.execute(_query())

        assert result.points[0].metrics.net_contributions == Dezimal(100)
        assert result.points[0].metrics.gain == Dezimal(0)

    @pytest.mark.asyncio
    async def test_reconciles_buy_before_first_position_snapshot(self):
        first_snapshot_day = date(2025, 1, 1)
        buy_day = date(2025, 1, 2)
        valuation_day = date(2025, 1, 3)

        def empty_snapshot(snapshot_day):
            return AssetSnapshot(
                holder="wallet",
                moment=datetime(
                    snapshot_day.year, snapshot_day.month, snapshot_day.day, 12
                ),
            )

        use_case, _ = _build(
            [
                empty_snapshot(first_snapshot_day),
                empty_snapshot(buy_day),
                _snapshot(valuation_day, "1", "95", cost_basis="100"),
            ],
            [
                _flow(date(2024, 11, 1), TxType.BUY, "100", quantity="1"),
                _flow(date(2024, 11, 2), TxType.SELL, "120", quantity="1"),
                _flow(buy_day, TxType.BUY, "100", quantity="1"),
            ],
        )

        result = await use_case.execute(_query())

        by_day = {point.date: point.metrics for point in result.points}
        assert by_day[date(2024, 11, 1)].value == Dezimal(100)
        assert by_day[date(2024, 11, 1)].gain == Dezimal(0)
        assert by_day[date(2024, 11, 2)].value == Dezimal(0)
        assert by_day[date(2024, 11, 2)].gain == Dezimal(20)
        assert by_day[date(2024, 12, 15)].value == Dezimal(0)
        assert by_day[date(2024, 12, 15)].gain == Dezimal(20)
        assert by_day[buy_day].value == Dezimal(100)
        assert by_day[buy_day].gain == Dezimal(20)
        metrics = result.points[-1].metrics
        assert metrics.value == Dezimal(95)
        assert metrics.cost_basis == Dezimal(100)
        assert metrics.net_contributions == Dezimal(80)
        assert metrics.gain == Dezimal(15)
        assert result.quality == GainsQuality.ESTIMATED

    @pytest.mark.asyncio
    async def test_shows_a_buy_on_its_day_when_the_next_save_has_its_units(self):
        first_day = date(2025, 1, 1)
        buy_day = date(2025, 1, 2)
        observed_day = date(2025, 1, 3)
        unrelated_snapshot = AssetSnapshot(
            holder="other-wallet",
            moment=datetime(buy_day.year, buy_day.month, buy_day.day, 12),
        )
        use_case, _ = _build(
            [
                _snapshot(first_day, "1", "100", cost_basis="100"),
                unrelated_snapshot,
                _snapshot(observed_day, "2", "210", cost_basis="200"),
            ],
            [_flow(buy_day, TxType.BUY, "100", quantity="1")],
        )

        result = await use_case.execute(_query())

        assert [point.date for point in result.points] == [
            first_day,
            buy_day,
            observed_day,
        ]
        bought = result.points[1].metrics
        assert bought.value == Dezimal(200)
        assert bought.net_contributions == Dezimal(200)
        assert bought.cost_basis == Dezimal(200)
        metrics = result.points[-1].metrics
        assert metrics.value == Dezimal(210)
        assert metrics.net_contributions == Dezimal(200)
        assert metrics.gain == Dezimal(10)

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "amount, price",
        [
            pytest.param("13.5", "102", id="paid more than the units are worth"),
            pytest.param("10.2", "137", id="price of something else"),
        ],
    )
    async def test_a_holding_is_worth_what_the_trade_says_closest_to_its_saves(
        self, amount, price
    ):
        first_day = date(2025, 1, 1)
        buy_day = date(2025, 1, 3)
        observed_day = date(2025, 1, 5)
        buy = _flow(buy_day, TxType.BUY, amount, quantity="0.1")
        buy.price = Dezimal(price)
        use_case, _ = _build(
            [
                _snapshot(first_day, "10", "1000", cost_basis="1000"),
                _snapshot(observed_day, "10.1", "1040.3", cost_basis="1013.5"),
            ],
            [buy],
        )

        result = await use_case.execute(_query())

        by_day = {point.date: point.metrics for point in result.points}
        # 10.1 units at 102
        assert by_day[buy_day].value == Dezimal("1030.2")
        assert by_day[buy_day].net_contributions == Dezimal(1000) + Dezimal(amount)

    @pytest.mark.asyncio
    async def test_waits_for_asset_snapshot_before_emitting_a_buy_that_does_not_add_up(
        self,
    ):
        first_day = date(2025, 1, 1)
        buy_day = date(2025, 1, 2)
        observed_day = date(2025, 1, 3)
        unrelated_snapshot = AssetSnapshot(
            holder="other-wallet",
            moment=datetime(buy_day.year, buy_day.month, buy_day.day, 12),
        )
        use_case, _ = _build(
            [
                _snapshot(first_day, "1", "100", cost_basis="100"),
                unrelated_snapshot,
                _snapshot(observed_day, "3", "315", cost_basis="300"),
            ],
            [_flow(buy_day, TxType.BUY, "100", quantity="1")],
        )

        result = await use_case.execute(_query())

        assert [point.date for point in result.points] == [first_day, observed_day]
        metrics = result.points[-1].metrics
        assert metrics.value == Dezimal(315)
        assert metrics.net_contributions == Dezimal(305)
        assert metrics.gain == Dezimal(10)

    @pytest.mark.asyncio
    async def test_emits_observed_holder_while_another_market_flow_is_pending(self):
        first_day = date(2025, 1, 1)
        stale_day = date(2025, 1, 2)

        def valuation(asset_key, market_value):
            return AssetValuation(
                product_type=ProductType.CRYPTO,
                asset_key=asset_key,
                currency="EUR",
                quantity=Dezimal(1),
                market_value=Dezimal(market_value),
                cost_basis=Dezimal(100),
            )

        def snapshot(day, holder, asset_key, market_value):
            return AssetSnapshot(
                holder=holder,
                moment=datetime(day.year, day.month, day.day, 12),
                valuations=[valuation(asset_key, market_value)],
            )

        use_case, _ = _build(
            [
                snapshot(first_day, "pending", "PENDING", "100"),
                snapshot(first_day, "observed", "OBSERVED", "100"),
                snapshot(stale_day, "pending", "PENDING", "95"),
                snapshot(stale_day, "observed", "OBSERVED", "110"),
            ],
            [
                GainsFlow(
                    holder="pending",
                    product_type=ProductType.CRYPTO,
                    asset_key="PENDING",
                    moment=datetime(stale_day.year, stale_day.month, stale_day.day, 12),
                    amount=Dezimal(100),
                    currency="EUR",
                    quantity=Dezimal(1),
                    transaction_type=TxType.BUY,
                )
            ],
        )

        result = await use_case.execute(_query())

        assert [point.date for point in result.points] == [first_day, stale_day]
        metrics = result.points[-1].metrics
        assert metrics.value == Dezimal(205)
        assert metrics.net_contributions == Dezimal(200)
        assert metrics.gain == Dezimal(5)

    @pytest.mark.asyncio
    async def test_releases_historical_quantity_mismatch_before_later_buy(self):
        first_day = date(2025, 1, 1)
        mismatched_observation_day = date(2025, 1, 3)
        later_buy_day = date(2025, 1, 4)
        later_observation_day = date(2025, 1, 5)
        use_case, _ = _build(
            [
                _snapshot(first_day, "10", "100", cost_basis="100"),
                _snapshot(mismatched_observation_day, "12", "120", cost_basis="120"),
                _snapshot(later_observation_day, "13", "130", cost_basis="130"),
            ],
            [
                _flow(date(2025, 1, 2), TxType.BUY, "10", quantity="1"),
                _flow(later_buy_day, TxType.BUY, "10", quantity="1"),
            ],
        )

        result = await use_case.execute(_query())

        by_day = {point.date: point.metrics for point in result.points}
        assert by_day[first_day].value == Dezimal(100)
        assert by_day[mismatched_observation_day].value == Dezimal(120)
        metrics = by_day[later_observation_day]
        assert metrics.value == Dezimal(130)
        assert metrics.net_contributions == Dezimal(130)
        assert metrics.gain == Dezimal(0)
        assert all(
            by_day[day].period_return == Dezimal(0)
            for day in (date(2025, 1, 2), date(2025, 1, 4))
        )

    @pytest.mark.asyncio
    async def test_keeps_late_released_buy_out_of_quantity_residual(self):
        first_day = date(2025, 1, 1)
        buy_day = date(2025, 1, 2)
        unchanged_day = date(2025, 1, 3)
        released_day = date(2025, 1, 4)
        use_case, _ = _build(
            [
                _snapshot(first_day, "10", "100", cost_basis="100"),
                _snapshot(unchanged_day, "10", "100", cost_basis="100"),
                _snapshot(released_day, "11", "110", cost_basis="110"),
            ],
            [_flow(buy_day, TxType.BUY, "10", quantity="1")],
        )

        result = await use_case.execute(_query())

        metrics = {point.date: point.metrics for point in result.points}[released_day]
        assert metrics.value == Dezimal(110)
        assert metrics.net_contributions == Dezimal(110)
        assert metrics.gain == Dezimal(0)

    @pytest.mark.asyncio
    async def test_keeps_late_released_sell_out_of_quantity_residual(self):
        first_day = date(2025, 1, 1)
        sell_day = date(2025, 1, 2)
        unchanged_day = date(2025, 1, 3)
        released_day = date(2025, 1, 4)
        use_case, _ = _build(
            [
                _snapshot(first_day, "10", "100", cost_basis="100"),
                _snapshot(unchanged_day, "10", "100", cost_basis="100"),
                _snapshot(released_day, "9", "90", cost_basis="90"),
            ],
            [_flow(sell_day, TxType.SELL, "10", quantity="1")],
        )

        result = await use_case.execute(_query())

        metrics = {point.date: point.metrics for point in result.points}[released_day]
        assert metrics.value == Dezimal(90)
        assert metrics.net_contributions == Dezimal(90)
        assert metrics.gain == Dezimal(0)
        assert metrics.period_return == Dezimal(0)
        assert metrics.index == Dezimal(100)
        assert result.quality == GainsQuality.COMPLETE
        assert result.warnings == []

    @pytest.mark.asyncio
    async def test_waits_for_quantity_change_after_stale_asset_snapshot(self):
        first_day = date(2025, 1, 1)
        buy_day = date(2025, 1, 2)
        observed_day = date(2025, 1, 3)
        use_case, _ = _build(
            [
                _snapshot(first_day, "1", "100", cost_basis="100"),
                _snapshot(buy_day, "1", "95", cost_basis="100"),
                _snapshot(observed_day, "2", "210", cost_basis="200"),
            ],
            [_flow(buy_day, TxType.BUY, "100", quantity="1")],
        )

        result = await use_case.execute(_query())

        assert [point.date for point in result.points] == [first_day, observed_day]
        metrics = result.points[-1].metrics
        assert metrics.value == Dezimal(210)
        assert metrics.net_contributions == Dezimal(200)
        assert metrics.gain == Dezimal(10)

    @pytest.mark.asyncio
    async def test_replaces_stale_fund_after_full_transfer_arrives(self):
        first_day = date(2025, 1, 1)
        transfer_day = date(2025, 1, 2)
        completion_day = date(2025, 1, 3)

        def valuation(asset_key, quantity, value, cost_basis):
            return AssetValuation(
                product_type=ProductType.FUND,
                asset_key=asset_key,
                currency="EUR",
                quantity=Dezimal(quantity),
                market_value=Dezimal(value),
                cost_basis=Dezimal(cost_basis),
            )

        def snapshot(day, valuations):
            return AssetSnapshot(
                holder="wallet",
                moment=datetime(day.year, day.month, day.day, 12),
                valuations=valuations,
            )

        def flow(day, asset_key, transaction_type, amount, quantity):
            return GainsFlow(
                holder="wallet",
                product_type=ProductType.FUND,
                asset_key=asset_key,
                moment=datetime(day.year, day.month, day.day, 12),
                amount=Dezimal(amount),
                currency="EUR",
                quantity=Dezimal(quantity),
                transaction_type=transaction_type,
            )

        use_case, _ = _build(
            [
                snapshot(first_day, [valuation("OLD", "100", "1000", "900")]),
                snapshot(
                    transfer_day,
                    [
                        valuation("OLD", "100", "1000", "900"),
                        valuation("NEW", "2", "20", "20"),
                    ],
                ),
                snapshot(
                    completion_day,
                    [
                        valuation("OLD", "100", "1000", "900"),
                        valuation("NEW", "102", "1000", "1020"),
                    ],
                ),
            ],
            [
                flow(transfer_day, "OLD", TxType.TRANSFER_OUT, "1000", "100"),
                flow(transfer_day, "NEW", TxType.TRANSFER_IN, "1000", "100"),
            ],
        )
        query = GainsTimelineQuery(
            assets=[GainsAssetFilter(product_type=ProductType.FUND)],
            entities=[uuid4()],
        )

        result = await use_case.execute(query)

        metrics = result.points[-1].metrics
        assert metrics.value == Dezimal(1000)
        assert metrics.cost_basis == Dezimal(1020)
        assert metrics.index == Dezimal(100)

    @pytest.mark.asyncio
    async def test_split_transfer_legs_do_not_inflate_contributions(self):
        first_day = date(2025, 1, 1)
        transfer_day = date(2025, 1, 2)
        arrival_day = date(2025, 1, 4)

        def valuation(asset_key, quantity, value, cost_basis):
            return AssetValuation(
                product_type=ProductType.FUND,
                asset_key=asset_key,
                currency="EUR",
                quantity=Dezimal(quantity),
                market_value=Dezimal(value),
                cost_basis=Dezimal(cost_basis),
            )

        def snapshot(day, valuations):
            return AssetSnapshot(
                holder="wallet",
                moment=datetime(day.year, day.month, day.day, 12),
                valuations=valuations,
            )

        def flow(day, asset_key, transaction_type, amount, quantity):
            return GainsFlow(
                holder="wallet",
                product_type=ProductType.FUND,
                asset_key=asset_key,
                moment=datetime(day.year, day.month, day.day, 12),
                amount=Dezimal(amount),
                currency="EUR",
                quantity=Dezimal(quantity),
                transaction_type=transaction_type,
            )

        source = valuation("SRC", "140.511", "2244", "1900")
        use_case, _ = _build(
            [
                snapshot(first_day, [source]),
                snapshot(transfer_day, [source]),
                snapshot(
                    arrival_day,
                    [
                        valuation("SRC", "0.001", "0.02", "0"),
                        valuation("A", "10", "1122", "1122"),
                        valuation("B", "5", "350", "350"),
                        valuation("C", "8", "772", "772"),
                    ],
                ),
            ],
            [
                flow(transfer_day, "SRC", TxType.TRANSFER_OUT, "1122", "71.08"),
                flow(transfer_day, "SRC", TxType.TRANSFER_OUT, "350", "22.09"),
                flow(transfer_day, "SRC", TxType.TRANSFER_OUT, "772", "47.34"),
                flow(transfer_day, "A", TxType.TRANSFER_IN, "1122", "10"),
                flow(transfer_day, "B", TxType.TRANSFER_IN, "350", "5"),
                flow(transfer_day, "C", TxType.TRANSFER_IN, "772", "8"),
            ],
        )
        query = GainsTimelineQuery(
            assets=[GainsAssetFilter(product_type=ProductType.FUND)],
            entities=[uuid4()],
        )

        result = await use_case.execute(query)

        opening = result.points[0].metrics
        metrics = result.points[-1].metrics
        assert metrics.value == Dezimal("2244.02")
        assert metrics.net_contributions == opening.net_contributions

    @pytest.mark.asyncio
    async def test_switch_nets_out_when_the_arriving_leg_is_listed_first(self):
        first_day = date(2025, 1, 1)
        switch_day = date(2025, 1, 2)
        arrival_day = date(2025, 1, 3)

        def valuation(asset_key, quantity, value, cost_basis):
            return AssetValuation(
                product_type=ProductType.FUND,
                asset_key=asset_key,
                currency="EUR",
                quantity=Dezimal(quantity),
                market_value=Dezimal(value),
                cost_basis=Dezimal(cost_basis),
            )

        def snapshot(day, valuations):
            return AssetSnapshot(
                holder="wallet",
                moment=datetime(day.year, day.month, day.day, 12),
                valuations=valuations,
            )

        def flow(day, asset_key, transaction_type, amount, quantity):
            return GainsFlow(
                holder="wallet",
                product_type=ProductType.FUND,
                asset_key=asset_key,
                moment=datetime(day.year, day.month, day.day, 12),
                amount=Dezimal(amount),
                currency="EUR",
                quantity=Dezimal(quantity),
                transaction_type=transaction_type,
            )

        source = valuation("SRC", "100", "1000", "900")
        use_case, _ = _build(
            [
                snapshot(first_day, [source]),
                snapshot(switch_day, [source]),
                snapshot(
                    arrival_day,
                    [
                        valuation("SRC", "98.95", "772.29", "672.29"),
                        valuation("DST", "0.57", "226.73", "226.73"),
                    ],
                ),
            ],
            [
                flow(switch_day, "DST", TxType.SWITCH_TO, "226.73", "0.57"),
                flow(switch_day, "SRC", TxType.SWITCH_FROM, "227.71", "1.05"),
            ],
        )
        query = GainsTimelineQuery(
            assets=[GainsAssetFilter(product_type=ProductType.FUND)],
            entities=[uuid4()],
        )

        result = await use_case.execute(query)

        opening = result.points[0].metrics
        metrics = result.points[-1].metrics
        assert metrics.value == Dezimal("999.02")
        assert metrics.net_contributions == opening.net_contributions

    @pytest.mark.asyncio
    async def test_transfer_in_flight_keeps_its_value_until_it_settles(self):
        buy_day = date(2025, 1, 1)
        out_day = date(2025, 2, 3)
        in_day = date(2025, 2, 6)

        def flow(day, asset_key, transaction_type, amount, quantity):
            return GainsFlow(
                holder="wallet",
                product_type=ProductType.FUND,
                asset_key=asset_key,
                moment=datetime(day.year, day.month, day.day, 12),
                amount=Dezimal(amount),
                currency="EUR",
                quantity=Dezimal(quantity),
                transaction_type=transaction_type,
            )

        use_case, _ = _build(
            [],
            [
                flow(buy_day, "SRC", TxType.BUY, "1200", "100"),
                flow(out_day, "SRC", TxType.TRANSFER_OUT, "1200", "100"),
                flow(in_day, "DST", TxType.TRANSFER_IN, "1200", "80"),
            ],
        )

        result = await use_case.execute(
            GainsTimelineQuery(
                assets=[GainsAssetFilter(product_type=ProductType.FUND)],
                entities=[uuid4()],
                from_date=buy_day,
                to_date=date(2025, 2, 10),
            )
        )

        values = {point.date: point.metrics.value for point in result.points}
        # the fund switch takes days to settle, but the redeemed money is still
        # ours while it travels between the two funds
        assert values[date(2025, 2, 4)] == Dezimal(1200)
        assert values[date(2025, 2, 5)] == Dezimal(1200)
        assert set(values.values()) == {Dezimal(1200)}

    @staticmethod
    def _fund_flow(day, asset_key, kind, amount, quantity, currency="EUR"):
        return GainsFlow(
            holder="wallet",
            product_type=ProductType.FUND,
            asset_key=asset_key,
            moment=datetime(day.year, day.month, day.day, 12),
            amount=Dezimal(amount),
            currency=currency,
            quantity=Dezimal(quantity),
            transaction_type=kind,
        )

    @staticmethod
    def _fund_save(day, *holdings):
        return AssetSnapshot(
            holder="wallet",
            moment=datetime(day.year, day.month, day.day, 13),
            valuations=[
                AssetValuation(
                    product_type=ProductType.FUND,
                    asset_key=asset_key,
                    currency="EUR",
                    market_value=Dezimal(value),
                    cost_basis=Dezimal(cost),
                    quantity=Dezimal(quantity),
                )
                for asset_key, quantity, value, cost in holdings
            ],
        )

    async def _fund_metrics(self, snapshots, flows, until):
        use_case, _ = _build(snapshots, flows)
        result = await use_case.execute(
            GainsTimelineQuery(
                assets=[GainsAssetFilter(product_type=ProductType.FUND)],
                entities=[uuid4()],
                to_date=until,
            )
        )
        return {point.date: point.metrics for point in result.points}

    @pytest.mark.asyncio
    @pytest.mark.parametrize("days_travelling", [1, 3, 7])
    async def test_a_transfer_from_a_saved_fund_is_kept_while_it_travels(
        self, days_travelling
    ):
        out_day = date(2025, 2, 3)
        in_day = out_day + timedelta(days=days_travelling)
        until = in_day + timedelta(days=5)

        metrics = await self._fund_metrics(
            [
                self._fund_save(date(2025, 1, 20), ("SRC", 100, 1200, 1000)),
                self._fund_save(out_day + timedelta(days=1), ("SRC", 100, 1200, 1000)),
                self._fund_save(in_day, ("SRC", 40, 480, 400), ("DST", 10, 720, 600)),
            ],
            [
                self._fund_flow(out_day, "SRC", TxType.TRANSFER_OUT, "720", "60"),
                self._fund_flow(in_day, "DST", TxType.TRANSFER_IN, "720", "10"),
            ],
            until,
        )

        assert {metric.value for metric in metrics.values()} == {Dezimal(1200)}
        assert {metric.net_contributions for metric in metrics.values()} == {
            Dezimal(1000)
        }

    @pytest.mark.asyncio
    async def test_parts_of_a_fund_moved_to_others_arrive_on_their_own_day(self):
        out_day = date(2025, 2, 3)

        metrics = await self._fund_metrics(
            [
                self._fund_save(date(2025, 1, 20), ("SRC", 100, 1200, 1000)),
                # one arrived and the source still shows all it had
                self._fund_save(
                    date(2025, 2, 6), ("SRC", 100, 1200, 1000), ("ONE", 5, 480, 400)
                ),
                self._fund_save(
                    date(2025, 2, 10), ("ONE", 5, 480, 400), ("TWO", 7, 720, 600)
                ),
            ],
            [
                self._fund_flow(out_day, "SRC", TxType.TRANSFER_OUT, "480", "40"),
                self._fund_flow(out_day, "SRC", TxType.TRANSFER_OUT, "720", "60"),
                self._fund_flow(
                    date(2025, 2, 6), "ONE", TxType.TRANSFER_IN, "480", "5"
                ),
                self._fund_flow(
                    date(2025, 2, 10), "TWO", TxType.TRANSFER_IN, "720", "7"
                ),
            ],
            date(2025, 2, 15),
        )

        assert metrics[date(2025, 2, 2)].value == Dezimal(1200)
        assert metrics[date(2025, 2, 8)].value == Dezimal(1200)
        assert metrics[date(2025, 2, 10)].value == Dezimal(1200)
        assert {metric.net_contributions for metric in metrics.values()} == {
            Dezimal(1000)
        }

    @pytest.mark.asyncio
    async def test_money_moved_without_a_price_keeps_what_it_was_worth(self):
        bought, moved = date(2025, 1, 1), date(2025, 2, 3)

        metrics = await self._fund_metrics(
            [],
            [
                self._fund_flow(bought, "SRC", TxType.BUY, "1000", "100"),
                self._fund_flow(moved, "SRC", TxType.TRANSFER_OUT, "1200", "100"),
                self._fund_flow(moved, "DST", TxType.TRANSFER_IN, "1200", "80"),
            ],
            date(2025, 2, 10),
        )

        assert metrics[date(2025, 2, 2)].value == Dezimal(1000)
        assert metrics[moved].value == Dezimal(1200)
        assert metrics[moved].cost_basis == Dezimal(1000)
        assert metrics[date(2025, 2, 10)].value == Dezimal(1200)
        assert metrics[date(2025, 2, 10)].net_contributions == Dezimal(1000)

    def test_transfers_at_the_same_time_are_paired_by_amount(self):
        day = date(2025, 2, 3)
        first = self._fund_flow(day, "A", TxType.TRANSFER_OUT, "1000", "10")
        second = self._fund_flow(day, "B", TxType.TRANSFER_OUT, "1008", "10")
        # the one of B arrives before
        to_c = self._fund_flow(
            day + timedelta(days=2), "C", TxType.TRANSFER_IN, "1008", "5"
        )
        to_d = self._fund_flow(
            day + timedelta(days=6), "D", TxType.TRANSFER_IN, "1000", "5"
        )

        pairs = GetGainsTimelineImpl._replay_transfer_pairs([first, second, to_c, to_d])

        assert pairs == {id(to_c): second, id(to_d): first}

    def test_transfers_of_the_same_amount_are_paired_by_day(self):
        flows = []
        for offset in (0, 7):
            day = date(2025, 2, 3) + timedelta(days=offset)
            flows += [
                self._fund_flow(day, "A", TxType.TRANSFER_OUT, "50", "1"),
                self._fund_flow(
                    day + timedelta(days=5), "B", TxType.TRANSFER_IN, "50", "1"
                ),
            ]

        pairs = GetGainsTimelineImpl._replay_transfer_pairs(flows)

        assert pairs == {id(flows[1]): flows[0], id(flows[3]): flows[2]}

    @pytest.mark.parametrize(
        "days, currency, amount",
        [(8, "EUR", "1000"), (2, "USD", "1000"), (2, "EUR", "900")],
    )
    def test_unrelated_transfers_are_not_paired(self, days, currency, amount):
        day = date(2025, 2, 3)
        outgoing = self._fund_flow(day, "A", TxType.TRANSFER_OUT, "1000", "10")
        incoming = self._fund_flow(
            day + timedelta(days=days), "B", TxType.TRANSFER_IN, amount, "5", currency
        )

        assert GetGainsTimelineImpl._replay_transfer_pairs([outgoing, incoming]) == {}

    def test_a_switch_does_not_take_the_money_of_an_earlier_one(self):
        # one fund split in two, days after another switch of a similar amount
        earlier, day = date(2025, 2, 3), date(2025, 2, 6)
        flows = [
            self._fund_flow(earlier, "A", TxType.SWITCH_FROM, "100", "10"),
            self._fund_flow(day, "B", TxType.SWITCH_FROM, "400", "10"),
            self._fund_flow(day, "C", TxType.SWITCH_TO, "99.5", "5"),
            self._fund_flow(day, "D", TxType.SWITCH_TO, "300", "5"),
        ]

        assert GetGainsTimelineImpl._replay_transfer_pairs(flows) == {}

    @pytest.mark.asyncio
    async def test_position_without_units_does_not_estimate_the_day(self):
        buy_day = date(2025, 1, 1)

        use_case, _ = _build(
            [],
            [
                GainsFlow(
                    holder="wallet",
                    product_type=ProductType.FUND,
                    asset_key="N5138",
                    moment=datetime(buy_day.year, buy_day.month, buy_day.day, 12),
                    amount=Dezimal(50),
                    currency="EUR",
                    quantity=Dezimal(0),
                    transaction_type=TxType.BUY,
                )
            ],
        )

        result = await use_case.execute(
            GainsTimelineQuery(
                assets=[GainsAssetFilter(product_type=ProductType.FUND)],
                entities=[uuid4()],
                from_date=buy_day,
                to_date=date(2025, 1, 10),
            )
        )

        # the broker reported no share count, so the amount paid is the exact
        # figure and there is no missing price to warn about
        assert not any(point.estimated for point in result.points)
        assert result.points[-1].metrics.value == Dezimal(50)

    @pytest.mark.asyncio
    async def test_recurring_transfers_out_do_not_retire_the_source(self):
        def valuation(asset_key, quantity, value, cost_basis):
            return AssetValuation(
                product_type=ProductType.FUND,
                asset_key=asset_key,
                currency="EUR",
                quantity=Dezimal(quantity),
                market_value=Dezimal(value),
                cost_basis=Dezimal(cost_basis),
            )

        def snapshot(day, valuations):
            return AssetSnapshot(
                holder="wallet",
                moment=datetime(day.year, day.month, day.day, 12),
                valuations=valuations,
            )

        def flow(day, asset_key, transaction_type, amount, quantity):
            return GainsFlow(
                holder="wallet",
                product_type=ProductType.FUND,
                asset_key=asset_key,
                moment=datetime(day.year, day.month, day.day, 12),
                amount=Dezimal(amount),
                currency="EUR",
                quantity=Dezimal(quantity),
                transaction_type=transaction_type,
            )

        snapshots = [
            snapshot(date(2025, 1, 1), [valuation("SRC", "100", "1000", "1000")])
        ]
        flows = []
        # each drip leaves a smaller source behind, so no single move empties it
        for index, day in enumerate((2, 4, 6), start=1):
            transfer_day = date(2025, 1, day)
            flows.append(flow(transfer_day, "SRC", TxType.TRANSFER_OUT, "300", "30"))
            flows.append(flow(transfer_day, "DST", TxType.TRANSFER_IN, "300", "30"))
            snapshots.append(
                snapshot(
                    date(2025, 1, day + 1),
                    [
                        valuation(
                            "SRC",
                            str(100 - 30 * index),
                            str(1000 - 300 * index),
                            "1000",
                        ),
                        valuation("DST", str(30 * index), str(300 * index), "0"),
                    ],
                )
            )

        use_case, _ = _build(snapshots, flows)
        query = GainsTimelineQuery(
            assets=[GainsAssetFilter(product_type=ProductType.FUND)],
            entities=[uuid4()],
        )

        result = await use_case.execute(query)

        opening = result.points[0].metrics
        metrics = result.points[-1].metrics
        assert metrics.value == Dezimal("1000")
        assert metrics.net_contributions == opening.net_contributions

    @pytest.mark.asyncio
    async def test_partial_transfer_out_keeps_the_remaining_position(self):
        first_day = date(2025, 1, 1)
        transfer_day = date(2025, 1, 2)
        arrival_day = date(2025, 1, 4)

        def valuation(asset_key, quantity, value, cost_basis):
            return AssetValuation(
                product_type=ProductType.FUND,
                asset_key=asset_key,
                currency="EUR",
                quantity=Dezimal(quantity),
                market_value=Dezimal(value),
                cost_basis=Dezimal(cost_basis),
            )

        def snapshot(day, valuations):
            return AssetSnapshot(
                holder="wallet",
                moment=datetime(day.year, day.month, day.day, 12),
                valuations=valuations,
            )

        def flow(day, asset_key, transaction_type, amount, quantity):
            return GainsFlow(
                holder="wallet",
                product_type=ProductType.FUND,
                asset_key=asset_key,
                moment=datetime(day.year, day.month, day.day, 12),
                amount=Dezimal(amount),
                currency="EUR",
                quantity=Dezimal(quantity),
                transaction_type=transaction_type,
            )

        source = valuation("SRC", "200", "2000", "1800")
        use_case, _ = _build(
            [
                snapshot(first_day, [source]),
                snapshot(transfer_day, [source]),
                snapshot(
                    arrival_day,
                    [
                        valuation("SRC", "150", "1500", "1350"),
                        valuation("DST", "10", "500", "500"),
                    ],
                ),
            ],
            [
                flow(transfer_day, "SRC", TxType.TRANSFER_OUT, "500", "50"),
                flow(transfer_day, "DST", TxType.TRANSFER_IN, "500", "10"),
            ],
        )
        query = GainsTimelineQuery(
            assets=[GainsAssetFilter(product_type=ProductType.FUND)],
            entities=[uuid4()],
        )

        result = await use_case.execute(query)

        opening = result.points[0].metrics
        metrics = result.points[-1].metrics
        assert metrics.value == Dezimal(2000)
        assert metrics.net_contributions == opening.net_contributions

    @pytest.mark.asyncio
    async def test_settled_trade_does_not_release_an_in_flight_transfer(self):
        first_day = date(2025, 1, 1)
        trade_day = date(2025, 1, 2)
        arrival_day = date(2025, 1, 3)

        def valuation(asset_key, quantity, value, cost_basis):
            return AssetValuation(
                product_type=ProductType.FUND,
                asset_key=asset_key,
                currency="EUR",
                quantity=Dezimal(quantity),
                market_value=Dezimal(value),
                cost_basis=Dezimal(cost_basis),
            )

        def snapshot(day, valuations):
            return AssetSnapshot(
                holder="wallet",
                moment=datetime(day.year, day.month, day.day, 12),
                valuations=valuations,
            )

        def flow(day, asset_key, transaction_type, amount, quantity):
            return GainsFlow(
                holder="wallet",
                product_type=ProductType.FUND,
                asset_key=asset_key,
                moment=datetime(day.year, day.month, day.day, 12),
                amount=Dezimal(amount),
                currency="EUR",
                quantity=Dezimal(quantity),
                transaction_type=transaction_type,
            )

        use_case, _ = _build(
            [
                snapshot(first_day, [valuation("SRC", "188.31", "2700", "2400")]),
                # only the buy has settled, the switch legs are still in flight
                snapshot(trade_day, [valuation("SRC", "189.351", "2715", "2415")]),
                snapshot(
                    arrival_day,
                    [
                        valuation("SRC", "140.511", "2015", "1724"),
                        valuation("A", "20", "296.05", "296.05"),
                        valuation("B", "30", "394.79", "394.79"),
                    ],
                ),
            ],
            [
                flow(trade_day, "SRC", TxType.BUY, "15", "1.041"),
                flow(trade_day, "SRC", TxType.TRANSFER_OUT, "296.05", "20.93"),
                flow(trade_day, "SRC", TxType.TRANSFER_OUT, "394.79", "27.91"),
                flow(trade_day, "A", TxType.TRANSFER_IN, "296.05", "20"),
                flow(trade_day, "B", TxType.TRANSFER_IN, "394.79", "30"),
            ],
        )
        query = GainsTimelineQuery(
            assets=[GainsAssetFilter(product_type=ProductType.FUND)],
            entities=[uuid4()],
        )

        result = await use_case.execute(query)

        opening = result.points[0].metrics
        metrics = result.points[-1].metrics
        assert metrics.net_contributions == opening.net_contributions + Dezimal(15)

    @pytest.mark.asyncio
    async def test_split_transfer_outs_drop_stale_source_snapshot(self):
        from domain.instrument_history import InstrumentPricePoint

        first_day = date(2025, 1, 1)
        transfer_day = date(2025, 1, 2)
        stale_day = date(2025, 1, 3)

        def valuation(asset_key, quantity, value, cost_basis):
            return AssetValuation(
                product_type=ProductType.FUND,
                asset_key=asset_key,
                currency="EUR",
                quantity=Dezimal(quantity),
                market_value=Dezimal(value),
                cost_basis=Dezimal(cost_basis),
            )

        def snapshot(day, valuations):
            return AssetSnapshot(
                holder="wallet",
                moment=datetime(day.year, day.month, day.day, 12),
                valuations=valuations,
            )

        def flow(day, asset_key, transaction_type, amount, quantity):
            return GainsFlow(
                holder="wallet",
                product_type=ProductType.FUND,
                asset_key=asset_key,
                moment=datetime(day.year, day.month, day.day, 12),
                amount=Dezimal(amount),
                currency="EUR",
                quantity=Dezimal(quantity),
                transaction_type=transaction_type,
            )

        port = AsyncMock(spec=GainsTimelinePort)
        port.get_data_version.return_value = "1"
        port.get_asset_snapshots.return_value = [
            snapshot(first_day, [valuation("OLD", "100", "1000", "900")]),
            snapshot(stale_day, [valuation("OLD", "100", "1000", "900")]),
        ]
        port.get_flows.return_value = [
            flow(transfer_day, "OLD", TxType.TRANSFER_OUT, "400", "40"),
            flow(transfer_day, "OLD", TxType.TRANSFER_OUT, "350", "35"),
            flow(transfer_day, "OLD", TxType.TRANSFER_OUT, "250", "25"),
            flow(transfer_day, "NEW", TxType.TRANSFER_IN, "400", "40"),
            flow(transfer_day, "NEW", TxType.TRANSFER_IN, "350", "35"),
            flow(transfer_day, "NEW", TxType.TRANSFER_IN, "250", "25"),
        ]
        port.get_settlements.return_value = []
        exchange = AsyncMock()
        exchange.get.return_value = {}
        entity = AsyncMock()
        entity.get_disabled_entities.return_value = []
        entity.get_all.return_value = []
        metal = AsyncMock()
        metal.get_price_history.return_value = None
        history_storage = AsyncMock()
        history_storage.is_no_result.return_value = False
        history_storage.get_known.return_value = {}
        history_storage.get_history.return_value = [
            InstrumentPricePoint(date=transfer_day, price=Dezimal(10), currency="EUR"),
            InstrumentPricePoint(date=stale_day, price=Dezimal(10), currency="EUR"),
        ]
        history_storage.get_covered_range.return_value = (transfer_day, stale_day)
        history_storage.get_resolved_symbol.return_value = None
        history_provider = AsyncMock()
        history_provider.get_history.return_value = ([], None, None)
        history_provider.get_splits.return_value = []
        use_case = GetGainsTimelineImpl(
            port, exchange, entity, metal, history_provider, history_storage
        )
        query = GainsTimelineQuery(
            assets=[GainsAssetFilter(product_type=ProductType.FUND)],
            entities=[uuid4()],
        )

        result = await use_case.execute(query)

        by_day = {point.date: point.metrics for point in result.points}
        after = by_day[transfer_day]
        stale = by_day[stale_day]
        assert after.value == Dezimal(1000)
        assert after.net_contributions == Dezimal(900)
        assert after.gain == Dezimal(100)
        assert stale.value == Dezimal(1000)
        assert stale.net_contributions == Dezimal(900)
        assert stale.gain == Dezimal(100)

    @pytest.mark.asyncio
    async def test_buy_before_the_range_is_part_of_its_opening(self):
        seed_day = date(2025, 1, 1)
        buy_day = date(2025, 1, 3)
        range_from = date(2025, 1, 5)
        snapshot_day = date(2025, 1, 7)

        def valuation(quantity, value, cost_basis):
            return AssetValuation(
                product_type=ProductType.FUND,
                asset_key="ACC",
                currency="EUR",
                quantity=Dezimal(quantity),
                market_value=Dezimal(value),
                cost_basis=Dezimal(cost_basis),
            )

        def snapshot(day, value):
            return AssetSnapshot(
                holder="wallet",
                moment=datetime(day.year, day.month, day.day, 12),
                valuations=[value],
            )

        port = AsyncMock(spec=GainsTimelinePort)
        port.get_data_version.return_value = "1"
        port.get_asset_snapshots.return_value = [
            snapshot(seed_day, valuation("10", "1000", "900")),
            snapshot(snapshot_day, valuation("11", "1150", "1000")),
        ]
        port.get_flows.return_value = [
            GainsFlow(
                holder="wallet",
                product_type=ProductType.FUND,
                asset_key="ACC",
                moment=datetime(buy_day.year, buy_day.month, buy_day.day, 12),
                amount=Dezimal(100),
                currency="EUR",
                quantity=Dezimal(1),
                transaction_type=TxType.BUY,
            )
        ]
        port.get_settlements.return_value = []
        exchange = AsyncMock()
        exchange.get.return_value = {}
        entity = AsyncMock()
        entity.get_disabled_entities.return_value = []
        entity.get_all.return_value = []
        metal = AsyncMock()
        metal.get_price_history.return_value = None
        use_case = GetGainsTimelineImpl(port, exchange, entity, metal)

        result = await use_case.execute(
            GainsTimelineQuery(
                assets=[GainsAssetFilter(product_type=ProductType.FUND)],
                entities=[uuid4()],
                from_date=range_from,
            )
        )

        by_day = {point.date: point.metrics for point in result.points}
        assert result.opening_value == Dezimal(1100)
        assert by_day[snapshot_day].net_contributions == Dezimal(0)
        assert by_day[snapshot_day].gain == Dezimal(50)

    @pytest.mark.asyncio
    async def test_bounded_handover_ignores_cost_carried_by_internal_transfer(self):
        from domain.instrument_history import InstrumentPricePoint

        seed_day = date(2025, 1, 1)
        range_from = date(2025, 1, 2)
        transfer_day = date(2025, 1, 3)
        buy_day = date(2025, 1, 4)
        snapshot_day = date(2025, 1, 6)

        def valuation(asset_key, quantity, value, cost_basis):
            return AssetValuation(
                product_type=ProductType.FUND,
                asset_key=asset_key,
                currency="EUR",
                quantity=Dezimal(quantity),
                market_value=Dezimal(value),
                cost_basis=Dezimal(cost_basis),
            )

        def snapshot(day, valuations):
            return AssetSnapshot(
                holder="wallet",
                moment=datetime(day.year, day.month, day.day, 12),
                valuations=valuations,
            )

        def flow(day, asset_key, transaction_type, amount, quantity):
            return GainsFlow(
                holder="wallet",
                product_type=ProductType.FUND,
                asset_key=asset_key,
                moment=datetime(day.year, day.month, day.day, 12),
                amount=Dezimal(amount),
                currency="EUR",
                quantity=Dezimal(quantity),
                transaction_type=transaction_type,
            )

        port = AsyncMock(spec=GainsTimelinePort)
        port.get_data_version.return_value = "1"
        port.get_asset_snapshots.return_value = [
            snapshot(seed_day, [valuation("OLD", "10", "1000", "900")]),
            snapshot(snapshot_day, [valuation("NEW", "6", "1300", "1100")]),
        ]
        port.get_flows.return_value = [
            flow(transfer_day, "OLD", TxType.TRANSFER_OUT, "1000", "10"),
            flow(transfer_day, "NEW", TxType.TRANSFER_IN, "1000", "5"),
            flow(buy_day, "NEW", TxType.BUY, "200", "1"),
        ]
        port.get_settlements.return_value = []
        exchange = AsyncMock()
        exchange.get.return_value = {}
        entity = AsyncMock()
        entity.get_disabled_entities.return_value = []
        entity.get_all.return_value = []
        metal = AsyncMock()
        metal.get_price_history.return_value = None
        history_storage = AsyncMock()
        history_storage.is_no_result.return_value = False
        history_storage.get_known.return_value = {}
        history_storage.get_resolved_symbol.return_value = None
        history_storage.get_history.return_value = [
            InstrumentPricePoint(date=transfer_day, price=Dezimal(200), currency="EUR"),
            InstrumentPricePoint(date=buy_day, price=Dezimal(200), currency="EUR"),
        ]
        history_storage.get_covered_range.return_value = (transfer_day, buy_day)
        history_provider = AsyncMock()
        history_provider.get_history.return_value = ([], None, None)
        history_provider.get_splits.return_value = []
        use_case = GetGainsTimelineImpl(
            port, exchange, entity, metal, history_provider, history_storage
        )

        result = await use_case.execute(
            GainsTimelineQuery(
                assets=[GainsAssetFilter(product_type=ProductType.FUND)],
                entities=[uuid4()],
                from_date=range_from,
            )
        )

        by_day = {point.date: point.metrics for point in result.points}
        assert result.opening_value == Dezimal(1000)
        # the switch carries cost across assets, so only the buy is a contribution
        assert by_day[snapshot_day].net_contributions == Dezimal(200)
        assert by_day[snapshot_day].gain == Dezimal(100)

    @pytest.mark.asyncio
    async def test_stale_snapshot_overlays_in_range_buy_at_market(self):
        from domain.instrument_history import InstrumentPricePoint

        seed_day = date(2025, 12, 25)
        range_from = date(2026, 1, 1)
        buy_day = date(2026, 1, 20)
        covering_day = date(2026, 2, 28)

        def valuation(quantity, value, cost_basis):
            return AssetValuation(
                product_type=ProductType.FUND,
                asset_key="IE000N4ZYX28",
                currency="EUR",
                quantity=Dezimal(quantity),
                market_value=Dezimal(value),
                cost_basis=Dezimal(cost_basis),
            )

        def snapshot(day, value):
            return AssetSnapshot(
                holder="wallet",
                moment=datetime(day.year, day.month, day.day, 12),
                valuations=[value],
            )

        port = AsyncMock(spec=GainsTimelinePort)
        port.get_data_version.return_value = "1"
        port.get_asset_snapshots.return_value = [
            snapshot(seed_day, valuation("10", "1000", "900")),
            snapshot(covering_day, valuation("11", "1150", "1000")),
        ]
        port.get_flows.return_value = [
            GainsFlow(
                holder="wallet",
                product_type=ProductType.FUND,
                asset_key="IE000N4ZYX28",
                moment=datetime(buy_day.year, buy_day.month, buy_day.day, 12),
                amount=Dezimal(100),
                currency="EUR",
                quantity=Dezimal(1),
                transaction_type=TxType.BUY,
            )
        ]
        port.get_settlements.return_value = []
        exchange = AsyncMock()
        exchange.get.return_value = {}
        entity = AsyncMock()
        entity.get_disabled_entities.return_value = []
        entity.get_all.return_value = []
        metal = AsyncMock()
        metal.get_price_history.return_value = None
        history_storage = AsyncMock()
        history_storage.is_no_result.return_value = False
        history_storage.get_known.return_value = {}
        history_storage.get_resolved_symbol.return_value = None
        history_storage.get_history.return_value = [
            InstrumentPricePoint(date=buy_day, price=Dezimal(100), currency="EUR"),
            InstrumentPricePoint(date=covering_day, price=Dezimal(100), currency="EUR"),
        ]
        history_storage.get_covered_range.return_value = (buy_day, covering_day)
        history_provider = AsyncMock()
        history_provider.get_history.return_value = ([], None, None)
        history_provider.get_splits.return_value = []
        use_case = GetGainsTimelineImpl(
            port, exchange, entity, metal, history_provider, history_storage
        )

        result = await use_case.execute(
            GainsTimelineQuery(
                assets=[GainsAssetFilter(product_type=ProductType.FUND)],
                entities=[uuid4()],
                from_date=range_from,
            )
        )

        by_day = {point.date: point.metrics for point in result.points}
        bought = by_day[buy_day]
        assert result.opening_value == Dezimal(1000)
        assert bought.net_contributions == Dezimal(100)
        assert bought.value == Dezimal(1100)
        assert bought.gain == Dezimal(0)

    @pytest.mark.asyncio
    async def test_stale_snapshot_overlays_in_range_buy_at_book_without_price(self):
        seed_day = date(2025, 12, 25)
        range_from = date(2026, 1, 1)
        buy_day = date(2026, 1, 20)
        covering_day = date(2026, 2, 28)

        def valuation(quantity, value, cost_basis):
            return AssetValuation(
                product_type=ProductType.FUND,
                asset_key="IE000N4ZYX28",
                currency="EUR",
                quantity=Dezimal(quantity),
                market_value=Dezimal(value),
                cost_basis=Dezimal(cost_basis),
            )

        def snapshot(day, value):
            return AssetSnapshot(
                holder="wallet",
                moment=datetime(day.year, day.month, day.day, 12),
                valuations=[value],
            )

        use_case, _ = _build(
            [
                snapshot(seed_day, valuation("10", "1000", "900")),
                snapshot(covering_day, valuation("11", "1150", "1000")),
            ],
            [
                GainsFlow(
                    holder="wallet",
                    product_type=ProductType.FUND,
                    asset_key="IE000N4ZYX28",
                    moment=datetime(buy_day.year, buy_day.month, buy_day.day, 12),
                    amount=Dezimal(100),
                    currency="EUR",
                    quantity=Dezimal(1),
                    transaction_type=TxType.BUY,
                )
            ],
        )

        result = await use_case.execute(
            GainsTimelineQuery(
                assets=[GainsAssetFilter(product_type=ProductType.FUND)],
                entities=[uuid4()],
                from_date=range_from,
            )
        )

        by_day = {point.date: point.metrics for point in result.points}
        bought = by_day[buy_day]
        assert result.opening_value == Dezimal(1000)
        assert bought.net_contributions == Dezimal(100)
        assert bought.value == Dezimal(1100)
        assert bought.gain == Dezimal(0)

    @pytest.mark.asyncio
    async def test_retains_fixed_income_rate_when_later_snapshot_reports_zero(self):
        first_day = date(2025, 1, 1)
        second_day = date(2025, 1, 2)

        def valuation(rate):
            return AssetValuation(
                product_type=ProductType.REAL_ESTATE_CF,
                asset_key="Project",
                currency="EUR",
                market_value=Dezimal(100),
                cost_basis=Dezimal(100),
                interest_rate=Dezimal(rate),
                start_date=first_day,
                maturity=date(2025, 1, 10),
            )

        def snapshot(day, value):
            return AssetSnapshot(
                holder="holder",
                moment=datetime(day.year, day.month, day.day, 12),
                valuations=[value],
            )

        use_case, _ = _build(
            [
                snapshot(first_day, valuation("0.365")),
                snapshot(second_day, valuation(0)),
            ]
        )
        query = GainsTimelineQuery(
            assets=[GainsAssetFilter(product_type=ProductType.REAL_ESTATE_CF)],
            entities=[uuid4()],
            to_date=second_day,
            accrue_fixed_income=FixedIncomeAccrual.GROSS,
        )

        result = await use_case.execute(query)

        assert result.points[-1].metrics.value == Dezimal("100.1")

    @pytest.mark.asyncio
    async def test_accrues_real_estate_cf_net_interest_through_partial_repayment(self):
        first_day = date(2025, 1, 1)
        before_payment = date(2025, 1, 2)
        payment_day = date(2025, 1, 3)

        def valuation(amount):
            return AssetValuation(
                product_type=ProductType.REAL_ESTATE_CF,
                asset_key="Project",
                currency="EUR",
                market_value=Dezimal(amount),
                cost_basis=Dezimal(amount),
                interest_rate=Dezimal("0.365"),
                start_date=first_day,
                maturity=date(2025, 1, 10),
            )

        def snapshot(day, value):
            return AssetSnapshot(
                holder="holder",
                moment=datetime(day.year, day.month, day.day, 12),
                valuations=[value],
            )

        def flow(transaction_type, amount, retentions="0", net_amount=None):
            return GainsFlow(
                holder="holder",
                product_type=ProductType.REAL_ESTATE_CF,
                asset_key="Project",
                moment=datetime(
                    payment_day.year, payment_day.month, payment_day.day, 12
                )
                if transaction_type != TxType.INVESTMENT
                else datetime(first_day.year, first_day.month, first_day.day, 12),
                amount=Dezimal(amount),
                currency="EUR",
                retentions=Dezimal(retentions),
                net_amount=Dezimal(net_amount) if net_amount is not None else None,
                transaction_type=transaction_type,
            )

        use_case, _ = _build(
            [
                snapshot(first_day, valuation("500")),
                snapshot(before_payment, valuation("500")),
                snapshot(payment_day, valuation("400")),
            ],
            [
                flow(TxType.INVESTMENT, "500"),
                flow(TxType.REPAYMENT, "100"),
                flow(TxType.INTEREST, "10", "2", "8"),
            ],
        )
        query = GainsTimelineQuery(
            assets=[GainsAssetFilter(product_type=ProductType.REAL_ESTATE_CF)],
            entities=[uuid4()],
            to_date=payment_day,
            accrue_fixed_income=FixedIncomeAccrual.NET,
        )

        result = await use_case.execute(query)

        by_day = {point.date: point.metrics for point in result.points}
        assert by_day[before_payment].gain == Dezimal(4)
        assert by_day[payment_day].gain == Dezimal(8)

    @pytest.mark.asyncio
    async def test_holds_interest_until_delayed_partial_repayment_snapshot(self):
        first_day = date(2025, 1, 1)
        before_payment = date(2025, 1, 2)
        payment_day = date(2025, 1, 3)
        snapshot_day = date(2025, 1, 4)

        def valuation(amount):
            return AssetValuation(
                product_type=ProductType.REAL_ESTATE_CF,
                asset_key="Project",
                currency="EUR",
                market_value=Dezimal(amount),
                cost_basis=Dezimal(amount),
                interest_rate=Dezimal("0.365"),
                start_date=first_day,
                maturity=date(2025, 1, 10),
            )

        def snapshot(day, value):
            return AssetSnapshot(
                holder="holder",
                moment=datetime(day.year, day.month, day.day, 12),
                valuations=[value],
            )

        def flow(transaction_type, amount, retentions="0", net_amount=None):
            return GainsFlow(
                holder="holder",
                product_type=ProductType.REAL_ESTATE_CF,
                asset_key="Project",
                moment=datetime(
                    payment_day.year, payment_day.month, payment_day.day, 12
                )
                if transaction_type != TxType.INVESTMENT
                else datetime(first_day.year, first_day.month, first_day.day, 12),
                amount=Dezimal(amount),
                currency="EUR",
                retentions=Dezimal(retentions),
                net_amount=Dezimal(net_amount) if net_amount is not None else None,
                transaction_type=transaction_type,
            )

        use_case, _ = _build(
            [
                snapshot(first_day, valuation("500")),
                snapshot(before_payment, valuation("500")),
                snapshot(payment_day, valuation("500")),
                snapshot(snapshot_day, valuation("400")),
            ],
            [
                flow(TxType.INVESTMENT, "500"),
                flow(TxType.REPAYMENT, "100"),
                flow(TxType.INTEREST, "10", "2", "8"),
            ],
        )
        query = GainsTimelineQuery(
            assets=[GainsAssetFilter(product_type=ProductType.REAL_ESTATE_CF)],
            entities=[uuid4()],
            to_date=snapshot_day,
            accrue_fixed_income=FixedIncomeAccrual.NET,
        )

        result = await use_case.execute(query)

        by_day = {point.date: point.metrics for point in result.points}
        assert by_day[payment_day].gain == Dezimal(8)
        assert by_day[snapshot_day].gain == Dezimal("8.4")

    @pytest.mark.asyncio
    async def test_accounts_for_completed_fixed_income_without_snapshot(self):
        first_day = date(2025, 1, 1)
        snapshot_day = date(2025, 1, 2)
        active = AssetValuation(
            product_type=ProductType.FACTORING,
            asset_key="active",
            currency="EUR",
            market_value=Dezimal(100),
            cost_basis=Dezimal(100),
            interest_rate=Dezimal(0),
            start_date=first_day,
            maturity=date(2025, 1, 10),
        )
        snapshot = AssetSnapshot(
            holder="holder",
            moment=datetime(
                snapshot_day.year, snapshot_day.month, snapshot_day.day, 12
            ),
            valuations=[active],
        )

        def flow(transaction_type, amount):
            return GainsFlow(
                holder="holder",
                product_type=ProductType.FACTORING,
                asset_key="completed",
                moment=datetime(first_day.year, first_day.month, first_day.day, 12),
                amount=Dezimal(amount),
                currency="EUR",
                transaction_type=transaction_type,
            )

        use_case, _ = _build(
            [snapshot],
            [
                flow(TxType.INVESTMENT, "100"),
                flow(TxType.REPAYMENT, "100"),
                flow(TxType.INTEREST, "10"),
            ],
        )
        query = GainsTimelineQuery(
            assets=[GainsAssetFilter(product_type=ProductType.FACTORING)],
            entities=[uuid4()],
            to_date=snapshot_day,
            accrue_fixed_income=FixedIncomeAccrual.NONE,
        )

        result = await use_case.execute(query)

        metrics = result.points[-1].metrics
        assert metrics.net_contributions == Dezimal(90)
        assert metrics.gain == Dezimal(10)

    @pytest.mark.asyncio
    async def test_skips_zero_point_between_deposit_maturity_and_rollover(self):
        first_day = date(2025, 1, 1)
        maturity_day = date(2025, 1, 2)
        rollover_day = date(2025, 1, 3)

        def valuation(asset_key, amount):
            return AssetValuation(
                product_type=ProductType.DEPOSIT,
                asset_key=asset_key,
                currency="EUR",
                market_value=Dezimal(amount),
                cost_basis=Dezimal(amount),
                interest_rate=Dezimal(0),
                start_date=first_day,
                maturity=maturity_day,
            )

        def snapshot(day, valuations):
            return AssetSnapshot(
                holder="holder",
                moment=datetime(day.year, day.month, day.day, 12),
                valuations=valuations,
            )

        def flow(day, asset_key, transaction_type, amount):
            return GainsFlow(
                holder="holder",
                product_type=ProductType.DEPOSIT,
                asset_key=asset_key,
                moment=datetime(day.year, day.month, day.day, 12),
                amount=Dezimal(amount),
                currency="EUR",
                transaction_type=transaction_type,
            )

        use_case, _ = _build(
            [
                snapshot(first_day, [valuation("old", "1000")]),
                snapshot(maturity_day, []),
                snapshot(rollover_day, [valuation("new", "1000")]),
            ],
            [
                flow(maturity_day, "old", TxType.REPAYMENT, "1000"),
                flow(maturity_day, "old", TxType.INTEREST, "10"),
                flow(maturity_day, "new", TxType.INVESTMENT, "1000"),
            ],
        )
        query = GainsTimelineQuery(
            assets=[GainsAssetFilter(product_type=ProductType.DEPOSIT)],
            entities=[uuid4()],
            accrue_fixed_income=FixedIncomeAccrual.NONE,
        )

        result = await use_case.execute(query)

        assert [point.date for point in result.points] == [first_day, rollover_day]
        assert result.points[-1].metrics.gain == Dezimal(10)

    @pytest.mark.asyncio
    async def test_stale_unreconciled_inflow_does_not_suppress_idle_days(self):
        stale_day = date(2024, 6, 1)
        first_day = date(2025, 1, 1)
        maturity_day = date(2025, 1, 2)
        reinvest_day = date(2025, 1, 6)

        def valuation(asset_key, amount):
            return AssetValuation(
                product_type=ProductType.FACTORING,
                asset_key=asset_key,
                currency="EUR",
                market_value=Dezimal(amount),
                cost_basis=Dezimal(amount),
                interest_rate=Dezimal(0),
                start_date=first_day,
                maturity=maturity_day,
            )

        def snapshot(day, valuations):
            return AssetSnapshot(
                holder="holder",
                moment=datetime(day.year, day.month, day.day, 12),
                valuations=valuations,
            )

        def flow(day, asset_key, transaction_type, amount):
            return GainsFlow(
                holder="holder",
                product_type=ProductType.FACTORING,
                asset_key=asset_key,
                moment=datetime(day.year, day.month, day.day, 12),
                amount=Dezimal(amount),
                currency="EUR",
                transaction_type=transaction_type,
            )

        use_case, _ = _build(
            [
                snapshot(first_day, [valuation("old", "1000")]),
                snapshot(maturity_day, []),
                snapshot(reinvest_day, [valuation("new", "1000")]),
            ],
            [
                # never reconciles against a snapshot - must not block the series
                flow(stale_day, "ghost", TxType.INVESTMENT, "500"),
                flow(maturity_day, "old", TxType.REPAYMENT, "1000"),
                flow(maturity_day, "old", TxType.INTEREST, "10"),
                flow(reinvest_day, "new", TxType.INVESTMENT, "1000"),
            ],
        )
        query = GainsTimelineQuery(
            assets=[GainsAssetFilter(product_type=ProductType.FACTORING)],
            entities=[uuid4()],
            accrue_fixed_income=FixedIncomeAccrual.NONE,
        )

        result = await use_case.execute(query)

        emitted = {point.date for point in result.points}
        assert {date(2025, 1, 3), date(2025, 1, 4), date(2025, 1, 5)} <= emitted

    @pytest.mark.asyncio
    async def test_keeps_flat_points_while_no_deposit_is_held(self):
        first_day = date(2025, 1, 1)
        maturity_day = date(2025, 1, 2)
        reinvest_day = date(2025, 1, 6)

        def valuation(asset_key, amount):
            return AssetValuation(
                product_type=ProductType.DEPOSIT,
                asset_key=asset_key,
                currency="EUR",
                market_value=Dezimal(amount),
                cost_basis=Dezimal(amount),
                interest_rate=Dezimal(0),
                start_date=first_day,
                maturity=maturity_day,
            )

        def snapshot(day, valuations):
            return AssetSnapshot(
                holder="holder",
                moment=datetime(day.year, day.month, day.day, 12),
                valuations=valuations,
            )

        def flow(day, asset_key, transaction_type, amount):
            return GainsFlow(
                holder="holder",
                product_type=ProductType.DEPOSIT,
                asset_key=asset_key,
                moment=datetime(day.year, day.month, day.day, 12),
                amount=Dezimal(amount),
                currency="EUR",
                transaction_type=transaction_type,
            )

        use_case, _ = _build(
            [
                snapshot(first_day, [valuation("old", "1000")]),
                snapshot(maturity_day, []),
                snapshot(reinvest_day, [valuation("new", "1000")]),
            ],
            [
                flow(maturity_day, "old", TxType.REPAYMENT, "1000"),
                flow(maturity_day, "old", TxType.INTEREST, "10"),
                flow(reinvest_day, "new", TxType.INVESTMENT, "1000"),
            ],
        )
        query = GainsTimelineQuery(
            assets=[GainsAssetFilter(product_type=ProductType.DEPOSIT)],
            entities=[uuid4()],
            accrue_fixed_income=FixedIncomeAccrual.NONE,
        )

        result = await use_case.execute(query)

        by_day = {point.date: point.metrics for point in result.points}
        assert [point.date for point in result.points] == [
            first_day,
            maturity_day,
            date(2025, 1, 3),
            date(2025, 1, 4),
            date(2025, 1, 5),
            reinvest_day,
        ]
        for idle_day in (date(2025, 1, 3), date(2025, 1, 4), date(2025, 1, 5)):
            assert by_day[idle_day].value == Dezimal(0)
            assert by_day[idle_day].gain == Dezimal(10)

    @pytest.mark.asyncio
    async def test_defers_deposit_rollover_flows_until_replacement_snapshot(self):
        first_day = date(2025, 1, 1)
        rollover_day = date(2025, 1, 2)
        replacement_day = date(2025, 1, 3)

        def valuation(asset_key, amount):
            return AssetValuation(
                product_type=ProductType.DEPOSIT,
                asset_key=asset_key,
                currency="EUR",
                market_value=Dezimal(amount),
                cost_basis=Dezimal(amount),
                interest_rate=Dezimal(0),
                start_date=first_day,
                maturity=rollover_day,
            )

        def snapshot(day, valuations):
            return AssetSnapshot(
                holder="holder",
                moment=datetime(day.year, day.month, day.day, 12),
                valuations=valuations,
            )

        def flow(asset_key, transaction_type, amount):
            return GainsFlow(
                holder="holder",
                product_type=ProductType.DEPOSIT,
                asset_key=asset_key,
                moment=datetime(
                    rollover_day.year, rollover_day.month, rollover_day.day, 12
                ),
                amount=Dezimal(amount),
                currency="EUR",
                transaction_type=transaction_type,
            )

        use_case, _ = _build(
            [
                snapshot(first_day, [valuation("old", "20000")]),
                snapshot(rollover_day, [valuation("old", "20000")]),
                snapshot(replacement_day, [valuation("new", "10000")]),
            ],
            [
                flow("old", TxType.REPAYMENT, "20000"),
                flow("old", TxType.INTEREST, "10"),
                flow("new", TxType.INVESTMENT, "10000"),
            ],
        )
        query = GainsTimelineQuery(
            assets=[GainsAssetFilter(product_type=ProductType.DEPOSIT)],
            entities=[uuid4()],
            accrue_fixed_income=FixedIncomeAccrual.NONE,
        )

        result = await use_case.execute(query)

        by_day = {point.date: point.metrics for point in result.points}
        assert by_day[rollover_day].gain == Dezimal(0)
        assert by_day[replacement_day].gain == Dezimal(10)
        assert by_day[replacement_day].period_return == Dezimal("0.0005")

    @pytest.mark.asyncio
    async def test_converts_fixed_income_accrual_to_target_currency(self):
        first_day = date(2025, 1, 1)
        second_day = date(2025, 1, 2)
        snapshot = AssetSnapshot(
            holder="deposit-holder",
            moment=datetime(first_day.year, first_day.month, first_day.day, 12),
            valuations=[
                AssetValuation(
                    product_type=ProductType.DEPOSIT,
                    asset_key="deposit",
                    currency="USD",
                    market_value=Dezimal(100),
                    cost_basis=Dezimal(100),
                    interest_rate=Dezimal("0.365"),
                    start_date=first_day,
                    maturity=date(2025, 1, 10),
                )
            ],
        )
        use_case, _ = _build([snapshot], rates={"EUR": {"USD": Dezimal(2)}})
        query = GainsTimelineQuery(
            assets=[GainsAssetFilter(product_type=ProductType.DEPOSIT)],
            entities=[uuid4()],
            base_currency="EUR",
            to_date=second_day,
            accrue_fixed_income=FixedIncomeAccrual.GROSS,
        )

        result = await use_case.execute(query)

        metrics = result.points[-1].metrics
        assert metrics.value == Dezimal("50.05")
        assert metrics.gain == Dezimal("0.05")

    @pytest.mark.asyncio
    async def test_reuses_cache_until_data_version_changes(self):
        first_day = date(2025, 1, 1)
        use_case, port = _build([_snapshot(first_day, "1", "100")])
        query = _query()

        await use_case.execute(query)
        await use_case.execute(query)

        assert port.get_asset_snapshots.await_count == 1
        assert port.get_flows.await_count == 1
        assert port.get_settlements.await_count == 1

        port.get_data_version.return_value = "2"
        await use_case.execute(query)

        assert port.get_asset_snapshots.await_count == 2

    @pytest.mark.asyncio
    async def test_wallet_filters_have_distinct_cache_entries(self):
        first_day = date(2025, 1, 1)
        entity_id = uuid4()
        use_case, port = _build([_snapshot(first_day, "1", "100")])

        for wallet_id in (uuid4(), uuid4()):
            await use_case.execute(
                GainsTimelineQuery(
                    assets=[
                        GainsAssetFilter(
                            product_type=ProductType.CRYPTO,
                            wallet_ids=[wallet_id],
                        )
                    ],
                    entities=[entity_id],
                )
            )

        assert port.get_asset_snapshots.await_count == 2

    @pytest.mark.asyncio
    async def test_uses_actual_fixed_income_settlement_proceeds(self):
        first_day = date(2025, 1, 1)
        settlement_day = date(2025, 1, 2)
        snapshot = AssetSnapshot(
            holder="holder",
            moment=datetime(first_day.year, first_day.month, first_day.day, 12),
            valuations=[
                AssetValuation(
                    product_type=ProductType.FACTORING,
                    asset_key="Project",
                    currency="EUR",
                    market_value=Dezimal(100),
                    cost_basis=Dezimal(100),
                    interest_rate=Dezimal("0.365"),
                    start_date=first_day,
                    maturity=date(2025, 1, 10),
                )
            ],
        )
        settlement = GainsSettlement(
            holder="holder",
            product_type=ProductType.FACTORING,
            asset_key="Project",
            moment=datetime(
                settlement_day.year, settlement_day.month, settlement_day.day, 12
            ),
            net_proceeds=Dezimal(110),
            currency="EUR",
        )
        use_case, _ = _build([snapshot], settlements=[settlement])
        query = GainsTimelineQuery(
            assets=[GainsAssetFilter(product_type=ProductType.FACTORING)],
            entities=[uuid4()],
            to_date=settlement_day,
        )

        result = await use_case.execute(query)

        metrics = result.points[-1].metrics
        assert metrics.value == Dezimal(0)
        assert metrics.net_contributions == Dezimal(-10)
        assert metrics.gain == Dezimal(10)
        assert metrics.period_return == Dezimal("0.1")


class TestGetGainsTimelineReplay:
    @pytest.mark.asyncio
    async def test_transactions_only_entity_shows_history_and_realized_gain(self):
        buy_day = date(2024, 11, 1)
        sell_day = date(2024, 11, 2)
        use_case, _ = _build(
            [],
            [
                _flow(buy_day, TxType.BUY, "100", quantity="1"),
                _flow(sell_day, TxType.SELL, "120", quantity="1"),
            ],
        )

        result = await use_case.execute(_query())

        assert result.points[0].date == buy_day
        by_day = {point.date: point.metrics for point in result.points}
        assert by_day[buy_day].value == Dezimal(100)
        assert by_day[buy_day].net_contributions == Dezimal(100)
        assert by_day[buy_day].gain == Dezimal(0)
        assert by_day[sell_day].value == Dezimal(0)
        assert by_day[sell_day].net_contributions == Dezimal(-20)
        assert by_day[sell_day].gain == Dezimal(20)
        assert by_day[sell_day].period_return == Dezimal("0.2")
        assert by_day[sell_day + timedelta(days=1)].value == Dezimal(0)
        assert by_day[sell_day + timedelta(days=1)].gain == Dezimal(20)
        assert result.quality == GainsQuality.ESTIMATED
        assert result.warnings == [GainsWarning.REPLAYED_POSITIONS]

    @pytest.mark.asyncio
    async def test_replay_xirr_converges_over_long_period(self):
        buy_day = date(2024, 1, 1)
        sell_day = date(2025, 1, 1)
        use_case, _ = _build(
            [],
            [
                _flow(buy_day, TxType.BUY, "100", quantity="1"),
                _flow(sell_day, TxType.SELL, "110", quantity="1"),
            ],
        )

        result = await use_case.execute(_query())

        assert result.xirr is not None
        assert Dezimal("0.09") < result.xirr < Dezimal("0.11")
        assert result.annualized_xirr is not None

    @pytest.mark.asyncio
    async def test_open_replayed_position_extends_to_yesterday(self):
        buy_day = date(2024, 11, 1)
        use_case, _ = _build(
            [],
            [_flow(buy_day, TxType.BUY, "100", quantity="2")],
        )

        result = await use_case.execute(_query())

        yesterday = date.today() - timedelta(days=1)
        assert result.points[0].date == buy_day
        assert result.points[-1].date == yesterday
        metrics = result.points[-1].metrics
        assert metrics.value == Dezimal(100)
        assert metrics.net_contributions == Dezimal(100)
        assert metrics.gain == Dezimal(0)
        assert all(point.metrics.period_return == Dezimal(0) for point in result.points)

    @pytest.mark.asyncio
    async def test_partial_sell_keeps_proportional_book_value(self):
        buy_day = date(2024, 11, 1)
        sell_day = date(2024, 11, 2)
        use_case, _ = _build(
            [],
            [
                _flow(buy_day, TxType.BUY, "200", quantity="2"),
                _flow(sell_day, TxType.SELL, "150", quantity="1"),
            ],
        )

        result = await use_case.execute(_query())

        yesterday = date.today() - timedelta(days=1)
        assert result.points[0].date == buy_day
        assert result.points[-1].date == yesterday
        metrics = result.points[-1].metrics
        assert metrics.value == Dezimal(100)
        assert metrics.net_contributions == Dezimal(50)
        assert metrics.gain == Dezimal(50)

    @pytest.mark.asyncio
    async def test_replay_handover_to_snapshot_without_double_counting(self):
        buy_day = date(2024, 11, 1)
        snapshot_day = date(2025, 1, 3)
        use_case, _ = _build(
            [_snapshot(snapshot_day, "1", "250", cost_basis="100")],
            [_flow(buy_day, TxType.BUY, "100", quantity="1")],
        )

        result = await use_case.execute(_query())

        assert result.points[0].date == buy_day
        assert result.points[-1].date == snapshot_day
        by_day = {point.date: point.metrics for point in result.points}
        assert by_day[buy_day].value == Dezimal(100)
        assert by_day[buy_day].gain == Dezimal(0)
        metrics = by_day[snapshot_day]
        assert metrics.value == Dezimal(250)
        assert metrics.net_contributions == Dezimal(100)
        assert metrics.gain == Dezimal(150)

    @pytest.mark.asyncio
    async def test_snapshot_anchored_identity_does_not_replay(self):
        first_day = date(2025, 1, 1)
        second_day = date(2025, 1, 2)
        use_case, _ = _build(
            [
                _snapshot(first_day, "1", "100", cost_basis="100"),
                _snapshot(second_day, "1", "110", cost_basis="100"),
            ],
            [_flow(first_day, TxType.BUY, "100", quantity="1")],
        )

        result = await use_case.execute(_query())

        assert [point.date for point in result.points] == [first_day, second_day]
        assert result.quality == GainsQuality.COMPLETE

    @pytest.mark.asyncio
    async def test_replayed_days_carry_book_cost_basis(self):
        buy_day = date(2024, 11, 1)
        snapshot_day = date(2025, 1, 3)
        use_case, _ = _build(
            [_snapshot(snapshot_day, "1", "250", cost_basis="100")],
            [_flow(buy_day, TxType.BUY, "100", quantity="1")],
        )

        result = await use_case.execute(_query())

        by_day = {point.date: point.metrics for point in result.points}
        assert by_day[buy_day].cost_basis == Dezimal(100)
        assert by_day[date(2025, 1, 2)].cost_basis == Dezimal(100)
        assert by_day[snapshot_day].cost_basis == Dezimal(100)

    @pytest.mark.asyncio
    async def test_handover_reconciles_replay_book_with_stored_cost_basis(self):
        buy_day = date(2024, 11, 1)
        snapshot_day = date(2025, 1, 3)
        use_case, _ = _build(
            [_snapshot(snapshot_day, "1", "250", cost_basis="80")],
            [_flow(buy_day, TxType.BUY, "100", quantity="1")],
        )

        result = await use_case.execute(_query())

        by_day = {point.date: point.metrics for point in result.points}
        assert by_day[snapshot_day].value == Dezimal(250)
        assert by_day[snapshot_day].net_contributions == Dezimal(80)
        assert by_day[snapshot_day].gain == Dezimal(170)

    @pytest.mark.asyncio
    async def test_replay_uses_historical_prices_when_available(self):
        from domain.instrument_history import InstrumentPricePoint

        buy_day = date(2024, 11, 1)
        later_day = date(2024, 11, 3)
        port = AsyncMock(spec=GainsTimelinePort)
        port.get_data_version.return_value = "1"
        port.get_asset_snapshots.return_value = []
        port.get_flows.return_value = [
            GainsFlow(
                holder="wallet",
                product_type=ProductType.FUND,
                asset_key="IE00TEST",
                moment=datetime(buy_day.year, buy_day.month, buy_day.day, 12),
                amount=Dezimal(100),
                currency="EUR",
                quantity=Dezimal(2),
                transaction_type=TxType.BUY,
            )
        ]
        port.get_settlements.return_value = []

        exchange = AsyncMock()
        exchange.get.return_value = {}
        entity = AsyncMock()
        entity.get_disabled_entities.return_value = []
        entity.get_all.return_value = []
        metal = AsyncMock()
        metal.get_price_history.return_value = None

        history_storage = AsyncMock()
        history_storage.is_no_result.return_value = False
        history_storage.get_known.return_value = {}
        history_storage.get_history.return_value = [
            InstrumentPricePoint(date=buy_day, price=Dezimal(50), currency="EUR"),
            InstrumentPricePoint(date=later_day, price=Dezimal(60), currency="EUR"),
        ]
        # the position is still held, so stored prices have to reach the present
        # for the provider to stay untouched
        history_storage.get_covered_range.return_value = (buy_day, date.today())
        history_storage.get_resolved_symbol.return_value = None
        history_provider = AsyncMock()
        use_case = GetGainsTimelineImpl(
            port,
            exchange,
            entity,
            metal,
            history_provider,
            history_storage,
        )

        result = await use_case.execute(
            GainsTimelineQuery(
                assets=[GainsAssetFilter(product_type=ProductType.FUND)],
                entities=[uuid4()],
            )
        )

        by_day = {point.date: point.metrics for point in result.points}
        assert by_day[buy_day].value == Dezimal(100)
        assert by_day[buy_day].gain == Dezimal(0)
        assert by_day[later_day].value == Dezimal(120)
        assert by_day[later_day].gain == Dezimal(20)
        history_provider.get_history.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_provider_failure_is_not_cached_as_missing_prices(self):
        from domain.exception.exceptions import InstrumentProviderUnavailable

        buy_day = date(2024, 11, 1)
        port = AsyncMock(spec=GainsTimelinePort)
        port.get_data_version.return_value = "1"
        port.get_asset_snapshots.return_value = []
        port.get_flows.return_value = [
            GainsFlow(
                holder="wallet",
                product_type=ProductType.FUND,
                asset_key="IE00TEST",
                moment=datetime(buy_day.year, buy_day.month, buy_day.day, 12),
                amount=Dezimal(100),
                currency="EUR",
                quantity=Dezimal(2),
                transaction_type=TxType.BUY,
            )
        ]
        port.get_settlements.return_value = []
        exchange = AsyncMock()
        exchange.get.return_value = {}
        entity = AsyncMock()
        entity.get_disabled_entities.return_value = []
        entity.get_all.return_value = []
        metal = AsyncMock()
        metal.get_price_history.return_value = None
        history_storage = AsyncMock()
        history_storage.is_no_result.return_value = False
        history_storage.get_known.return_value = {}
        history_storage.get_history.return_value = []
        history_storage.get_covered_range.return_value = None
        history_storage.get_resolved_symbol.return_value = None
        history_storage.get_empty_gap_days.return_value = set()
        history_provider = AsyncMock()
        history_provider.get_history.side_effect = InstrumentProviderUnavailable(
            "IE00TEST"
        )
        use_case = GetGainsTimelineImpl(
            port, exchange, entity, metal, history_provider, history_storage
        )

        await use_case.execute(
            GainsTimelineQuery(
                assets=[GainsAssetFilter(product_type=ProductType.FUND)],
                entities=[uuid4()],
            )
        )

        history_storage.mark_no_result.assert_not_awaited()
        history_storage.mark_empty_gap_days.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_fetches_and_persists_history_when_storage_empty(self):
        from domain.instrument_history import InstrumentPricePoint

        buy_day = date(2024, 11, 1)
        port = AsyncMock(spec=GainsTimelinePort)
        port.get_data_version.return_value = "1"
        port.get_asset_snapshots.return_value = []
        port.get_flows.return_value = [
            GainsFlow(
                holder="wallet",
                product_type=ProductType.FUND,
                asset_key="IE00TEST",
                moment=datetime(buy_day.year, buy_day.month, buy_day.day, 12),
                amount=Dezimal(100),
                currency="EUR",
                quantity=Dezimal(2),
                transaction_type=TxType.BUY,
            )
        ]
        port.get_settlements.return_value = []
        exchange = AsyncMock()
        exchange.get.return_value = {}
        entity = AsyncMock()
        entity.get_disabled_entities.return_value = []
        entity.get_all.return_value = []
        metal = AsyncMock()
        metal.get_price_history.return_value = None
        history_storage = AsyncMock()
        history_storage.is_no_result.return_value = False
        history_storage.get_known.return_value = {}
        history_storage.get_history.return_value = []
        history_storage.get_covered_range.return_value = None
        history_storage.get_resolved_symbol.return_value = None
        history_provider = AsyncMock()
        history_provider.get_history.return_value = (
            [InstrumentPricePoint(date=buy_day, price=Dezimal(50), currency="EUR")],
            "IE00TEST.F",
            "yfinance",
        )
        use_case = GetGainsTimelineImpl(
            port, exchange, entity, metal, history_provider, history_storage
        )

        await use_case.execute(
            GainsTimelineQuery(
                assets=[GainsAssetFilter(product_type=ProductType.FUND)],
                entities=[uuid4()],
            )
        )

        history_provider.get_history.assert_awaited_once()
        history_storage.upsert.assert_awaited_once()
        _, kwargs = history_storage.upsert.call_args
        assert kwargs["source"] == "yfinance"
        history_storage.save_resolved_symbol.assert_awaited_once_with(
            "FUND:IE00TEST", "IE00TEST.F", source="yfinance"
        )

    @pytest.mark.asyncio
    async def test_etf_typed_snapshot_classifies_stock_etf_as_etf(self):
        from domain.instrument_history import InstrumentPricePoint

        buy_day = date(2024, 11, 1)
        snapshot_day = date(2024, 11, 2)
        port = AsyncMock(spec=GainsTimelinePort)
        port.get_data_version.return_value = "1"
        port.get_asset_snapshots.return_value = [
            AssetSnapshot(
                holder="broker",
                moment=datetime(
                    snapshot_day.year, snapshot_day.month, snapshot_day.day, 12
                ),
                valuations=[
                    AssetValuation(
                        product_type=ProductType.STOCK_ETF,
                        asset_key="IE00B4ND3602",
                        currency="EUR",
                        quantity=Dezimal(2),
                        market_value=Dezimal(120),
                        equity_type=EquityType.ETF,
                    )
                ],
            )
        ]
        port.get_flows.return_value = [
            GainsFlow(
                holder="broker",
                product_type=ProductType.STOCK_ETF,
                asset_key="IE00B4ND3602",
                moment=datetime(buy_day.year, buy_day.month, buy_day.day, 12),
                amount=Dezimal(100),
                currency="EUR",
                quantity=Dezimal(2),
                transaction_type=TxType.BUY,
            )
        ]
        port.get_settlements.return_value = []
        exchange = AsyncMock()
        exchange.get.return_value = {}
        entity = AsyncMock()
        entity.get_disabled_entities.return_value = []
        entity.get_all.return_value = []
        metal = AsyncMock()
        metal.get_price_history.return_value = None
        history_storage = AsyncMock()
        history_storage.is_no_result.return_value = False
        history_storage.get_known.return_value = {}
        history_storage.get_history.return_value = []
        history_storage.get_covered_range.return_value = None
        history_storage.get_resolved_symbol.return_value = None
        history_provider = AsyncMock()
        history_provider.get_history.return_value = (
            [InstrumentPricePoint(date=buy_day, price=Dezimal(50), currency="EUR")],
            "IE00B4ND3602",
            "justetf",
        )
        use_case = GetGainsTimelineImpl(
            port, exchange, entity, metal, history_provider, history_storage
        )

        await use_case.execute(
            GainsTimelineQuery(
                assets=[GainsAssetFilter(product_type=ProductType.STOCK_ETF)],
                entities=[uuid4()],
            )
        )

        request = history_provider.get_history.await_args.args[0]
        assert request.type == InstrumentType.ETF

    @pytest.mark.asyncio
    async def test_marks_empty_tail_of_successful_fetch(self):
        from domain.instrument_history import InstrumentPricePoint

        buy_day = date(2024, 1, 2)
        last_priced_day = date(2024, 1, 5)
        sell_day = date(2024, 1, 10)
        port = AsyncMock(spec=GainsTimelinePort)
        port.get_data_version.return_value = "1"
        port.get_asset_snapshots.return_value = []
        port.get_flows.return_value = [
            GainsFlow(
                holder="wallet",
                product_type=ProductType.FUND,
                asset_key="IE00TEST",
                moment=datetime(buy_day.year, buy_day.month, buy_day.day, 12),
                amount=Dezimal(100),
                currency="EUR",
                quantity=Dezimal(2),
                transaction_type=TxType.BUY,
            ),
            GainsFlow(
                holder="wallet",
                product_type=ProductType.FUND,
                asset_key="IE00TEST",
                moment=datetime(sell_day.year, sell_day.month, sell_day.day, 12),
                amount=Dezimal(110),
                currency="EUR",
                quantity=Dezimal(2),
                transaction_type=TxType.SELL,
            ),
        ]
        port.get_settlements.return_value = []
        exchange = AsyncMock()
        exchange.get.return_value = {}
        entity = AsyncMock()
        entity.get_disabled_entities.return_value = []
        entity.get_all.return_value = []
        metal = AsyncMock()
        metal.get_price_history.return_value = None
        history_storage = AsyncMock()
        history_storage.is_no_result.return_value = False
        history_storage.get_known.return_value = {}
        history_storage.get_history.return_value = []
        history_storage.get_covered_range.return_value = None
        history_storage.get_resolved_symbol.return_value = None
        history_storage.get_empty_gap_days.return_value = set()
        history_provider = AsyncMock()
        history_provider.get_history.return_value = (
            [
                InstrumentPricePoint(
                    date=last_priced_day, price=Dezimal(50), currency="EUR"
                )
            ],
            "efb8b08c",
            "finect",
        )
        use_case = GetGainsTimelineImpl(
            port, exchange, entity, metal, history_provider, history_storage
        )

        await use_case.execute(
            GainsTimelineQuery(
                assets=[GainsAssetFilter(product_type=ProductType.FUND)],
                entities=[uuid4()],
                from_date=buy_day,
                to_date=sell_day,
            )
        )

        marked = [
            day
            for call in history_storage.mark_empty_gap_days.await_args_list
            for day in call.args[1]
        ]
        assert marked == [
            date(2024, 1, 6),
            date(2024, 1, 7),
            date(2024, 1, 8),
            date(2024, 1, 9),
            date(2024, 1, 10),
        ]

    @pytest.mark.asyncio
    async def test_does_not_blacklist_recent_unpublished_tail(self):
        from domain.instrument_history import InstrumentPricePoint

        today = date.today()
        buy_day = today - timedelta(days=30)
        last_priced_day = today - timedelta(days=4)
        port = AsyncMock(spec=GainsTimelinePort)
        port.get_data_version.return_value = "1"
        port.get_asset_snapshots.return_value = []
        port.get_flows.return_value = [
            GainsFlow(
                holder="wallet",
                product_type=ProductType.FUND,
                asset_key="IE00TEST",
                moment=datetime(buy_day.year, buy_day.month, buy_day.day, 12),
                amount=Dezimal(100),
                currency="EUR",
                quantity=Dezimal(2),
                transaction_type=TxType.BUY,
            )
        ]
        port.get_settlements.return_value = []
        exchange = AsyncMock()
        exchange.get.return_value = {}
        entity = AsyncMock()
        entity.get_disabled_entities.return_value = []
        entity.get_all.return_value = []
        metal = AsyncMock()
        metal.get_price_history.return_value = None
        history_storage = AsyncMock()
        history_storage.is_no_result.return_value = False
        history_storage.get_known.return_value = {}
        history_storage.get_history.return_value = []
        history_storage.get_covered_range.return_value = None
        history_storage.get_resolved_symbol.return_value = None
        history_storage.get_empty_gap_days.return_value = set()
        history_provider = AsyncMock()
        history_provider.get_history.return_value = (
            [
                InstrumentPricePoint(
                    date=last_priced_day, price=Dezimal(50), currency="EUR"
                )
            ],
            "efb8b08c",
            "finect",
        )
        use_case = GetGainsTimelineImpl(
            port, exchange, entity, metal, history_provider, history_storage
        )

        await use_case.execute(
            GainsTimelineQuery(
                assets=[GainsAssetFilter(product_type=ProductType.FUND)],
                entities=[uuid4()],
            )
        )

        marked = [
            day
            for call in history_storage.mark_empty_gap_days.await_args_list
            for day in call.args[1]
        ]
        assert marked == []

    @pytest.mark.asyncio
    async def test_mutual_funds_never_check_splits(self):
        from domain.instrument_history import InstrumentPricePoint

        buy_day = date(2024, 11, 1)
        port = AsyncMock(spec=GainsTimelinePort)
        port.get_data_version.return_value = "1"
        port.get_asset_snapshots.return_value = []
        port.get_flows.return_value = [
            GainsFlow(
                holder="wallet",
                product_type=ProductType.FUND,
                asset_key="IE00BYX5NX33",
                moment=datetime(buy_day.year, buy_day.month, buy_day.day, 12),
                amount=Dezimal(100),
                currency="EUR",
                quantity=Dezimal(2),
                transaction_type=TxType.BUY,
            )
        ]
        port.get_settlements.return_value = []
        exchange = AsyncMock()
        exchange.get.return_value = {}
        entity = AsyncMock()
        entity.get_disabled_entities.return_value = []
        entity.get_all.return_value = []
        metal = AsyncMock()
        metal.get_price_history.return_value = None
        history_storage = AsyncMock()
        history_storage.is_no_result.return_value = False
        history_storage.get_known.return_value = {}
        history_storage.get_history.return_value = [
            InstrumentPricePoint(date=buy_day, price=Dezimal(50), currency="EUR")
        ]
        history_storage.get_covered_range.return_value = (buy_day, buy_day)
        history_storage.get_resolved_symbol.return_value = ("efb8b08c", "finect")
        history_storage.is_splits_checked.return_value = False
        history_provider = AsyncMock()
        history_provider.get_history.return_value = ([], None, None)
        use_case = GetGainsTimelineImpl(
            port, exchange, entity, metal, history_provider, history_storage
        )

        await use_case.execute(
            GainsTimelineQuery(
                assets=[GainsAssetFilter(product_type=ProductType.FUND)],
                entities=[uuid4()],
            )
        )

        history_provider.get_splits.assert_not_awaited()
        history_storage.is_splits_checked.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_replay_prefers_manual_ratio_over_provider_split(self):
        from domain.instrument_history import InstrumentPricePoint, InstrumentSplit

        buy_day = date(2025, 2, 13)
        later_day = date(2025, 2, 14)
        split_day = date(2025, 6, 19)
        port = AsyncMock(spec=GainsTimelinePort)
        port.get_data_version.return_value = "1"
        port.get_asset_snapshots.return_value = []
        port.get_flows.return_value = [
            GainsFlow(
                holder="wallet",
                product_type=ProductType.STOCK_ETF,
                asset_key="ES0105046009",
                moment=datetime(buy_day.year, buy_day.month, buy_day.day, 12),
                amount=Dezimal(1094),
                currency="EUR",
                quantity=Dezimal(5),
                transaction_type=TxType.BUY,
                name="Aena",
            ),
            GainsFlow(
                holder="wallet",
                product_type=ProductType.STOCK_ETF,
                asset_key="ES0105046009",
                moment=datetime(split_day.year, split_day.month, split_day.day, 12),
                amount=Dezimal(0),
                currency="EUR",
                split_ratio=Dezimal(10),
                transaction_type=TxType.SPLIT,
                name="Aena",
            ),
        ]
        port.get_settlements.return_value = []

        exchange = AsyncMock()
        exchange.get.return_value = {}
        entity = AsyncMock()
        entity.get_disabled_entities.return_value = []
        entity.get_all.return_value = []
        metal = AsyncMock()
        metal.get_price_history.return_value = None

        history_storage = AsyncMock()
        history_storage.is_no_result.return_value = False
        history_storage.get_known.return_value = {}
        history_storage.get_history.return_value = [
            InstrumentPricePoint(date=buy_day, price=Dezimal("22.02"), currency="EUR"),
            InstrumentPricePoint(
                date=later_day, price=Dezimal("22.02"), currency="EUR"
            ),
        ]
        history_storage.get_covered_range.return_value = (buy_day, later_day)
        history_storage.get_resolved_symbol.return_value = ("AENA.MC", "yfinance")
        history_storage.is_splits_checked.return_value = False
        history_provider = AsyncMock()
        history_provider.get_splits.return_value = [
            InstrumentSplit(date=split_day, ratio=Dezimal(5))
        ]
        use_case = GetGainsTimelineImpl(
            port, exchange, entity, metal, history_provider, history_storage
        )

        result = await use_case.execute(
            GainsTimelineQuery(
                assets=[GainsAssetFilter(product_type=ProductType.STOCK_ETF)],
                entities=[uuid4()],
                from_date=buy_day,
                to_date=later_day,
            )
        )

        by_day = {point.date: point.metrics for point in result.points}
        assert by_day[buy_day].value == Dezimal("1101.00")
        assert by_day[buy_day].gain == Dezimal("1101.00") - Dezimal(1094)
        history_provider.get_splits.assert_awaited()

    @pytest.mark.asyncio
    async def test_manual_split_does_not_infer_quantity_residual_as_contribution(self):
        before_split = date(2025, 6, 18)
        split_day = date(2025, 6, 19)
        asset_key = "ES0105046009"
        snapshots = [
            AssetSnapshot(
                holder="wallet",
                moment=datetime(
                    before_split.year, before_split.month, before_split.day, 12
                ),
                valuations=[
                    AssetValuation(
                        product_type=ProductType.STOCK_ETF,
                        asset_key=asset_key,
                        currency="EUR",
                        market_value=Dezimal(1000),
                        cost_basis=Dezimal(1000),
                        quantity=Dezimal(10),
                    )
                ],
            ),
            AssetSnapshot(
                holder="wallet",
                moment=datetime(split_day.year, split_day.month, split_day.day, 12),
                valuations=[
                    AssetValuation(
                        product_type=ProductType.STOCK_ETF,
                        asset_key=asset_key,
                        currency="EUR",
                        market_value=Dezimal(1000),
                        cost_basis=Dezimal(1000),
                        quantity=Dezimal(20),
                    )
                ],
            ),
        ]
        split = GainsFlow(
            holder="wallet",
            product_type=ProductType.STOCK_ETF,
            asset_key=asset_key,
            moment=datetime(split_day.year, split_day.month, split_day.day, 12),
            amount=Dezimal(0),
            currency="EUR",
            transaction_type=TxType.SPLIT,
            split_ratio=Dezimal(2),
        )
        use_case, _ = _build(snapshots, [split])

        result = await use_case.execute(
            GainsTimelineQuery(
                assets=[GainsAssetFilter(product_type=ProductType.STOCK_ETF)],
                entities=[uuid4()],
                from_date=before_split,
                to_date=split_day,
            )
        )

        by_day = {point.date: point.metrics for point in result.points}
        assert (
            by_day[split_day].net_contributions
            == by_day[before_split].net_contributions
        )
        assert by_day[split_day].gain == by_day[before_split].gain

    @pytest.mark.asyncio
    async def test_instrument_split_ratio_reconciles_filtered_holder_snapshots(self):
        before_split = date(2025, 6, 18)
        split_day = date(2025, 6, 19)
        asset_key = "ES0105046009"
        snapshots = [
            AssetSnapshot(
                holder="selected-wallet",
                moment=datetime(
                    before_split.year, before_split.month, before_split.day, 12
                ),
                valuations=[
                    AssetValuation(
                        product_type=ProductType.STOCK_ETF,
                        asset_key=asset_key,
                        currency="EUR",
                        market_value=Dezimal(1000),
                        cost_basis=Dezimal(1000),
                        quantity=Dezimal(10),
                    )
                ],
            ),
            AssetSnapshot(
                holder="selected-wallet",
                moment=datetime(split_day.year, split_day.month, split_day.day, 12),
                valuations=[
                    AssetValuation(
                        product_type=ProductType.STOCK_ETF,
                        asset_key=asset_key,
                        currency="EUR",
                        market_value=Dezimal(1000),
                        cost_basis=Dezimal(1000),
                        quantity=Dezimal(20),
                    )
                ],
            ),
        ]
        use_case, port = _build(snapshots)
        port.get_split_ratios.return_value = [
            GainsSplit(
                product_type=ProductType.STOCK_ETF,
                asset_key=asset_key,
                day=split_day,
                ratio=Dezimal(2),
            )
        ]

        result = await use_case.execute(
            GainsTimelineQuery(
                assets=[GainsAssetFilter(product_type=ProductType.STOCK_ETF)],
                entities=[uuid4()],
                from_date=before_split,
                to_date=split_day,
            )
        )

        by_day = {point.date: point.metrics for point in result.points}
        assert (
            by_day[split_day].net_contributions
            == by_day[before_split].net_contributions
        )
        assert by_day[split_day].gain == by_day[before_split].gain

    @pytest.mark.asyncio
    async def test_replay_books_split_cash_in_lieu_and_releases_basis(self):
        from domain.instrument_history import InstrumentPricePoint

        buy_day = date(2025, 2, 13)
        split_day = date(2025, 2, 14)
        asset_key = "ES0105046009"
        port = AsyncMock(spec=GainsTimelinePort)
        port.get_data_version.return_value = "1"
        port.get_asset_snapshots.return_value = []
        port.get_flows.return_value = [
            GainsFlow(
                holder="wallet",
                product_type=ProductType.STOCK_ETF,
                asset_key=asset_key,
                moment=datetime(buy_day.year, buy_day.month, buy_day.day, 12),
                amount=Dezimal(1000),
                currency="EUR",
                quantity=Dezimal(10),
                transaction_type=TxType.BUY,
            ),
            GainsFlow(
                holder="wallet",
                product_type=ProductType.STOCK_ETF,
                asset_key=asset_key,
                moment=datetime(split_day.year, split_day.month, split_day.day, 12),
                amount=Dezimal(25),
                currency="EUR",
                price=Dezimal(50),
                split_ratio=Dezimal(2),
                transaction_type=TxType.SPLIT,
            ),
        ]
        port.get_settlements.return_value = []

        exchange = AsyncMock()
        exchange.get.return_value = {}
        entity = AsyncMock()
        entity.get_disabled_entities.return_value = []
        entity.get_all.return_value = []
        metal = AsyncMock()
        metal.get_price_history.return_value = None

        history_storage = AsyncMock()
        history_storage.is_no_result.return_value = False
        history_storage.get_known.return_value = {}
        history_storage.get_history.return_value = [
            InstrumentPricePoint(date=buy_day, price=Dezimal(50), currency="EUR"),
            InstrumentPricePoint(date=split_day, price=Dezimal(50), currency="EUR"),
        ]
        history_storage.get_covered_range.return_value = (buy_day, split_day)
        history_storage.get_resolved_symbol.return_value = ("TEST", "test")
        history_storage.is_splits_checked.return_value = False
        history_provider = AsyncMock()
        history_provider.get_splits.return_value = []
        use_case = GetGainsTimelineImpl(
            port, exchange, entity, metal, history_provider, history_storage
        )

        result = await use_case.execute(
            GainsTimelineQuery(
                assets=[GainsAssetFilter(product_type=ProductType.STOCK_ETF)],
                entities=[uuid4()],
                from_date=buy_day,
                to_date=split_day,
            )
        )

        by_day = {point.date: point.metrics for point in result.points}
        assert by_day[split_day].value == Dezimal(975)
        assert by_day[split_day].cost_basis == Dezimal(975)
        assert by_day[split_day].net_contributions == Dezimal(975)
        assert by_day[split_day].gain == Dezimal(0)

    @pytest.mark.asyncio
    async def test_replay_normalizes_mixed_pre_post_split_buys(self):
        from domain.instrument_history import InstrumentPricePoint, InstrumentSplit

        port = AsyncMock(spec=GainsTimelinePort)
        port.get_data_version.return_value = "1"
        port.get_asset_snapshots.return_value = []
        port.get_flows.return_value = [
            GainsFlow(
                holder="wallet",
                product_type=ProductType.STOCK_ETF,
                asset_key="ES0105046009",
                moment=datetime(2025, 2, 13, 12),
                amount=Dezimal(1094),
                currency="EUR",
                quantity=Dezimal(5),
                transaction_type=TxType.BUY,
                name="Aena",
            ),
            GainsFlow(
                holder="wallet",
                product_type=ProductType.STOCK_ETF,
                asset_key="ES0105046009",
                moment=datetime(2025, 7, 1, 12),
                amount=Dezimal(220),
                currency="EUR",
                quantity=Dezimal(10),
                transaction_type=TxType.BUY,
                name="Aena",
            ),
        ]
        port.get_settlements.return_value = []

        exchange = AsyncMock()
        exchange.get.return_value = {}
        entity = AsyncMock()
        entity.get_disabled_entities.return_value = []
        entity.get_all.return_value = []
        metal = AsyncMock()
        metal.get_price_history.return_value = None

        history_storage = AsyncMock()
        history_storage.is_no_result.return_value = False
        history_storage.get_known.return_value = {}
        history_storage.get_history.return_value = [
            InstrumentPricePoint(
                date=date(2025, 2, 13), price=Dezimal("22.02"), currency="EUR"
            ),
            InstrumentPricePoint(
                date=date(2025, 7, 1), price=Dezimal("23.00"), currency="EUR"
            ),
        ]
        history_storage.get_covered_range.return_value = (
            date(2025, 2, 13),
            date(2025, 7, 1),
        )
        history_storage.get_resolved_symbol.return_value = ("AENA.MC", "yfinance")
        history_storage.is_splits_checked.return_value = False
        history_provider = AsyncMock()
        history_provider.get_splits.return_value = [
            InstrumentSplit(date=date(2025, 6, 19), ratio=Dezimal(10))
        ]
        use_case = GetGainsTimelineImpl(
            port, exchange, entity, metal, history_provider, history_storage
        )

        result = await use_case.execute(
            GainsTimelineQuery(
                assets=[GainsAssetFilter(product_type=ProductType.STOCK_ETF)],
                entities=[uuid4()],
                from_date=date(2025, 2, 13),
                to_date=date(2025, 7, 1),
            )
        )

        by_day = {point.date: point.metrics for point in result.points}
        assert by_day[date(2025, 7, 1)].value == Dezimal("60") * Dezimal("23.00")
        assert by_day[date(2025, 7, 1)].cost_basis == Dezimal(1094) + Dezimal(220)

    @pytest.mark.asyncio
    async def test_fund_transfer_carries_cost_without_new_contribution(self):
        first_snapshot = date(2025, 9, 15)
        transfer_day = date(2025, 9, 25)
        port = AsyncMock(spec=GainsTimelinePort)
        port.get_data_version.return_value = "1"
        port.get_asset_snapshots.return_value = [
            AssetSnapshot(
                holder="wallet",
                moment=datetime(2025, 9, 15, 12),
                valuations=[
                    AssetValuation(
                        product_type=ProductType.FUND,
                        asset_key="IE0032126645",
                        currency="EUR",
                        market_value=Dezimal("1.0158"),
                        cost_basis=Dezimal(2),
                        quantity=Dezimal("0.014921"),
                    )
                ],
            ),
            AssetSnapshot(
                holder="wallet",
                moment=datetime(2025, 9, 25, 12),
                valuations=[
                    AssetValuation(
                        product_type=ProductType.FUND,
                        asset_key="IE0007201266",
                        currency="EUR",
                        market_value=Dezimal("1.0027"),
                        cost_basis=Dezimal(2),
                        quantity=Dezimal("0.003156"),
                    )
                ],
            ),
        ]
        port.get_flows.return_value = [
            GainsFlow(
                holder="wallet",
                product_type=ProductType.FUND,
                asset_key="IE0032126645",
                moment=datetime(2025, 9, 8, 12),
                amount=Dezimal(1),
                currency="EUR",
                fees=Dezimal(1),
                quantity=Dezimal("0.014921"),
                transaction_type=TxType.BUY,
            )
        ]
        port.get_settlements.return_value = []

        exchange = AsyncMock()
        exchange.get.return_value = {}
        entity = AsyncMock()
        entity.get_disabled_entities.return_value = []
        entity.get_all.return_value = []
        metal = AsyncMock()
        metal.get_price_history.return_value = None
        history_storage = AsyncMock()
        history_storage.is_no_result.return_value = False
        history_storage.get_known.return_value = {}
        history_storage.get_history.return_value = []
        history_storage.get_covered_range.return_value = None
        history_storage.get_resolved_symbol.return_value = None
        history_storage.is_splits_checked.return_value = True
        history_provider = AsyncMock()
        history_provider.get_history.return_value = ([], None, None)
        use_case = GetGainsTimelineImpl(
            port, exchange, entity, metal, history_provider, history_storage
        )

        result = await use_case.execute(
            GainsTimelineQuery(
                assets=[GainsAssetFilter(product_type=ProductType.FUND)],
                entities=[uuid4()],
                from_date=date(2025, 9, 1),
            )
        )

        by_day = {point.date: point.metrics for point in result.points}
        assert by_day[first_snapshot].net_contributions == Dezimal(2)
        assert by_day[transfer_day].net_contributions == Dezimal(2)
        assert by_day[transfer_day].gain == Dezimal("1.0027") - Dezimal(2)
        assert by_day[transfer_day].gain - by_day[first_snapshot].gain == (
            Dezimal("1.0027") - Dezimal("1.0158")
        )

    @pytest.mark.asyncio
    async def test_switch_inherits_portfolio_onto_predecessor_buys(self):
        buy_day = date(2023, 8, 9)
        switch_day = date(2024, 2, 8)
        later_day = date(2024, 3, 1)

        def fund_flow(
            day, asset_key, transaction_type, amount, quantity, portfolio=None
        ):
            return GainsFlow(
                holder="indexa",
                product_type=ProductType.FUND,
                asset_key=asset_key,
                moment=datetime(day.year, day.month, day.day, 12),
                amount=Dezimal(amount),
                currency="EUR",
                quantity=Dezimal(quantity),
                portfolio_name=portfolio,
                transaction_type=transaction_type,
            )

        use_case, _ = _build(
            [
                AssetSnapshot(
                    holder="indexa",
                    moment=datetime(later_day.year, later_day.month, later_day.day, 12),
                    valuations=[
                        AssetValuation(
                            product_type=ProductType.FUND,
                            asset_key="IE00NEW",
                            currency="EUR",
                            market_value=Dezimal(1600),
                            cost_basis=Dezimal(1500),
                            quantity=Dezimal(15),
                            portfolio_name="AMNAYXT2",
                        )
                    ],
                )
            ],
            [
                fund_flow(buy_day, "IE00OLD", TxType.BUY, "1500", "15"),
                fund_flow(switch_day, "IE00OLD", TxType.SWITCH_FROM, "1500", "15"),
                fund_flow(
                    switch_day, "IE00NEW", TxType.SWITCH_TO, "1500", "15", "AMNAYXT2"
                ),
            ],
        )

        result = await use_case.execute(
            GainsTimelineQuery(
                assets=[
                    GainsAssetFilter(
                        product_type=ProductType.FUND, portfolio_names=["AMNAYXT2"]
                    )
                ],
                entities=[uuid4()],
                from_date=buy_day,
            )
        )

        assert result.points
        assert result.points[0].date == buy_day
        assert result.points[0].metrics.net_contributions == Dezimal(1500)
        assert use_case._port.get_flows.return_value[0].related_portfolios == [
            "AMNAYXT2"
        ]

    @pytest.mark.asyncio
    async def test_unpaired_transfer_in_does_not_create_false_loss(self):
        from domain.instrument_history import InstrumentPricePoint

        buy_day = date(2023, 8, 10)
        transfer_day = date(2023, 12, 22)
        later_day = date(2024, 3, 1)
        price = Dezimal("290")

        def fund_flow(day, transaction_type, amount, quantity, portfolio=None):
            return GainsFlow(
                holder="indexa",
                product_type=ProductType.FUND,
                asset_key="IE00OLD",
                moment=datetime(day.year, day.month, day.day, 12),
                amount=Dezimal(amount),
                currency="EUR",
                quantity=Dezimal(quantity),
                portfolio_name=portfolio,
                transaction_type=transaction_type,
            )

        port = AsyncMock(spec=GainsTimelinePort)
        port.get_data_version.return_value = "1"
        port.get_asset_snapshots.return_value = [
            AssetSnapshot(
                holder="indexa",
                moment=datetime(later_day.year, later_day.month, later_day.day, 12),
                valuations=[
                    AssetValuation(
                        product_type=ProductType.FUND,
                        asset_key="IE00OLD",
                        currency="EUR",
                        market_value=Dezimal("3190"),
                        cost_basis=Dezimal("3238.70"),
                        quantity=Dezimal("11"),
                        portfolio_name="AMNAYXT2",
                    )
                ],
            )
        ]
        port.get_flows.return_value = [
            fund_flow(buy_day, TxType.BUY, "600", "2"),
            fund_flow(transfer_day, TxType.TRANSFER_IN, "2638.70", "9.1"),
            fund_flow(date(2024, 2, 12), TxType.BUY, "87", "0.3", "AMNAYXT2"),
        ]
        port.get_settlements.return_value = []
        exchange = AsyncMock()
        exchange.get.return_value = {}
        entity = AsyncMock()
        entity.get_disabled_entities.return_value = []
        entity.get_all.return_value = []
        metal = AsyncMock()
        metal.get_price_history.return_value = None
        history_storage = AsyncMock()
        history_storage.is_no_result.return_value = False
        history_storage.get_known.return_value = {}
        history_storage.get_history.return_value = [
            InstrumentPricePoint(date=buy_day, price=price, currency="EUR"),
            InstrumentPricePoint(date=transfer_day, price=price, currency="EUR"),
        ]
        history_storage.get_covered_range.return_value = (buy_day, later_day)
        history_storage.get_resolved_symbol.return_value = None
        history_storage.is_splits_checked.return_value = True
        history_provider = AsyncMock()
        history_provider.get_history.return_value = ([], None, None)
        use_case = GetGainsTimelineImpl(
            port, exchange, entity, metal, history_provider, history_storage
        )

        result = await use_case.execute(
            GainsTimelineQuery(
                assets=[
                    GainsAssetFilter(
                        product_type=ProductType.FUND, portfolio_names=["AMNAYXT2"]
                    )
                ],
                entities=[uuid4()],
                from_date=buy_day,
            )
        )

        by_day = {point.date: point.metrics for point in result.points}
        transfer = by_day[transfer_day]
        assert transfer.net_contributions == Dezimal("3238.70")
        assert transfer.value == Dezimal("11.1") * price
        assert transfer.gain == transfer.value - Dezimal("3238.70")
        assert abs(transfer.gain) < Dezimal(30)

    @pytest.mark.asyncio
    async def test_isin_change_closes_book_on_merger_exit(self):
        # Liberbank ES0168675009 -> ES0168675090 (reverse split) -> swapped into
        # Unicaja and sold; the old ISIN never receives an outflow of its own.
        old_isin = "ES0168675009"
        new_isin = "ES0168675090"
        merged_isin = "ES0180907000"
        swap_day = date(2021, 8, 1)
        sell_day = date(2021, 10, 31)

        def stock_flow(day, asset, ttype, amount, quantity, name):
            return GainsFlow(
                holder="ing",
                product_type=ProductType.STOCK_ETF,
                asset_key=asset,
                moment=datetime(day.year, day.month, day.day, 12),
                amount=Dezimal(amount),
                currency="EUR",
                quantity=Dezimal(quantity),
                transaction_type=ttype,
                name=name,
            )

        use_case, _ = _build(
            [],
            [
                stock_flow(
                    date(2014, 3, 16), old_isin, TxType.BUY, "857", "1000", "LIBERBANK"
                ),
                stock_flow(
                    date(2014, 7, 21),
                    old_isin,
                    TxType.BUY,
                    "309.50",
                    "500",
                    "LIBERBANK",
                ),
                stock_flow(
                    date(2014, 8, 5), old_isin, TxType.BUY, "307.50", "500", "LIBERBANK"
                ),
                stock_flow(
                    date(2019, 5, 12),
                    new_isin,
                    TxType.DIVIDEND,
                    "4.93",
                    "681",
                    "LIBERBANK",
                ),
                stock_flow(
                    swap_day, new_isin, TxType.SWAP_FROM, "0", "681", "LIBERBANK"
                ),
                stock_flow(
                    swap_day, merged_isin, TxType.SWAP_TO, "0", "245", "UNICAJA"
                ),
                stock_flow(
                    sell_day, merged_isin, TxType.SELL, "232.63", "245", "UNICAJA"
                ),
            ],
        )

        result = await use_case.execute(
            GainsTimelineQuery(
                assets=[GainsAssetFilter(product_type=ProductType.STOCK_ETF)],
                entities=[uuid4()],
            )
        )

        last = result.points[-1].metrics
        assert last.value == Dezimal(0)
        # 1474 invested, 232.63 back on the merged sale, 4.93 of dividends
        assert last.net_contributions == Dezimal("1236.44")
        assert last.gain == Dezimal("-1236.44")

        by_day = {point.date: point.metrics for point in result.points}
        # the swap carries the book onto the surviving ISIN instead of zeroing it
        assert by_day[swap_day].cost_basis == Dezimal("1474.00")

    @pytest.mark.asyncio
    async def test_delisted_leg_is_not_priced_from_its_successor(self):
        from domain.instrument_history import InstrumentPricePoint

        old_isin = "ES0168675009"
        new_isin = "ES0180907000"
        buy_day = date(2025, 1, 6)
        swap_day = date(2025, 2, 3)
        sell_day = date(2025, 2, 10)

        def stock_flow(day, asset, ttype, amount, quantity):
            return GainsFlow(
                holder="ing",
                product_type=ProductType.STOCK_ETF,
                asset_key=asset,
                moment=datetime(day.year, day.month, day.day, 12),
                amount=Dezimal(amount),
                currency="EUR",
                quantity=Dezimal(quantity),
                transaction_type=ttype,
            )

        port = AsyncMock(spec=GainsTimelinePort)
        port.get_data_version.return_value = "1"
        port.get_asset_snapshots.return_value = []
        port.get_flows.return_value = [
            stock_flow(buy_day, old_isin, TxType.BUY, "1000", "100"),
            stock_flow(swap_day, old_isin, TxType.SWAP_FROM, "0", "100"),
            stock_flow(swap_day, new_isin, TxType.SWAP_TO, "0", "50"),
            stock_flow(sell_day, new_isin, TxType.SELL, "900", "50"),
        ]
        port.get_settlements.return_value = []
        exchange = AsyncMock()
        exchange.get.return_value = {}
        entity = AsyncMock()
        entity.get_disabled_entities.return_value = []
        entity.get_all.return_value = []
        metal = AsyncMock()
        metal.get_price_history.return_value = None
        history_storage = AsyncMock()
        history_storage.is_no_result.return_value = False
        history_storage.get_known.return_value = {}
        history_storage.get_history.return_value = []
        history_storage.get_covered_range.return_value = None
        history_storage.get_resolved_symbol.return_value = None
        history_provider = AsyncMock()

        # the old ISIN is delisted, only the absorbing company still quotes
        async def _history(request, *args, **kwargs):
            if request.isin != new_isin:
                return [], None, None
            return (
                [
                    InstrumentPricePoint(
                        date=buy_day, price=Dezimal(24), currency="EUR"
                    ),
                    InstrumentPricePoint(
                        date=swap_day, price=Dezimal(20), currency="EUR"
                    ),
                ],
                "UNI.MC",
                "yfinance",
            )

        history_provider.get_history.side_effect = _history
        history_provider.get_splits.return_value = []
        use_case = GetGainsTimelineImpl(
            port, exchange, entity, metal, history_provider, history_storage
        )

        result = await use_case.execute(
            GainsTimelineQuery(
                assets=[GainsAssetFilter(product_type=ProductType.STOCK_ETF)],
                entities=[uuid4()],
            )
        )

        by_day = {point.date: point for point in result.points}
        # the swap ratio only holds on the swap day, so it cannot price earlier
        # days off a company the holder did not own yet
        assert by_day[buy_day].metrics.value == Dezimal(1000)
        assert by_day[buy_day].metrics.cost_basis == Dezimal(1000)
        assert by_day[buy_day].estimated

    @pytest.mark.asyncio
    async def test_unmatched_custody_transfer_is_valued_at_market(self):
        from domain.instrument_history import InstrumentPricePoint

        isin = "ES0124244E34"
        buy_day = date(2025, 1, 6)
        out_day = date(2025, 2, 3)

        def stock_flow(day, ttype, amount, quantity):
            return GainsFlow(
                holder="ing",
                product_type=ProductType.STOCK_ETF,
                asset_key=isin,
                moment=datetime(day.year, day.month, day.day, 12),
                amount=Dezimal(amount),
                currency="EUR",
                quantity=Dezimal(quantity),
                transaction_type=ttype,
            )

        port = AsyncMock(spec=GainsTimelinePort)
        port.get_data_version.return_value = "1"
        port.get_asset_snapshots.return_value = []
        port.get_flows.return_value = [
            stock_flow(buy_day, TxType.BUY, "1000", "100"),
            # moved to another bank, never seen coming back
            stock_flow(out_day, TxType.TRANSFER_OUT, "0", "100"),
        ]
        port.get_settlements.return_value = []
        exchange = AsyncMock()
        exchange.get.return_value = {}
        entity = AsyncMock()
        entity.get_disabled_entities.return_value = []
        entity.get_all.return_value = []
        metal = AsyncMock()
        metal.get_price_history.return_value = None
        history_storage = AsyncMock()
        history_storage.is_no_result.return_value = False
        history_storage.get_known.return_value = {}
        history_storage.get_history.return_value = []
        history_storage.get_covered_range.return_value = None
        history_storage.get_resolved_symbol.return_value = None
        history_provider = AsyncMock()
        history_provider.get_history.return_value = (
            [
                InstrumentPricePoint(date=buy_day, price=Dezimal(10), currency="EUR"),
                InstrumentPricePoint(
                    date=out_day - timedelta(days=1),
                    price=Dezimal(12),
                    currency="EUR",
                ),
                InstrumentPricePoint(date=out_day, price=Dezimal(12), currency="EUR"),
            ],
            "MAPE.XC",
            "yfinance",
        )
        history_provider.get_splits.return_value = []
        use_case = GetGainsTimelineImpl(
            port, exchange, entity, metal, history_provider, history_storage
        )

        result = await use_case.execute(
            GainsTimelineQuery(
                assets=[GainsAssetFilter(product_type=ProductType.STOCK_ETF)],
                entities=[uuid4()],
            )
        )

        by_day = {point.date: point.metrics for point in result.points}
        before = by_day[out_day - timedelta(days=1)]
        after = by_day[out_day]
        # leaving custody is a withdrawal, not a loss, so the gain must hold
        assert before.value == Dezimal(1200)
        assert before.gain == Dezimal(200)
        assert after.value == Dezimal(0)
        assert after.gain == Dezimal(200)
        assert after.net_contributions == Dezimal(-200)

    @pytest.mark.asyncio
    async def test_unpriceable_custody_exit_closes_the_position(self):
        isin = "ES0168675009"
        buy_day = date(2025, 1, 6)
        out_day = date(2025, 2, 3)

        def stock_flow(day, ttype, amount, quantity):
            return GainsFlow(
                holder="ing",
                product_type=ProductType.STOCK_ETF,
                asset_key=isin,
                moment=datetime(day.year, day.month, day.day, 12),
                amount=Dezimal(amount),
                currency="EUR",
                quantity=Dezimal(quantity),
                transaction_type=ttype,
            )

        use_case, _ = _build(
            [],
            [
                stock_flow(buy_day, TxType.BUY, "1518", "2000"),
                stock_flow(out_day, TxType.TRANSFER_OUT, "0", "2000"),
            ],
        )

        result = await use_case.execute(
            GainsTimelineQuery(
                assets=[GainsAssetFilter(product_type=ProductType.STOCK_ETF)],
                entities=[uuid4()],
            )
        )

        by_day = {point.date: point for point in result.points}
        after = by_day[out_day]
        # with no price the move books at cost, so nothing is left to estimate
        assert after.metrics.value == Dezimal(0)
        assert after.metrics.net_contributions == Dezimal(0)
        assert after.metrics.gain == Dezimal(0)
        assert not after.estimated
        assert not result.points[-1].estimated

    @pytest.mark.asyncio
    async def test_unpriceable_custody_transfer_is_left_out_of_gains(self):
        isin = "ES0168675009"
        in_day = date(2025, 1, 6)
        sell_day = date(2025, 2, 3)

        use_case, _ = _build(
            [],
            [
                GainsFlow(
                    holder="ing",
                    product_type=ProductType.STOCK_ETF,
                    asset_key=isin,
                    moment=datetime(in_day.year, in_day.month, in_day.day, 12),
                    amount=Dezimal(0),
                    currency="EUR",
                    quantity=Dezimal(681),
                    transaction_type=TxType.TRANSFER_IN,
                ),
                GainsFlow(
                    holder="ing",
                    product_type=ProductType.STOCK_ETF,
                    asset_key=isin,
                    moment=datetime(sell_day.year, sell_day.month, sell_day.day, 12),
                    amount=Dezimal(223),
                    currency="EUR",
                    quantity=Dezimal(681),
                    transaction_type=TxType.SELL,
                ),
            ],
        )

        result = await use_case.execute(
            GainsTimelineQuery(
                assets=[GainsAssetFilter(product_type=ProductType.STOCK_ETF)],
                entities=[uuid4()],
            )
        )

        # shares of unknown cost arriving with no price cannot produce a gain
        assert all(point.metrics.gain == Dezimal(0) for point in result.points)

    @pytest.mark.asyncio
    async def test_unpriceable_replay_day_is_flagged_as_estimated(self):
        buy_day = date(2025, 1, 6)

        use_case, _ = _build(
            [],
            [
                GainsFlow(
                    holder="ing",
                    product_type=ProductType.STOCK_ETF,
                    asset_key="ES0168675009",
                    moment=datetime(buy_day.year, buy_day.month, buy_day.day, 12),
                    amount=Dezimal(1000),
                    currency="EUR",
                    quantity=Dezimal(100),
                    transaction_type=TxType.BUY,
                )
            ],
        )

        result = await use_case.execute(
            GainsTimelineQuery(
                assets=[GainsAssetFilter(product_type=ProductType.STOCK_ETF)],
                entities=[uuid4()],
            )
        )

        # with no price series the position sits at cost, which is not a fact
        assert all(point.estimated for point in result.points)

    @pytest.mark.asyncio
    async def test_foreign_currency_handover_does_not_shift_contributions(self):
        buy_day = date(2025, 1, 6)
        snapshot_day = date(2025, 9, 15)

        use_case, _ = _build(
            [
                AssetSnapshot(
                    holder="broker",
                    moment=datetime(
                        snapshot_day.year, snapshot_day.month, snapshot_day.day, 12
                    ),
                    valuations=[
                        AssetValuation(
                            product_type=ProductType.STOCK_ETF,
                            asset_key="US0378331005",
                            currency="USD",
                            market_value=Dezimal(12000),
                            cost_basis=Dezimal(10000),
                            quantity=Dezimal(100),
                        )
                    ],
                )
            ],
            [
                GainsFlow(
                    holder="broker",
                    product_type=ProductType.STOCK_ETF,
                    asset_key="US0378331005",
                    moment=datetime(buy_day.year, buy_day.month, buy_day.day, 12),
                    amount=Dezimal(10000),
                    currency="USD",
                    quantity=Dezimal(100),
                    transaction_type=TxType.BUY,
                )
            ],
            rates={"EUR": {"USD": Dezimal(2)}},
        )

        result = await use_case.execute(
            GainsTimelineQuery(
                assets=[GainsAssetFilter(product_type=ProductType.STOCK_ETF)],
                entities=[uuid4()],
                base_currency="EUR",
            )
        )

        by_day = {point.date: point.metrics for point in result.points}
        before = by_day[snapshot_day - timedelta(days=1)]
        after = by_day[snapshot_day]
        # the stored cost matches the replayed book, so handover must not move it
        assert before.net_contributions == Dezimal(5000)
        assert after.net_contributions == Dezimal(5000)
        assert after.value == Dezimal(6000)
        assert after.gain == Dezimal(1000)

    @pytest.mark.asyncio
    async def test_partial_first_snapshot_keeps_replayed_holdings(self):
        buy_day = date(2024, 7, 24)
        snapshot_day = date(2025, 9, 25)

        def fund(asset, quantity, value, cost):
            return AssetValuation(
                product_type=ProductType.FUND,
                asset_key=asset,
                currency="EUR",
                quantity=Dezimal(quantity),
                market_value=Dezimal(value),
                cost_basis=Dezimal(cost),
            )

        use_case, _ = _build(
            # the broker's first snapshot only lists one of the two funds held
            [
                AssetSnapshot(
                    holder="myinvestor",
                    moment=datetime(
                        snapshot_day.year, snapshot_day.month, snapshot_day.day, 12
                    ),
                    valuations=[fund("IE00OTHER", "10", "1100", "1000")],
                )
            ],
            [
                GainsFlow(
                    holder="myinvestor",
                    product_type=ProductType.FUND,
                    asset_key="IE00OTHER",
                    moment=datetime(buy_day.year, buy_day.month, buy_day.day, 12),
                    amount=Dezimal(1000),
                    currency="EUR",
                    quantity=Dezimal(10),
                    transaction_type=TxType.BUY,
                ),
                GainsFlow(
                    holder="myinvestor",
                    product_type=ProductType.FUND,
                    asset_key="FR0000989626",
                    moment=datetime(buy_day.year, buy_day.month, buy_day.day, 12),
                    amount=Dezimal(10000),
                    currency="EUR",
                    quantity=Dezimal("0.2374"),
                    transaction_type=TxType.BUY,
                ),
            ],
        )

        result = await use_case.execute(
            GainsTimelineQuery(
                assets=[GainsAssetFilter(product_type=ProductType.FUND)],
                entities=[uuid4()],
            )
        )

        by_day = {point.date: point.metrics for point in result.points}
        before = by_day[snapshot_day - timedelta(days=1)]
        after = by_day[snapshot_day]
        # the missing fund is still replayed, so nothing may be sold off
        assert after.net_contributions == before.net_contributions
        assert after.value >= Dezimal(11000)

    @pytest.mark.asyncio
    async def test_dividends_before_any_holding_are_not_gains(self):
        dividend_day = date(2013, 12, 19)
        buy_day = date(2022, 6, 23)
        sell_day = date(2022, 9, 12)

        def stock_flow(day, ttype, amount, quantity):
            return GainsFlow(
                holder="ing",
                product_type=ProductType.STOCK_ETF,
                asset_key="ES0124244E34",
                moment=datetime(day.year, day.month, day.day, 12),
                amount=Dezimal(amount),
                currency="EUR",
                quantity=Dezimal(quantity),
                transaction_type=ttype,
                name="MAPFRE",
            )

        use_case, _ = _build(
            [],
            [
                stock_flow(dividend_day, TxType.DIVIDEND, "50.85", "1017"),
                stock_flow(date(2014, 1, 16), TxType.SELL, "1778.48", "517"),
                stock_flow(buy_day, TxType.BUY, "1489.50", "900"),
                stock_flow(sell_day, TxType.SELL, "1555.20", "900"),
            ],
        )

        result = await use_case.execute(
            GainsTimelineQuery(
                assets=[GainsAssetFilter(product_type=ProductType.STOCK_ETF)],
                entities=[uuid4()],
            )
        )

        by_day = {point.date: point.metrics for point in result.points}
        # nothing was owned yet, so the dividend cannot show up as profit
        assert by_day[result.points[0].date].gain == Dezimal(0)
        assert by_day[result.points[0].date].net_contributions == Dezimal(0)
        last = result.points[-1].metrics
        assert last.value == Dezimal(0)
        assert last.gain == Dezimal("65.70")

    @pytest.mark.asyncio
    async def test_orphan_sell_does_not_count_as_gain(self):
        orphan_sell_day = date(2023, 6, 15)
        port = AsyncMock(spec=GainsTimelinePort)
        port.get_data_version.return_value = "1"
        port.get_asset_snapshots.return_value = []
        port.get_flows.return_value = [
            GainsFlow(
                holder="wallet",
                product_type=ProductType.STOCK_ETF,
                asset_key="ES0162600003",
                moment=datetime(2023, 2, 22, 12),
                amount=Dezimal(1440),
                currency="EUR",
                quantity=Dezimal(1600),
                transaction_type=TxType.BUY,
            ),
            GainsFlow(
                holder="wallet",
                product_type=ProductType.STOCK_ETF,
                asset_key="ES0162600003",
                moment=datetime(2023, 2, 22, 13),
                amount=Dezimal(1488),
                currency="EUR",
                quantity=Dezimal(1600),
                transaction_type=TxType.SELL,
            ),
            GainsFlow(
                holder="wallet",
                product_type=ProductType.STOCK_ETF,
                asset_key="ES0162600003",
                moment=datetime(2023, 6, 15, 12),
                amount=Dezimal(2228),
                currency="EUR",
                quantity=Dezimal(3184),
                transaction_type=TxType.SELL,
            ),
        ]
        port.get_settlements.return_value = []

        exchange = AsyncMock()
        exchange.get.return_value = {}
        entity = AsyncMock()
        entity.get_disabled_entities.return_value = []
        entity.get_all.return_value = []
        metal = AsyncMock()
        metal.get_price_history.return_value = None
        history_storage = AsyncMock()
        history_storage.is_no_result.return_value = False
        history_storage.get_known.return_value = {}
        history_storage.get_history.return_value = []
        history_storage.get_covered_range.return_value = None
        history_storage.get_resolved_symbol.return_value = None
        history_storage.get_empty_gap_days.return_value = set()
        history_storage.is_splits_checked.return_value = True
        history_provider = AsyncMock()
        history_provider.get_history.return_value = ([], None, None)
        use_case = GetGainsTimelineImpl(
            port, exchange, entity, metal, history_provider, history_storage
        )

        result = await use_case.execute(
            GainsTimelineQuery(
                assets=[GainsAssetFilter(product_type=ProductType.STOCK_ETF)],
                entities=[uuid4()],
                from_date=date(2023, 1, 1),
            )
        )

        by_day = {point.date: point.metrics for point in result.points}
        assert by_day[orphan_sell_day].gain == by_day[date(2023, 2, 22)].gain
        assert GainsWarning.ORPHAN_SELLS in result.warnings

    @pytest.mark.asyncio
    async def test_skips_history_persist_when_provider_returns_nothing(self):
        buy_day = date(2024, 11, 1)
        port = AsyncMock(spec=GainsTimelinePort)
        port.get_data_version.return_value = "1"
        port.get_asset_snapshots.return_value = []
        port.get_flows.return_value = [
            GainsFlow(
                holder="wallet",
                product_type=ProductType.FUND,
                asset_key="IE00TEST",
                moment=datetime(buy_day.year, buy_day.month, buy_day.day, 12),
                amount=Dezimal(100),
                currency="EUR",
                quantity=Dezimal(2),
                transaction_type=TxType.BUY,
            )
        ]
        port.get_settlements.return_value = []
        exchange = AsyncMock()
        exchange.get.return_value = {}
        entity = AsyncMock()
        entity.get_disabled_entities.return_value = []
        entity.get_all.return_value = []
        metal = AsyncMock()
        metal.get_price_history.return_value = None
        history_storage = AsyncMock()
        history_storage.is_no_result.return_value = False
        history_storage.get_known.return_value = {}
        history_storage.get_history.return_value = []
        history_storage.get_covered_range.return_value = None
        history_storage.get_resolved_symbol.return_value = None
        history_provider = AsyncMock()
        history_provider.get_history.return_value = ([], None, None)
        use_case = GetGainsTimelineImpl(
            port, exchange, entity, metal, history_provider, history_storage
        )

        await use_case.execute(
            GainsTimelineQuery(
                assets=[GainsAssetFilter(product_type=ProductType.FUND)],
                entities=[uuid4()],
            )
        )

        history_storage.upsert.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_closed_position_before_range_is_not_fetched(self):
        port = AsyncMock(spec=GainsTimelinePort)
        port.get_data_version.return_value = "1"
        port.get_asset_snapshots.return_value = []
        port.get_flows.return_value = [
            GainsFlow(
                holder="wallet",
                product_type=ProductType.STOCK_ETF,
                asset_key="ES0113900J37",
                moment=datetime(2020, 3, 13, 12),
                amount=Dezimal(2313),
                currency="EUR",
                quantity=Dezimal(1000),
                transaction_type=TxType.BUY,
            ),
            GainsFlow(
                holder="wallet",
                product_type=ProductType.STOCK_ETF,
                asset_key="ES0113900J37",
                moment=datetime(2020, 12, 4, 12),
                amount=Dezimal(2715),
                currency="EUR",
                quantity=Dezimal(1000),
                transaction_type=TxType.SELL,
            ),
        ]
        port.get_settlements.return_value = []
        exchange = AsyncMock()
        exchange.get.return_value = {}
        entity = AsyncMock()
        entity.get_disabled_entities.return_value = []
        entity.get_all.return_value = []
        metal = AsyncMock()
        metal.get_price_history.return_value = None
        history_storage = AsyncMock()
        history_storage.is_no_result.return_value = False
        history_storage.get_known.return_value = {}
        history_storage.get_history.return_value = []
        history_storage.get_covered_range.return_value = None
        history_storage.get_resolved_symbol.return_value = None
        history_storage.get_empty_gap_days.return_value = set()
        history_provider = AsyncMock()
        history_provider.get_history.return_value = ([], None, None)
        use_case = GetGainsTimelineImpl(
            port, exchange, entity, metal, history_provider, history_storage
        )

        await use_case.execute(
            GainsTimelineQuery(
                assets=[GainsAssetFilter(product_type=ProductType.STOCK_ETF)],
                entities=[uuid4()],
                from_date=date(2026, 1, 1),
            )
        )

        history_provider.get_history.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_no_result_asset_is_not_refetched(self):
        port = AsyncMock(spec=GainsTimelinePort)
        port.get_data_version.return_value = "1"
        port.get_asset_snapshots.return_value = []
        port.get_flows.return_value = [
            GainsFlow(
                holder="wallet",
                product_type=ProductType.STOCK_ETF,
                asset_key="ES0168675009",
                moment=datetime(2024, 11, 1, 12),
                amount=Dezimal(100),
                currency="EUR",
                quantity=Dezimal(1),
                transaction_type=TxType.BUY,
            )
        ]
        port.get_settlements.return_value = []
        exchange = AsyncMock()
        exchange.get.return_value = {}
        entity = AsyncMock()
        entity.get_disabled_entities.return_value = []
        entity.get_all.return_value = []
        metal = AsyncMock()
        metal.get_price_history.return_value = None
        history_storage = AsyncMock()
        history_storage.is_no_result.return_value = True
        history_storage.get_known.return_value = {}
        history_storage.get_history.return_value = []
        history_storage.get_covered_range.return_value = None
        history_provider = AsyncMock()
        use_case = GetGainsTimelineImpl(
            port, exchange, entity, metal, history_provider, history_storage
        )

        await use_case.execute(
            GainsTimelineQuery(
                assets=[GainsAssetFilter(product_type=ProductType.STOCK_ETF)],
                entities=[uuid4()],
            )
        )

        history_provider.get_history.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_held_position_is_priced_after_its_last_flow(self):
        from domain.instrument_history import InstrumentPricePoint

        buy_day = date(2024, 11, 1)
        port = AsyncMock(spec=GainsTimelinePort)
        port.get_data_version.return_value = "1"
        port.get_asset_snapshots.return_value = []
        port.get_flows.return_value = [
            GainsFlow(
                holder="wallet",
                product_type=ProductType.FUND,
                asset_key="IE00TEST",
                moment=datetime(buy_day.year, buy_day.month, buy_day.day, 12),
                amount=Dezimal(100),
                currency="EUR",
                quantity=Dezimal(2),
                transaction_type=TxType.BUY,
            )
        ]
        port.get_settlements.return_value = []
        exchange = AsyncMock()
        exchange.get.return_value = {}
        entity = AsyncMock()
        entity.get_disabled_entities.return_value = []
        entity.get_all.return_value = []
        metal = AsyncMock()
        metal.get_price_history.return_value = None
        history_storage = AsyncMock()
        history_storage.is_no_result.return_value = False
        history_storage.get_known.return_value = {}
        history_storage.get_history.return_value = [
            InstrumentPricePoint(date=buy_day, price=Dezimal(50), currency="EUR")
        ]
        history_storage.get_covered_range.return_value = (buy_day, buy_day)
        history_storage.get_resolved_symbol.return_value = None
        history_storage.get_empty_gap_days.return_value = set()
        history_provider = AsyncMock()
        history_provider.get_history.return_value = ([], None, None)
        use_case = GetGainsTimelineImpl(
            port, exchange, entity, metal, history_provider, history_storage
        )

        await use_case.execute(
            GainsTimelineQuery(
                assets=[GainsAssetFilter(product_type=ProductType.FUND)],
                entities=[uuid4()],
            )
        )

        yesterday = date.today() - timedelta(days=1)
        _, args, _ = history_provider.get_history.mock_calls[0]
        # the fund is never sold, so it has to stay priced up to the last day
        # shown instead of freezing on the day it was bought
        assert args[2] >= yesterday

    @pytest.mark.asyncio
    async def test_history_fetch_scoped_to_asset_replay_window(self):
        from domain.instrument_history import InstrumentPricePoint

        buy_day = date(2024, 11, 1)
        sell_day = date(2024, 11, 10)
        port = AsyncMock(spec=GainsTimelinePort)
        port.get_data_version.return_value = "1"
        port.get_asset_snapshots.return_value = []
        port.get_flows.return_value = [
            GainsFlow(
                holder="wallet",
                product_type=ProductType.FUND,
                asset_key="IE00TEST",
                moment=datetime(buy_day.year, buy_day.month, buy_day.day, 12),
                amount=Dezimal(100),
                currency="EUR",
                quantity=Dezimal(2),
                transaction_type=TxType.BUY,
            ),
            GainsFlow(
                holder="wallet",
                product_type=ProductType.FUND,
                asset_key="IE00TEST",
                moment=datetime(sell_day.year, sell_day.month, sell_day.day, 12),
                amount=Dezimal(120),
                currency="EUR",
                quantity=Dezimal(2),
                transaction_type=TxType.SELL,
            ),
        ]
        port.get_settlements.return_value = []
        exchange = AsyncMock()
        exchange.get.return_value = {}
        entity = AsyncMock()
        entity.get_disabled_entities.return_value = []
        entity.get_all.return_value = []
        metal = AsyncMock()
        metal.get_price_history.return_value = None
        history_storage = AsyncMock()
        history_storage.is_no_result.return_value = False
        history_storage.get_known.return_value = {}
        history_storage.get_history.return_value = []
        history_storage.get_covered_range.return_value = None
        history_storage.get_resolved_symbol.return_value = None
        history_storage.get_empty_gap_days.return_value = set()
        history_provider = AsyncMock()
        history_provider.get_history.return_value = (
            [InstrumentPricePoint(date=buy_day, price=Dezimal(50), currency="EUR")],
            "IE00TEST.F",
            "yfinance",
        )
        use_case = GetGainsTimelineImpl(
            port, exchange, entity, metal, history_provider, history_storage
        )

        await use_case.execute(
            GainsTimelineQuery(
                assets=[GainsAssetFilter(product_type=ProductType.FUND)],
                entities=[uuid4()],
                from_date=date(2022, 1, 1),
            )
        )

        call = history_provider.get_history.mock_calls[0]
        _, args, _ = call
        _, from_arg, to_arg = args[:3]
        assert from_arg == buy_day
        assert to_arg == sell_day + timedelta(days=1)

    @pytest.mark.asyncio
    async def test_partial_stored_coverage_fetches_only_missing_leading_gap(self):
        from domain.instrument_history import InstrumentPricePoint

        buy_day = date(2024, 11, 1)
        sell_day = date(2024, 11, 10)
        stored_start = date(2024, 11, 5)
        port = AsyncMock(spec=GainsTimelinePort)
        port.get_data_version.return_value = "1"
        port.get_asset_snapshots.return_value = []
        port.get_flows.return_value = [
            GainsFlow(
                holder="wallet",
                product_type=ProductType.FUND,
                asset_key="IE00TEST",
                moment=datetime(buy_day.year, buy_day.month, buy_day.day, 12),
                amount=Dezimal(100),
                currency="EUR",
                quantity=Dezimal(2),
                transaction_type=TxType.BUY,
            ),
            GainsFlow(
                holder="wallet",
                product_type=ProductType.FUND,
                asset_key="IE00TEST",
                moment=datetime(sell_day.year, sell_day.month, sell_day.day, 12),
                amount=Dezimal(120),
                currency="EUR",
                quantity=Dezimal(2),
                transaction_type=TxType.SELL,
            ),
        ]
        port.get_settlements.return_value = []
        exchange = AsyncMock()
        exchange.get.return_value = {}
        entity = AsyncMock()
        entity.get_disabled_entities.return_value = []
        entity.get_all.return_value = []
        metal = AsyncMock()
        metal.get_price_history.return_value = None
        history_storage = AsyncMock()
        history_storage.is_no_result.return_value = False
        history_storage.get_known.return_value = {}
        history_storage.get_history.return_value = [
            InstrumentPricePoint(date=stored_start, price=Dezimal(55), currency="EUR"),
            InstrumentPricePoint(date=sell_day, price=Dezimal(60), currency="EUR"),
        ]
        history_storage.get_covered_range.return_value = (stored_start, sell_day)
        history_storage.get_resolved_symbol.return_value = None
        history_provider = AsyncMock()
        history_provider.get_history.return_value = (
            [InstrumentPricePoint(date=buy_day, price=Dezimal(50), currency="EUR")],
            "IE00TEST.F",
            "yfinance",
        )
        use_case = GetGainsTimelineImpl(
            port, exchange, entity, metal, history_provider, history_storage
        )

        await use_case.execute(
            GainsTimelineQuery(
                assets=[GainsAssetFilter(product_type=ProductType.FUND)],
                entities=[uuid4()],
            )
        )

        call = history_provider.get_history.mock_calls[0]
        _, args, _ = call
        _, from_arg, to_arg = args[:3]
        assert from_arg == buy_day
        assert to_arg == stored_start
        history_storage.upsert.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_handover_matches_when_portfolio_metadata_drifts(self):
        snapshot_day = date(2025, 1, 3)
        flow = GainsFlow(
            holder="wallet",
            product_type=ProductType.FUND,
            asset_key="IE00TEST",
            moment=datetime(2024, 11, 1, 12),
            amount=Dezimal(100),
            currency="EUR",
            quantity=Dezimal(1),
            transaction_type=TxType.SUBSCRIPTION,
            portfolio_name="Long-term",
        )
        valuation = AssetValuation(
            product_type=ProductType.FUND,
            asset_key="IE00TEST",
            currency="EUR",
            quantity=Dezimal(1),
            market_value=Dezimal(130),
            cost_basis=Dezimal(100),
            portfolio_name=None,
        )
        snapshot = AssetSnapshot(
            holder="wallet",
            moment=datetime(2025, 1, 3, 12),
            valuations=[valuation],
        )
        use_case, _ = _build([snapshot], [flow])
        query = GainsTimelineQuery(
            assets=[GainsAssetFilter(product_type=ProductType.FUND)],
            entities=[uuid4()],
        )

        result = await use_case.execute(query)

        by_day = {point.date: point.metrics for point in result.points}
        assert by_day[snapshot_day].value == Dezimal(130)
        assert by_day[snapshot_day].gain == Dezimal(30)
        assert by_day[snapshot_day].net_contributions == Dezimal(100)


class TestGetGainsTimelineBoundedRange:
    @pytest.mark.asyncio
    async def test_range_gain_starts_at_zero_and_excludes_past_growth(self):
        first_day = date(2024, 1, 1)
        mid_day = date(2025, 1, 1)
        last_day = date(2025, 1, 3)
        use_case, port = _build(
            [
                _snapshot(first_day, "1", "100", cost_basis="100"),
                _snapshot(mid_day, "1", "150", cost_basis="100"),
                _snapshot(last_day, "1", "165", cost_basis="100"),
            ]
        )
        query = GainsTimelineQuery(
            assets=[GainsAssetFilter(product_type=ProductType.CRYPTO)],
            entities=[uuid4()],
            from_date=mid_day,
        )

        result = await use_case.execute(query)

        by_day = {point.date: point.metrics for point in result.points}
        assert list(by_day) == [mid_day, date(2025, 1, 2), last_day]
        assert by_day[mid_day].value == Dezimal(150)
        assert by_day[mid_day].net_contributions == Dezimal(0)
        assert by_day[mid_day].gain == Dezimal(50)
        assert by_day[mid_day].index == Dezimal(100)
        assert by_day[last_day].gain == Dezimal(65)
        assert by_day[last_day].net_contributions == Dezimal(0)
        assert result.opening_value == Dezimal(100)

    @pytest.mark.asyncio
    async def test_pre_range_flows_do_not_count_as_range_flows(self):
        buy_day = date(2024, 1, 1)
        mid_day = date(2025, 1, 1)
        last_day = date(2025, 1, 3)
        use_case, _ = _build(
            [
                _snapshot(buy_day, "1", "100", cost_basis="100"),
                _snapshot(last_day, "2", "260", cost_basis="200"),
            ],
            [_flow(mid_day, TxType.BUY, "100", quantity="1")],
        )
        query = GainsTimelineQuery(
            assets=[GainsAssetFilter(product_type=ProductType.CRYPTO)],
            entities=[uuid4()],
            from_date=mid_day,
        )

        result = await use_case.execute(query)

        metrics = result.points[-1].metrics
        assert metrics.value == Dezimal(260)
        assert metrics.net_contributions == Dezimal(100)
        assert metrics.gain == Dezimal(60)

    @pytest.mark.asyncio
    async def test_replay_builds_opening_value_before_range(self):
        buy_day = date(2024, 1, 1)
        range_start = date(2025, 1, 1)
        snapshot_day = date(2025, 6, 1)
        use_case, _ = _build(
            [_snapshot(snapshot_day, "1", "130", cost_basis="100")],
            [_flow(buy_day, TxType.BUY, "100", quantity="1")],
        )
        query = GainsTimelineQuery(
            assets=[GainsAssetFilter(product_type=ProductType.CRYPTO)],
            entities=[uuid4()],
            from_date=range_start,
        )

        result = await use_case.execute(query)

        by_day = {point.date: point.metrics for point in result.points}
        assert result.points[0].date == range_start
        assert result.points[-1].date == snapshot_day
        assert by_day[range_start].value == Dezimal(100)
        assert by_day[range_start].gain == Dezimal(0)
        assert by_day[snapshot_day].gain == Dezimal(30)
        assert result.opening_value == Dezimal(100)

    @pytest.mark.asyncio
    async def test_bounded_ranges_have_separate_cache_entries(self):
        first_day = date(2025, 1, 1)
        use_case, port = _build([_snapshot(first_day, "1", "100", cost_basis="100")])

        await use_case.execute(_query())
        await use_case.execute(
            GainsTimelineQuery(
                assets=[GainsAssetFilter(product_type=ProductType.CRYPTO)],
                entities=[uuid4()],
                from_date=first_day,
            )
        )

        assert port.get_asset_snapshots.await_count == 2

    @pytest.mark.asyncio
    async def test_flow_days_apply_start_of_day_inflow_convention(self):
        first_day = date(2025, 1, 1)
        second_day = date(2025, 1, 2)
        use_case, _ = _build(
            [
                _snapshot(first_day, "1", "100", cost_basis="100"),
                _snapshot(second_day, "2", "205", cost_basis="200"),
            ],
            [_flow(second_day, TxType.BUY, "100", quantity="1")],
        )

        result = await use_case.execute(_query())

        metrics = result.points[-1].metrics
        assert metrics.period_return == Dezimal("0.025")
        assert metrics.index == Dezimal("102.5")

    @pytest.mark.asyncio
    async def test_computes_annualized_xirr_for_long_periods(self):
        first_day = date(2025, 1, 1)
        second_day = date(2026, 1, 1)
        use_case, _ = _build(
            [
                _snapshot(first_day, "1", "100", cost_basis="100"),
                _snapshot(second_day, "1", "110", cost_basis="100"),
            ]
        )

        result = await use_case.execute(_query())

        assert result.xirr is not None
        assert result.annualized_xirr is not None
        assert Dezimal("0.099") < result.annualized_xirr < Dezimal("0.101")

    @pytest.mark.asyncio
    async def test_annualized_xirr_omitted_for_short_periods(self):
        first_day = date(2025, 1, 1)
        second_day = date(2025, 1, 20)
        use_case, _ = _build(
            [
                _snapshot(first_day, "1", "100", cost_basis="100"),
                _snapshot(second_day, "1", "105", cost_basis="100"),
            ]
        )

        result = await use_case.execute(_query())

        assert result.xirr is not None
        assert result.annualized_xirr is None


class TestGetGainsTimelineIndexRebasing:
    @staticmethod
    def _query(from_date=None):
        return GainsTimelineQuery(
            assets=[GainsAssetFilter(product_type=ProductType.CRYPTO)],
            entities=[uuid4()],
            from_date=from_date,
            to_date=date(2025, 1, 7),
        )

    @pytest.mark.asyncio
    async def test_range_starting_on_a_wiped_out_position_keeps_a_flat_index(self):
        wiped_day = date(2025, 1, 5)
        last_day = date(2025, 1, 6)
        use_case, _ = _build(
            [
                _snapshot(date(2025, 1, 1), "10", "1000", cost_basis="1000"),
                _snapshot(wiped_day, "10", "0", cost_basis="1000"),
                _snapshot(last_day, "10", "0", cost_basis="1000"),
            ]
        )

        result = await use_case.execute(self._query(wiped_day))

        assert [point.date for point in result.points] == [wiped_day, last_day]
        for point in result.points:
            assert point.metrics.value == Dezimal(0)
            assert point.metrics.gain == Dezimal(-1000)
            assert point.metrics.index == Dezimal(100)
            assert point.breakdown[ProductType.CRYPTO.value].index == Dezimal(100)
        assert result.opening_value == Dezimal(1000)

    @pytest.mark.asyncio
    async def test_position_opened_without_value_keeps_a_flat_index(self):
        first_day = date(2025, 1, 1)
        use_case, _ = _build(
            [
                _snapshot(first_day, "10", "0", cost_basis="1000"),
                _snapshot(date(2025, 1, 3), "10", "500", cost_basis="1000"),
            ]
        )

        result = await use_case.execute(self._query())

        assert result.points[0].date == first_day
        assert all(point.metrics.index == Dezimal(100) for point in result.points)
        assert result.points[-1].metrics.value == Dezimal(500)
        assert result.points[-1].metrics.gain == Dezimal(-500)

    @pytest.mark.asyncio
    async def test_later_wipe_out_is_still_rebased_on_the_first_day(self):
        first_day = date(2025, 1, 1)
        wiped_day = date(2025, 1, 3)
        use_case, _ = _build(
            [
                _snapshot(first_day, "10", "1000", cost_basis="1000"),
                _snapshot(date(2025, 1, 2), "10", "1100", cost_basis="1000"),
                _snapshot(wiped_day, "10", "0", cost_basis="1000"),
            ]
        )

        result = await use_case.execute(self._query(date(2025, 1, 2)))

        by_day = {point.date: point.metrics for point in result.points}
        assert by_day[date(2025, 1, 2)].index == Dezimal(100)
        assert by_day[wiped_day].index == Dezimal(0)
        assert by_day[wiped_day].gain == Dezimal(-1000)


class TestGetGainsTimelineSnapshotsMode:
    def _snapshots_query(self):
        return GainsTimelineQuery(
            assets=[GainsAssetFilter(product_type=ProductType.CRYPTO)],
            entities=[uuid4()],
            calculation_mode=GainsCalculationMode.SNAPSHOTS,
        )

    @pytest.mark.asyncio
    async def test_skips_flows_and_settlements_and_uses_book_basis(self):
        first_day = date(2025, 1, 1)
        second_day = date(2025, 1, 3)
        use_case, port = _build(
            [
                _snapshot(first_day, "1", "100", cost_basis="100"),
                _snapshot(second_day, "1", "130", cost_basis="100"),
            ],
            flows=[_flow(first_day, TxType.BUY, "100", quantity="1")],
        )

        result = await use_case.execute(self._snapshots_query())

        port.get_flows.assert_not_awaited()
        port.get_settlements.assert_not_awaited()
        assert result.method == GainsMethod.SNAPSHOT_BOOK_BASIS
        assert result.basis == GainsBasis.BOOK_BASIS
        assert result.quality == GainsQuality.COMPLETE
        assert result.basis_status == GainsBasisStatus.COMPLETE
        assert result.warnings == []
        assert result.not_applicable_reasons == []
        assert [point.date for point in result.points] == [
            first_day,
            date(2025, 1, 2),
            second_day,
        ]
        last = result.points[-1].metrics
        assert last.value == Dezimal(130)
        assert last.cost_basis == Dezimal(100)
        assert last.net_contributions == Dezimal(100)
        assert last.gain == Dezimal(30)
        assert last.period_return is None
        assert last.index is None

    @pytest.mark.asyncio
    async def test_hybrid_mode_keeps_value_contract(self):
        first_day = date(2025, 1, 1)
        use_case, _ = _build([_snapshot(first_day, "1", "100", cost_basis="100")])

        result = await use_case.execute(_query())

        assert result.method == GainsMethod.HYBRID_VALUE
        assert result.basis == GainsBasis.NET_CONTRIBUTIONS
        assert result.quality == GainsQuality.COMPLETE
        assert result.basis_status == GainsBasisStatus.NOT_APPLICABLE
        assert result.points[-1].metrics.index is not None

    @pytest.mark.asyncio
    async def test_missing_cost_basis_marks_gain_unavailable(self):
        first_day = date(2025, 1, 1)
        use_case, _ = _build([_snapshot(first_day, "1", "100")])

        result = await use_case.execute(self._snapshots_query())

        assert result.basis_status == GainsBasisStatus.UNKNOWN
        assert result.quality == GainsQuality.DEGRADED
        assert result.not_applicable_reasons == [GainsNotApplicableReason.NO_COST_BASIS]
        metrics = result.points[-1].metrics
        assert metrics.value == Dezimal(100)
        assert metrics.cost_basis == Dezimal(0)
        assert metrics.gain is None

    @pytest.mark.asyncio
    async def test_partial_cost_basis_scopes_gain_to_covered_positions(self):
        snapshot = AssetSnapshot(
            holder="wallet",
            moment=datetime(2025, 1, 1, 12),
            valuations=[
                _valuation("1", "100", cost_basis="80"),
                AssetValuation(
                    product_type=ProductType.CRYPTO,
                    asset_key="ETH",
                    currency="EUR",
                    quantity=Dezimal(2),
                    market_value=Dezimal(50),
                ),
            ],
        )
        use_case, _ = _build([snapshot])

        result = await use_case.execute(self._snapshots_query())

        assert result.basis_status == GainsBasisStatus.PARTIAL_UNKNOWN
        assert result.quality == GainsQuality.DEGRADED
        assert result.warnings == [GainsWarning.PARTIAL_COST_BASIS]
        metrics = result.points[-1].metrics
        assert metrics.value == Dezimal(150)
        assert metrics.cost_basis == Dezimal(80)
        assert metrics.gain == Dezimal(20)

    @pytest.mark.asyncio
    async def test_snapshot_mode_has_separate_cache_entry(self):
        first_day = date(2025, 1, 1)
        use_case, port = _build([_snapshot(first_day, "1", "100", cost_basis="100")])

        await use_case.execute(_query())
        await use_case.execute(self._snapshots_query())

        assert port.get_asset_snapshots.await_count == 2
        assert port.get_flows.await_count == 1


class TestGetGainsTimelineHybridQuality:
    @pytest.mark.asyncio
    async def test_complete_when_flows_fully_explain_positions(self):
        first_day = date(2025, 1, 1)
        use_case, _ = _build(
            [_snapshot(first_day, "1", "100", cost_basis="120")],
            flows=[_flow(first_day, TxType.BUY, "120", quantity="1")],
        )

        result = await use_case.execute(_query())

        assert result.quality == GainsQuality.COMPLETE
        assert result.warnings == []

    @pytest.mark.asyncio
    async def test_estimated_when_flows_are_inferred_from_snapshots(self):
        first_day = date(2025, 1, 1)
        second_day = date(2025, 1, 2)
        use_case, _ = _build(
            [
                _snapshot(first_day, "1", "100"),
                _snapshot(second_day, "2", "260"),
            ]
        )

        result = await use_case.execute(_query())

        assert result.quality == GainsQuality.ESTIMATED
        assert result.warnings == [GainsWarning.INFERRED_FLOWS]

    @pytest.mark.asyncio
    async def test_degraded_when_asset_disappears_without_flows(self):
        first_day = date(2025, 1, 1)
        use_case, _ = _build(
            [
                _snapshot(first_day, "1", "100", cost_basis="100"),
                AssetSnapshot(
                    holder="wallet",
                    moment=datetime(2025, 1, 2, 12),
                    valuations=[],
                ),
            ]
        )

        result = await use_case.execute(_query())

        assert result.quality == GainsQuality.DEGRADED
        assert result.warnings == [GainsWarning.UNRECONCILED_FLOWS]
        assert result.xirr is None
        assert result.not_applicable_reasons == [
            GainsNotApplicableReason.IRR_UNVALUED_FLOWS
        ]


class TestGetGainsTimelineXirr:
    @pytest.mark.asyncio
    async def test_computes_xirr_from_opening_and_ending_values(self):
        first_day = date(2025, 1, 1)
        second_day = date(2026, 1, 1)
        use_case, _ = _build(
            [
                _snapshot(first_day, "1", "100", cost_basis="100"),
                _snapshot(second_day, "1", "110", cost_basis="100"),
            ]
        )

        result = await use_case.execute(_query())

        assert result.xirr is not None
        assert Dezimal("0.099") < result.xirr < Dezimal("0.101")

    @pytest.mark.asyncio
    async def test_xirr_accounts_for_dated_flows(self):
        first_day = date(2025, 1, 1)
        mid_day = date(2025, 7, 2)
        end_day = date(2026, 1, 1)
        use_case, _ = _build(
            [
                _snapshot(first_day, "1", "100", cost_basis="100"),
                _snapshot(mid_day, "2", "200", cost_basis="200"),
                _snapshot(end_day, "2", "220", cost_basis="200"),
            ],
            flows=[_flow(mid_day, TxType.BUY, "100", quantity="1")],
        )

        result = await use_case.execute(_query())

        assert result.xirr is not None
        assert Dezimal("0.12") < result.xirr < Dezimal("0.15")

    @pytest.mark.asyncio
    async def test_xirr_unavailable_without_sign_change(self):
        second_day = date(2026, 1, 1)
        use_case, _ = _build(
            [
                AssetSnapshot(
                    holder="wallet",
                    moment=datetime(2025, 1, 1, 12),
                    valuations=[],
                ),
                _snapshot(second_day, "1", "0"),
            ]
        )

        result = await use_case.execute(_query())

        assert result.xirr is None


class TestGetGainsTimelineSplitSafety:
    @staticmethod
    def _asset(asset_key, quantity, value, cost, product_type=ProductType.STOCK_ETF):
        return AssetValuation(
            product_type=product_type,
            asset_key=asset_key,
            currency="EUR",
            quantity=Dezimal(quantity),
            market_value=Dezimal(value),
            cost_basis=Dezimal(cost) if cost is not None else None,
        )

    @staticmethod
    def _snapshot(day, valuations, holder="wallet"):
        return AssetSnapshot(
            holder=holder,
            moment=datetime(day.year, day.month, day.day, 12),
            valuations=valuations,
        )

    @staticmethod
    def _flow(
        day,
        transaction_type,
        amount,
        quantity=None,
        *,
        asset_key="TEST",
        product_type=ProductType.STOCK_ETF,
        ratio=None,
        price=None,
        fees="0",
        holder="wallet",
    ):
        return GainsFlow(
            holder=holder,
            product_type=product_type,
            asset_key=asset_key,
            moment=datetime(day.year, day.month, day.day, 12),
            amount=Dezimal(amount),
            currency="EUR",
            quantity=Dezimal(quantity) if quantity is not None else None,
            split_ratio=Dezimal(ratio) if ratio is not None else None,
            price=Dezimal(price) if price is not None else None,
            fees=Dezimal(fees),
            transaction_type=transaction_type,
        )

    @staticmethod
    def _query(first_day, last_day, product_type=ProductType.STOCK_ETF):
        return GainsTimelineQuery(
            assets=[GainsAssetFilter(product_type=product_type)],
            entities=[uuid4()],
            from_date=first_day,
            to_date=last_day,
        )

    @staticmethod
    def _history(first_day, last_day, prices):
        storage = AsyncMock()
        storage.is_no_result.return_value = False
        storage.get_known.return_value = {}
        storage.get_history.side_effect = lambda key, start, end: [
            point for point in prices if start <= point.date <= end
        ]
        storage.get_covered_range.return_value = (first_day, last_day)
        storage.get_resolved_symbol.return_value = ("TEST", "test")
        storage.get_empty_gap_days.return_value = set()
        storage.is_splits_checked.return_value = False
        storage.get_splits.return_value = []
        provider = AsyncMock()
        provider.get_history.return_value = ([], None, None)
        provider.get_splits.return_value = []
        return provider, storage

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        ("ratio", "before", "after"),
        [
            ("2", "10", "20"),
            ("10", "2", "20"),
            ("0.5", "10", "5"),
            ("0.1", "100", "10"),
            ("3", "2.5", "7.5"),
        ],
    )
    async def test_split_without_cash_preserves_gain_and_returns(
        self, ratio, before, after
    ):
        first_day = date(2025, 1, 1)
        split_day = date(2025, 6, 1)
        last_day = date(2026, 1, 1)
        use_case, port = _build(
            [
                self._snapshot(
                    first_day, [self._asset("TEST", before, "1000", "1000")]
                ),
                self._snapshot(split_day, [self._asset("TEST", after, "1000", "1000")]),
                self._snapshot(last_day, [self._asset("TEST", after, "1000", "1000")]),
            ],
            [self._flow(split_day, TxType.SPLIT, "0", ratio=ratio)],
        )
        port.get_split_ratios.return_value = []

        result = await use_case.execute(self._query(first_day, last_day))

        by_day = {point.date: point.metrics for point in result.points}
        assert by_day[split_day].net_contributions == Dezimal(1000)
        assert by_day[split_day].gain == Dezimal(0)
        assert by_day[last_day].value == Dezimal(1000)
        assert by_day[last_day].index == Dezimal(100)
        assert result.xirr is not None
        assert abs(result.xirr) < Dezimal("0.00000001")
        assert result.quality == GainsQuality.COMPLETE
        assert result.warnings == []

    @pytest.mark.asyncio
    async def test_multiple_splits_with_intervening_buy_do_not_create_gain(self):
        first_day = date(2025, 1, 1)
        first_split_day = date(2025, 1, 2)
        buy_day = date(2025, 1, 3)
        second_split_day = date(2025, 1, 4)
        use_case, port = _build(
            [
                self._snapshot(first_day, [self._asset("TEST", "10", "900", "900")]),
                self._snapshot(
                    first_split_day, [self._asset("TEST", "20", "900", "900")]
                ),
                self._snapshot(
                    second_split_day, [self._asset("TEST", "78", "1170", "1170")]
                ),
            ],
            [
                self._flow(first_split_day, TxType.SPLIT, "0", ratio="2"),
                self._flow(buy_day, TxType.BUY, "270", "6"),
                self._flow(second_split_day, TxType.SPLIT, "0", ratio="3"),
            ],
        )
        port.get_split_ratios.return_value = []

        result = await use_case.execute(self._query(first_day, second_split_day))

        metrics = result.points[-1].metrics
        assert metrics.value == Dezimal(1170)
        assert metrics.net_contributions == Dezimal(1170)
        assert metrics.gain == Dezimal(0)
        assert metrics.index == Dezimal(100)
        assert result.quality == GainsQuality.COMPLETE

    @pytest.mark.asyncio
    async def test_realised_sale_after_split_preserves_gain_and_return(self):
        first_day = date(2025, 1, 1)
        split_day = date(2025, 6, 1)
        sell_day = date(2025, 7, 1)
        last_day = date(2026, 1, 1)
        use_case, port = _build(
            [
                self._snapshot(first_day, [self._asset("TEST", "10", "1000", "1000")]),
                self._snapshot(split_day, [self._asset("TEST", "20", "1000", "1000")]),
                self._snapshot(sell_day, [self._asset("TEST", "15", "900", "750")]),
                self._snapshot(last_day, [self._asset("TEST", "15", "900", "750")]),
            ],
            [
                self._flow(split_day, TxType.SPLIT, "0", ratio="2"),
                self._flow(sell_day, TxType.SELL, "300", "5"),
            ],
        )
        port.get_split_ratios.return_value = []

        result = await use_case.execute(self._query(first_day, last_day))

        metrics = result.points[-1].metrics
        assert metrics.value == Dezimal(900)
        assert metrics.cost_basis == Dezimal(750)
        assert metrics.net_contributions == Dezimal(700)
        assert metrics.gain == Dezimal(200)
        assert metrics.index == Dezimal(120)
        assert result.xirr is not None
        assert Dezimal("0.20") < result.xirr < Dezimal("0.30")
        assert result.quality == GainsQuality.COMPLETE

    @pytest.mark.asyncio
    async def test_split_ratio_applies_to_each_holder_of_the_instrument(self):
        first_day = date(2025, 1, 1)
        split_day = date(2025, 1, 2)
        use_case, port = _build(
            [
                self._snapshot(
                    first_day, [self._asset("TEST", "10", "1000", "1000")], "first"
                ),
                self._snapshot(
                    first_day, [self._asset("TEST", "5", "500", "500")], "second"
                ),
                self._snapshot(
                    split_day, [self._asset("TEST", "20", "1000", "1000")], "first"
                ),
                self._snapshot(
                    split_day, [self._asset("TEST", "10", "500", "500")], "second"
                ),
            ],
            [self._flow(split_day, TxType.SPLIT, "0", ratio="2", holder="first")],
        )
        port.get_split_ratios.return_value = [
            GainsSplit(
                product_type=ProductType.STOCK_ETF,
                asset_key="TEST",
                day=split_day,
                ratio=Dezimal(2),
            )
        ]

        result = await use_case.execute(self._query(first_day, split_day))

        metrics = result.points[-1].metrics
        assert metrics.value == Dezimal(1500)
        assert metrics.net_contributions == Dezimal(1500)
        assert metrics.gain == Dezimal(0)
        assert result.quality == GainsQuality.COMPLETE

    @pytest.mark.asyncio
    async def test_unpaired_transfer_into_selected_asset_is_a_contribution(self):
        first_day = date(2025, 1, 1)
        transfer_day = date(2025, 1, 2)
        product_type = ProductType.FUND
        use_case, port = _build(
            [
                self._snapshot(
                    first_day, [self._asset("TARGET", "10", "100", "90", product_type)]
                ),
                self._snapshot(
                    transfer_day,
                    [self._asset("TARGET", "20", "200", "190", product_type)],
                ),
            ],
            [
                self._flow(
                    transfer_day,
                    TxType.TRANSFER_IN,
                    "100",
                    "10",
                    asset_key="TARGET",
                    product_type=product_type,
                )
            ],
        )
        port.get_split_ratios.return_value = []

        result = await use_case.execute(
            self._query(first_day, transfer_day, product_type)
        )

        metrics = result.points[-1].metrics
        assert metrics.value == Dezimal(200)
        assert metrics.net_contributions == Dezimal(190)
        assert metrics.gain == Dezimal(10)

    @pytest.mark.asyncio
    async def test_internal_transfer_with_buy_only_counts_the_buy(self):
        first_day = date(2025, 1, 1)
        trade_day = date(2025, 1, 2)
        observed_day = date(2025, 1, 3)
        product_type = ProductType.FUND
        source = self._asset("SOURCE", "100", "1000", "900", product_type)
        target = self._asset("TARGET", "10", "100", "90", product_type)
        use_case, port = _build(
            [
                self._snapshot(first_day, [source, target]),
                self._snapshot(trade_day, [source, target]),
                self._snapshot(
                    observed_day,
                    [
                        self._asset("SOURCE", "40", "400", "360", product_type),
                        self._asset("TARGET", "71", "710", "640", product_type),
                    ],
                ),
            ],
            [
                self._flow(
                    trade_day,
                    TxType.TRANSFER_OUT,
                    "600",
                    "60",
                    asset_key="SOURCE",
                    product_type=product_type,
                ),
                self._flow(
                    trade_day,
                    TxType.TRANSFER_IN,
                    "600",
                    "60",
                    asset_key="TARGET",
                    product_type=product_type,
                ),
                self._flow(
                    trade_day,
                    TxType.BUY,
                    "10",
                    "1",
                    asset_key="TARGET",
                    product_type=product_type,
                ),
            ],
        )
        port.get_split_ratios.return_value = []

        result = await use_case.execute(
            self._query(first_day, observed_day, product_type)
        )

        metrics = result.points[-1].metrics
        assert metrics.value == Dezimal(1110)
        assert metrics.net_contributions == Dezimal(1000)
        assert metrics.gain == Dezimal(110)
        assert metrics.index == Dezimal(100)

    @pytest.mark.asyncio
    async def test_pending_buy_crossing_split_is_counted_once(self):
        first_day = date(2025, 1, 1)
        buy_day = date(2025, 1, 2)
        split_day = date(2025, 1, 3)
        observed_day = date(2025, 1, 4)
        use_case, port = _build(
            [
                self._snapshot(first_day, [self._asset("TEST", "10", "1000", "1000")]),
                self._snapshot(split_day, [self._asset("TEST", "20", "1000", "1000")]),
                self._snapshot(
                    observed_day, [self._asset("TEST", "44", "2200", "2200")]
                ),
            ],
            [
                self._flow(buy_day, TxType.BUY, "1200", "12"),
                self._flow(split_day, TxType.SPLIT, "0", ratio="2"),
            ],
        )
        port.get_split_ratios.return_value = []

        result = await use_case.execute(self._query(first_day, observed_day))

        metrics = result.points[-1].metrics
        assert metrics.value == Dezimal(2200)
        assert metrics.net_contributions == Dezimal(2200)
        assert metrics.gain == Dezimal(0)

    @pytest.mark.asyncio
    async def test_split_without_settlement_does_not_release_pending_buy(self):
        first_day = date(2025, 1, 1)
        buy_day = date(2025, 1, 2)
        split_day = date(2025, 1, 3)
        observed_day = date(2025, 1, 4)
        use_case, port = _build(
            [
                self._snapshot(first_day, [self._asset("TEST", "10", "1000", "1000")]),
                self._snapshot(split_day, [self._asset("TEST", "20", "1000", "1000")]),
                self._snapshot(
                    observed_day, [self._asset("TEST", "22", "1320", "1100")]
                ),
            ],
            [
                self._flow(buy_day, TxType.BUY, "100", "1"),
                self._flow(split_day, TxType.SPLIT, "0", ratio="2"),
            ],
        )
        port.get_split_ratios.return_value = []

        result = await use_case.execute(self._query(first_day, observed_day))

        metrics = result.points[-1].metrics
        assert metrics.value == Dezimal(1320)
        assert metrics.net_contributions == Dezimal(1100)
        assert metrics.gain == Dezimal(220)

    @pytest.mark.asyncio
    async def test_pending_buy_crossing_reverse_split_is_counted_once(self):
        first_day = date(2025, 1, 1)
        buy_day = date(2025, 1, 2)
        split_day = date(2025, 1, 3)
        observed_day = date(2025, 1, 4)
        last_day = date(2025, 1, 11)
        use_case, port = _build(
            [
                self._snapshot(first_day, [self._asset("TEST", "100", "1000", "1000")]),
                self._snapshot(split_day, [self._asset("TEST", "10", "1000", "1000")]),
                self._snapshot(
                    observed_day, [self._asset("TEST", "10.1", "1010", "1010")]
                ),
                self._snapshot(last_day, [self._asset("TEST", "10.2", "1020", "1020")]),
            ],
            [
                self._flow(buy_day, TxType.BUY, "10", "1"),
                self._flow(split_day, TxType.SPLIT, "0", ratio="0.1"),
            ],
        )
        port.get_split_ratios.return_value = []

        result = await use_case.execute(self._query(first_day, last_day))

        metrics = result.points[-1].metrics
        assert metrics.value == Dezimal(1020)
        assert metrics.net_contributions == Dezimal(1020)
        assert metrics.gain == Dezimal(0)

    @pytest.mark.asyncio
    async def test_bounded_range_retains_partly_sold_split_position(self):
        buy_day = date(2024, 1, 1)
        split_day = date(2024, 2, 1)
        sell_day = date(2024, 3, 1)
        first_day = date(2025, 1, 1)
        last_day = date(2025, 1, 2)
        use_case, port = _build(
            [],
            [
                self._flow(buy_day, TxType.BUY, "1000", "10"),
                self._flow(split_day, TxType.SPLIT, "0", ratio="2"),
                self._flow(sell_day, TxType.SELL, "600", "12"),
            ],
        )
        port.get_split_ratios.return_value = []

        result = await use_case.execute(self._query(first_day, last_day))

        assert result.points
        assert result.opening_value == Dezimal(400)
        assert result.points[-1].metrics.value == Dezimal(400)
        assert result.points[-1].metrics.cost_basis == Dezimal(400)

    @pytest.mark.asyncio
    async def test_bounded_range_applies_pre_range_split_cash_in_lieu(self):
        buy_day = date(2024, 1, 1)
        split_day = date(2024, 2, 1)
        first_day = date(2024, 3, 1)
        last_day = date(2024, 3, 2)
        flows = [
            self._flow(buy_day, TxType.BUY, "500", "5"),
            self._flow(split_day, TxType.SPLIT, "100", ratio="0.5", price="200"),
        ]
        full_case, full_port = _build([], flows)
        bounded_case, bounded_port = _build([], flows)
        full_port.get_split_ratios.return_value = []
        bounded_port.get_split_ratios.return_value = []

        full = await full_case.execute(self._query(buy_day, last_day))
        bounded = await bounded_case.execute(self._query(first_day, last_day))

        assert full.points[-1].metrics.value == Dezimal(400)
        assert bounded.points
        assert bounded.opening_value == Dezimal(400)
        assert bounded.points[-1].metrics.value == Dezimal(400)
        assert bounded.points[-1].metrics.cost_basis == Dezimal(400)

    @pytest.mark.asyncio
    async def test_cash_in_lieu_and_sale_close_position_before_range(self):
        buy_day = date(2024, 1, 1)
        split_day = date(2024, 2, 1)
        sell_day = date(2024, 3, 1)
        first_day = date(2025, 1, 1)
        last_day = date(2025, 1, 2)
        use_case, port = _build(
            [],
            [
                self._flow(buy_day, TxType.BUY, "500", "5"),
                self._flow(split_day, TxType.SPLIT, "100", ratio="0.5", price="200"),
                self._flow(sell_day, TxType.SELL, "400", "2"),
            ],
        )
        port.get_split_ratios.return_value = []

        result = await use_case.execute(self._query(first_day, last_day))

        assert result.points == []

    @pytest.mark.asyncio
    async def test_bounded_range_keeps_pending_buy_cash(self):
        snapshot_day = date(2025, 1, 1)
        buy_day = date(2025, 1, 2)
        unchanged_day = date(2025, 1, 3)
        first_day = date(2025, 1, 4)
        observed_day = date(2025, 1, 5)
        product_type = ProductType.FUND
        use_case, port = _build(
            [
                self._snapshot(
                    snapshot_day,
                    [self._asset("FUND", "10", "1000", "1000", product_type)],
                ),
                self._snapshot(
                    unchanged_day,
                    [self._asset("FUND", "10", "1000", "1000", product_type)],
                ),
                self._snapshot(
                    observed_day,
                    [self._asset("FUND", "11", "1100", "1102", product_type)],
                ),
            ],
            [
                self._flow(
                    buy_day,
                    TxType.BUY,
                    "102",
                    "1",
                    asset_key="FUND",
                    product_type=product_type,
                )
            ],
        )
        port.get_split_ratios.return_value = []

        result = await use_case.execute(
            self._query(first_day, observed_day, product_type)
        )

        assert result.opening_value == Dezimal(1000)
        assert result.points[-1].metrics.net_contributions == Dezimal(102)
        assert result.points[-1].metrics.gain == Dezimal(-2)

    @pytest.mark.asyncio
    async def test_pending_fund_buy_uses_actual_cash_and_observation_date_xirr(self):
        first_day = date(2024, 1, 1)
        buy_day = date(2024, 1, 2)
        drift_day = date(2024, 1, 3)
        observed_day = date(2024, 1, 4)
        last_day = date(2025, 1, 5)
        product_type = ProductType.FUND
        use_case, port = _build(
            [
                self._snapshot(
                    first_day, [self._asset("FUND", "10", "1000", "1000", product_type)]
                ),
                self._snapshot(
                    drift_day, [self._asset("FUND", "9.9", "990", "990", product_type)]
                ),
                self._snapshot(
                    observed_day,
                    [self._asset("FUND", "10.9", "1090", "1092", product_type)],
                ),
                self._snapshot(
                    last_day, [self._asset("FUND", "11", "1210", "1103", product_type)]
                ),
            ],
            [
                self._flow(
                    buy_day,
                    TxType.BUY,
                    "102",
                    "1",
                    asset_key="FUND",
                    product_type=product_type,
                )
            ],
        )
        port.get_split_ratios.return_value = []

        result = await use_case.execute(self._query(first_day, last_day, product_type))

        assert result.points[-1].metrics.net_contributions == Dezimal(1103)
        assert result.points[-1].metrics.gain == Dezimal(107)
        assert result.xirr is not None
        assert abs(result.xirr - Dezimal("0.0967401693")) < Dezimal("0.00000001")

    @pytest.mark.asyncio
    async def test_late_fund_buy_is_not_double_counted_after_force_release(self):
        first_day = date(2025, 1, 1)
        buy_day = date(2025, 1, 2)
        drift_day = date(2025, 1, 10)
        observed_day = date(2025, 1, 11)
        product_type = ProductType.FUND
        use_case, port = _build(
            [
                self._snapshot(
                    first_day, [self._asset("FUND", "10", "1000", "1000", product_type)]
                ),
                self._snapshot(
                    drift_day,
                    [self._asset("FUND", "10.1", "1010", "1010", product_type)],
                ),
                self._snapshot(
                    observed_day,
                    [self._asset("FUND", "11.1", "1221", "1112", product_type)],
                ),
            ],
            [
                self._flow(
                    buy_day,
                    TxType.BUY,
                    "102",
                    "1",
                    asset_key="FUND",
                    product_type=product_type,
                )
            ],
        )
        port.get_split_ratios.return_value = []

        result = await use_case.execute(
            self._query(first_day, observed_day, product_type)
        )

        metrics = result.points[-1].metrics
        assert metrics.net_contributions == Dezimal(1112)
        assert metrics.gain == Dezimal(109)

    @pytest.mark.asyncio
    async def test_old_unobserved_fund_buy_is_not_reported_complete(self):
        first_day = date(2025, 1, 1)
        buy_day = date(2025, 1, 2)
        last_day = date(2025, 1, 12)
        product_type = ProductType.FUND
        use_case, port = _build(
            [
                self._snapshot(
                    first_day, [self._asset("FUND", "10", "1000", "1000", product_type)]
                ),
                self._snapshot(
                    last_day, [self._asset("FUND", "10", "1000", "1000", product_type)]
                ),
            ],
            [
                self._flow(
                    buy_day,
                    TxType.BUY,
                    "102",
                    "1",
                    asset_key="FUND",
                    product_type=product_type,
                )
            ],
        )
        port.get_split_ratios.return_value = []

        result = await use_case.execute(self._query(first_day, last_day, product_type))

        assert result.quality != GainsQuality.COMPLETE
        assert result.warnings

    @pytest.mark.asyncio
    async def test_old_fund_buy_after_last_snapshot_is_not_reported_complete(self):
        first_day = date(2025, 1, 1)
        buy_day = date(2025, 1, 2)
        last_day = date(2025, 1, 12)
        product_type = ProductType.FUND
        use_case, port = _build(
            [
                self._snapshot(
                    first_day, [self._asset("FUND", "10", "1000", "1000", product_type)]
                )
            ],
            [
                self._flow(
                    buy_day,
                    TxType.BUY,
                    "102",
                    "1",
                    asset_key="FUND",
                    product_type=product_type,
                )
            ],
        )
        port.get_split_ratios.return_value = []

        result = await use_case.execute(self._query(first_day, last_day, product_type))

        assert result.quality != GainsQuality.COMPLETE
        assert result.warnings

    @pytest.mark.asyncio
    async def test_old_pending_fund_buy_matches_later_snapshot_change(self):
        first_day = date(2025, 1, 1)
        buy_day = date(2025, 1, 2)
        drift_day = date(2025, 1, 10)
        observed_day = date(2025, 1, 11)
        product_type = ProductType.FUND
        use_case, port = _build(
            [
                self._snapshot(
                    first_day, [self._asset("FUND", "10", "1000", "1000", product_type)]
                ),
                self._snapshot(
                    drift_day, [self._asset("FUND", "9.9", "990", "990", product_type)]
                ),
                self._snapshot(
                    observed_day,
                    [self._asset("FUND", "10.9", "1090", "1092", product_type)],
                ),
            ],
            [
                self._flow(
                    buy_day,
                    TxType.BUY,
                    "102",
                    "1",
                    asset_key="FUND",
                    product_type=product_type,
                )
            ],
        )
        port.get_split_ratios.return_value = []

        result = await use_case.execute(
            self._query(first_day, observed_day, product_type)
        )

        assert result.points[-1].metrics.net_contributions == Dezimal(1092)
        assert result.points[-1].metrics.gain == Dezimal(-2)

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        ("fees", "expected_cost", "expected_gain"),
        [("0", "2000", "400"), ("10", "2010", "390")],
    )
    async def test_partially_observed_buy_is_not_repriced_as_a_residual(
        self, fees, expected_cost, expected_gain
    ):
        first_day = date(2025, 1, 1)
        buy_day = date(2025, 1, 2)
        partial_day = date(2025, 1, 3)
        observed_day = date(2025, 1, 4)
        product_type = ProductType.FUND
        use_case, port = _build(
            [
                self._snapshot(
                    first_day, [self._asset("FUND", "10", "1000", "1000", product_type)]
                ),
                self._snapshot(
                    partial_day,
                    [
                        self._asset(
                            "FUND",
                            "15",
                            "1500",
                            str(Dezimal(1500) + Dezimal(fees) / 2),
                            product_type,
                        )
                    ],
                ),
                self._snapshot(
                    observed_day,
                    [self._asset("FUND", "20", "2400", expected_cost, product_type)],
                ),
            ],
            [
                self._flow(
                    buy_day,
                    TxType.BUY,
                    "1000",
                    "10",
                    asset_key="FUND",
                    product_type=product_type,
                    fees=fees,
                )
            ],
        )
        port.get_split_ratios.return_value = []

        result = await use_case.execute(
            self._query(first_day, observed_day, product_type)
        )

        assert result.points[-1].metrics.net_contributions == Dezimal(expected_cost)
        assert result.points[-1].metrics.gain == Dezimal(expected_gain)

    @pytest.mark.asyncio
    async def test_partially_observed_sell_is_not_repriced_as_a_residual(self):
        first_day = date(2025, 1, 1)
        sell_day = date(2025, 1, 2)
        partial_day = date(2025, 1, 3)
        observed_day = date(2025, 1, 4)
        product_type = ProductType.FUND
        use_case, port = _build(
            [
                self._snapshot(
                    first_day, [self._asset("FUND", "20", "2000", "2000", product_type)]
                ),
                self._snapshot(
                    partial_day,
                    [self._asset("FUND", "15", "1500", "1500", product_type)],
                ),
                self._snapshot(
                    observed_day,
                    [self._asset("FUND", "10", "1200", "1000", product_type)],
                ),
            ],
            [
                self._flow(
                    sell_day,
                    TxType.SELL,
                    "1000",
                    "10",
                    asset_key="FUND",
                    product_type=product_type,
                )
            ],
        )
        port.get_split_ratios.return_value = []

        result = await use_case.execute(
            self._query(first_day, observed_day, product_type)
        )

        assert result.points[-1].metrics.net_contributions == Dezimal(1000)
        assert result.points[-1].metrics.gain == Dezimal(200)

    @pytest.mark.asyncio
    async def test_partial_buy_without_cost_evidence_remains_estimated(self):
        first_day = date(2025, 1, 1)
        buy_day = date(2025, 1, 2)
        partial_day = date(2025, 1, 3)
        product_type = ProductType.FUND
        use_case, port = _build(
            [
                self._snapshot(
                    first_day, [self._asset("FUND", "10", "1000", "1000", product_type)]
                ),
                self._snapshot(
                    partial_day, [self._asset("FUND", "15", "1500", None, product_type)]
                ),
            ],
            [
                self._flow(
                    buy_day,
                    TxType.BUY,
                    "1200",
                    "10",
                    asset_key="FUND",
                    product_type=product_type,
                )
            ],
        )
        port.get_split_ratios.return_value = []

        result = await use_case.execute(
            self._query(first_day, partial_day, product_type)
        )

        assert result.points[-1].metrics.net_contributions == Dezimal(1500)
        assert result.quality == GainsQuality.ESTIMATED
        assert GainsWarning.INFERRED_FLOWS in result.warnings

    @pytest.mark.asyncio
    async def test_partly_sold_split_position_keeps_later_price_history(self):
        buy_day = date(2024, 1, 1)
        split_day = date(2024, 2, 1)
        sell_day = date(2024, 3, 1)
        last_day = date(2025, 1, 2)
        provider, storage = self._history(
            buy_day,
            last_day,
            [
                InstrumentPricePoint(date=buy_day, price=Dezimal(50), currency="EUR"),
                InstrumentPricePoint(date=sell_day, price=Dezimal(50), currency="EUR"),
                InstrumentPricePoint(date=last_day, price=Dezimal(60), currency="EUR"),
            ],
        )
        use_case, port = _build(
            [],
            [
                self._flow(buy_day, TxType.BUY, "1000", "10"),
                self._flow(split_day, TxType.SPLIT, "0", ratio="2"),
                self._flow(sell_day, TxType.SELL, "600", "12"),
            ],
            history_provider=provider,
            history_storage=storage,
        )
        port.get_split_ratios.return_value = []

        result = await use_case.execute(self._query(buy_day, last_day))

        metrics = result.points[-1].metrics
        assert metrics.value == Dezimal(480)
        assert metrics.cost_basis == Dezimal(400)
        assert metrics.gain == Dezimal(80)

    @pytest.mark.asyncio
    async def test_provider_split_keeps_partly_sold_bounded_position(self):
        buy_day = date(2024, 1, 1)
        split_day = date(2024, 2, 1)
        sell_day = date(2024, 3, 1)
        first_day = date(2025, 1, 1)
        last_day = date(2025, 1, 2)
        provider, storage = self._history(
            buy_day,
            last_day,
            [
                InstrumentPricePoint(date=buy_day, price=Dezimal(50), currency="EUR"),
                InstrumentPricePoint(date=last_day, price=Dezimal(60), currency="EUR"),
            ],
        )
        provider.get_splits.return_value = [
            InstrumentSplit(date=split_day, ratio=Dezimal(2))
        ]
        use_case, port = _build(
            [],
            [
                self._flow(buy_day, TxType.BUY, "1000", "10"),
                self._flow(sell_day, TxType.SELL, "600", "12"),
            ],
            history_provider=provider,
            history_storage=storage,
        )
        port.get_split_ratios.return_value = []

        result = await use_case.execute(self._query(first_day, last_day))

        assert result.points
        assert result.points[-1].metrics.value == Dezimal(480)
        assert result.points[-1].metrics.cost_basis == Dezimal(400)

    @pytest.mark.asyncio
    async def test_stale_snapshot_overlay_uses_split_adjusted_quantity(self):
        snapshot_day = date(2025, 1, 1)
        buy_day = date(2025, 1, 2)
        split_day = date(2025, 1, 3)
        first_day = date(2025, 1, 4)
        last_day = date(2025, 1, 5)
        provider, storage = self._history(
            buy_day,
            last_day,
            [
                InstrumentPricePoint(date=buy_day, price=Dezimal(50), currency="EUR"),
                InstrumentPricePoint(date=last_day, price=Dezimal(50), currency="EUR"),
            ],
        )
        use_case, port = _build(
            [self._snapshot(snapshot_day, [self._asset("TEST", "10", "1000", "1000")])],
            [
                self._flow(buy_day, TxType.BUY, "100", "1"),
                self._flow(split_day, TxType.SPLIT, "0", ratio="2"),
            ],
            history_provider=provider,
            history_storage=storage,
        )
        port.get_split_ratios.return_value = []

        result = await use_case.execute(self._query(first_day, last_day))

        assert result.points[-1].metrics.value == Dezimal(1100)
        assert result.points[-1].metrics.cost_basis == Dezimal(1100)

    @pytest.mark.asyncio
    async def test_snapshot_only_position_loads_provider_split(self):
        first_day = date(2025, 1, 1)
        split_day = date(2025, 1, 2)
        provider, storage = self._history(first_day, split_day, [])
        provider.get_splits.return_value = [
            InstrumentSplit(date=split_day, ratio=Dezimal(2))
        ]
        use_case, port = _build(
            [
                self._snapshot(first_day, [self._asset("TEST", "10", "1000", "1000")]),
                self._snapshot(split_day, [self._asset("TEST", "20", "1000", "1000")]),
            ],
            history_provider=provider,
            history_storage=storage,
        )
        port.get_split_ratios.return_value = []

        result = await use_case.execute(self._query(first_day, split_day))

        assert result.points[-1].metrics.net_contributions == Dezimal(1000)
        assert result.points[-1].metrics.gain == Dezimal(0)
        provider.get_splits.assert_awaited()

    @pytest.mark.asyncio
    async def test_snapshot_only_position_uses_cached_split_offline(self):
        first_day = date(2025, 1, 1)
        split_day = date(2025, 1, 2)
        _, storage = self._history(first_day, split_day, [])
        storage.get_splits.return_value = [
            InstrumentSplit(date=split_day, ratio=Dezimal(2))
        ]
        use_case, port = _build(
            [
                self._snapshot(first_day, [self._asset("TEST", "10", "1000", "1000")]),
                self._snapshot(split_day, [self._asset("TEST", "20", "1000", "1000")]),
            ],
            history_storage=storage,
        )
        port.get_split_ratios.return_value = []

        result = await use_case.execute(self._query(first_day, split_day))

        assert result.points[-1].metrics.net_contributions == Dezimal(1000)
        assert result.points[-1].metrics.gain == Dezimal(0)

    @pytest.mark.asyncio
    async def test_snapshot_split_is_loaded_with_negative_price_cache(self):
        first_day = date(2025, 1, 1)
        split_day = date(2025, 1, 2)
        provider, storage = self._history(first_day, split_day, [])
        storage.is_no_result.return_value = True
        storage.get_known.return_value = {}
        provider.get_splits.return_value = [
            InstrumentSplit(date=split_day, ratio=Dezimal(2))
        ]
        use_case, port = _build(
            [
                self._snapshot(first_day, [self._asset("TEST", "10", "1000", "1000")]),
                self._snapshot(split_day, [self._asset("TEST", "20", "1000", "1000")]),
            ],
            history_provider=provider,
            history_storage=storage,
        )
        port.get_split_ratios.return_value = []

        result = await use_case.execute(self._query(first_day, split_day))

        assert result.points[-1].metrics.net_contributions == Dezimal(1000)
        assert result.points[-1].metrics.gain == Dezimal(0)
        provider.get_splits.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_snapshot_split_is_discovered_after_an_ordinary_buy(self):
        first_day = date(2025, 1, 1)
        buy_day = date(2025, 1, 2)
        split_day = date(2025, 1, 3)
        provider, storage = self._history(first_day, split_day, [])
        provider.get_splits.return_value = [
            InstrumentSplit(date=split_day, ratio=Dezimal(2))
        ]
        use_case, port = _build(
            [
                self._snapshot(first_day, [self._asset("TEST", "10", "1000", "1000")]),
                self._snapshot(buy_day, [self._asset("TEST", "11", "1100", "1100")]),
                self._snapshot(split_day, [self._asset("TEST", "22", "1100", "1100")]),
            ],
            [self._flow(buy_day, TxType.BUY, "100", "1")],
            history_provider=provider,
            history_storage=storage,
        )
        port.get_split_ratios.return_value = []

        result = await use_case.execute(self._query(first_day, split_day))

        assert result.points[-1].metrics.net_contributions == Dezimal(1100)
        assert result.points[-1].metrics.gain == Dezimal(0)
        provider.get_splits.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_wider_split_range_fetches_uncached_history(self):
        split_day = date(2024, 6, 1)
        recent_start = date(2025, 1, 1)
        earlier_start = date(2024, 1, 1)
        seed_day = date(2024, 12, 31)
        later_buy = date(2025, 2, 1)
        last_day = date(2025, 3, 1)
        provider, storage = self._history(
            earlier_start,
            last_day,
            [
                InstrumentPricePoint(
                    date=earlier_start, price=Dezimal(50), currency="EUR"
                ),
                InstrumentPricePoint(date=later_buy, price=Dezimal(50), currency="EUR"),
            ],
        )
        stored_splits = []
        checked_range = None

        async def is_checked(asset_key, start, end):
            return (
                checked_range is not None
                and checked_range[0] <= start
                and checked_range[1] >= end
            )

        async def mark_checked(asset_key, start, end):
            nonlocal checked_range
            checked_range = (start, end)

        async def save_splits(asset_key, splits):
            stored_splits[:] = splits

        async def get_splits(asset_key):
            return list(stored_splits)

        storage.is_splits_checked.side_effect = is_checked
        storage.mark_splits_checked.side_effect = mark_checked
        storage.save_splits.side_effect = save_splits
        storage.get_splits.side_effect = get_splits
        provider.get_splits.side_effect = lambda request, start, end, symbol, source: (
            [InstrumentSplit(date=split_day, ratio=Dezimal(2))]
            if start <= split_day
            else []
        )
        use_case, port = _build(
            [self._snapshot(seed_day, [self._asset("TEST", "20", "1000", "1000")])],
            [
                self._flow(earlier_start, TxType.BUY, "1000", "10"),
                self._flow(later_buy, TxType.BUY, "50", "1"),
            ],
            history_provider=provider,
            history_storage=storage,
        )
        port.get_split_ratios.return_value = []
        entity_id = uuid4()
        recent_query = self._query(recent_start, last_day)
        widened_query = self._query(earlier_start, last_day)
        recent_query.entities = [entity_id]
        widened_query.entities = [entity_id]

        await use_case.execute(recent_query)
        widened = await use_case.execute(widened_query)

        by_day = {point.date: point.metrics for point in widened.points}
        assert by_day[earlier_start].value == Dezimal(1000)
        provider.get_splits.assert_awaited()

    @pytest.mark.asyncio
    async def test_unchanged_snapshot_does_not_require_split_lookup(self):
        first_day = date(2025, 1, 1)
        last_day = date(2025, 1, 2)
        provider, storage = self._history(first_day, last_day, [])
        use_case, port = _build(
            [
                self._snapshot(first_day, [self._asset("TEST", "10", "1000", "1000")]),
                self._snapshot(last_day, [self._asset("TEST", "10", "1000", "1000")]),
            ],
            history_provider=provider,
            history_storage=storage,
        )
        port.get_split_ratios.return_value = []

        result = await use_case.execute(self._query(first_day, last_day))

        assert result.points[-1].metrics.gain == Dezimal(0)
        provider.get_splits.assert_not_awaited()

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        ("response", "expected_cache_writes"), [(None, 0), ([], 1)]
    )
    async def test_split_provider_failure_is_not_cached_as_empty(
        self, response, expected_cache_writes
    ):
        first_day = date(2025, 1, 1)
        last_day = date(2025, 12, 31)
        provider, storage = self._history(first_day, last_day, [])
        provider.get_splits.return_value = response
        use_case, _ = _build([], history_provider=provider, history_storage=storage)
        request = InstrumentDataRequest(type=InstrumentType.STOCK, ticker="TEST")

        splits = await use_case._load_splits(
            {"TEST": request}, {"TEST": (first_day, last_day)}
        )

        assert splits == {}
        assert storage.mark_splits_checked.await_count == expected_cache_writes

    @pytest.mark.asyncio
    async def test_stock_history_does_not_revalue_crypto_with_same_key(self):
        buy_day = date(2025, 1, 1)
        split_day = date(2025, 2, 1)
        last_day = date(2025, 3, 1)
        provider, storage = self._history(
            buy_day,
            last_day,
            [
                InstrumentPricePoint(date=buy_day, price=Dezimal(50), currency="EUR"),
                InstrumentPricePoint(date=last_day, price=Dezimal(60), currency="EUR"),
            ],
        )
        use_case, port = _build(
            [],
            [
                self._flow(buy_day, TxType.BUY, "500", "5"),
                self._flow(
                    buy_day, TxType.BUY, "500", "5", product_type=ProductType.CRYPTO
                ),
                self._flow(split_day, TxType.SPLIT, "0", ratio="2"),
            ],
            history_provider=provider,
            history_storage=storage,
        )
        port.get_split_ratios.return_value = []
        query = GainsTimelineQuery(
            assets=[
                GainsAssetFilter(product_type=ProductType.STOCK_ETF),
                GainsAssetFilter(product_type=ProductType.CRYPTO),
            ],
            entities=[uuid4()],
            from_date=buy_day,
            to_date=last_day,
        )

        result = await use_case.execute(query)

        point = result.points[-1]
        assert point.breakdown["STOCK_ETF"].value == Dezimal(600)
        assert point.breakdown["CRYPTO"].value == Dezimal(500)
        assert point.metrics.value == Dezimal(1100)

    @pytest.mark.asyncio
    async def test_stock_and_fund_history_are_isolated_for_same_key(self):
        buy_day = date(2025, 1, 1)
        split_day = date(2025, 2, 1)
        last_day = date(2025, 3, 1)
        provider, storage = self._history(buy_day, last_day, [])
        storage.get_covered_range.return_value = None

        def history(request, start, end, symbol, source):
            prices = (
                ("100", "120")
                if request.type == InstrumentType.MUTUAL_FUND
                else ("50", "60")
            )
            return (
                [
                    InstrumentPricePoint(
                        date=buy_day, price=Dezimal(prices[0]), currency="EUR"
                    ),
                    InstrumentPricePoint(
                        date=last_day, price=Dezimal(prices[1]), currency="EUR"
                    ),
                ],
                "TEST",
                "test",
            )

        provider.get_history.side_effect = history
        use_case, port = _build(
            [],
            [
                self._flow(buy_day, TxType.BUY, "500", "5"),
                self._flow(
                    buy_day, TxType.BUY, "200", "2", product_type=ProductType.FUND
                ),
                self._flow(split_day, TxType.SPLIT, "0", ratio="2"),
            ],
            history_provider=provider,
            history_storage=storage,
        )
        port.get_split_ratios.return_value = []
        query = GainsTimelineQuery(
            assets=[
                GainsAssetFilter(product_type=ProductType.STOCK_ETF),
                GainsAssetFilter(product_type=ProductType.FUND),
            ],
            entities=[uuid4()],
            from_date=buy_day,
            to_date=last_day,
        )

        result = await use_case.execute(query)

        point = result.points[-1]
        assert point.breakdown["STOCK_ETF"].value == Dezimal(600)
        assert point.breakdown["FUND"].value == Dezimal(240)
        assert point.metrics.value == Dezimal(840)

    @pytest.mark.asyncio
    async def test_separate_stock_and_fund_queries_do_not_share_price_cache(self):
        buy_day = date(2025, 1, 1)
        split_day = date(2025, 2, 1)
        last_day = date(2025, 3, 1)
        provider, storage = self._history(buy_day, last_day, [])
        cached = {}

        async def get_history(key, start, end):
            return [
                point for point in cached.get(key, []) if start <= point.date <= end
            ]

        async def get_covered_range(key):
            points = cached.get(key, [])
            if not points:
                return None
            return min(point.date for point in points), max(
                point.date for point in points
            )

        async def upsert(key, points, source):
            cached[key] = list(points)

        def history(request, start, end, symbol, source):
            prices = (
                ("100", "120")
                if request.type == InstrumentType.MUTUAL_FUND
                else ("50", "60")
            )
            return (
                [
                    InstrumentPricePoint(
                        date=buy_day, price=Dezimal(prices[0]), currency="EUR"
                    ),
                    InstrumentPricePoint(
                        date=last_day, price=Dezimal(prices[1]), currency="EUR"
                    ),
                ],
                "TEST",
                "test",
            )

        storage.get_history.side_effect = get_history
        storage.get_covered_range.side_effect = get_covered_range
        storage.upsert.side_effect = upsert
        provider.get_history.side_effect = history
        use_case, port = _build(
            [],
            [
                self._flow(buy_day, TxType.BUY, "500", "5"),
                self._flow(
                    buy_day, TxType.BUY, "200", "2", product_type=ProductType.FUND
                ),
                self._flow(split_day, TxType.SPLIT, "0", ratio="2"),
            ],
            history_provider=provider,
            history_storage=storage,
        )
        port.get_split_ratios.return_value = []
        fund_query = self._query(buy_day, last_day, ProductType.FUND)
        stock_query = self._query(buy_day, last_day, ProductType.STOCK_ETF)
        stock_query.entities = fund_query.entities

        fund = await use_case.execute(fund_query)
        stock = await use_case.execute(stock_query)

        assert fund.points[-1].metrics.value == Dezimal(240)
        assert stock.points[-1].metrics.value == Dezimal(600)

    @pytest.mark.asyncio
    async def test_pending_sell_crossing_split_is_counted_once(self):
        first_day = date(2025, 1, 1)
        sell_day = date(2025, 1, 2)
        split_day = date(2025, 1, 3)
        observed_day = date(2025, 1, 4)
        last_day = date(2025, 1, 12)
        use_case, port = _build(
            [
                self._snapshot(first_day, [self._asset("TEST", "30", "3000", "3000")]),
                self._snapshot(split_day, [self._asset("TEST", "60", "3000", "3000")]),
                self._snapshot(
                    observed_day, [self._asset("TEST", "36", "1800", "1800")]
                ),
                self._snapshot(last_day, [self._asset("TEST", "35", "2100", "1750")]),
            ],
            [
                self._flow(sell_day, TxType.SELL, "1200", "12"),
                self._flow(split_day, TxType.SPLIT, "0", ratio="2"),
            ],
        )
        port.get_split_ratios.return_value = []

        result = await use_case.execute(self._query(first_day, last_day))

        metrics = result.points[-1].metrics
        assert metrics.value == Dezimal(2100)
        assert metrics.net_contributions == Dezimal(1740)
        assert metrics.gain == Dezimal(360)

    @pytest.mark.asyncio
    async def test_ambiguous_pending_buys_are_not_reported_complete(self):
        first_day = date(2025, 1, 1)
        buy_day = date(2025, 1, 2)
        observed_day = date(2025, 1, 3)
        use_case, port = _build(
            [
                self._snapshot(first_day, [self._asset("TEST", "10", "1000", "1000")]),
                self._snapshot(observed_day, [self._asset("TEST", "11", "1100", None)]),
            ],
            [
                self._flow(buy_day, TxType.BUY, "90", "1"),
                self._flow(buy_day, TxType.BUY, "110", "1"),
            ],
        )
        port.get_split_ratios.return_value = []

        result = await use_case.execute(self._query(first_day, observed_day))

        assert result.quality in {GainsQuality.ESTIMATED, GainsQuality.DEGRADED}
        assert result.warnings


class TestGetGainsTimelineHistoricExchangeRates:
    @staticmethod
    def _usd_history(overrides):
        days = []
        day = date(2025, 1, 2)
        while day < date.today():
            if day.weekday() < 5:
                days.append(day)
            day += timedelta(days=1)
        return HistoricExchangeRates(
            series={
                "USD": HistoricExchangeRateSeries(
                    days=tuple(days),
                    units_per_eur=tuple(
                        Dezimal(overrides.get(day, "1.25")) for day in days
                    ),
                )
            }
        )

    @staticmethod
    def _usd_snapshot(day, quantity, market_value, cost_basis):
        return AssetSnapshot(
            holder="wallet",
            moment=datetime(day.year, day.month, day.day, 12),
            valuations=[
                AssetValuation(
                    product_type=ProductType.CRYPTO,
                    asset_key="BTC",
                    currency="USD",
                    quantity=Dezimal(quantity),
                    market_value=Dezimal(market_value),
                    cost_basis=Dezimal(cost_basis),
                )
            ],
        )

    def _use_case(self, fx_history):
        port = AsyncMock(spec=GainsTimelinePort)
        port.get_data_version.return_value = "1"
        port.get_asset_snapshots.return_value = [
            self._usd_snapshot(date(2025, 1, 2), "1", "125", "125"),
            self._usd_snapshot(date(2025, 1, 6), "2", "250", "225"),
        ]
        port.get_flows.return_value = [
            GainsFlow(
                holder="wallet",
                product_type=ProductType.CRYPTO,
                asset_key="BTC",
                moment=datetime(2025, 1, 3, 12),
                amount=Dezimal(100),
                currency="USD",
                quantity=Dezimal(1),
                transaction_type=TxType.BUY,
            )
        ]
        port.get_settlements.return_value = []
        exchange = AsyncMock()
        exchange.get.return_value = {"EUR": {"USD": Dezimal("1.25")}}
        entity = AsyncMock()
        entity.get_disabled_entities.return_value = []
        metal = AsyncMock()
        metal.get_price_history.return_value = None
        fx = AsyncMock()
        fx.get_historic_rates.return_value = fx_history
        use_case = GetGainsTimelineImpl(
            port, exchange, entity, metal, historic_exchange_rate_provider=fx
        )
        return use_case, fx

    @pytest.mark.asyncio
    async def test_flows_use_their_own_day_and_values_the_valuation_day(self):
        use_case, fx = self._use_case(self._usd_history({date(2025, 1, 3): "1.00"}))

        timeline = await use_case.execute(_query())

        fx.get_historic_rates.assert_awaited_once_with({"USD", "EUR"})
        points = {point.date: point.metrics for point in timeline.points}
        assert points[date(2025, 1, 2)].value == Dezimal(100)
        # two units at the 100 USD paid that day, at 1.00
        assert points[date(2025, 1, 3)].value == Dezimal(200)
        # 125 USD opening basis at 1.25 plus the 100 USD buy on a 1.00 day
        assert points[date(2025, 1, 6)].net_contributions == Dezimal(200)
        assert points[date(2025, 1, 6)].value == Dezimal(200)
        assert GainsWarning.FX_AT_CURRENT_RATES not in timeline.warnings
        last_rate_day = date.today() - timedelta(days=1)
        while last_rate_day.weekday() >= 5:
            last_rate_day -= timedelta(days=1)
        assert max(points) == last_rate_day

    @pytest.mark.asyncio
    async def test_unavailable_history_falls_back_and_warns(self):
        use_case, _ = self._use_case(None)

        timeline = await use_case.execute(_query())

        points = {point.date: point.metrics for point in timeline.points}
        assert points[date(2025, 1, 6)].net_contributions == Dezimal(180)
        assert GainsWarning.FX_AT_CURRENT_RATES in timeline.warnings
        assert max(points) == date(2025, 1, 6)

    @pytest.mark.asyncio
    async def test_provider_errors_do_not_break_the_timeline(self):
        use_case, fx = self._use_case(None)
        fx.get_historic_rates.side_effect = RuntimeError("boom")

        timeline = await use_case.execute(_query())

        assert timeline.points
        assert GainsWarning.FX_AT_CURRENT_RATES in timeline.warnings

    @pytest.mark.asyncio
    async def test_replay_handover_restates_flows_at_the_snapshot_rate(self):
        fx = AsyncMock()
        fx.get_historic_rates.return_value = self._usd_history(
            {date(2025, 1, 2): "1.00", date(2025, 1, 3): "1.00"}
        )

        def fund_snapshot(day, quantity, market_value, cost_basis):
            return AssetSnapshot(
                holder="wallet",
                moment=datetime(day.year, day.month, day.day, 12),
                valuations=[
                    AssetValuation(
                        product_type=ProductType.FUND,
                        asset_key="ACC",
                        currency="USD",
                        quantity=Dezimal(quantity),
                        market_value=Dezimal(market_value),
                        cost_basis=Dezimal(cost_basis),
                    )
                ],
            )

        use_case, port = _build(
            [
                fund_snapshot(date(2025, 1, 2), "10", "1000", "900"),
                fund_snapshot(date(2025, 1, 7), "11", "1100", "1000"),
            ],
            flows=[
                GainsFlow(
                    holder="wallet",
                    product_type=ProductType.FUND,
                    asset_key="ACC",
                    moment=datetime(2025, 1, 3, 12),
                    amount=Dezimal(100),
                    currency="USD",
                    quantity=Dezimal(1),
                    transaction_type=TxType.BUY,
                )
            ],
            rates={"EUR": {"USD": Dezimal("1.25")}},
            fx_provider=fx,
        )

        timeline = await use_case.execute(
            GainsTimelineQuery(
                assets=[GainsAssetFilter(product_type=ProductType.FUND)],
                entities=[uuid4()],
                from_date=date(2025, 1, 3),
            )
        )

        points = {point.date: point.metrics for point in timeline.points}
        # 100 USD bought on a 1.00 day stays 100 EUR once the rate moves to 1.25
        assert points[date(2025, 1, 3)].net_contributions == Dezimal(100)
        assert points[date(2025, 1, 7)].net_contributions == Dezimal(100)
        assert GainsWarning.INFERRED_FLOWS not in timeline.warnings

    @pytest.mark.asyncio
    async def test_cached_fallback_is_recomputed_once_history_is_available(self):
        use_case, fx = self._use_case(None)
        query = _query()

        offline = await use_case.execute(query)
        fx.get_historic_rates.return_value = self._usd_history(
            {date(2025, 1, 3): "1.00"}
        )
        online = await use_case.execute(query)

        assert GainsWarning.FX_AT_CURRENT_RATES in offline.warnings
        assert GainsWarning.FX_AT_CURRENT_RATES not in online.warnings
        points = {point.date: point.metrics for point in online.points}
        assert points[date(2025, 1, 6)].net_contributions == Dezimal(200)

    @pytest.mark.asyncio
    async def test_unchanged_history_keeps_serving_the_cache(self):
        use_case, fx = self._use_case(self._usd_history({date(2025, 1, 3): "1.00"}))
        query = _query()

        await use_case.execute(query)
        await use_case.execute(query)

        assert fx.get_historic_rates.await_count == 2
        use_case._port.get_asset_snapshots.assert_awaited_once()


def _holder_snapshot(holder, day, market_value, product_type=ProductType.CRYPTO):
    return AssetSnapshot(
        holder=holder,
        moment=datetime(day.year, day.month, day.day, 12),
        valuations=[
            AssetValuation(
                product_type=product_type,
                asset_key="BTC" if product_type == ProductType.CRYPTO else "FUND1",
                currency="EUR",
                quantity=Dezimal(1),
                market_value=Dezimal(market_value),
            )
        ],
    )


class TestObservedUntil:
    @staticmethod
    def _days():
        today = date.today()
        return (
            today - timedelta(days=40),
            today - timedelta(days=20),
            today - timedelta(days=5),
        )

    @pytest.mark.asyncio
    async def test_ends_at_the_last_sync_of_the_bulk_of_the_value(self):
        first, stale, recent = self._days()
        use_case, _ = _build(
            [
                _holder_snapshot("broker", first, "9000"),
                _holder_snapshot("broker", stale, "9500"),
                _holder_snapshot("wallet", first, "500"),
                _holder_snapshot("wallet", recent, "520"),
            ]
        )

        timeline = await use_case.execute(_query())

        assert timeline.observed_until == stale
        assert timeline.points[-1].date == recent

    @pytest.mark.asyncio
    async def test_ignores_a_small_holder_that_stopped_syncing(self):
        first, stale, recent = self._days()
        use_case, _ = _build(
            [
                _holder_snapshot("broker", first, "9500"),
                _holder_snapshot("broker", recent, "9600"),
                _holder_snapshot("wallet", stale, "400"),
            ]
        )

        timeline = await use_case.execute(_query())

        assert timeline.observed_until == recent

    @pytest.mark.asyncio
    async def test_a_large_stale_holder_holds_the_date_back(self):
        first, stale, recent = self._days()
        use_case, _ = _build(
            [
                _holder_snapshot("broker", first, "5000"),
                _holder_snapshot("broker", recent, "5000"),
                _holder_snapshot("wallet", stale, "5000"),
            ]
        )

        timeline = await use_case.execute(_query())

        assert timeline.observed_until == stale

    @pytest.mark.asyncio
    async def test_skips_deleted_holders_and_other_products(self):
        first, stale, recent = self._days()
        deleted = _holder_snapshot("closed", stale, "90000")
        deleted.holder_deleted_at = stale + timedelta(days=1)
        use_case, _ = _build(
            [
                _holder_snapshot("broker", first, "1000"),
                _holder_snapshot("broker", recent, "1000"),
                deleted,
                _holder_snapshot("funds", stale, "90000", ProductType.FUND),
            ]
        )

        timeline = await use_case.execute(_query())

        assert timeline.observed_until == recent

    @pytest.mark.asyncio
    async def test_is_set_in_snapshot_mode_and_kept_from_the_cache(self):
        first, stale, recent = self._days()
        use_case, port = _build(
            [
                _holder_snapshot("broker", first, "9000"),
                _holder_snapshot("broker", stale, "9000"),
                _holder_snapshot("wallet", recent, "100"),
            ]
        )
        query = GainsTimelineQuery(
            assets=[GainsAssetFilter(product_type=ProductType.CRYPTO)],
            entities=[uuid4()],
            calculation_mode=GainsCalculationMode.SNAPSHOTS,
        )

        computed = await use_case.execute(query)
        cached = await use_case.execute(query)

        assert computed.observed_until == stale
        assert cached.observed_until == stale
        assert port.get_asset_snapshots.await_count == 1

    @pytest.mark.asyncio
    async def test_is_none_without_snapshots(self):
        use_case, _ = _build([])

        timeline = await use_case.execute(_query())

        assert timeline.observed_until is None


class TestHoldingRouting:
    @staticmethod
    def _holding(holder, source, asset_key="BTC", entity_id="entity"):
        return AssetSnapshot(
            holder=holder,
            moment=datetime(2025, 3, 1, 12),
            valuations=[
                AssetValuation(
                    product_type=ProductType.CRYPTO,
                    asset_key=asset_key,
                    currency="EUR",
                    quantity=Dezimal(1),
                    market_value=Dezimal(100),
                    cost_basis=Dezimal(100),
                )
            ],
            entity_id=entity_id,
            source=source,
        )

    @staticmethod
    def _leg(source, entity_id="entity", holder="entity|account"):
        return GainsFlow(
            holder=holder,
            product_type=ProductType.CRYPTO,
            asset_key="BTC",
            moment=datetime(2025, 2, 1, 12),
            amount=Dezimal(100),
            currency="EUR",
            quantity=Dezimal(1),
            transaction_type=TxType.BUY,
            entity_id=entity_id,
            source=source,
        )

    async def _routed(self, snapshots, flow):
        use_case, _ = _build(snapshots, [flow])
        await use_case.execute(_query())
        return flow.holder

    @pytest.mark.asyncio
    async def test_hand_entered_leg_prefers_the_hand_entered_holding(self):
        holder = await self._routed(
            [
                self._holding("entity|account", DataSource.REAL),
                self._holding("MANUAL:entity", DataSource.MANUAL),
            ],
            self._leg(DataSource.MANUAL),
        )

        assert holder == "MANUAL:entity"

    @pytest.mark.asyncio
    async def test_reported_leg_stays_with_the_reported_holding(self):
        holder = await self._routed(
            [
                self._holding("entity|account", DataSource.REAL),
                self._holding("MANUAL:entity", DataSource.MANUAL),
            ],
            self._leg(DataSource.REAL),
        )

        assert holder == "entity|account"

    @pytest.mark.asyncio
    async def test_hand_entered_leg_explains_a_reported_holding_of_its_asset(self):
        holder = await self._routed(
            [
                self._holding("entity|account", DataSource.REAL),
                self._holding("MANUAL:entity", DataSource.MANUAL, asset_key="ETH"),
            ],
            self._leg(DataSource.MANUAL),
        )

        assert holder == "entity|account"

    @pytest.mark.asyncio
    async def test_leg_falls_back_to_another_source_holding_its_asset(self):
        holder = await self._routed(
            [
                self._holding("MANUAL:entity", DataSource.MANUAL, asset_key="ETH"),
                self._holding("SHEETS:entity", DataSource.SHEETS),
            ],
            self._leg(DataSource.MANUAL),
        )

        assert holder == "SHEETS:entity"

    @pytest.mark.asyncio
    async def test_reported_leg_explains_a_hand_entered_holding_of_its_asset(self):
        holder = await self._routed(
            [self._holding("MANUAL:entity", DataSource.MANUAL)],
            self._leg(DataSource.REAL),
        )

        assert holder == "MANUAL:entity"

    @pytest.mark.asyncio
    async def test_other_entities_legs_are_left_alone(self):
        holder = await self._routed(
            [self._holding("MANUAL:entity", DataSource.MANUAL)],
            self._leg(DataSource.MANUAL, entity_id="other", holder="other|"),
        )

        assert holder == "other|"

    @pytest.mark.asyncio
    async def test_reported_only_profiles_are_left_alone(self):
        holder = await self._routed(
            [self._holding("entity|other-account", DataSource.REAL)],
            self._leg(DataSource.MANUAL),
        )

        assert holder == "entity|account"


class TestReturnFlows:
    @pytest.mark.asyncio
    async def test_fees_are_contributed_but_not_counted_as_money_in(self):
        first_day = date(2025, 1, 1)
        second_day = date(2025, 1, 2)
        use_case, _ = _build(
            [
                _snapshot(first_day, "1", "100", cost_basis="100"),
                _snapshot(second_day, "1", "95", cost_basis="100"),
            ],
            [_flow(second_day, TxType.FEE, "5")],
        )

        result = await use_case.execute(_query())

        metrics = result.points[-1].metrics
        assert metrics.net_contributions == Dezimal(105)
        assert metrics.net_return_flows == Dezimal(100)
        assert metrics.period_return == Dezimal("-0.05")
        assert result.points[-1].breakdown["CRYPTO"].net_return_flows == Dezimal(100)

    @pytest.mark.asyncio
    async def test_snapshot_mode_does_not_report_return_flows(self):
        use_case, _ = _build([_snapshot(date(2025, 1, 1), "1", "100", "100")])

        result = await use_case.execute(
            GainsTimelineQuery(
                assets=[GainsAssetFilter(product_type=ProductType.CRYPTO)],
                entities=[uuid4()],
                calculation_mode=GainsCalculationMode.SNAPSHOTS,
            )
        )

        assert result.points[0].metrics.net_return_flows is None


class TestLegsConfirmedAfterTheSeries:
    @staticmethod
    def _today_snapshot(quantity, market_value):
        today = date.today()
        return AssetSnapshot(
            holder="wallet",
            moment=datetime(today.year, today.month, today.day, 12),
            valuations=[_valuation(quantity, market_value, "100")],
        )

    async def _timeline(self, later_snapshots):
        today = date.today()
        use_case, _ = _build(
            [
                _snapshot(today - timedelta(days=30), "1", "100", "100"),
                *later_snapshots,
            ],
            [_flow(today - timedelta(days=10), TxType.BUY, "100", quantity="1")],
        )
        return await use_case.execute(_query())

    @pytest.mark.asyncio
    async def test_backdated_trade_confirmed_by_todays_snapshot_is_not_unreconciled(
        self,
    ):
        result = await self._timeline([self._today_snapshot("2", "200")])

        assert result.quality == GainsQuality.COMPLETE
        assert GainsWarning.UNRECONCILED_FLOWS not in result.warnings

    @pytest.mark.asyncio
    async def test_trade_without_a_later_snapshot_is_still_unreconciled(self):
        result = await self._timeline([])

        assert result.quality == GainsQuality.DEGRADED

    @pytest.mark.asyncio
    async def test_later_snapshot_must_move_the_position_the_trade_way(self):
        unchanged = await self._timeline([self._today_snapshot("1", "100")])
        reduced = await self._timeline([self._today_snapshot("0.5", "50")])

        assert unchanged.quality == GainsQuality.DEGRADED
        assert reduced.quality == GainsQuality.DEGRADED


class TestZeroInferredFlows:
    @pytest.mark.asyncio
    async def test_unchanged_fixed_income_snapshot_does_not_flag_inferred_flows(self):
        def deposit_snapshot(day):
            return AssetSnapshot(
                holder="bank",
                moment=datetime(day.year, day.month, day.day, 12),
                valuations=[
                    AssetValuation(
                        product_type=ProductType.DEPOSIT,
                        asset_key="DEPOSIT:2025-01-01:2025-12-31:1000:EUR",
                        currency="EUR",
                        market_value=Dezimal(1000),
                        cost_basis=Dezimal(1000),
                        interest_rate=Dezimal("0.02"),
                        start_date=date(2025, 1, 1),
                        maturity=date(2025, 12, 31),
                    )
                ],
            )

        use_case, _ = _build(
            [deposit_snapshot(date(2025, 2, 1)), deposit_snapshot(date(2025, 2, 2))]
        )

        result = await use_case.execute(
            GainsTimelineQuery(
                assets=[GainsAssetFilter(product_type=ProductType.DEPOSIT)],
                entities=[uuid4()],
            )
        )

        assert result.quality == GainsQuality.COMPLETE
        assert result.warnings == []
