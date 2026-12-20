from uuid import uuid4

import pytest
from datetime import datetime, timedelta
from unittest.mock import AsyncMock, MagicMock

from dateutil.tz import tzlocal

from application.ports.config_port import ConfigPort
from application.ports.tracked_updates_port import TrackedUpdatesPort
from application.use_cases.update_tracked_quotes import UpdateTrackedQuotesImpl
from domain.commodity import CommodityType, WeightUnit, WEIGHT_CONVERSIONS
from domain.crypto import CryptoCurrencyType
from domain.dezimal import Dezimal
from domain.entity import Entity, EntityOrigin, EntityType, Feature
from domain.global_position import (
    Commodities,
    Commodity,
    CryptoCurrencies,
    CryptoCurrencyPosition,
    CryptoCurrencyWallet,
    DataSource,
    EquityType,
    FundDetail,
    FundInvestments,
    FundType,
    GlobalPosition,
    ManualEntryData,
    ManualPositionData,
    ProductType,
    StockDetail,
    StockInvestments,
)
from domain.instrument import InstrumentDataRequest, InstrumentInfo, InstrumentType
from domain.native_entities import COMMODITIES
from domain.settings import (
    DataConfig,
    PartialSettings,
    SettingsSection,
    TrackedQuotesConfig,
    TrackedQuotesInterval,
)
from domain.virtual_data import VirtualDataImport, VirtualDataSource


class _NoopTransaction:
    async def __aenter__(self):
        return None

    async def __aexit__(self, *args):
        return False


def _make_transaction_handler():
    handler = MagicMock()
    handler.start = MagicMock(return_value=_NoopTransaction())
    return handler


def _make_entity() -> Entity:
    return Entity(
        id=uuid4(),
        name="Manual",
        natural_id=None,
        type=EntityType.FINANCIAL_INSTITUTION,
        origin=EntityOrigin.MANUAL,
        icon_url=None,
    )


def _config_port(interval: TrackedQuotesInterval = TrackedQuotesInterval.EIGHT_HOURS):
    config_port = AsyncMock(spec=ConfigPort)
    config_port.load_sections.return_value = PartialSettings(
        data=DataConfig(trackedQuotes=TrackedQuotesConfig(interval=interval))
    )
    return config_port


def _build_use_case(
    position_port=None,
    manual_position_data_port=None,
    instrument_info_provider=None,
    exchange_rate_provider=None,
    exchange_rate_storage=None,
    virtual_import_registry=None,
    snapshot_writer=None,
    throttle_port=None,
    config_port=None,
    transaction_handler_port=None,
    error_reporter=None,
):
    if position_port is None:
        position_port = MagicMock()
        position_port.get_by_id = AsyncMock(return_value=None)
        position_port.get_manual_crypto_position_ids = AsyncMock(return_value=set())
    if not isinstance(position_port.get_last_grouped_by_entity, AsyncMock):
        position_port.get_last_grouped_by_entity = AsyncMock(return_value={})
    if manual_position_data_port is None:
        manual_position_data_port = MagicMock()
        manual_position_data_port.get_trackable = AsyncMock(return_value=[])
    if instrument_info_provider is None:
        instrument_info_provider = MagicMock()
        instrument_info_provider.get_info = AsyncMock(return_value=None)
    if exchange_rate_provider is None:
        exchange_rate_provider = MagicMock()
        exchange_rate_provider.get_matrix = AsyncMock(return_value={})
    if exchange_rate_storage is None:
        exchange_rate_storage = MagicMock()
        exchange_rate_storage.get = AsyncMock(return_value={})
    if virtual_import_registry is None:
        virtual_import_registry = MagicMock()
        virtual_import_registry.get_last_import_records = AsyncMock(return_value=[])
    if snapshot_writer is None:
        snapshot_writer = MagicMock()
        snapshot_writer.write = AsyncMock()
    if throttle_port is None:
        throttle_port = AsyncMock(spec=TrackedUpdatesPort)
        throttle_port.get_last_executed.return_value = None
    if config_port is None:
        config_port = _config_port()
    if transaction_handler_port is None:
        transaction_handler_port = _make_transaction_handler()

    return UpdateTrackedQuotesImpl(
        position_port=position_port,
        manual_position_data_port=manual_position_data_port,
        instrument_info_provider=instrument_info_provider,
        exchange_rate_provider=exchange_rate_provider,
        exchange_rate_storage=exchange_rate_storage,
        virtual_import_registry=virtual_import_registry,
        snapshot_writer=snapshot_writer,
        throttle_port=throttle_port,
        config_port=config_port,
        transaction_handler_port=transaction_handler_port,
        error_reporter=error_reporter,
    )


def _make_trackable_entry(
    entry_id=None,
    global_position_id=None,
    product_type: ProductType = ProductType.STOCK_ETF,
    tracker_key: str = "AAPL",
) -> ManualPositionData:
    return ManualPositionData(
        entry_id=entry_id or uuid4(),
        global_position_id=global_position_id or uuid4(),
        product_type=product_type,
        data=ManualEntryData(tracker_key=tracker_key),
    )


def _make_stock_detail(
    entry_id=None,
    shares=Dezimal(10),
    currency="EUR",
    equity_type=EquityType.STOCK,
    market_value=Dezimal(0),
) -> StockDetail:
    return StockDetail(
        id=entry_id or uuid4(),
        name="Test Stock",
        ticker="TST",
        isin="US0000000000",
        shares=shares,
        market_value=market_value,
        currency=currency,
        type=equity_type,
        initial_investment=Dezimal(100),
    )


def _make_fund_detail(
    entry_id=None,
    shares=Dezimal(10),
    currency="EUR",
    fund_type=FundType.MUTUAL_FUND,
    market_value=Dezimal(0),
) -> FundDetail:
    return FundDetail(
        id=entry_id or uuid4(),
        name="Test Fund",
        isin="LU0000000000",
        market=None,
        shares=shares,
        market_value=market_value,
        currency=currency,
        type=fund_type,
        initial_investment=Dezimal(100),
    )


def _make_position(
    global_position_id,
    stocks=None,
    funds=None,
    crypto_wallets=None,
) -> GlobalPosition:
    products = {}
    if stocks is not None:
        products[ProductType.STOCK_ETF] = StockInvestments(entries=stocks)
    if funds is not None:
        products[ProductType.FUND] = FundInvestments(entries=funds)
    if crypto_wallets is not None:
        products[ProductType.CRYPTO] = CryptoCurrencies(entries=crypto_wallets)
    return GlobalPosition(
        id=global_position_id,
        entity=_make_entity(),
        products=products,
    )


def _make_crypto_asset(
    symbol="BTC",
    amount=Dezimal(2),
    currency="EUR",
    market_value=Dezimal(0),
    source=DataSource.MANUAL,
    crypto_type=CryptoCurrencyType.NATIVE,
    contract_address=None,
) -> CryptoCurrencyPosition:
    return CryptoCurrencyPosition(
        id=uuid4(),
        symbol=symbol,
        amount=amount,
        type=crypto_type,
        currency=currency,
        market_value=market_value,
        source=source,
        contract_address=contract_address,
    )


def _make_crypto_wallet(assets, wallet_id=None) -> CryptoCurrencyWallet:
    return CryptoCurrencyWallet(id=wallet_id, assets=assets)


def _make_virtual_import(
    global_position_id,
    feature=Feature.POSITION,
    source=VirtualDataSource.MANUAL,
) -> VirtualDataImport:
    return VirtualDataImport(
        import_id=uuid4(),
        global_position_id=global_position_id,
        source=source,
        date=datetime.now(tzlocal()),
        feature=feature,
        entity_id=uuid4(),
    )


def _make_crypto_registry_and_port(position, crypto_ids):
    virtual_import_registry = MagicMock()
    virtual_import_registry.get_last_import_records = AsyncMock(
        return_value=[_make_virtual_import(gpid) for gpid in crypto_ids]
    )
    position_port = MagicMock()
    position_port.get_by_id = AsyncMock(return_value=position)
    position_port.get_manual_crypto_position_ids = AsyncMock(
        return_value=set(crypto_ids)
    )
    return position_port, virtual_import_registry


def _make_instrument_info(
    price=Dezimal(50),
    currency="EUR",
    instrument_type=InstrumentType.STOCK,
) -> InstrumentInfo:
    return InstrumentInfo(
        name="Test Instrument",
        currency=currency,
        type=instrument_type,
        price=price,
    )


class TestNoTrackableEntries:
    @pytest.mark.asyncio
    async def test_does_nothing_when_no_trackable_entries(self):
        position_port = MagicMock()
        position_port.get_by_id = AsyncMock()

        exchange_rate_provider = MagicMock()
        exchange_rate_provider.get_matrix = AsyncMock(return_value={})

        manual_position_data_port = MagicMock()
        manual_position_data_port.get_trackable = AsyncMock(return_value=[])

        snapshot_writer = MagicMock()
        snapshot_writer.write = AsyncMock()

        use_case = _build_use_case(
            position_port=position_port,
            manual_position_data_port=manual_position_data_port,
            exchange_rate_provider=exchange_rate_provider,
            snapshot_writer=snapshot_writer,
        )

        await use_case.execute()

        exchange_rate_provider.get_matrix.assert_not_called()
        position_port.get_by_id.assert_not_called()
        snapshot_writer.write.assert_not_called()


class TestStockQuoteUpdate:
    @pytest.mark.asyncio
    async def test_updates_stock_market_value(self):
        global_position_id = uuid4()
        entry = _make_trackable_entry(
            global_position_id=global_position_id,
            product_type=ProductType.STOCK_ETF,
            tracker_key="TST",
        )
        stock_detail = _make_stock_detail(
            entry_id=entry.entry_id,
            shares=Dezimal(10),
            currency="EUR",
            equity_type=EquityType.STOCK,
        )
        position = _make_position(global_position_id, stocks=[stock_detail])
        instrument_info = _make_instrument_info(
            price=Dezimal(50),
            currency="EUR",
            instrument_type=InstrumentType.STOCK,
        )

        position_port = MagicMock()
        position_port.get_by_id = AsyncMock(return_value=position)

        manual_position_data_port = MagicMock()
        manual_position_data_port.get_trackable = AsyncMock(return_value=[entry])

        instrument_info_provider = MagicMock()
        instrument_info_provider.get_info = AsyncMock(return_value=instrument_info)

        snapshot_writer = MagicMock()
        snapshot_writer.write = AsyncMock()

        use_case = _build_use_case(
            position_port=position_port,
            manual_position_data_port=manual_position_data_port,
            instrument_info_provider=instrument_info_provider,
            snapshot_writer=snapshot_writer,
        )

        await use_case.execute()

        assert stock_detail.market_value == Dezimal(500)
        snapshot_writer.write.assert_awaited_once()
        written_entity, written_position = snapshot_writer.write.await_args.args
        assert written_entity is position.entity
        assert written_position is position

    @pytest.mark.asyncio
    async def test_updates_etf_market_value(self):
        global_position_id = uuid4()
        entry = _make_trackable_entry(
            global_position_id=global_position_id,
            product_type=ProductType.STOCK_ETF,
            tracker_key="VWCE",
        )
        stock_detail = _make_stock_detail(
            entry_id=entry.entry_id,
            shares=Dezimal(5),
            currency="EUR",
            equity_type=EquityType.ETF,
        )
        position = _make_position(global_position_id, stocks=[stock_detail])
        instrument_info = _make_instrument_info(
            price=Dezimal(100),
            currency="EUR",
            instrument_type=InstrumentType.ETF,
        )

        position_port = MagicMock()
        position_port.get_by_id = AsyncMock(return_value=position)

        manual_position_data_port = MagicMock()
        manual_position_data_port.get_trackable = AsyncMock(return_value=[entry])

        instrument_info_provider = MagicMock()
        instrument_info_provider.get_info = AsyncMock(return_value=instrument_info)

        snapshot_writer = MagicMock()
        snapshot_writer.write = AsyncMock()

        use_case = _build_use_case(
            position_port=position_port,
            manual_position_data_port=manual_position_data_port,
            instrument_info_provider=instrument_info_provider,
            snapshot_writer=snapshot_writer,
        )

        await use_case.execute()

        instrument_info_provider.get_info.assert_called_once_with(
            InstrumentDataRequest(type=InstrumentType.ETF, ticker="VWCE")
        )
        assert stock_detail.market_value == Dezimal(500)
        snapshot_writer.write.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_converts_currency_when_price_currency_differs(self):
        global_position_id = uuid4()
        entry = _make_trackable_entry(
            global_position_id=global_position_id,
            product_type=ProductType.STOCK_ETF,
            tracker_key="AAPL",
        )
        stock_detail = _make_stock_detail(
            entry_id=entry.entry_id,
            shares=Dezimal(10),
            currency="EUR",
            equity_type=EquityType.STOCK,
        )
        position = _make_position(global_position_id, stocks=[stock_detail])
        instrument_info = _make_instrument_info(
            price=Dezimal(100),
            currency="USD",
            instrument_type=InstrumentType.STOCK,
        )

        # fiat_matrix[target_currency][source_currency] = rate
        # conversion: price / rate => 100 / 1.25 = 80 EUR
        # market_value = 10 * 80 = 800
        fiat_matrix = {
            "EUR": {"USD": Dezimal("1.25")},
        }

        position_port = MagicMock()
        position_port.get_by_id = AsyncMock(return_value=position)

        manual_position_data_port = MagicMock()
        manual_position_data_port.get_trackable = AsyncMock(return_value=[entry])

        instrument_info_provider = MagicMock()
        instrument_info_provider.get_info = AsyncMock(return_value=instrument_info)

        exchange_rate_provider = MagicMock()
        exchange_rate_provider.get_matrix = AsyncMock(return_value=fiat_matrix)

        snapshot_writer = MagicMock()
        snapshot_writer.write = AsyncMock()

        use_case = _build_use_case(
            position_port=position_port,
            manual_position_data_port=manual_position_data_port,
            instrument_info_provider=instrument_info_provider,
            exchange_rate_provider=exchange_rate_provider,
            snapshot_writer=snapshot_writer,
        )

        await use_case.execute()

        expected_price = Dezimal(100) / Dezimal("1.25")
        expected_market_value = round(Dezimal(10) * expected_price, 4)
        assert stock_detail.market_value == expected_market_value
        snapshot_writer.write.assert_awaited_once()


class TestFundQuoteUpdate:
    @pytest.mark.asyncio
    async def test_updates_mutual_fund_market_value(self):
        global_position_id = uuid4()
        entry = _make_trackable_entry(
            global_position_id=global_position_id,
            product_type=ProductType.FUND,
            tracker_key="LU0001",
        )
        fund_detail = _make_fund_detail(
            entry_id=entry.entry_id,
            shares=Dezimal(20),
            currency="EUR",
            fund_type=FundType.MUTUAL_FUND,
        )
        position = _make_position(global_position_id, funds=[fund_detail])
        instrument_info = _make_instrument_info(
            price=Dezimal(25),
            currency="EUR",
            instrument_type=InstrumentType.MUTUAL_FUND,
        )

        position_port = MagicMock()
        position_port.get_by_id = AsyncMock(return_value=position)

        manual_position_data_port = MagicMock()
        manual_position_data_port.get_trackable = AsyncMock(return_value=[entry])

        instrument_info_provider = MagicMock()
        instrument_info_provider.get_info = AsyncMock(return_value=instrument_info)

        snapshot_writer = MagicMock()
        snapshot_writer.write = AsyncMock()

        use_case = _build_use_case(
            position_port=position_port,
            manual_position_data_port=manual_position_data_port,
            instrument_info_provider=instrument_info_provider,
            snapshot_writer=snapshot_writer,
        )

        await use_case.execute()

        instrument_info_provider.get_info.assert_called_once_with(
            InstrumentDataRequest(type=InstrumentType.MUTUAL_FUND, ticker="LU0001")
        )
        assert fund_detail.market_value == Dezimal(500)
        snapshot_writer.write.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_skips_non_mutual_fund(self):
        global_position_id = uuid4()
        entry = _make_trackable_entry(
            global_position_id=global_position_id,
            product_type=ProductType.FUND,
            tracker_key="PEN001",
        )
        fund_detail = _make_fund_detail(
            entry_id=entry.entry_id,
            shares=Dezimal(10),
            currency="EUR",
            fund_type=FundType.PENSION_FUND,
        )
        position = _make_position(global_position_id, funds=[fund_detail])

        position_port = MagicMock()
        position_port.get_by_id = AsyncMock(return_value=position)

        manual_position_data_port = MagicMock()
        manual_position_data_port.get_trackable = AsyncMock(return_value=[entry])

        instrument_info_provider = MagicMock()
        instrument_info_provider.get_info = AsyncMock()

        snapshot_writer = MagicMock()
        snapshot_writer.write = AsyncMock()

        use_case = _build_use_case(
            position_port=position_port,
            manual_position_data_port=manual_position_data_port,
            instrument_info_provider=instrument_info_provider,
            snapshot_writer=snapshot_writer,
        )

        await use_case.execute()

        instrument_info_provider.get_info.assert_not_called()
        snapshot_writer.write.assert_not_called()


class TestSkipScenarios:
    @pytest.mark.asyncio
    async def test_skips_entry_without_tracker_key(self):
        global_position_id = uuid4()
        entry = ManualPositionData(
            entry_id=uuid4(),
            global_position_id=global_position_id,
            product_type=ProductType.STOCK_ETF,
            data=ManualEntryData(tracker_key=None),
        )
        stock_detail = _make_stock_detail(entry_id=entry.entry_id)
        position = _make_position(global_position_id, stocks=[stock_detail])

        position_port = MagicMock()
        position_port.get_by_id = AsyncMock(return_value=position)

        manual_position_data_port = MagicMock()
        manual_position_data_port.get_trackable = AsyncMock(return_value=[entry])

        instrument_info_provider = MagicMock()
        instrument_info_provider.get_info = AsyncMock()

        snapshot_writer = MagicMock()
        snapshot_writer.write = AsyncMock()

        use_case = _build_use_case(
            position_port=position_port,
            manual_position_data_port=manual_position_data_port,
            instrument_info_provider=instrument_info_provider,
            snapshot_writer=snapshot_writer,
        )

        await use_case.execute()

        instrument_info_provider.get_info.assert_not_called()
        snapshot_writer.write.assert_not_called()

    @pytest.mark.asyncio
    async def test_skips_when_position_not_found(self):
        entry = _make_trackable_entry(
            product_type=ProductType.STOCK_ETF,
            tracker_key="MISSING",
        )

        position_port = MagicMock()
        position_port.get_by_id = AsyncMock(return_value=None)

        manual_position_data_port = MagicMock()
        manual_position_data_port.get_trackable = AsyncMock(return_value=[entry])

        instrument_info_provider = MagicMock()
        instrument_info_provider.get_info = AsyncMock()

        snapshot_writer = MagicMock()
        snapshot_writer.write = AsyncMock()

        use_case = _build_use_case(
            position_port=position_port,
            manual_position_data_port=manual_position_data_port,
            instrument_info_provider=instrument_info_provider,
            snapshot_writer=snapshot_writer,
        )

        await use_case.execute()

        instrument_info_provider.get_info.assert_not_called()
        snapshot_writer.write.assert_not_called()

    @pytest.mark.asyncio
    async def test_skips_when_instrument_info_not_found(self):
        global_position_id = uuid4()
        entry = _make_trackable_entry(
            global_position_id=global_position_id,
            product_type=ProductType.STOCK_ETF,
            tracker_key="TST",
        )
        stock_detail = _make_stock_detail(
            entry_id=entry.entry_id,
            shares=Dezimal(10),
            currency="EUR",
            equity_type=EquityType.STOCK,
        )
        position = _make_position(global_position_id, stocks=[stock_detail])

        position_port = MagicMock()
        position_port.get_by_id = AsyncMock(return_value=position)

        manual_position_data_port = MagicMock()
        manual_position_data_port.get_trackable = AsyncMock(return_value=[entry])

        instrument_info_provider = MagicMock()
        instrument_info_provider.get_info = AsyncMock(return_value=None)

        snapshot_writer = MagicMock()
        snapshot_writer.write = AsyncMock()

        use_case = _build_use_case(
            position_port=position_port,
            manual_position_data_port=manual_position_data_port,
            instrument_info_provider=instrument_info_provider,
            snapshot_writer=snapshot_writer,
        )

        await use_case.execute()

        snapshot_writer.write.assert_not_called()

    @pytest.mark.asyncio
    async def test_skips_write_when_value_unchanged(self):
        global_position_id = uuid4()
        entry = _make_trackable_entry(
            global_position_id=global_position_id,
            product_type=ProductType.STOCK_ETF,
            tracker_key="TST",
        )
        stock_detail = _make_stock_detail(
            entry_id=entry.entry_id,
            shares=Dezimal(10),
            currency="EUR",
            equity_type=EquityType.STOCK,
            market_value=Dezimal(500),
        )
        position = _make_position(global_position_id, stocks=[stock_detail])
        instrument_info = _make_instrument_info(
            price=Dezimal(50),
            currency="EUR",
            instrument_type=InstrumentType.STOCK,
        )

        position_port = MagicMock()
        position_port.get_by_id = AsyncMock(return_value=position)

        manual_position_data_port = MagicMock()
        manual_position_data_port.get_trackable = AsyncMock(return_value=[entry])

        instrument_info_provider = MagicMock()
        instrument_info_provider.get_info = AsyncMock(return_value=instrument_info)

        snapshot_writer = MagicMock()
        snapshot_writer.write = AsyncMock()

        use_case = _build_use_case(
            position_port=position_port,
            manual_position_data_port=manual_position_data_port,
            instrument_info_provider=instrument_info_provider,
            snapshot_writer=snapshot_writer,
        )

        await use_case.execute()

        snapshot_writer.write.assert_not_called()


class TestErrorHandling:
    @pytest.mark.asyncio
    async def test_continues_on_individual_position_failure(self):
        gp_fail = uuid4()
        gp_ok = uuid4()
        entry_fail = _make_trackable_entry(
            global_position_id=gp_fail,
            product_type=ProductType.STOCK_ETF,
            tracker_key="FAIL",
        )
        entry_ok = _make_trackable_entry(
            global_position_id=gp_ok,
            product_type=ProductType.STOCK_ETF,
            tracker_key="OK",
        )

        stock_ok = _make_stock_detail(
            entry_id=entry_ok.entry_id,
            shares=Dezimal(5),
            currency="EUR",
            equity_type=EquityType.STOCK,
        )
        position_ok = _make_position(gp_ok, stocks=[stock_ok])
        instrument_info_ok = _make_instrument_info(
            price=Dezimal(20),
            currency="EUR",
            instrument_type=InstrumentType.STOCK,
        )

        async def get_by_id_side_effect(position_id):
            if position_id == gp_fail:
                raise RuntimeError("Simulated failure")
            return position_ok

        position_port = MagicMock()
        position_port.get_by_id = AsyncMock(side_effect=get_by_id_side_effect)

        manual_position_data_port = MagicMock()
        manual_position_data_port.get_trackable = AsyncMock(
            return_value=[entry_fail, entry_ok]
        )

        instrument_info_provider = MagicMock()
        instrument_info_provider.get_info = AsyncMock(return_value=instrument_info_ok)

        snapshot_writer = MagicMock()
        snapshot_writer.write = AsyncMock()

        use_case = _build_use_case(
            position_port=position_port,
            manual_position_data_port=manual_position_data_port,
            instrument_info_provider=instrument_info_provider,
            snapshot_writer=snapshot_writer,
        )

        await use_case.execute()

        assert stock_ok.market_value == Dezimal(100)
        snapshot_writer.write.assert_awaited_once()
        _, written_position = snapshot_writer.write.await_args.args
        assert written_position is position_ok


class TestManualCryptoUpdate:
    @pytest.mark.asyncio
    async def test_updates_native_crypto_market_value(self):
        gpid = uuid4()
        rate = Dezimal(1) / Dezimal(50000)
        asset = _make_crypto_asset(
            symbol="BTC",
            amount=Dezimal(2),
            currency="EUR",
            market_value=Dezimal(0),
        )
        position = _make_position(gpid, crypto_wallets=[_make_crypto_wallet([asset])])

        position_port, virtual_import_registry = _make_crypto_registry_and_port(
            position, [gpid]
        )

        exchange_rate_storage = MagicMock()
        exchange_rate_storage.get = AsyncMock(return_value={"EUR": {"BTC": rate}})

        snapshot_writer = MagicMock()
        snapshot_writer.write = AsyncMock()

        use_case = _build_use_case(
            position_port=position_port,
            virtual_import_registry=virtual_import_registry,
            exchange_rate_storage=exchange_rate_storage,
            snapshot_writer=snapshot_writer,
        )

        await use_case.execute()

        expected = round(Dezimal(2) * (Dezimal(1) / rate), 2)
        assert asset.market_value == expected
        snapshot_writer.write.assert_awaited_once()
        written_entity, written_position = snapshot_writer.write.await_args.args
        assert written_entity is position.entity
        assert written_position is position

    @pytest.mark.asyncio
    async def test_updates_token_market_value_by_contract_address(self):
        gpid = uuid4()
        rate = Dezimal(1) / Dezimal("0.06")
        asset = _make_crypto_asset(
            symbol="BTCB",
            amount=Dezimal(2),
            currency="EUR",
            market_value=Dezimal(0),
            crypto_type=CryptoCurrencyType.TOKEN,
            contract_address="0xAbC123",
        )
        position = _make_position(gpid, crypto_wallets=[_make_crypto_wallet([asset])])

        position_port, virtual_import_registry = _make_crypto_registry_and_port(
            position, [gpid]
        )

        exchange_rate_storage = MagicMock()
        exchange_rate_storage.get = AsyncMock(
            return_value={
                "EUR": {"BTCB": Dezimal(1) / Dezimal(50000), "0xabc123": rate}
            }
        )

        snapshot_writer = MagicMock()
        snapshot_writer.write = AsyncMock()

        use_case = _build_use_case(
            position_port=position_port,
            virtual_import_registry=virtual_import_registry,
            exchange_rate_storage=exchange_rate_storage,
            snapshot_writer=snapshot_writer,
        )

        await use_case.execute()

        expected = round(Dezimal(2) * Dezimal("0.06"), 2)
        assert asset.market_value == expected
        snapshot_writer.write.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_token_ignores_symbol_keyed_rate(self):
        gpid = uuid4()
        asset = _make_crypto_asset(
            symbol="BTCB",
            amount=Dezimal(2),
            currency="EUR",
            market_value=Dezimal(0),
            crypto_type=CryptoCurrencyType.TOKEN,
            contract_address="0xAbC123",
        )
        position = _make_position(gpid, crypto_wallets=[_make_crypto_wallet([asset])])

        position_port, virtual_import_registry = _make_crypto_registry_and_port(
            position, [gpid]
        )

        exchange_rate_storage = MagicMock()
        exchange_rate_storage.get = AsyncMock(
            return_value={"EUR": {"BTCB": Dezimal(1) / Dezimal(50000)}}
        )

        snapshot_writer = MagicMock()
        snapshot_writer.write = AsyncMock()

        use_case = _build_use_case(
            position_port=position_port,
            virtual_import_registry=virtual_import_registry,
            exchange_rate_storage=exchange_rate_storage,
            snapshot_writer=snapshot_writer,
        )

        await use_case.execute()

        assert asset.market_value == Dezimal(0)
        snapshot_writer.write.assert_not_called()

    @pytest.mark.asyncio
    async def test_skips_crypto_when_symbol_missing_from_matrix(self):
        gpid = uuid4()
        asset = _make_crypto_asset(symbol="BTC", currency="EUR")
        position = _make_position(gpid, crypto_wallets=[_make_crypto_wallet([asset])])

        position_port, virtual_import_registry = _make_crypto_registry_and_port(
            position, [gpid]
        )

        exchange_rate_storage = MagicMock()
        exchange_rate_storage.get = AsyncMock(
            return_value={"EUR": {"ETH": Dezimal(1) / Dezimal(3000)}}
        )

        snapshot_writer = MagicMock()
        snapshot_writer.write = AsyncMock()

        use_case = _build_use_case(
            position_port=position_port,
            virtual_import_registry=virtual_import_registry,
            exchange_rate_storage=exchange_rate_storage,
            snapshot_writer=snapshot_writer,
        )

        await use_case.execute()

        assert asset.market_value == Dezimal(0)
        snapshot_writer.write.assert_not_called()

    @pytest.mark.asyncio
    async def test_skips_crypto_when_currency_missing_from_matrix(self):
        gpid = uuid4()
        asset = _make_crypto_asset(symbol="BTC", currency="EUR")
        position = _make_position(gpid, crypto_wallets=[_make_crypto_wallet([asset])])

        position_port, virtual_import_registry = _make_crypto_registry_and_port(
            position, [gpid]
        )

        exchange_rate_storage = MagicMock()
        exchange_rate_storage.get = AsyncMock(
            return_value={"USD": {"BTC": Dezimal(1) / Dezimal(50000)}}
        )

        snapshot_writer = MagicMock()
        snapshot_writer.write = AsyncMock()

        use_case = _build_use_case(
            position_port=position_port,
            virtual_import_registry=virtual_import_registry,
            exchange_rate_storage=exchange_rate_storage,
            snapshot_writer=snapshot_writer,
        )

        await use_case.execute()

        assert asset.market_value == Dezimal(0)
        snapshot_writer.write.assert_not_called()

    @pytest.mark.asyncio
    async def test_skips_non_manual_crypto_asset(self):
        gpid = uuid4()
        asset = _make_crypto_asset(symbol="BTC", currency="EUR", source=DataSource.REAL)
        position = _make_position(gpid, crypto_wallets=[_make_crypto_wallet([asset])])

        position_port, virtual_import_registry = _make_crypto_registry_and_port(
            position, [gpid]
        )

        exchange_rate_storage = MagicMock()
        exchange_rate_storage.get = AsyncMock(
            return_value={"EUR": {"BTC": Dezimal(1) / Dezimal(50000)}}
        )

        snapshot_writer = MagicMock()
        snapshot_writer.write = AsyncMock()

        use_case = _build_use_case(
            position_port=position_port,
            virtual_import_registry=virtual_import_registry,
            exchange_rate_storage=exchange_rate_storage,
            snapshot_writer=snapshot_writer,
        )

        await use_case.execute()

        assert asset.market_value == Dezimal(0)
        snapshot_writer.write.assert_not_called()

    @pytest.mark.asyncio
    async def test_skips_non_manual_wallet(self):
        gpid = uuid4()
        asset = _make_crypto_asset(symbol="BTC", currency="EUR")
        position = _make_position(
            gpid,
            crypto_wallets=[_make_crypto_wallet([asset], wallet_id=uuid4())],
        )

        position_port, virtual_import_registry = _make_crypto_registry_and_port(
            position, [gpid]
        )

        exchange_rate_storage = MagicMock()
        exchange_rate_storage.get = AsyncMock(
            return_value={"EUR": {"BTC": Dezimal(1) / Dezimal(50000)}}
        )

        snapshot_writer = MagicMock()
        snapshot_writer.write = AsyncMock()

        use_case = _build_use_case(
            position_port=position_port,
            virtual_import_registry=virtual_import_registry,
            exchange_rate_storage=exchange_rate_storage,
            snapshot_writer=snapshot_writer,
        )

        await use_case.execute()

        assert asset.market_value == Dezimal(0)
        snapshot_writer.write.assert_not_called()

    @pytest.mark.asyncio
    async def test_skips_write_when_crypto_value_unchanged(self):
        gpid = uuid4()
        rate = Dezimal(1) / Dezimal(50000)
        current_value = round(Dezimal(2) * (Dezimal(1) / rate), 2)
        asset = _make_crypto_asset(
            symbol="BTC",
            amount=Dezimal(2),
            currency="EUR",
            market_value=current_value,
        )
        position = _make_position(gpid, crypto_wallets=[_make_crypto_wallet([asset])])

        position_port, virtual_import_registry = _make_crypto_registry_and_port(
            position, [gpid]
        )

        exchange_rate_storage = MagicMock()
        exchange_rate_storage.get = AsyncMock(return_value={"EUR": {"BTC": rate}})

        snapshot_writer = MagicMock()
        snapshot_writer.write = AsyncMock()

        use_case = _build_use_case(
            position_port=position_port,
            virtual_import_registry=virtual_import_registry,
            exchange_rate_storage=exchange_rate_storage,
            snapshot_writer=snapshot_writer,
        )

        await use_case.execute()

        snapshot_writer.write.assert_not_called()

    @pytest.mark.asyncio
    async def test_ignores_non_position_virtual_records(self):
        gpid = uuid4()
        asset = _make_crypto_asset(symbol="BTC", currency="EUR")
        position = _make_position(gpid, crypto_wallets=[_make_crypto_wallet([asset])])

        virtual_import_registry = MagicMock()
        virtual_import_registry.get_last_import_records = AsyncMock(
            return_value=[_make_virtual_import(gpid, feature=None)]
        )

        position_port = MagicMock()
        position_port.get_by_id = AsyncMock(return_value=position)
        position_port.get_manual_crypto_position_ids = AsyncMock(return_value=set())

        snapshot_writer = MagicMock()
        snapshot_writer.write = AsyncMock()

        use_case = _build_use_case(
            position_port=position_port,
            virtual_import_registry=virtual_import_registry,
            snapshot_writer=snapshot_writer,
        )

        await use_case.execute()

        position_port.get_manual_crypto_position_ids.assert_not_called()
        position_port.get_by_id.assert_not_called()
        snapshot_writer.write.assert_not_called()

    @pytest.mark.asyncio
    async def test_unified_stock_and_crypto_snapshot(self):
        gpid = uuid4()
        rate = Dezimal(1) / Dezimal(50000)

        entry = _make_trackable_entry(
            global_position_id=gpid,
            product_type=ProductType.STOCK_ETF,
            tracker_key="TST",
        )
        stock_detail = _make_stock_detail(
            entry_id=entry.entry_id,
            shares=Dezimal(10),
            currency="EUR",
            equity_type=EquityType.STOCK,
        )
        crypto_asset = _make_crypto_asset(
            symbol="BTC",
            amount=Dezimal(2),
            currency="EUR",
            market_value=Dezimal(0),
        )
        position = _make_position(
            gpid,
            stocks=[stock_detail],
            crypto_wallets=[_make_crypto_wallet([crypto_asset])],
        )

        position_port, virtual_import_registry = _make_crypto_registry_and_port(
            position, [gpid]
        )

        manual_position_data_port = MagicMock()
        manual_position_data_port.get_trackable = AsyncMock(return_value=[entry])

        instrument_info_provider = MagicMock()
        instrument_info_provider.get_info = AsyncMock(
            return_value=_make_instrument_info(
                price=Dezimal(50),
                currency="EUR",
                instrument_type=InstrumentType.STOCK,
            )
        )

        exchange_rate_storage = MagicMock()
        exchange_rate_storage.get = AsyncMock(return_value={"EUR": {"BTC": rate}})

        snapshot_writer = MagicMock()
        snapshot_writer.write = AsyncMock()

        use_case = _build_use_case(
            position_port=position_port,
            manual_position_data_port=manual_position_data_port,
            instrument_info_provider=instrument_info_provider,
            virtual_import_registry=virtual_import_registry,
            exchange_rate_storage=exchange_rate_storage,
            snapshot_writer=snapshot_writer,
        )

        await use_case.execute()

        assert stock_detail.market_value == Dezimal(500)
        assert crypto_asset.market_value == round(Dezimal(2) * (Dezimal(1) / rate), 2)
        snapshot_writer.write.assert_awaited_once()


class TestResult:
    @pytest.mark.asyncio
    async def test_no_trackable_returns_not_tracked(self):
        use_case = _build_use_case()

        result = await use_case.execute()

        assert result.had_tracked is False
        assert result.changed is False
        assert result.changed_entities == []

    @pytest.mark.asyncio
    async def test_changed_position_returns_entity_id(self):
        global_position_id = uuid4()
        entry = _make_trackable_entry(
            global_position_id=global_position_id,
            product_type=ProductType.STOCK_ETF,
            tracker_key="TST",
        )
        stock_detail = _make_stock_detail(
            entry_id=entry.entry_id,
            shares=Dezimal(10),
            currency="EUR",
            equity_type=EquityType.STOCK,
        )
        position = _make_position(global_position_id, stocks=[stock_detail])
        instrument_info = _make_instrument_info(
            price=Dezimal(50),
            currency="EUR",
            instrument_type=InstrumentType.STOCK,
        )

        position_port = MagicMock()
        position_port.get_by_id = AsyncMock(return_value=position)

        manual_position_data_port = MagicMock()
        manual_position_data_port.get_trackable = AsyncMock(return_value=[entry])

        instrument_info_provider = MagicMock()
        instrument_info_provider.get_info = AsyncMock(return_value=instrument_info)

        use_case = _build_use_case(
            position_port=position_port,
            manual_position_data_port=manual_position_data_port,
            instrument_info_provider=instrument_info_provider,
        )

        result = await use_case.execute()

        assert result.had_tracked is True
        assert result.changed is True
        assert result.changed_entities == [position.entity.id]

    @pytest.mark.asyncio
    async def test_unchanged_position_returns_no_changed_entities(self):
        global_position_id = uuid4()
        entry = _make_trackable_entry(
            global_position_id=global_position_id,
            product_type=ProductType.STOCK_ETF,
            tracker_key="TST",
        )
        stock_detail = _make_stock_detail(
            entry_id=entry.entry_id,
            shares=Dezimal(10),
            currency="EUR",
            equity_type=EquityType.STOCK,
            market_value=Dezimal(500),
        )
        position = _make_position(global_position_id, stocks=[stock_detail])
        instrument_info = _make_instrument_info(
            price=Dezimal(50),
            currency="EUR",
            instrument_type=InstrumentType.STOCK,
        )

        position_port = MagicMock()
        position_port.get_by_id = AsyncMock(return_value=position)

        manual_position_data_port = MagicMock()
        manual_position_data_port.get_trackable = AsyncMock(return_value=[entry])

        instrument_info_provider = MagicMock()
        instrument_info_provider.get_info = AsyncMock(return_value=instrument_info)

        use_case = _build_use_case(
            position_port=position_port,
            manual_position_data_port=manual_position_data_port,
            instrument_info_provider=instrument_info_provider,
        )

        result = await use_case.execute()

        assert result.had_tracked is True
        assert result.changed is False
        assert result.changed_entities == []


def _make_commodity(
    commodity_type=CommodityType.GOLD,
    amount=Dezimal(2),
    unit=WeightUnit.TROY_OUNCE,
    market_value=Dezimal(0),
    currency="EUR",
    commodity_id=None,
) -> Commodity:
    return Commodity(
        id=commodity_id or uuid4(),
        name="Test Commodity",
        type=commodity_type,
        amount=amount,
        unit=unit,
        market_value=market_value,
        initial_investment=Dezimal(100),
        average_buy_price=None,
        currency=currency,
    )


def _make_commodities_position(commodities, position_id=None) -> GlobalPosition:
    return GlobalPosition(
        id=position_id or uuid4(),
        entity=COMMODITIES,
        products={ProductType.COMMODITY: Commodities(entries=commodities)},
    )


def _make_commodities_port(position) -> MagicMock:
    port = MagicMock()
    port.get_by_id = AsyncMock(return_value=None)
    port.get_manual_crypto_position_ids = AsyncMock(return_value=set())
    port.get_last_grouped_by_entity = AsyncMock(return_value={COMMODITIES.id: position})
    port.delete_position_for_date = AsyncMock()
    port.save = AsyncMock()
    return port


class TestCommodityUpdate:
    @pytest.mark.asyncio
    async def test_updates_commodity_market_value(self):
        position_id = uuid4()
        rate = Dezimal(1) / Dezimal(2000)
        commodity = _make_commodity(
            commodity_type=CommodityType.GOLD,
            amount=Dezimal(2),
            unit=WeightUnit.TROY_OUNCE,
            market_value=Dezimal(0),
            currency="EUR",
        )
        position = _make_commodities_position([commodity], position_id=position_id)
        position_port = _make_commodities_port(position)

        exchange_rate_storage = MagicMock()
        exchange_rate_storage.get = AsyncMock(return_value={"EUR": {"XAU": rate}})

        use_case = _build_use_case(
            position_port=position_port,
            exchange_rate_storage=exchange_rate_storage,
        )

        result = await use_case.execute()

        assert commodity.market_value == round(Dezimal(2) * (Dezimal(1) / rate), 2)
        position_port.delete_position_for_date.assert_awaited_once()
        position_port.save.assert_awaited_once()
        saved_position = position_port.save.await_args.args[0]
        assert saved_position.source == DataSource.REAL
        assert saved_position.id != position_id
        assert result.had_tracked is True
        assert result.changed is True
        assert result.changed_entities == [COMMODITIES.id]

    @pytest.mark.asyncio
    async def test_no_change_no_snapshot(self):
        rate = Dezimal(1) / Dezimal(2000)
        current_value = round(Dezimal(2) * (Dezimal(1) / rate), 2)
        commodity = _make_commodity(
            amount=Dezimal(2),
            market_value=current_value,
        )
        position = _make_commodities_position([commodity])
        position_port = _make_commodities_port(position)

        exchange_rate_storage = MagicMock()
        exchange_rate_storage.get = AsyncMock(return_value={"EUR": {"XAU": rate}})

        use_case = _build_use_case(
            position_port=position_port,
            exchange_rate_storage=exchange_rate_storage,
        )

        result = await use_case.execute()

        position_port.save.assert_not_awaited()
        position_port.delete_position_for_date.assert_not_awaited()
        assert result.had_tracked is True
        assert result.changed is False

    @pytest.mark.asyncio
    async def test_gram_unit_conversion(self):
        rate = Dezimal(1) / Dezimal(2000)
        grams = WEIGHT_CONVERSIONS[WeightUnit.TROY_OUNCE][WeightUnit.GRAM]
        commodity = _make_commodity(
            amount=grams,
            unit=WeightUnit.GRAM,
            market_value=Dezimal(0),
        )
        position = _make_commodities_position([commodity])
        position_port = _make_commodities_port(position)

        exchange_rate_storage = MagicMock()
        exchange_rate_storage.get = AsyncMock(return_value={"EUR": {"XAU": rate}})

        use_case = _build_use_case(
            position_port=position_port,
            exchange_rate_storage=exchange_rate_storage,
        )

        await use_case.execute()

        assert commodity.market_value == round(Dezimal(1) * (Dezimal(1) / rate), 2)

    @pytest.mark.asyncio
    async def test_uses_commodity_currency(self):
        rate = Dezimal(1) / Dezimal(1800)
        commodity = _make_commodity(
            amount=Dezimal(1),
            currency="USD",
            market_value=Dezimal(0),
        )
        position = _make_commodities_position([commodity])
        position_port = _make_commodities_port(position)

        exchange_rate_storage = MagicMock()
        exchange_rate_storage.get = AsyncMock(return_value={"USD": {"XAU": rate}})

        use_case = _build_use_case(
            position_port=position_port,
            exchange_rate_storage=exchange_rate_storage,
        )

        await use_case.execute()

        assert commodity.market_value == round(Dezimal(1) * (Dezimal(1) / rate), 2)

    @pytest.mark.asyncio
    async def test_silver_symbol(self):
        rate = Dezimal(1) / Dezimal(25)
        commodity = _make_commodity(
            commodity_type=CommodityType.SILVER,
            amount=Dezimal(10),
            market_value=Dezimal(0),
        )
        position = _make_commodities_position([commodity])
        position_port = _make_commodities_port(position)

        exchange_rate_storage = MagicMock()
        exchange_rate_storage.get = AsyncMock(return_value={"EUR": {"XAG": rate}})

        use_case = _build_use_case(
            position_port=position_port,
            exchange_rate_storage=exchange_rate_storage,
        )

        await use_case.execute()

        assert commodity.market_value == round(Dezimal(10) * (Dezimal(1) / rate), 2)

    @pytest.mark.asyncio
    async def test_skips_when_rate_missing(self):
        commodity = _make_commodity(amount=Dezimal(1), market_value=Dezimal(0))
        position = _make_commodities_position([commodity])
        position_port = _make_commodities_port(position)

        exchange_rate_storage = MagicMock()
        exchange_rate_storage.get = AsyncMock(return_value={"EUR": {}})

        use_case = _build_use_case(
            position_port=position_port,
            exchange_rate_storage=exchange_rate_storage,
        )

        result = await use_case.execute()

        assert commodity.market_value == Dezimal(0)
        position_port.save.assert_not_awaited()
        assert result.changed is False


class TestThrottle:
    @pytest.mark.asyncio
    async def test_skips_when_recently_executed(self):
        throttle = AsyncMock(spec=TrackedUpdatesPort)
        throttle.get_last_executed.return_value = datetime.now(tzlocal()) - timedelta(
            hours=1
        )

        manual_position_data_port = MagicMock()
        manual_position_data_port.get_trackable = AsyncMock(return_value=[])

        use_case = _build_use_case(
            manual_position_data_port=manual_position_data_port,
            throttle_port=throttle,
        )

        result = await use_case.execute()

        assert result.throttled is True
        assert result.had_tracked is False
        manual_position_data_port.get_trackable.assert_not_called()
        throttle.update_last_executed.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_records_timestamp_when_none(self):
        throttle = AsyncMock(spec=TrackedUpdatesPort)
        throttle.get_last_executed.return_value = None

        use_case = _build_use_case(throttle_port=throttle)

        result = await use_case.execute()

        assert result.throttled is False
        throttle.update_last_executed.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_proceeds_when_stale(self):
        throttle = AsyncMock(spec=TrackedUpdatesPort)
        throttle.get_last_executed.return_value = datetime.now(tzlocal()) - timedelta(
            hours=9
        )

        use_case = _build_use_case(throttle_port=throttle)

        result = await use_case.execute()

        assert result.throttled is False
        throttle.update_last_executed.assert_awaited_once()

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        ("interval", "elapsed", "throttled"),
        [
            (TrackedQuotesInterval.FIVE_MINUTES, timedelta(minutes=4), True),
            (TrackedQuotesInterval.FIVE_MINUTES, timedelta(minutes=6), False),
            (TrackedQuotesInterval.THIRTY_MINUTES, timedelta(minutes=29), True),
            (TrackedQuotesInterval.THIRTY_MINUTES, timedelta(minutes=31), False),
            (TrackedQuotesInterval.ONE_HOUR, timedelta(minutes=59), True),
            (TrackedQuotesInterval.ONE_HOUR, timedelta(minutes=61), False),
            (TrackedQuotesInterval.FOUR_HOURS, timedelta(hours=3, minutes=59), True),
            (TrackedQuotesInterval.FOUR_HOURS, timedelta(hours=4, minutes=1), False),
            (TrackedQuotesInterval.EIGHT_HOURS, timedelta(hours=7), True),
            (TrackedQuotesInterval.EIGHT_HOURS, timedelta(hours=9), False),
            (TrackedQuotesInterval.DAY, timedelta(hours=23), True),
            (TrackedQuotesInterval.DAY, timedelta(hours=25), False),
        ],
    )
    async def test_uses_configured_interval(self, interval, elapsed, throttled):
        throttle = AsyncMock(spec=TrackedUpdatesPort)
        throttle.get_last_executed.return_value = datetime.now(tzlocal()) - elapsed
        config_port = _config_port(interval)

        use_case = _build_use_case(throttle_port=throttle, config_port=config_port)

        result = await use_case.execute()

        assert result.throttled is throttled
        config_port.load_sections.assert_awaited_once_with({SettingsSection.DATA})
        if throttled:
            throttle.update_last_executed.assert_not_awaited()
        else:
            throttle.update_last_executed.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_falls_back_to_default_interval_when_settings_fail(self):
        throttle = AsyncMock(spec=TrackedUpdatesPort)
        config_port = AsyncMock(spec=ConfigPort)
        config_port.load_sections.side_effect = RuntimeError("db locked")

        throttle.get_last_executed.return_value = datetime.now(tzlocal()) - timedelta(
            hours=7
        )
        use_case = _build_use_case(throttle_port=throttle, config_port=config_port)
        assert (await use_case.execute()).throttled is True

        throttle.get_last_executed.return_value = datetime.now(tzlocal()) - timedelta(
            hours=9
        )
        use_case = _build_use_case(throttle_port=throttle, config_port=config_port)
        assert (await use_case.execute()).throttled is False

    @pytest.mark.asyncio
    async def test_shorter_interval_applies_on_next_call(self):
        throttle = AsyncMock(spec=TrackedUpdatesPort)
        throttle.get_last_executed.return_value = datetime.now(tzlocal()) - timedelta(
            minutes=45
        )
        config_port = _config_port(TrackedQuotesInterval.EIGHT_HOURS)
        use_case = _build_use_case(throttle_port=throttle, config_port=config_port)

        assert (await use_case.execute()).throttled is True

        config_port.load_sections.return_value = PartialSettings(
            data=DataConfig(
                trackedQuotes=TrackedQuotesConfig(
                    interval=TrackedQuotesInterval.THIRTY_MINUTES
                )
            )
        )

        assert (await use_case.execute()).throttled is False
        throttle.update_last_executed.assert_awaited_once()


class TestErrorReporting:
    @pytest.mark.asyncio
    async def test_position_refresh_failure_is_reported(self):
        position_id = uuid4()
        error = RuntimeError("refresh boom")

        position_port = MagicMock()
        position_port.get_by_id = AsyncMock(side_effect=error)
        position_port.get_manual_crypto_position_ids = AsyncMock(return_value=set())

        manual_port = MagicMock()
        manual_port.get_trackable = AsyncMock(
            return_value=[_make_trackable_entry(global_position_id=position_id)]
        )

        reporter = MagicMock()
        use_case = _build_use_case(
            position_port=position_port,
            manual_position_data_port=manual_port,
            error_reporter=reporter,
        )

        result = await use_case.execute()

        assert result.had_tracked is True
        reporter.capture_exception.assert_called_once()
        assert reporter.capture_exception.call_args.args[0] is error
        tags = reporter.capture_exception.call_args.kwargs["tags"]
        assert tags["use_case"] == "update_tracked_quotes"

    @pytest.mark.asyncio
    async def test_failure_without_reporter_is_swallowed(self):
        position_id = uuid4()

        position_port = MagicMock()
        position_port.get_by_id = AsyncMock(side_effect=RuntimeError("refresh boom"))
        position_port.get_manual_crypto_position_ids = AsyncMock(return_value=set())

        manual_port = MagicMock()
        manual_port.get_trackable = AsyncMock(
            return_value=[_make_trackable_entry(global_position_id=position_id)]
        )

        use_case = _build_use_case(
            position_port=position_port,
            manual_position_data_port=manual_port,
        )

        result = await use_case.execute()

        assert result.had_tracked is True
        assert result.changed_entities == []
