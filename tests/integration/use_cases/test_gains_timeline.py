import sqlite3
from datetime import date, datetime, timedelta, timezone
from random import Random
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
import pytest_asyncio
from dateutil.tz import tzlocal

from application.use_cases.get_gains_timeline import GetGainsTimelineImpl
from domain.commodity import CommodityType, WeightUnit
from domain.dezimal import Dezimal
from domain.exchange_rate import (
    HistoricExchangeRates,
    HistoricExchangeRateSeries,
    HistoricMetalRates,
)
from domain.gains_timeline import (
    AssetValuation,
    GainsAssetFilter,
    GainsBasis,
    GainsCalculationMode,
    GainsMethod,
    GainsQuality,
    GainsTimelineQuery,
    GainsWarning,
)
from domain.global_position import EquityType, ProductType
from domain.instrument_history import InstrumentPricePoint
from domain.transactions import TxType
from infrastructure.repository.db.client import DBClient
from infrastructure.repository.gains_timeline.gains_timeline_repository import (
    GainsTimelineSQLRepository,
)

_SCHEMA = """
    CREATE TABLE global_positions (
        id CHAR(36) PRIMARY KEY,
        entity_id CHAR(36) NOT NULL,
        date DATETIME NOT NULL,
        source VARCHAR(255) NOT NULL,
        entity_account_id CHAR(36)
    );
    CREATE TABLE entity_accounts (
        id CHAR(36) PRIMARY KEY,
        entity_id CHAR(36),
        deleted_at TIMESTAMP
    );
    CREATE TABLE virtual_data_imports (
        id CHAR(36) PRIMARY KEY,
        import_id CHAR(36) NOT NULL,
        global_position_id CHAR(36),
        source VARCHAR(255) NOT NULL,
        date TIMESTAMP NOT NULL,
        feature VARCHAR(255),
        entity_id CHAR(36)
    );
    CREATE TABLE stock_positions (
        id CHAR(36) PRIMARY KEY, global_position_id CHAR(36), name TEXT,
        ticker TEXT, isin TEXT, currency CHAR(3), market_value TEXT,
        shares TEXT, initial_investment TEXT, type TEXT
    );
    CREATE TABLE fund_portfolios (
        id CHAR(36) PRIMARY KEY, global_position_id CHAR(36), name TEXT
    );
    CREATE TABLE fund_positions (
        id CHAR(36) PRIMARY KEY, global_position_id CHAR(36), name TEXT,
        isin TEXT, currency CHAR(3), market_value TEXT, shares TEXT,
        initial_investment TEXT, portfolio_id CHAR(36)
    );
    CREATE TABLE crypto_currency_positions (
        id CHAR(36) PRIMARY KEY, global_position_id CHAR(36), name TEXT,
        symbol TEXT, amount TEXT, type TEXT, market_value TEXT, currency CHAR(3),
        contract_address TEXT, wallet_id CHAR(36)
    );
    CREATE TABLE crypto_currency_initial_investments (
        id CHAR(36) PRIMARY KEY, crypto_currency_position CHAR(36), currency CHAR(3),
        initial_investment TEXT, average_buy_price TEXT
    );
    CREATE TABLE commodity_positions (
        id CHAR(36) PRIMARY KEY, global_position_id CHAR(36), name TEXT, type TEXT,
        currency CHAR(3), market_value TEXT, amount TEXT, unit TEXT,
        initial_investment TEXT, purchase_date DATE, piece_key CHAR(36)
    );
    CREATE TABLE deposit_positions (
        id CHAR(36) PRIMARY KEY, global_position_id CHAR(36), name TEXT,
        currency CHAR(3), amount TEXT, interest_rate TEXT, creation DATETIME,
        maturity DATE
    );
    CREATE TABLE factoring_positions (
        id CHAR(36) PRIMARY KEY, global_position_id CHAR(36), name TEXT,
        currency CHAR(3), amount TEXT, interest_rate TEXT, start DATETIME,
        maturity DATE, late_interest_rate TEXT
    );
    CREATE TABLE real_estate_cf_positions (
        id CHAR(36) PRIMARY KEY, global_position_id CHAR(36), name TEXT,
        currency CHAR(3), pending_amount TEXT, interest_rate TEXT, start DATETIME,
        maturity DATE, extended_maturity DATE, extended_interest_rate TEXT
    );
    CREATE TABLE alternative_positions (
        id CHAR(36) PRIMARY KEY, global_position_id CHAR(36), name TEXT,
        currency CHAR(3), pending_amount TEXT, market_value TEXT,
        interest_rate TEXT, start DATETIME, maturity DATE, asset_key TEXT
    );
    CREATE TABLE investment_transactions (
        id CHAR(36) PRIMARY KEY, ref TEXT, entity_id CHAR(36),
        entity_account_id CHAR(36), source TEXT, product_type TEXT, type TEXT,
        date DATETIME, amount TEXT, currency CHAR(3), shares TEXT,
        price TEXT, split_ratio TEXT, net_amount TEXT, fees TEXT, retentions TEXT,
        isin TEXT, ticker TEXT,
        asset_contract_address TEXT, name TEXT, portfolio_name TEXT,
        product_subtype TEXT
    );
    CREATE TABLE investment_historic (
        id CHAR(36) PRIMARY KEY, entity_id CHAR(36), entity_account_id CHAR(36),
        source TEXT, product_type TEXT, name TEXT, effective_maturity DATETIME,
        last_tx_date DATETIME, currency CHAR(3), returned TEXT, repaid TEXT,
        interests TEXT, fees TEXT, retentions TEXT, state TEXT, manual_key TEXT
    );
    CREATE TABLE investment_historic_txs (
        tx_id CHAR(36), historic_entry_id CHAR(36)
    );
    CREATE TABLE sys_config (key TEXT PRIMARY KEY, value TEXT);
"""


def _insert_position(conn, entity_id, day, *, source="REAL", account_id=None):
    position_id = str(uuid4())
    conn.execute(
        "INSERT INTO global_positions (id, entity_id, date, source, entity_account_id) "
        "VALUES (?, ?, ?, ?, ?)",
        (
            position_id,
            str(entity_id),
            f"{day}T12:00:00",
            source,
            str(account_id) if account_id else None,
        ),
    )
    return position_id


@pytest_asyncio.fixture
async def setup():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(_SCHEMA)
    repository = GainsTimelineSQLRepository(DBClient(conn))
    yield repository, conn
    conn.close()


def _use_case(repository, metal=None, history_provider=None):
    exchange = AsyncMock()
    exchange.get.return_value = {}
    entity = AsyncMock()
    entity.get_disabled_entities.return_value = []
    entity.get_all.return_value = []
    if metal is None:
        metal = AsyncMock()
        metal.get_price_history.return_value = None
    return GetGainsTimelineImpl(
        repository,
        exchange,
        entity,
        metal,
        instrument_history_provider=history_provider,
    )


_MANUAL_ISIN = "IE00MANUAL01"


def _price_history(prices: dict[str, str]):
    provider = AsyncMock()
    provider.get_history.return_value = (
        [
            InstrumentPricePoint(
                date=date.fromisoformat(day), price=Dezimal(price), currency="EUR"
            )
            for day, price in prices.items()
        ],
        None,
        None,
    )
    provider.get_splits.return_value = []
    return provider


def _virtual_batch(conn, day, entity_ids, source="MANUAL", reuse=None):
    import_id = str(uuid4())
    moment = f"{day}T12:00:00"
    reuse = reuse or {}
    position_ids = {}
    for entity_id in entity_ids:
        position_id = reuse.get(entity_id)
        if position_id is None:
            position_id = str(uuid4())
            conn.execute(
                "INSERT INTO global_positions (id, entity_id, date, source, entity_account_id) "
                "VALUES (?, ?, ?, ?, NULL)",
                (position_id, str(entity_id), moment, source),
            )
        conn.execute(
            "INSERT INTO virtual_data_imports "
            "(id, import_id, global_position_id, source, date, feature, entity_id) "
            "VALUES (?, ?, ?, ?, ?, 'POSITION', ?)",
            (str(uuid4()), import_id, position_id, source, moment, str(entity_id)),
        )
        position_ids[entity_id] = position_id
    return position_ids


def _stock_holding(
    conn,
    position_id,
    shares,
    market_value,
    cost,
    isin=_MANUAL_ISIN,
    name="Manual ETF",
):
    conn.execute(
        "INSERT INTO stock_positions "
        "(id, global_position_id, name, ticker, isin, currency, market_value, "
        "shares, initial_investment, type) "
        "VALUES (?, ?, ?, NULL, ?, 'EUR', ?, ?, ?, 'ETF')",
        (str(uuid4()), position_id, name, isin, market_value, shares, cost),
    )


def _deposit_holding(
    conn, position_id, amount, interest_rate, creation, maturity, name="Deposit"
):
    conn.execute(
        "INSERT INTO deposit_positions "
        "(id, global_position_id, name, currency, amount, interest_rate, creation, maturity) "
        "VALUES (?, ?, ?, 'EUR', ?, ?, ?, ?)",
        (str(uuid4()), position_id, name, amount, interest_rate, creation, maturity),
    )


def _investment_tx(
    conn,
    entity_id,
    tx_type,
    moment,
    amount,
    *,
    shares=None,
    product_type="STOCK_ETF",
    source="MANUAL",
    isin=_MANUAL_ISIN,
    name="Manual ETF",
    account_id=None,
    fees="0",
    retentions="0",
    ref=None,
    portfolio_name=None,
    subtype=None,
):
    if "T" not in moment:
        moment = f"{moment}T12:00:00"
    tx_id = str(uuid4())
    conn.execute(
        "INSERT INTO investment_transactions "
        "(id, ref, entity_id, entity_account_id, source, product_type, type, date, "
        "amount, currency, shares, price, net_amount, fees, retentions, isin, ticker, "
        "asset_contract_address, name, portfolio_name, product_subtype) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'EUR', ?, NULL, ?, ?, ?, ?, NULL, NULL, ?, ?, ?)",
        (
            tx_id,
            ref or f"manual-{uuid4().hex}",
            str(entity_id),
            str(account_id) if account_id else None,
            source,
            product_type,
            tx_type,
            moment,
            amount,
            shares,
            str(Dezimal(amount) - Dezimal(fees) - Dezimal(retentions)),
            fees,
            retentions,
            isin if product_type in ("STOCK_ETF", "FUND") else None,
            name,
            portfolio_name,
            subtype,
        ),
    )
    return tx_id


def _local_midnight(day: date, hours_behind: int = 0) -> str:
    """Local midnight of ``day``, written with an offset ``hours_behind`` the
    local one, the way a client in another timezone would have stored it."""
    moment = datetime(day.year, day.month, day.day, tzinfo=tzlocal())
    if not hours_behind:
        return moment.isoformat()
    shifted = timezone(moment.utcoffset() - timedelta(hours=hours_behind))
    return moment.astimezone(shifted).isoformat()


class TestGainsTimelineRepositoryIntegration:
    @pytest.mark.asyncio
    async def test_calculates_crypto_gain_from_repository_snapshots_and_flow(
        self, setup
    ):
        repository, conn = setup
        entity_id = uuid4()
        first_position = _insert_position(conn, entity_id, "2025-01-01")
        second_position = _insert_position(conn, entity_id, "2025-01-02")
        conn.execute(
            "INSERT INTO crypto_currency_positions "
            "(id, global_position_id, name, symbol, amount, type, market_value, currency, contract_address) "
            "VALUES (?, ?, 'Bitcoin', 'BTC', '1', 'COIN', '100', 'EUR', NULL)",
            (str(uuid4()), first_position),
        )
        conn.execute(
            "INSERT INTO crypto_currency_positions "
            "(id, global_position_id, name, symbol, amount, type, market_value, currency, contract_address) "
            "VALUES (?, ?, 'Bitcoin', 'BTC', '2', 'COIN', '250', 'EUR', NULL)",
            (str(uuid4()), second_position),
        )
        conn.execute(
            "INSERT INTO investment_transactions "
            "(id, ref, entity_id, entity_account_id, source, product_type, type, date, amount, currency, shares, net_amount, fees, retentions, isin, ticker, asset_contract_address, name) "
            "VALUES (?, 'buy-btc', ?, NULL, 'REAL', 'CRYPTO', 'BUY', ?, '125', 'EUR', '1', '120', '5', '0', NULL, 'BTC', NULL, 'Bitcoin')",
            (str(uuid4()), str(entity_id), "2025-01-02T12:00:00"),
        )
        conn.execute(
            "INSERT INTO sys_config (key, value) VALUES ('last_update', 'version-1')"
        )
        conn.commit()

        result = await _use_case(repository).execute(
            GainsTimelineQuery(
                assets=[GainsAssetFilter(product_type=ProductType.CRYPTO)],
                entities=[entity_id],
            )
        )

        metrics = result.points[-1].metrics
        assert metrics.value == Dezimal(250)
        assert metrics.net_contributions == Dezimal(230)
        assert metrics.gain == Dezimal(20)
        assert metrics.period_return == Dezimal("0.086956521739130434782608696")
        assert metrics.index == Dezimal("108.6956521739130434782608696")
        assert await repository.get_data_version() == "version-1"

    @pytest.mark.asyncio
    async def test_snapshots_mode_uses_stored_cost_basis_without_flows(self, setup):
        repository, conn = setup
        entity_id = uuid4()
        first_position = _insert_position(conn, entity_id, "2025-01-01")
        second_position = _insert_position(conn, entity_id, "2025-01-02")
        first_crypto_id = str(uuid4())
        second_crypto_id = str(uuid4())
        conn.execute(
            "INSERT INTO crypto_currency_positions "
            "(id, global_position_id, name, symbol, amount, type, market_value, currency, contract_address) "
            "VALUES (?, ?, 'Bitcoin', 'BTC', '1', 'COIN', '100', 'EUR', NULL)",
            (first_crypto_id, first_position),
        )
        conn.execute(
            "INSERT INTO crypto_currency_positions "
            "(id, global_position_id, name, symbol, amount, type, market_value, currency, contract_address) "
            "VALUES (?, ?, 'Bitcoin', 'BTC', '1', 'COIN', '130', 'EUR', NULL)",
            (second_crypto_id, second_position),
        )
        for crypto_id in (first_crypto_id, second_crypto_id):
            conn.execute(
                "INSERT INTO crypto_currency_initial_investments "
                "(id, crypto_currency_position, currency, initial_investment, average_buy_price) "
                "VALUES (?, ?, 'EUR', '100', '100')",
                (str(uuid4()), crypto_id),
            )
        conn.execute(
            "INSERT INTO investment_transactions "
            "(id, ref, entity_id, entity_account_id, source, product_type, type, date, amount, currency, shares, net_amount, fees, retentions, isin, ticker, asset_contract_address, name) "
            "VALUES (?, 'buy-btc', ?, NULL, 'REAL', 'CRYPTO', 'BUY', ?, '100', 'EUR', '1', '100', '0', '0', NULL, 'BTC', NULL, 'Bitcoin')",
            (str(uuid4()), str(entity_id), "2025-01-01T12:00:00"),
        )
        conn.execute(
            "INSERT INTO sys_config (key, value) VALUES ('last_update', 'version-1')"
        )
        conn.commit()

        result = await _use_case(repository).execute(
            GainsTimelineQuery(
                assets=[GainsAssetFilter(product_type=ProductType.CRYPTO)],
                entities=[entity_id],
                calculation_mode=GainsCalculationMode.SNAPSHOTS,
            )
        )

        assert result.method == GainsMethod.SNAPSHOT_BOOK_BASIS
        assert result.basis == GainsBasis.BOOK_BASIS
        assert result.quality == GainsQuality.COMPLETE
        assert [point.date for point in result.points] == [
            date(2025, 1, 1),
            date(2025, 1, 2),
        ]
        metrics = result.points[-1].metrics
        assert metrics.value == Dezimal(130)
        assert metrics.cost_basis == Dezimal(100)
        assert metrics.net_contributions == Dezimal(100)
        assert metrics.gain == Dezimal(30)
        assert metrics.period_return is None
        assert metrics.index is None

    @pytest.mark.asyncio
    async def test_replays_transactions_without_any_position_snapshots(self, setup):
        repository, conn = setup
        entity_id = uuid4()
        conn.execute(
            "INSERT INTO investment_transactions "
            "(id, ref, entity_id, entity_account_id, source, product_type, type, date, amount, currency, shares, net_amount, fees, retentions, isin, ticker, asset_contract_address, name) "
            "VALUES (?, 'buy-btc', ?, NULL, 'REAL', 'CRYPTO', 'BUY', ?, '100', 'EUR', '1', '100', '0', '0', NULL, 'BTC', NULL, 'Bitcoin')",
            (str(uuid4()), str(entity_id), "2024-01-01T12:00:00"),
        )
        conn.execute(
            "INSERT INTO investment_transactions "
            "(id, ref, entity_id, entity_account_id, source, product_type, type, date, amount, currency, shares, net_amount, fees, retentions, isin, ticker, asset_contract_address, name) "
            "VALUES (?, 'sell-btc', ?, NULL, 'REAL', 'CRYPTO', 'SELL', ?, '120', 'EUR', '1', '120', '0', '0', NULL, 'BTC', NULL, 'Bitcoin')",
            (str(uuid4()), str(entity_id), "2024-06-01T12:00:00"),
        )
        conn.execute(
            "INSERT INTO sys_config (key, value) VALUES ('last_update', 'version-1')"
        )
        conn.commit()

        result = await _use_case(repository).execute(
            GainsTimelineQuery(
                assets=[GainsAssetFilter(product_type=ProductType.CRYPTO)],
                entities=[entity_id],
            )
        )

        assert result.points[0].date == date(2024, 1, 1)
        assert result.points[-1].date == date.today() - timedelta(days=1)
        by_day = {point.date: point.metrics for point in result.points}
        assert by_day[date(2024, 1, 1)].value == Dezimal(100)
        assert by_day[date(2024, 1, 1)].gain == Dezimal(0)
        assert by_day[date(2024, 6, 1)].value == Dezimal(0)
        assert by_day[date(2024, 6, 1)].net_contributions == Dezimal(-20)
        assert by_day[date(2024, 6, 1)].gain == Dezimal(20)
        assert by_day[date(2024, 6, 2)].value == Dezimal(0)
        assert by_day[date(2024, 6, 2)].gain == Dezimal(20)
        assert result.quality == GainsQuality.ESTIMATED

    @pytest.mark.asyncio
    async def test_hand_entered_buy_is_closed_by_the_reported_sell(self, setup):
        repository, conn = setup
        entity_id = uuid4()
        account_id = uuid4()
        conn.execute(
            "INSERT INTO entity_accounts (id, entity_id, deleted_at) VALUES (?, ?, NULL)",
            (str(account_id), str(entity_id)),
        )
        conn.execute(
            "INSERT INTO investment_transactions "
            "(id, ref, entity_id, entity_account_id, source, product_type, type, date, amount, currency, shares, net_amount, fees, retentions, isin, ticker, asset_contract_address, name) "
            "VALUES (?, 'manual-buy', ?, NULL, 'MANUAL', 'STOCK_ETF', 'BUY', ?, '2165.12', 'EUR', '3184', '2165.12', '0', '0', 'ES0162600003', NULL, NULL, 'Duro Felguera')",
            (str(uuid4()), str(entity_id), "2024-01-01T12:00:00"),
        )
        conn.execute(
            "INSERT INTO investment_transactions "
            "(id, ref, entity_id, entity_account_id, source, product_type, type, date, amount, currency, shares, net_amount, fees, retentions, isin, ticker, asset_contract_address, name) "
            "VALUES (?, 'reported-sell', ?, ?, 'REAL', 'STOCK_ETF', 'SELL', ?, '2228.80', 'EUR', '3184', '2228.80', '0', '0', 'ES0162600003', NULL, NULL, 'DURO FELGUERA')",
            (str(uuid4()), str(entity_id), str(account_id), "2024-06-01T12:00:00"),
        )
        conn.execute(
            "INSERT INTO sys_config (key, value) VALUES ('last_update', 'version-1')"
        )
        conn.commit()

        result = await _use_case(repository).execute(
            GainsTimelineQuery(
                assets=[GainsAssetFilter(product_type=ProductType.STOCK_ETF)],
                entities=[entity_id],
            )
        )

        by_day = {point.date: point.metrics for point in result.points}
        assert by_day[date(2024, 1, 1)].value == Dezimal("2165.12")
        assert by_day[date(2024, 6, 1)].value == Dezimal(0)
        assert by_day[date.today() - timedelta(days=1)].value == Dezimal(0)

    @pytest.mark.asyncio
    async def test_bounded_range_loads_latest_pre_range_snapshot(self, setup):
        repository, conn = setup
        entity_id = uuid4()
        old_position = _insert_position(conn, entity_id, "2024-01-01")
        in_range_position = _insert_position(conn, entity_id, "2025-06-01")
        conn.execute(
            "INSERT INTO crypto_currency_positions "
            "(id, global_position_id, name, symbol, amount, type, market_value, currency, contract_address) "
            "VALUES (?, ?, 'Bitcoin', 'BTC', '1', 'COIN', '100', 'EUR', NULL)",
            (str(uuid4()), old_position),
        )
        conn.execute(
            "INSERT INTO crypto_currency_positions "
            "(id, global_position_id, name, symbol, amount, type, market_value, currency, contract_address) "
            "VALUES (?, ?, 'Bitcoin', 'BTC', '1', 'COIN', '130', 'EUR', NULL)",
            (str(uuid4()), in_range_position),
        )
        conn.execute(
            "INSERT INTO sys_config (key, value) VALUES ('last_update', 'version-1')"
        )
        conn.commit()

        result = await _use_case(repository).execute(
            GainsTimelineQuery(
                assets=[GainsAssetFilter(product_type=ProductType.CRYPTO)],
                entities=[entity_id],
                from_date=date(2025, 1, 1),
            )
        )

        assert result.points[0].date == date(2025, 1, 1)
        assert result.points[-1].date == date(2025, 6, 1)
        by_day = {point.date: point.metrics for point in result.points}
        assert by_day[date(2025, 1, 1)].value == Dezimal(100)
        assert by_day[date(2025, 1, 1)].gain == Dezimal(0)
        assert by_day[date(2025, 6, 1)].value == Dezimal(130)
        assert by_day[date(2025, 6, 1)].gain == Dezimal(30)
        assert result.opening_value == Dezimal(100)

    @pytest.mark.asyncio
    async def test_scopes_crypto_snapshots_to_wallet_and_excludes_unassigned_flows(
        self, setup
    ):
        repository, conn = setup
        entity_id = uuid4()
        selected_wallet_id = uuid4()
        other_wallet_id = uuid4()
        position_id = _insert_position(conn, entity_id, "2025-01-01")
        for wallet_id, symbol, amount, market_value in (
            (selected_wallet_id, "BTC", "1", "100"),
            (other_wallet_id, "ETH", "2", "200"),
        ):
            conn.execute(
                "INSERT INTO crypto_currency_positions "
                "(id, global_position_id, name, symbol, amount, type, market_value, currency, contract_address, wallet_id) "
                "VALUES (?, ?, ?, ?, ?, 'COIN', ?, 'EUR', NULL, ?)",
                (
                    str(uuid4()),
                    position_id,
                    symbol,
                    symbol,
                    amount,
                    market_value,
                    str(wallet_id),
                ),
            )
        conn.execute(
            "INSERT INTO investment_transactions "
            "(id, ref, entity_id, entity_account_id, source, product_type, type, date, amount, currency, shares, net_amount, fees, retentions, isin, ticker, asset_contract_address, name) "
            "VALUES (?, 'buy-btc', ?, NULL, 'REAL', 'CRYPTO', 'BUY', ?, '50', 'EUR', '0.5', '50', '0', '0', NULL, 'BTC', NULL, 'Bitcoin')",
            (str(uuid4()), str(entity_id), "2025-01-01T12:00:00"),
        )
        conn.execute(
            "INSERT INTO sys_config (key, value) VALUES ('last_update', 'version-1')"
        )
        conn.commit()

        scoped_assets = [
            GainsAssetFilter(
                product_type=ProductType.CRYPTO,
                wallet_ids=[selected_wallet_id],
            )
        ]
        scoped_snapshots = await repository.get_asset_snapshots(
            scoped_assets, [str(entity_id)]
        )
        scoped_flows = await repository.get_flows(scoped_assets, [str(entity_id)])

        assert [
            (value.asset_key, value.wallet_id, value.market_value)
            for value in scoped_snapshots[0].valuations
        ] == [("BTC", selected_wallet_id, Dezimal(100))]
        assert scoped_flows == []

        scoped = await _use_case(repository).execute(
            GainsTimelineQuery(assets=scoped_assets, entities=[entity_id])
        )
        broad = await _use_case(repository).execute(
            GainsTimelineQuery(
                assets=[GainsAssetFilter(product_type=ProductType.CRYPTO)],
                entities=[entity_id],
            )
        )

        assert scoped.points[0].metrics.value == Dezimal(100)
        assert broad.points[0].metrics.value == Dezimal(300)
        assert (
            len(
                await repository.get_flows(
                    [GainsAssetFilter(product_type=ProductType.CRYPTO)],
                    [str(entity_id)],
                )
            )
            == 1
        )

    @pytest.mark.asyncio
    async def test_aggregates_duplicate_market_assets_within_one_snapshot(self, setup):
        repository, conn = setup
        entity_id = uuid4()
        position_id = _insert_position(conn, entity_id, "2025-01-01")
        for amount, market_value in (("1", "100"), ("2", "250")):
            conn.execute(
                "INSERT INTO crypto_currency_positions "
                "(id, global_position_id, name, symbol, amount, type, market_value, currency, contract_address) "
                "VALUES (?, ?, 'Ethereum', 'ETH', ?, 'COIN', ?, 'EUR', NULL)",
                (str(uuid4()), position_id, amount, market_value),
            )
        for shares, market_value, cost_basis in (
            ("1", "100", "90"),
            ("2", "200", "180"),
        ):
            conn.execute(
                "INSERT INTO fund_positions "
                "(id, global_position_id, name, isin, currency, market_value, shares, initial_investment) "
                "VALUES (?, ?, 'Global Fund', 'IE00TEST0001', 'EUR', ?, ?, ?)",
                (str(uuid4()), position_id, market_value, shares, cost_basis),
            )
        conn.execute(
            "INSERT INTO sys_config (key, value) VALUES ('last_update', 'version-1')"
        )
        conn.commit()
        assets = [
            GainsAssetFilter(product_type=ProductType.CRYPTO),
            GainsAssetFilter(product_type=ProductType.FUND),
        ]

        snapshots = await repository.get_asset_snapshots(assets, [str(entity_id)])
        result = await _use_case(repository).execute(
            GainsTimelineQuery(assets=assets, entities=[entity_id])
        )

        valuations = {
            valuation.product_type: valuation for valuation in snapshots[0].valuations
        }
        assert valuations[ProductType.CRYPTO].quantity == Dezimal(3)
        assert valuations[ProductType.CRYPTO].market_value == Dezimal(350)
        assert valuations[ProductType.FUND].quantity == Dezimal(3)
        assert valuations[ProductType.FUND].market_value == Dezimal(300)
        assert valuations[ProductType.FUND].cost_basis == Dezimal(270)
        assert result.points[0].metrics.value == Dezimal(650)

    @pytest.mark.asyncio
    async def test_aggregates_duplicate_market_assets_within_one_batched_import(
        self, setup
    ):
        repository, conn = setup
        entity_id = uuid4()
        import_id = str(uuid4())
        position_ids = [str(uuid4()), str(uuid4())]
        for position_id, market_value, shares, cost_basis in (
            (position_ids[0], "100", "1", "90"),
            (position_ids[1], "200", "2", "180"),
        ):
            conn.execute(
                "INSERT INTO global_positions (id, entity_id, date, source, entity_account_id) "
                "VALUES (?, ?, '2025-01-01T12:00:00', 'MANUAL', NULL)",
                (position_id, str(entity_id)),
            )
            conn.execute(
                "INSERT INTO virtual_data_imports "
                "(id, import_id, global_position_id, source, date, feature, entity_id) "
                "VALUES (?, ?, ?, 'MANUAL', '2025-01-01T12:00:00', 'POSITION', ?)",
                (str(uuid4()), import_id, position_id, str(entity_id)),
            )
            conn.execute(
                "INSERT INTO fund_positions "
                "(id, global_position_id, name, isin, currency, market_value, shares, initial_investment) "
                "VALUES (?, ?, 'Global Fund', 'IE00TEST0001', 'EUR', ?, ?, ?)",
                (str(uuid4()), position_id, market_value, shares, cost_basis),
            )
        conn.commit()

        snapshots = await repository.get_asset_snapshots(
            [GainsAssetFilter(product_type=ProductType.FUND)], [str(entity_id)]
        )

        assert len(snapshots) == 1
        assert len(snapshots[0].valuations) == 1
        valuation = snapshots[0].valuations[0]
        assert valuation.market_value == Dezimal(300)
        assert valuation.quantity == Dezimal(3)
        assert valuation.cost_basis == Dezimal(270)

    @pytest.mark.asyncio
    async def test_projects_fund_portfolio_and_stock_equity_type_metadata(self, setup):
        repository, conn = setup
        entity_id = uuid4()
        position_id = _insert_position(conn, entity_id, "2025-01-02")
        portfolio_id = str(uuid4())
        conn.execute(
            "INSERT INTO fund_portfolios (id, global_position_id, name) VALUES (?, ?, 'Retirement')",
            (portfolio_id, position_id),
        )
        conn.execute(
            "INSERT INTO fund_positions "
            "(id, global_position_id, name, isin, currency, market_value, shares, initial_investment, portfolio_id) "
            "VALUES (?, ?, 'Retirement Fund', 'IE00FUND0001', 'EUR', '100', '1', '100', ?)",
            (str(uuid4()), position_id, portfolio_id),
        )
        conn.execute(
            "INSERT INTO stock_positions "
            "(id, global_position_id, name, ticker, isin, currency, market_value, shares, initial_investment, type) "
            "VALUES (?, ?, 'ETF', 'ETF', 'IE00ETF0001', 'EUR', '200', '1', '200', 'ETF')",
            (str(uuid4()), position_id),
        )
        later_position_id = _insert_position(conn, entity_id, "2025-01-03")
        later_portfolio_id = str(uuid4())
        conn.execute(
            "INSERT INTO fund_portfolios (id, global_position_id, name) VALUES (?, ?, 'Brokerage')",
            (later_portfolio_id, later_position_id),
        )
        conn.execute(
            "INSERT INTO fund_positions "
            "(id, global_position_id, name, isin, currency, market_value, shares, initial_investment, portfolio_id) "
            "VALUES (?, ?, 'Retirement Fund', 'IE00FUND0001', 'EUR', '100', '1', '100', ?)",
            (str(uuid4()), later_position_id, later_portfolio_id),
        )
        conn.execute(
            "INSERT INTO stock_positions "
            "(id, global_position_id, name, ticker, isin, currency, market_value, shares, initial_investment, type) "
            "VALUES (?, ?, 'ETF', 'ETF', 'IE00ETF0001', 'EUR', '200', '1', '200', 'STOCK')",
            (str(uuid4()), later_position_id),
        )
        for product_type, isin, ticker in (
            ("FUND", "IE00FUND0001", None),
            ("STOCK_ETF", "IE00ETF0001", "ETF"),
        ):
            conn.execute(
                "INSERT INTO investment_transactions "
                "(id, ref, entity_id, entity_account_id, source, product_type, type, date, amount, currency, shares, net_amount, fees, retentions, isin, ticker, asset_contract_address, name) "
                "VALUES (?, ?, ?, NULL, 'REAL', ?, 'BUY', '2025-01-01T12:00:00', '100', 'EUR', '1', '100', '0', '0', ?, ?, NULL, 'Investment')",
                (
                    str(uuid4()),
                    str(uuid4()),
                    str(entity_id),
                    product_type,
                    isin,
                    ticker,
                ),
            )
        conn.commit()

        assets = [
            GainsAssetFilter(product_type=ProductType.FUND),
            GainsAssetFilter(product_type=ProductType.STOCK_ETF),
        ]
        snapshots = await repository.get_asset_snapshots(assets, [str(entity_id)])
        flows = await repository.get_flows(assets, [str(entity_id)])

        valuations = {
            valuation.product_type: valuation for valuation in snapshots[0].valuations
        }
        flows_by_type = {flow.product_type: flow for flow in flows}
        assert valuations[ProductType.FUND].portfolio_name == "Retirement"
        assert valuations[ProductType.STOCK_ETF].equity_type == EquityType.ETF
        assert flows_by_type[ProductType.FUND].portfolio_name == "Retirement"
        assert flows_by_type[ProductType.STOCK_ETF].equity_type == EquityType.ETF

    @pytest.mark.asyncio
    async def test_maps_manual_split_price_and_ratio(self, setup):
        repository, conn = setup
        entity_id = uuid4()
        conn.execute(
            "INSERT INTO investment_transactions "
            "(id, ref, entity_id, entity_account_id, source, product_type, type, date, "
            "amount, currency, shares, price, split_ratio, net_amount, fees, retentions, "
            "isin, ticker, asset_contract_address, name) "
            "VALUES (?, ?, ?, NULL, 'REAL', 'STOCK_ETF', 'SPLIT', "
            "'2025-02-14T12:00:00', '25', 'EUR', NULL, '50', '2', '25', '0', '0', "
            "'IE00STOCK0001', NULL, NULL, 'Stock')",
            (str(uuid4()), str(uuid4()), str(entity_id)),
        )
        conn.commit()

        flows = await repository.get_flows(
            [GainsAssetFilter(product_type=ProductType.STOCK_ETF)], [str(entity_id)]
        )

        assert len(flows) == 1
        assert flows[0].price == Dezimal(50)
        assert flows[0].split_ratio == Dezimal(2)

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "pending_buy",
        [
            pytest.param(False, id="split-only"),
            pytest.param(True, id="pending-buy"),
        ],
    )
    async def test_stock_split_reconciles_repository_snapshots(
        self, setup, pending_buy
    ):
        repository, conn = setup
        entity_id = uuid4()
        account_id = uuid4()
        conn.execute(
            "INSERT INTO entity_accounts (id, entity_id, deleted_at) VALUES (?, ?, NULL)",
            (str(account_id), str(entity_id)),
        )
        snapshots = [
            ("2025-01-01", "10", "1000", "1000"),
            ("2025-01-03", "20", "1000", "1000"),
        ]
        if pending_buy:
            snapshots.append(("2025-01-04", "44", "2200", "2200"))
        for day, shares, market_value, initial_investment in snapshots:
            position_id = _insert_position(conn, entity_id, day)
            conn.execute(
                "UPDATE global_positions SET entity_account_id = ? WHERE id = ?",
                (str(account_id), position_id),
            )
            conn.execute(
                "INSERT INTO stock_positions "
                "(id, global_position_id, name, ticker, isin, currency, market_value, "
                "shares, initial_investment, type) "
                "VALUES (?, ?, 'Stock', 'TEST', 'IE00STOCK0001', 'EUR', ?, ?, ?, 'STOCK')",
                (str(uuid4()), position_id, market_value, shares, initial_investment),
            )
        conn.execute(
            "INSERT INTO investment_transactions "
            "(id, ref, entity_id, entity_account_id, source, product_type, type, date, "
            "amount, currency, shares, price, split_ratio, net_amount, fees, retentions, "
            "isin, ticker, asset_contract_address, name) "
            "VALUES (?, 'split', ?, ?, 'REAL', 'STOCK_ETF', 'SPLIT', "
            "'2025-01-03T12:00:00', '0', 'EUR', NULL, NULL, '2', '0', '0', '0', "
            "'IE00STOCK0001', 'TEST', NULL, 'Stock')",
            (str(uuid4()), str(entity_id), str(account_id)),
        )
        if pending_buy:
            conn.execute(
                "INSERT INTO investment_transactions "
                "(id, ref, entity_id, entity_account_id, source, product_type, type, date, "
                "amount, currency, shares, price, split_ratio, net_amount, fees, retentions, "
                "isin, ticker, asset_contract_address, name) "
                "VALUES (?, 'buy', ?, ?, 'REAL', 'STOCK_ETF', 'BUY', "
                "'2025-01-02T12:00:00', '1200', 'EUR', '12', '100', NULL, '1200', '0', '0', "
                "'IE00STOCK0001', 'TEST', NULL, 'Stock')",
                (str(uuid4()), str(entity_id), str(account_id)),
            )
        conn.execute(
            "INSERT INTO sys_config (key, value) VALUES ('last_update', 'version-1')"
        )
        conn.commit()

        result = await _use_case(repository).execute(
            GainsTimelineQuery(
                assets=[GainsAssetFilter(product_type=ProductType.STOCK_ETF)],
                entities=[entity_id],
                from_date=date(2025, 1, 1),
                to_date=date(2025, 1, 4) if pending_buy else date(2025, 1, 3),
            )
        )

        metrics = result.points[-1].metrics
        assert metrics.value == Dezimal(2200 if pending_buy else 1000)
        assert metrics.net_contributions == Dezimal(2200 if pending_buy else 1000)
        assert metrics.gain == Dezimal(0)
        assert result.quality == GainsQuality.COMPLETE

    @pytest.mark.asyncio
    async def test_stock_trade_reconciles_with_single_account_fallback(self, setup):
        repository, conn = setup
        entity_id = uuid4()
        account_id = uuid4()
        conn.execute(
            "INSERT INTO entity_accounts (id, entity_id, deleted_at) VALUES (?, ?, NULL)",
            (str(account_id), str(entity_id)),
        )
        for day, shares, market_value, initial_investment in (
            ("2025-01-01", "10", "1000", "1000"),
            ("2025-01-03", "11", "1100", "1102"),
        ):
            position_id = _insert_position(conn, entity_id, day)
            conn.execute(
                "INSERT INTO stock_positions "
                "(id, global_position_id, name, ticker, isin, currency, market_value, "
                "shares, initial_investment, type) "
                "VALUES (?, ?, 'Stock', 'TEST', 'IE00STOCK0001', 'EUR', ?, ?, ?, 'STOCK')",
                (str(uuid4()), position_id, market_value, shares, initial_investment),
            )
        conn.execute(
            "INSERT INTO investment_transactions "
            "(id, ref, entity_id, entity_account_id, source, product_type, type, date, "
            "amount, currency, shares, price, split_ratio, net_amount, fees, retentions, "
            "isin, ticker, asset_contract_address, name) "
            "VALUES (?, 'buy', ?, ?, 'REAL', 'STOCK_ETF', 'BUY', "
            "'2025-01-02T12:00:00', '102', 'EUR', '1', '102', NULL, '102', '0', '0', "
            "'IE00STOCK0001', 'TEST', NULL, 'Stock')",
            (str(uuid4()), str(entity_id), str(account_id)),
        )
        conn.execute(
            "INSERT INTO sys_config (key, value) VALUES ('last_update', 'version-1')"
        )
        conn.commit()

        result = await _use_case(repository).execute(
            GainsTimelineQuery(
                assets=[GainsAssetFilter(product_type=ProductType.STOCK_ETF)],
                entities=[entity_id],
                from_date=date(2025, 1, 1),
                to_date=date(2025, 1, 3),
            )
        )

        assert result.points[-1].metrics.net_contributions == Dezimal(1102)
        assert result.points[-1].metrics.gain == Dezimal(-2)
        assert result.quality == GainsQuality.COMPLETE

    @pytest.mark.asyncio
    async def test_fund_trade_reconciles_with_single_account_fallback(self, setup):
        repository, conn = setup
        entity_id = uuid4()
        account_id = uuid4()
        conn.execute(
            "INSERT INTO entity_accounts (id, entity_id, deleted_at) VALUES (?, ?, NULL)",
            (str(account_id), str(entity_id)),
        )
        for day, shares, market_value, initial_investment in (
            ("2025-01-01", "10", "1000", "1000"),
            ("2025-01-03", "11", "1100", "1102"),
        ):
            position_id = _insert_position(conn, entity_id, day)
            portfolio_id = str(uuid4())
            conn.execute(
                "INSERT INTO fund_portfolios (id, global_position_id, name) VALUES (?, ?, 'Retirement')",
                (portfolio_id, position_id),
            )
            conn.execute(
                "INSERT INTO fund_positions "
                "(id, global_position_id, name, isin, currency, market_value, shares, initial_investment, portfolio_id) "
                "VALUES (?, ?, 'Fund', 'IE00FUND0001', 'EUR', ?, ?, ?, ?)",
                (
                    str(uuid4()),
                    position_id,
                    market_value,
                    shares,
                    initial_investment,
                    portfolio_id,
                ),
            )
        conn.execute(
            "INSERT INTO investment_transactions "
            "(id, ref, entity_id, entity_account_id, source, product_type, type, date, "
            "amount, currency, shares, net_amount, fees, retentions, isin, ticker, asset_contract_address, name) "
            "VALUES (?, 'buy', ?, ?, 'REAL', 'FUND', 'BUY', '2025-01-02T12:00:00', "
            "'102', 'EUR', '1', '102', '0', '0', 'IE00FUND0001', NULL, NULL, 'Fund')",
            (str(uuid4()), str(entity_id), str(account_id)),
        )
        conn.execute(
            "INSERT INTO sys_config (key, value) VALUES ('last_update', 'version-1')"
        )
        conn.commit()

        result = await _use_case(repository).execute(
            GainsTimelineQuery(
                assets=[
                    GainsAssetFilter(
                        product_type=ProductType.FUND, portfolio_names=["Retirement"]
                    )
                ],
                entities=[entity_id],
                from_date=date(2025, 1, 1),
                to_date=date(2025, 1, 3),
            )
        )

        assert result.points[-1].metrics.net_contributions == Dezimal(1102)
        assert result.points[-1].metrics.gain == Dezimal(-2)
        assert result.quality == GainsQuality.COMPLETE

    @pytest.mark.asyncio
    async def test_deposit_flow_uses_single_account_fallback(self, setup):
        repository, conn = setup
        entity_id = uuid4()
        account_id = uuid4()
        conn.execute(
            "INSERT INTO entity_accounts (id, entity_id, deleted_at) VALUES (?, ?, NULL)",
            (str(account_id), str(entity_id)),
        )
        position_id = _insert_position(conn, entity_id, "2025-01-01")
        conn.execute(
            "INSERT INTO deposit_positions "
            "(id, global_position_id, name, currency, amount, interest_rate, creation, maturity) "
            "VALUES (?, ?, 'Deposit', 'EUR', '100', '0', '2025-01-01T12:00:00', '2025-01-30')",
            (str(uuid4()), position_id),
        )
        conn.execute(
            "INSERT INTO investment_transactions "
            "(id, ref, entity_id, entity_account_id, source, product_type, type, date, "
            "amount, currency, shares, net_amount, fees, retentions, isin, ticker, asset_contract_address, name) "
            "VALUES (?, 'investment', ?, ?, 'REAL', 'DEPOSIT', 'INVESTMENT', "
            "'2025-01-01T12:00:00', '100', 'EUR', NULL, '100', '0', '0', NULL, NULL, NULL, 'Deposit')",
            (str(uuid4()), str(entity_id), str(account_id)),
        )
        conn.commit()

        flows = await repository.get_flows(
            [GainsAssetFilter(product_type=ProductType.DEPOSIT)], [str(entity_id)]
        )

        assert len(flows) == 1
        assert flows[0].asset_key == "DEPOSIT:2025-01-01:2025-01-30:100:EUR"

    @pytest.mark.asyncio
    async def test_fund_transfer_and_buy_only_count_external_cash(self, setup):
        repository, conn = setup
        entity_id = uuid4()
        account_id = uuid4()
        conn.execute(
            "INSERT INTO entity_accounts (id, entity_id, deleted_at) VALUES (?, ?, NULL)",
            (str(account_id), str(entity_id)),
        )
        snapshots = [
            ("2025-01-01", "100", "1000", "900", "10", "100", "90"),
            ("2025-01-02", "100", "1000", "900", "10", "100", "90"),
            ("2025-01-03", "40", "400", "360", "71", "710", "640"),
        ]
        for (
            day,
            source_shares,
            source_value,
            source_cost,
            target_shares,
            target_value,
            target_cost,
        ) in snapshots:
            position_id = _insert_position(conn, entity_id, day)
            conn.execute(
                "UPDATE global_positions SET entity_account_id = ? WHERE id = ?",
                (str(account_id), position_id),
            )
            for name, isin, shares, value, cost in (
                ("Source", "IE00SRC00001", source_shares, source_value, source_cost),
                ("Target", "IE00DST00001", target_shares, target_value, target_cost),
            ):
                conn.execute(
                    "INSERT INTO fund_positions "
                    "(id, global_position_id, name, isin, currency, market_value, shares, initial_investment, portfolio_id) "
                    "VALUES (?, ?, ?, ?, 'EUR', ?, ?, ?, NULL)",
                    (str(uuid4()), position_id, name, isin, value, shares, cost),
                )
        for ref, transaction_type, isin, amount, shares in (
            ("out", "TRANSFER_OUT", "IE00SRC00001", "600", "60"),
            ("in", "TRANSFER_IN", "IE00DST00001", "600", "60"),
            ("buy", "BUY", "IE00DST00001", "10", "1"),
        ):
            conn.execute(
                "INSERT INTO investment_transactions "
                "(id, ref, entity_id, entity_account_id, source, product_type, type, date, "
                "amount, currency, shares, net_amount, fees, retentions, isin, ticker, asset_contract_address, name) "
                "VALUES (?, ?, ?, ?, 'REAL', 'FUND', ?, '2025-01-02T12:00:00', "
                "?, 'EUR', ?, ?, '0', '0', ?, NULL, NULL, 'Fund')",
                (
                    str(uuid4()),
                    ref,
                    str(entity_id),
                    str(account_id),
                    transaction_type,
                    amount,
                    shares,
                    amount,
                    isin,
                ),
            )
        conn.execute(
            "INSERT INTO sys_config (key, value) VALUES ('last_update', 'version-1')"
        )
        conn.commit()

        result = await _use_case(repository).execute(
            GainsTimelineQuery(
                assets=[GainsAssetFilter(product_type=ProductType.FUND)],
                entities=[entity_id],
                from_date=date(2025, 1, 1),
                to_date=date(2025, 1, 3),
            )
        )

        metrics = result.points[-1].metrics
        assert metrics.value == Dezimal(1110)
        assert metrics.net_contributions == Dezimal(1000)
        assert metrics.gain == Dezimal(110)
        assert metrics.index == Dezimal(100)

    @pytest.mark.asyncio
    async def test_bounded_range_carries_unsettled_fund_buy(self, setup):
        repository, conn = setup
        entity_id = uuid4()
        account_id = uuid4()
        conn.execute(
            "INSERT INTO entity_accounts (id, entity_id, deleted_at) VALUES (?, ?, NULL)",
            (str(account_id), str(entity_id)),
        )
        for day, shares, market_value, initial_investment in (
            ("2025-01-01", "10", "1000", "1000"),
            ("2025-01-03", "10", "1000", "1000"),
            ("2025-01-05", "11", "1100", "1102"),
        ):
            position_id = _insert_position(conn, entity_id, day)
            conn.execute(
                "UPDATE global_positions SET entity_account_id = ? WHERE id = ?",
                (str(account_id), position_id),
            )
            conn.execute(
                "INSERT INTO fund_positions "
                "(id, global_position_id, name, isin, currency, market_value, shares, initial_investment, portfolio_id) "
                "VALUES (?, ?, 'Fund', 'IE00FUND0001', 'EUR', ?, ?, ?, NULL)",
                (str(uuid4()), position_id, market_value, shares, initial_investment),
            )
        conn.execute(
            "INSERT INTO investment_transactions "
            "(id, ref, entity_id, entity_account_id, source, product_type, type, date, "
            "amount, currency, shares, net_amount, fees, retentions, isin, ticker, asset_contract_address, name) "
            "VALUES (?, 'buy', ?, ?, 'REAL', 'FUND', 'BUY', '2025-01-02T12:00:00', "
            "'102', 'EUR', '1', '102', '0', '0', 'IE00FUND0001', NULL, NULL, 'Fund')",
            (str(uuid4()), str(entity_id), str(account_id)),
        )
        conn.execute(
            "INSERT INTO sys_config (key, value) VALUES ('last_update', 'version-1')"
        )
        conn.commit()

        result = await _use_case(repository).execute(
            GainsTimelineQuery(
                assets=[GainsAssetFilter(product_type=ProductType.FUND)],
                entities=[entity_id],
                from_date=date(2025, 1, 4),
                to_date=date(2025, 1, 5),
            )
        )

        assert result.opening_value == Dezimal(1000)
        assert result.points[-1].metrics.net_contributions == Dezimal(102)
        assert result.points[-1].metrics.gain == Dezimal(-2)

    @pytest.mark.asyncio
    async def test_stock_round_trip_is_booked_once_the_position_confirms_it(
        self, setup
    ):
        repository, conn = setup
        entity_id = uuid4()
        for day, market_value in (
            ("2025-01-01", "1000"),
            ("2025-01-11", "1000"),
            ("2025-03-02", "1100"),
        ):
            position_id = _insert_position(conn, entity_id, day)
            conn.execute(
                "INSERT INTO stock_positions "
                "(id, global_position_id, name, ticker, isin, currency, market_value, "
                "shares, initial_investment, type) "
                "VALUES (?, ?, 'Stock', 'TEST', 'IE00STOCK0001', 'EUR', ?, '10', '1000', 'STOCK')",
                (str(uuid4()), position_id, market_value),
            )
        for ref, transaction_type, day, amount, shares, price in (
            ("buy", "BUY", "2025-01-05", "500", "5", "100"),
            ("sell", "SELL", "2025-01-06", "550", "5", "110"),
        ):
            conn.execute(
                "INSERT INTO investment_transactions "
                "(id, ref, entity_id, entity_account_id, source, product_type, type, date, "
                "amount, currency, shares, price, split_ratio, net_amount, fees, retentions, "
                "isin, ticker, asset_contract_address, name) "
                "VALUES (?, ?, ?, NULL, 'REAL', 'STOCK_ETF', ?, ?, ?, 'EUR', ?, ?, NULL, ?, "
                "'0', '0', 'IE00STOCK0001', 'TEST', NULL, 'Stock')",
                (
                    str(uuid4()),
                    ref,
                    str(entity_id),
                    transaction_type,
                    f"{day}T12:00:00",
                    amount,
                    shares,
                    price,
                    amount,
                ),
            )
        conn.execute(
            "INSERT INTO sys_config (key, value) VALUES ('last_update', 'version-1')"
        )
        conn.commit()

        result = await _use_case(repository).execute(
            GainsTimelineQuery(
                assets=[GainsAssetFilter(product_type=ProductType.STOCK_ETF)],
                entities=[entity_id],
                to_date=date(2025, 3, 2),
            )
        )

        assert result.points[-1].date == date(2025, 3, 2)
        metrics = result.points[-1].metrics
        assert metrics.value == Dezimal(1100)
        assert metrics.net_contributions == Dezimal(950)
        assert metrics.gain == Dezimal(150)
        assert result.quality == GainsQuality.COMPLETE
        assert result.xirr is not None

    @pytest.mark.asyncio
    async def test_fund_round_trip_is_not_split_by_an_unrelated_change(self, setup):
        repository, conn = setup
        entity_id = uuid4()
        for day, shares, market_value, initial_investment in (
            ("2025-01-01", "10", "1000", "1000"),
            ("2025-01-11", "10", "1000", "1000"),
            ("2025-01-31", "20", "2000", "2000"),
            ("2025-03-02", "20", "2200", "2000"),
        ):
            position_id = _insert_position(conn, entity_id, day)
            conn.execute(
                "INSERT INTO fund_positions "
                "(id, global_position_id, name, isin, currency, market_value, shares, initial_investment, portfolio_id) "
                "VALUES (?, ?, 'Fund', 'IE00FUND0001', 'EUR', ?, ?, ?, NULL)",
                (str(uuid4()), position_id, market_value, shares, initial_investment),
            )
        for ref, transaction_type, day, amount in (
            ("buy", "BUY", "2025-01-05", "500"),
            ("sell", "SELL", "2025-01-06", "550"),
        ):
            conn.execute(
                "INSERT INTO investment_transactions "
                "(id, ref, entity_id, entity_account_id, source, product_type, type, date, "
                "amount, currency, shares, net_amount, fees, retentions, isin, ticker, asset_contract_address, name) "
                "VALUES (?, ?, ?, NULL, 'REAL', 'FUND', ?, ?, ?, 'EUR', '5', ?, '0', '0', "
                "'IE00FUND0001', NULL, NULL, 'Fund')",
                (
                    str(uuid4()),
                    ref,
                    str(entity_id),
                    transaction_type,
                    f"{day}T12:00:00",
                    amount,
                    amount,
                ),
            )
        conn.execute(
            "INSERT INTO sys_config (key, value) VALUES ('last_update', 'version-1')"
        )
        conn.commit()

        result = await _use_case(repository).execute(
            GainsTimelineQuery(
                assets=[GainsAssetFilter(product_type=ProductType.FUND)],
                entities=[entity_id],
                to_date=date(2025, 3, 2),
            )
        )

        by_day = {point.date: point.metrics for point in result.points}
        assert by_day[date(2025, 1, 31)].net_contributions == Dezimal(1950)
        assert result.points[-1].date == date(2025, 3, 2)
        assert by_day[date(2025, 3, 2)].gain == Dezimal(250)
        assert result.quality == GainsQuality.ESTIMATED
        assert result.xirr is not None

    @pytest.mark.asyncio
    async def test_split_ratios_are_available_without_entity_filter(self, setup):
        repository, conn = setup
        split_entity_id = uuid4()
        conn.execute(
            "INSERT INTO investment_transactions "
            "(id, ref, entity_id, entity_account_id, source, product_type, type, date, "
            "amount, currency, shares, price, split_ratio, net_amount, fees, retentions, "
            "isin, ticker, asset_contract_address, name) "
            "VALUES (?, ?, ?, NULL, 'REAL', 'STOCK_ETF', 'SPLIT', "
            "'2025-02-14T12:00:00', '0', 'EUR', NULL, '0', '2', '0', '0', '0', "
            "'IE00STOCK0001', NULL, NULL, 'Stock')",
            (str(uuid4()), str(uuid4()), str(split_entity_id)),
        )
        conn.commit()

        selected_entity_flows = await repository.get_flows(
            [GainsAssetFilter(product_type=ProductType.STOCK_ETF)], [str(uuid4())]
        )
        split_ratios = await repository.get_split_ratios(
            [GainsAssetFilter(product_type=ProductType.STOCK_ETF)]
        )

        assert selected_entity_flows == []
        assert len(split_ratios) == 1
        assert split_ratios[0].asset_key == "IE00STOCK0001"
        assert split_ratios[0].ratio == Dezimal(2)

    @pytest.mark.asyncio
    async def test_fund_flow_portfolio_is_resolved_per_currency(self, setup):
        repository, conn = setup
        entity_id = uuid4()
        position_id = _insert_position(conn, entity_id, "2025-01-02")
        portfolio_id = str(uuid4())
        conn.execute(
            "INSERT INTO fund_portfolios (id, global_position_id, name) VALUES (?, ?, 'goifolio')",
            (portfolio_id, position_id),
        )
        conn.execute(
            "INSERT INTO fund_positions "
            "(id, global_position_id, name, isin, currency, market_value, shares, initial_investment, portfolio_id) "
            "VALUES (?, ?, 'Vangoi', 'IE00FUND0001', 'EUR', '650', '10', '600', ?)",
            (str(uuid4()), position_id, portfolio_id),
        )
        conn.execute(
            "INSERT INTO fund_positions "
            "(id, global_position_id, name, isin, currency, market_value, shares, initial_investment, portfolio_id) "
            "VALUES (?, ?, 'Vangoi', 'IE00FUND0001', 'GBP', '600', '500', '500', NULL)",
            (str(uuid4()), position_id),
        )
        for currency, amount in (("EUR", "600"), ("GBP", "32350")):
            conn.execute(
                "INSERT INTO investment_transactions "
                "(id, ref, entity_id, entity_account_id, source, product_type, type, date, amount, currency, shares, net_amount, fees, retentions, isin, ticker, asset_contract_address, name) "
                "VALUES (?, ?, ?, NULL, 'REAL', 'FUND', 'BUY', '2025-01-01T12:00:00', ?, ?, '1', ?, '0', '0', 'IE00FUND0001', NULL, NULL, 'Vangoi')",
                (str(uuid4()), str(uuid4()), str(entity_id), amount, currency, amount),
            )
        conn.commit()

        flows = await repository.get_flows(
            [GainsAssetFilter(product_type=ProductType.FUND)], [str(entity_id)]
        )

        by_currency = {flow.currency: flow for flow in flows}
        assert by_currency["EUR"].portfolio_name == "goifolio"
        assert by_currency["GBP"].portfolio_name is None

    @pytest.mark.asyncio
    @pytest.mark.parametrize("seed", range(6))
    async def test_flows_take_what_they_miss_from_the_nearest_snapshot(
        self, setup, seed
    ):
        """The first one from the day of the movement on, and otherwise the last
        before it, however many times the holding changed portfolio or type."""
        repository, conn = setup
        random = Random(seed)
        entity_id = uuid4()
        start = date(2025, 1, 1)
        seen: dict[str, dict[str, str | None]] = {"FUND": {}, "STOCK_ETF": {}}
        for offset in sorted(random.sample(range(5, 55), 25)):
            day = (start + timedelta(days=offset)).isoformat()
            position_id = _insert_position(conn, entity_id, day)
            portfolio = random.choice(["Long-term", "Long-term", "Short-term", None])
            portfolio_id = str(uuid4()) if portfolio else None
            if portfolio:
                conn.execute(
                    "INSERT INTO fund_portfolios (id, global_position_id, name) "
                    "VALUES (?, ?, ?)",
                    (portfolio_id, position_id, portfolio),
                )
            conn.execute(
                "INSERT INTO fund_positions (id, global_position_id, name, isin, "
                "currency, market_value, shares, initial_investment, portfolio_id) "
                "VALUES (?, ?, 'Fund', 'IE00FUND0001', 'EUR', '10', '1', '10', ?)",
                (str(uuid4()), position_id, portfolio_id),
            )
            equity_type = random.choice(["STOCK", "STOCK", "ETF", None])
            conn.execute(
                "INSERT INTO stock_positions (id, global_position_id, name, isin, "
                "currency, market_value, shares, initial_investment, type) "
                "VALUES (?, ?, 'Stock', 'IE00STOCK001', 'EUR', '10', '1', '10', ?)",
                (str(uuid4()), position_id, equity_type),
            )
            seen["FUND"][day] = portfolio
            seen["STOCK_ETF"][day] = equity_type
        for offset in range(60):
            for product_type, isin in (
                ("FUND", "IE00FUND0001"),
                ("STOCK_ETF", "IE00STOCK001"),
            ):
                _investment_tx(
                    conn,
                    entity_id,
                    "BUY",
                    f"{start + timedelta(days=offset)}T12:00:00",
                    "10",
                    shares="1",
                    product_type=product_type,
                    source="REAL",
                    isin=isin,
                )
        conn.commit()

        def nearest(by_day, day):
            later = [other for other in by_day if other >= day]
            earlier = [other for other in by_day if other < day]
            found = by_day[min(later)] if later else None
            return found or (by_day[max(earlier)] if earlier else None)

        def nearest_type(by_day, day):
            later = [other for other in by_day if other >= day]
            return (by_day[min(later)] if later else None) or by_day[max(by_day)]

        flows = await repository.get_flows(
            [
                GainsAssetFilter(product_type=ProductType.FUND),
                GainsAssetFilter(product_type=ProductType.STOCK_ETF),
            ],
            [str(entity_id)],
        )

        assert len(flows) == 120
        assert [flow.moment for flow in flows] == sorted(flow.moment for flow in flows)
        for flow in flows:
            day = flow.moment.date().isoformat()
            if flow.product_type == ProductType.FUND:
                assert flow.portfolio_name == nearest(seen["FUND"], day)
            else:
                kind = nearest_type(seen["STOCK_ETF"], day)
                assert flow.equity_type == (EquityType(kind) if kind else None)

    @pytest.mark.asyncio
    async def test_fund_flow_portfolio_is_left_unset_when_the_asset_is_ambiguous(
        self, setup
    ):
        repository, conn = setup
        entity_id = uuid4()
        position_id = _insert_position(conn, entity_id, "2025-01-02")
        portfolio_id = str(uuid4())
        other_portfolio_id = str(uuid4())
        conn.execute(
            "INSERT INTO fund_portfolios (id, global_position_id, name) VALUES (?, ?, 'goifolio')",
            (portfolio_id, position_id),
        )
        conn.execute(
            "INSERT INTO fund_portfolios (id, global_position_id, name) VALUES (?, ?, 'other')",
            (other_portfolio_id, position_id),
        )
        conn.execute(
            "INSERT INTO fund_positions "
            "(id, global_position_id, name, isin, currency, market_value, shares, initial_investment, portfolio_id) "
            "VALUES (?, ?, 'Vangoi', 'IE00FUND0001', 'EUR', '650', '10', '600', ?)",
            (str(uuid4()), position_id, portfolio_id),
        )
        conn.execute(
            "INSERT INTO fund_positions "
            "(id, global_position_id, name, isin, currency, market_value, shares, initial_investment, portfolio_id) "
            "VALUES (?, ?, 'Vangoi', 'IE00FUND0001', 'EUR', '600', '500', '500', ?)",
            (str(uuid4()), position_id, other_portfolio_id),
        )
        conn.execute(
            "INSERT INTO investment_transactions "
            "(id, ref, entity_id, entity_account_id, source, product_type, type, date, amount, currency, shares, net_amount, fees, retentions, isin, ticker, asset_contract_address, name) "
            "VALUES (?, ?, ?, NULL, 'REAL', 'FUND', 'SELL', '2025-01-01T12:00:00', '32350', 'EUR', '1', '32350', '0', '0', 'IE00FUND0001', NULL, NULL, 'Vangoi')",
            (str(uuid4()), str(uuid4()), str(entity_id)),
        )
        conn.commit()

        flows = await repository.get_flows(
            [GainsAssetFilter(product_type=ProductType.FUND)], [str(entity_id)]
        )

        assert [flow.portfolio_name for flow in flows] == [None]

    @pytest.mark.asyncio
    async def test_inferring_commodity_flows_normalizes_units_and_keeps_same_type_holdings(
        self, setup
    ):
        repository, conn = setup
        entity_id = uuid4()
        first_position = _insert_position(conn, entity_id, "2025-01-01")
        second_position = _insert_position(conn, entity_id, "2025-01-02")
        for position_id, gold_amount, gold_unit, gold_value in (
            (first_position, "1", "TROY_OUNCE", "100"),
            (second_position, "62.2069536", "GRAM", "200"),
        ):
            conn.execute(
                "INSERT INTO commodity_positions "
                "(id, global_position_id, name, type, currency, market_value, amount, unit, initial_investment) "
                "VALUES (?, ?, 'Gold Coins', 'GOLD', 'EUR', ?, ?, ?, '100')",
                (str(uuid4()), position_id, gold_value, gold_amount, gold_unit),
            )
            for name, value in (("Platinum Coin", "30"), ("Platinum Bar", "70")):
                conn.execute(
                    "INSERT INTO commodity_positions "
                    "(id, global_position_id, name, type, currency, market_value, amount, unit, initial_investment) "
                    "VALUES (?, ?, ?, 'PLATINUM', 'EUR', ?, '1', 'TROY_OUNCE', ?)",
                    (str(uuid4()), position_id, name, value, value),
                )
        conn.execute(
            "INSERT INTO sys_config (key, value) VALUES ('last_update', 'version-1')"
        )
        conn.commit()

        result = await _use_case(repository).execute(
            GainsTimelineQuery(
                assets=[GainsAssetFilter(product_type=ProductType.COMMODITY)],
                entities=[entity_id],
            )
        )
        platinum_result = await _use_case(repository).execute(
            GainsTimelineQuery(
                assets=[
                    GainsAssetFilter(
                        product_type=ProductType.COMMODITY,
                        asset_keys=["PLATINUM"],
                    )
                ],
                entities=[entity_id],
            )
        )

        first_day, second_day = result.points
        assert first_day.metrics.value == Dezimal(200)
        assert first_day.metrics.net_contributions == Dezimal(200)
        assert second_day.metrics.value == Dezimal(300)
        assert second_day.metrics.net_contributions == Dezimal(300)
        assert second_day.metrics.gain == Dezimal(0)
        assert platinum_result.points[-1].metrics.value == Dezimal(100)
        assert platinum_result.points[-1].metrics.net_contributions == Dezimal(100)

    @pytest.mark.asyncio
    async def test_revalues_repository_commodity_snapshots_from_historic_rates(
        self, setup
    ):
        repository, conn = setup
        entity_id = uuid4()
        position_id = _insert_position(conn, entity_id, "2025-01-01")
        conn.execute(
            "INSERT INTO commodity_positions "
            "(id, global_position_id, name, type, currency, market_value, amount, unit, initial_investment) "
            "VALUES (?, ?, 'Gold Coins', 'GOLD', 'EUR', '100', '31.1034768', 'GRAM', '100')",
            (str(uuid4()), position_id),
        )
        conn.execute(
            "INSERT INTO sys_config (key, value) VALUES ('last_update', 'version-1')"
        )
        conn.commit()
        metal = AsyncMock()
        metal.get_price_history.return_value = HistoricMetalRates(
            unit=WeightUnit.TROY_OUNCE,
            days=(date(2025, 1, 1), date(2025, 1, 2)),
            prices={"EUR": (Dezimal(100), Dezimal(120))},
        )

        result = await _use_case(repository, metal).execute(
            GainsTimelineQuery(
                assets=[GainsAssetFilter(product_type=ProductType.COMMODITY)],
                entities=[entity_id],
            )
        )

        by_day = {point.date: point.metrics for point in result.points}
        assert by_day[date(2025, 1, 1)].value == Dezimal(100)
        assert by_day[date(2025, 1, 2)].value == Dezimal(120)
        assert by_day[date(2025, 1, 2)].gain == Dezimal(20)
        metal.get_price_history.assert_awaited_once_with(CommodityType.GOLD)

    @pytest.mark.asyncio
    async def test_commodity_added_below_its_value_enters_without_a_jump(self, setup):
        repository, conn = setup
        entity_id = uuid4()
        holdings = {
            "2025-01-01": [("Silver Bar", "SILVER", "100", "100")],
            "2025-01-02": [
                ("Silver Bar", "SILVER", "100", "100"),
                ("Gold Coin", "GOLD", "150", "100"),
            ],
            "2025-01-03": [
                ("Silver Bar", "SILVER", "100", "100"),
                ("Gold Coin", "GOLD", "175", "100"),
            ],
        }
        for day, entries in holdings.items():
            position_id = _insert_position(conn, entity_id, day)
            for name, commodity, value, cost in entries:
                conn.execute(
                    "INSERT INTO commodity_positions "
                    "(id, global_position_id, name, type, currency, market_value, amount, unit, initial_investment) "
                    "VALUES (?, ?, ?, ?, 'EUR', ?, '1', 'TROY_OUNCE', ?)",
                    (str(uuid4()), position_id, name, commodity, value, cost),
                )
        conn.execute(
            "INSERT INTO sys_config (key, value) VALUES ('last_update', 'version-1')"
        )
        conn.commit()

        result = await _use_case(repository).execute(
            GainsTimelineQuery(
                assets=[GainsAssetFilter(product_type=ProductType.COMMODITY)],
                entities=[entity_id],
            )
        )

        by_day = {point.date: point.metrics for point in result.points}
        added = by_day[date(2025, 1, 2)]
        assert added.value == Dezimal(250)
        assert added.period_return == Dezimal(0)
        assert added.index == by_day[date(2025, 1, 1)].index
        assert added.net_contributions == Dezimal(200)
        assert added.net_return_flows == Dezimal(250)
        assert added.gain == Dezimal(50)
        assert by_day[date(2025, 1, 3)].period_return == Dezimal("0.1")
        assert by_day[date(2025, 1, 3)].gain == Dezimal(75)

    @pytest.mark.asyncio
    async def test_projects_unlinked_fixed_income_settlement(self, setup):
        repository, conn = setup
        entity_id = uuid4()
        conn.execute(
            "INSERT INTO investment_historic "
            "(id, entity_id, entity_account_id, source, product_type, name, effective_maturity, last_tx_date, currency, returned, repaid, interests, fees, retentions, state) "
            "VALUES (?, ?, NULL, 'REAL', 'FACTORING', 'Project', ?, ?, 'EUR', '115', '100', '15', '2', '3', 'COMPLETED')",
            (
                str(uuid4()),
                str(entity_id),
                "2025-01-03T12:00:00",
                "2025-01-03T12:00:00",
            ),
        )
        conn.commit()

        settlements = await repository.get_settlements(
            [GainsAssetFilter(product_type=ProductType.FACTORING)], [str(entity_id)]
        )

        assert len(settlements) == 1
        assert settlements[0].asset_key == "Project"
        assert settlements[0].net_proceeds == Dezimal(110)

    @pytest.mark.asyncio
    async def test_normalizes_mixed_timezone_transaction_timestamps(self, setup):
        repository, conn = setup
        entity_id = uuid4()
        for transaction_date in (
            "2025-01-01T12:00:00",
            "2025-01-02T12:00:00+02:00",
        ):
            conn.execute(
                "INSERT INTO investment_transactions "
                "(id, ref, entity_id, entity_account_id, source, product_type, type, date, amount, currency, shares, net_amount, fees, retentions, isin, ticker, asset_contract_address, name) "
                "VALUES (?, ?, ?, NULL, 'REAL', 'CRYPTO', 'BUY', ?, '100', 'EUR', '1', '100', '0', '0', NULL, 'BTC', NULL, 'Bitcoin')",
                (str(uuid4()), str(uuid4()), str(entity_id), transaction_date),
            )
        conn.commit()

        flows = await repository.get_flows(
            [GainsAssetFilter(product_type=ProductType.CRYPTO)], [str(entity_id)]
        )

        assert all(flow.moment.tzinfo is not None for flow in flows)
        assert sorted(flow.moment for flow in flows)

    @pytest.mark.asyncio
    async def test_maps_aggregated_deposit_transactions_to_one_lifecycle(self, setup):
        repository, conn = setup
        entity_id = uuid4()
        position_id = _insert_position(conn, entity_id, "2025-01-01")
        conn.execute(
            "INSERT INTO deposit_positions "
            "(id, global_position_id, name, currency, amount, interest_rate, creation, maturity) "
            "VALUES (?, ?, 'Deposit', 'EUR', '5000', '0.02', '2025-01-01T00:00:00', '2025-02-01')",
            (str(uuid4()), position_id),
        )
        for transaction_type, transaction_date in (
            ("INVESTMENT", "2025-01-01T12:00:00"),
            ("REPAYMENT", "2025-02-01T12:00:00"),
            ("INTEREST", "2025-02-01T12:00:00"),
        ):
            conn.execute(
                "INSERT INTO investment_transactions "
                "(id, ref, entity_id, entity_account_id, source, product_type, type, date, amount, currency, shares, net_amount, fees, retentions, isin, ticker, asset_contract_address, name) "
                "VALUES (?, ?, ?, NULL, 'REAL', 'DEPOSIT', ?, ?, '1000', 'EUR', NULL, '1000', '0', '0', NULL, NULL, NULL, 'Provider operation')",
                (
                    str(uuid4()),
                    str(uuid4()),
                    str(entity_id),
                    transaction_type,
                    transaction_date,
                ),
            )
        conn.commit()

        flows = await repository.get_flows(
            [GainsAssetFilter(product_type=ProductType.DEPOSIT)], [str(entity_id)]
        )

        assert {flow.asset_key for flow in flows} == {
            "DEPOSIT:2025-01-01:2025-02-01:5000:EUR"
        }

    @pytest.mark.asyncio
    async def test_deduplicates_identical_real_factoring_flows(self, setup):
        repository, conn = setup
        entity_id = uuid4()
        for reference in ("provider-ref-1", "provider-ref-2"):
            conn.execute(
                "INSERT INTO investment_transactions "
                "(id, ref, entity_id, entity_account_id, source, product_type, type, date, amount, currency, shares, net_amount, fees, retentions, isin, ticker, asset_contract_address, name) "
                "VALUES (?, ?, ?, NULL, 'REAL', 'FACTORING', 'REPAYMENT', '2025-01-02T00:00:00', '100', 'EUR', NULL, '100', '0', '0', NULL, NULL, NULL, 'Project')",
                (str(uuid4()), reference, str(entity_id)),
            )
        conn.commit()

        flows = await repository.get_flows(
            [GainsAssetFilter(product_type=ProductType.FACTORING)], [str(entity_id)]
        )

        assert len(flows) == 1
        assert flows[0].amount == Dezimal(100)

    @pytest.mark.asyncio
    @pytest.mark.parametrize("prices", [None, {"2025-01-01": "100"}])
    @pytest.mark.parametrize("shares", ["10", "0", None])
    async def test_a_dividend_counts_the_same_without_its_shares(
        self, setup, shares, prices
    ):
        repository, conn = setup
        entity_id = uuid4()

        def add(tx_type, day, amount, shares, retentions="0"):
            _investment_tx(
                conn,
                entity_id,
                tx_type,
                day,
                amount,
                shares=shares,
                retentions=retentions,
                source="REAL",
            )

        add("BUY", "2025-01-01", "1000", "10")
        add("DIVIDEND", "2025-01-10", "50", shares, retentions="10")
        add("SELL", "2025-01-20", "400", "4")
        for day, held in (("01", 10), ("05", 10), ("15", 10), ("25", 6)):
            position_id = _insert_position(conn, entity_id, f"2025-01-{day}")
            _stock_holding(
                conn, position_id, str(held), str(held * 100), str(held * 100)
            )
        conn.commit()

        result = await _use_case(
            repository, history_provider=_price_history(prices) if prices else None
        ).execute(_stock_query([entity_id]))

        by_day = _by_day(result)
        assert by_day[date(2025, 1, 9)].gain == Dezimal(0)
        paid = by_day[date(2025, 1, 10)]
        assert paid.gain == Dezimal(40)
        assert paid.period_return == Dezimal("0.04")
        last = by_day[date(2025, 1, 25)]
        assert last.value == Dezimal(600)
        assert last.gain == Dezimal(40)
        assert last.index == Dezimal(104)
        assert result.quality == GainsQuality.COMPLETE
        assert result.warnings == []


def _stock_query(entity_ids):
    return GainsTimelineQuery(
        assets=[GainsAssetFilter(product_type=ProductType.STOCK_ETF)],
        entities=list(entity_ids),
    )


def _by_day(timeline):
    return {point.date: point.metrics for point in timeline.points}


def _settled_manual_factoring(conn, entity_id):
    """A manual invoice added on 01-20 (started 01-10) and settled on 03-12,
    removed from the position by the 03-15 save."""
    added = _virtual_batch(conn, "2025-01-20", [entity_id])
    conn.execute(
        "INSERT INTO factoring_positions "
        "(id, global_position_id, name, currency, amount, interest_rate, start, maturity) "
        "VALUES (?, ?, 'Invoice 7', 'EUR', '1000', '0.10', ?, '2025-03-10')",
        (str(uuid4()), added[entity_id], "2025-01-10T00:00:00"),
    )
    tx_ids = [
        _investment_tx(
            conn,
            entity_id,
            "INVESTMENT",
            "2025-01-10T00:00:00",
            "1000",
            product_type="FACTORING",
            name="Invoice 7",
        )
    ]
    for tx_type, amount, retentions in (
        ("REPAYMENT", "1000", "0"),
        ("INTEREST", "16.44", "3.12"),
    ):
        tx_ids.append(
            _investment_tx(
                conn,
                entity_id,
                tx_type,
                "2025-03-12T00:00:00",
                amount,
                product_type="FACTORING",
                name="Invoice 7",
                retentions=retentions,
                ref=f"manual-settlement-{uuid4().hex}",
            )
        )
    historic_id = str(uuid4())
    conn.execute(
        "INSERT INTO investment_historic "
        "(id, entity_id, entity_account_id, source, product_type, name, effective_maturity, "
        "last_tx_date, currency, returned, repaid, interests, fees, retentions, state) "
        "VALUES (?, ?, NULL, 'MANUAL', 'FACTORING', 'Invoice 7', ?, ?, 'EUR', "
        "'1016.44', '1000', '16.44', '0', '3.12', 'COMPLETED')",
        (historic_id, str(entity_id), "2025-03-12T00:00:00", "2025-03-12T00:00:00"),
    )
    for tx_id in tx_ids:
        conn.execute(
            "INSERT INTO investment_historic_txs (tx_id, historic_entry_id) VALUES (?, ?)",
            (tx_id, historic_id),
        )
    _virtual_batch(conn, "2025-03-15", [entity_id])


class TestCoinsPaidInAnotherCurrency:
    """An exchange reports a coin in euros whatever it was bought with."""

    _RATES = {"EUR": {"USD": Dezimal("1.25")}, "USD": {"EUR": Dezimal("0.8")}}

    @staticmethod
    def _coin_leg(
        conn,
        entity_id,
        tx_type,
        day,
        amount,
        currency,
        shares="1",
        coin="BTC",
        source="REAL",
        at="12:00:00",
    ):
        conn.execute(
            "INSERT INTO investment_transactions "
            "(id, ref, entity_id, entity_account_id, source, product_type, type, date, "
            "amount, currency, shares, net_amount, fees, retentions, isin, ticker, "
            "asset_contract_address, name) "
            "VALUES (?, ?, ?, NULL, ?, 'CRYPTO', ?, ?, ?, ?, ?, ?, '0', '0', NULL, "
            "?, NULL, ?)",
            (
                str(uuid4()),
                uuid4().hex,
                str(entity_id),
                source,
                tx_type,
                f"{day}T{at}",
                amount,
                currency,
                shares,
                amount,
                coin,
                coin,
            ),
        )

    @staticmethod
    def _held(conn, entity_id, day, amount, value, *, currency="EUR", coin="BTC"):
        TestCoinsPaidInAnotherCurrency._coin(
            conn, _insert_position(conn, entity_id, day), amount, value, currency, coin
        )

    @staticmethod
    def _coin(conn, position_id, amount, value, currency="EUR", coin="BTC"):
        conn.execute(
            "INSERT INTO crypto_currency_positions "
            "(id, global_position_id, name, symbol, amount, type, market_value, "
            "currency, contract_address) "
            "VALUES (?, ?, ?, ?, ?, 'NATIVE', ?, ?, NULL)",
            (str(uuid4()), position_id, coin, coin, amount, value, currency),
        )

    async def _timeline(
        self,
        setup,
        entity_id,
        historic=True,
        from_date=None,
        to_date=date(2025, 1, 2),
        coins=None,
        rates=None,
    ):
        repository, conn = setup
        conn.execute("INSERT INTO sys_config (key, value) VALUES ('last_update', '1')")
        conn.commit()
        use_case = _use_case(repository)
        use_case._exchange_rate_storage.get.return_value = rates or self._RATES
        if historic:
            fx = AsyncMock()
            fx.get_historic_rates.return_value = HistoricExchangeRates(
                series={
                    "USD": HistoricExchangeRateSeries(
                        days=(date(2024, 1, 10),),
                        units_per_eur=(Dezimal(2),),
                    )
                }
            )
            use_case._historic_fx_provider = fx
        return await use_case.execute(
            GainsTimelineQuery(
                assets=[
                    GainsAssetFilter(
                        product_type=ProductType.CRYPTO, asset_keys=coins or []
                    )
                ],
                entities=[entity_id],
                from_date=from_date,
                to_date=to_date,
            )
        )

    @pytest.mark.asyncio
    @pytest.mark.parametrize("currency", ["USD", "USDT", "USDC"])
    @pytest.mark.parametrize("from_date", [None, date(2025, 1, 1)])
    async def test_counts_once_at_the_rate_of_the_purchase(
        self, setup, currency, from_date
    ):
        _, conn = setup
        entity_id = uuid4()
        self._coin_leg(conn, entity_id, "BUY", "2024-01-10", "8000", currency)
        self._held(conn, entity_id, "2025-01-01", "1", "50000")
        self._held(conn, entity_id, "2025-01-02", "1", "51000")

        result = await self._timeline(setup, entity_id, from_date=from_date)

        metrics = result.points[-1].metrics
        assert metrics.value == Dezimal(51000)
        assert GainsWarning.FX_AT_CURRENT_RATES not in result.warnings
        assert GainsWarning.UNRECONCILED_FLOWS not in result.warnings
        if from_date is None:
            assert result.points[0].date == date(2024, 1, 10)
            assert metrics.net_contributions == Dezimal(4000)
            assert metrics.gain == Dezimal(47000)
        else:
            assert result.points[0].date == from_date
            assert metrics.period_return == Dezimal("0.02")

    @pytest.mark.asyncio
    async def test_uses_current_rates_without_history_and_says_so(self, setup):
        _, conn = setup
        entity_id = uuid4()
        self._coin_leg(conn, entity_id, "BUY", "2024-01-10", "8000", "USDT")
        self._held(conn, entity_id, "2025-01-02", "1", "50000")

        result = await self._timeline(setup, entity_id, historic=False)

        metrics = result.points[-1].metrics
        assert metrics.value == Dezimal(50000)
        assert metrics.net_contributions == Dezimal(6400)
        assert GainsWarning.FX_AT_CURRENT_RATES in result.warnings

    @pytest.mark.asyncio
    async def test_warns_when_the_rate_is_unknown(self, setup):
        _, conn = setup
        entity_id = uuid4()
        self._coin_leg(conn, entity_id, "BUY", "2024-01-10", "20", "ETH")
        self._held(conn, entity_id, "2025-01-01", "1", "50000")
        self._held(conn, entity_id, "2025-01-02", "1", "51000")

        result = await self._timeline(setup, entity_id)

        metrics = result.points[-1].metrics
        assert metrics.value == Dezimal(51000)
        assert result.quality == GainsQuality.DEGRADED
        assert GainsWarning.UNRECONCILED_FLOWS in result.warnings

    @pytest.mark.asyncio
    async def test_buys_more_with_another_currency_between_snapshots(self, setup):
        _, conn = setup
        entity_id = uuid4()
        self._held(conn, entity_id, "2025-01-01", "1", "50000")
        self._coin_leg(conn, entity_id, "BUY", "2025-01-02", "62500", "USDT")
        self._held(conn, entity_id, "2025-01-02", "2", "101000")

        result = await self._timeline(setup, entity_id, historic=False)

        metrics = result.points[-1].metrics
        assert metrics.value == Dezimal(101000)
        assert metrics.net_contributions == Dezimal(100000)
        assert metrics.gain == Dezimal(1000)

    @pytest.mark.asyncio
    async def test_sold_for_another_currency_before_the_first_snapshot(self, setup):
        _, conn = setup
        entity_id = uuid4()
        self._coin_leg(conn, entity_id, "BUY", "2024-01-10", "5000", "EUR")
        self._coin_leg(conn, entity_id, "SELL", "2024-01-12", "16000", "USDT")

        result = await self._timeline(setup, entity_id)

        metrics = result.points[-1].metrics
        assert metrics.value == Dezimal(0)
        assert metrics.net_contributions == Dezimal(-3000)

    @pytest.mark.asyncio
    async def test_a_dollar_coin_still_held_keeps_its_purchase(self, setup):
        _, conn = setup
        entity_id = uuid4()
        self._coin_leg(
            conn, entity_id, "BUY", "2024-01-10", "1000", "EUR", "2000", coin="USDT"
        )
        for day in ("2025-01-01", "2025-01-02"):
            self._held(conn, entity_id, day, "2000", "1100", coin="USDT")

        metrics = (await self._timeline(setup, entity_id)).points[-1].metrics

        assert metrics.value == Dezimal(1100)
        assert metrics.net_contributions == Dezimal(1000)

    @pytest.mark.asyncio
    @pytest.mark.parametrize("sold_for", ["EUR", "USDT"])
    async def test_a_dollar_coin_sold_before_the_first_snapshot(self, setup, sold_for):
        _, conn = setup
        entity_id = uuid4()
        leg = self._coin_leg
        leg(conn, entity_id, "BUY", "2024-01-10", "5000", "EUR", "10000", coin="USDC")
        amount = "6000" if sold_for == "EUR" else "12000"
        leg(conn, entity_id, "SELL", "2024-01-12", amount, sold_for, "10000", "USDC")
        self._held(conn, entity_id, "2025-01-01", "1", "50000")
        self._held(conn, entity_id, "2025-01-02", "1", "50000")

        result = await self._timeline(setup, entity_id)

        values = {point.date: point.metrics.value for point in result.points}
        assert values[date(2024, 1, 10)] == Dezimal(5000)
        assert values[date(2024, 1, 12)] == Dezimal(0)
        assert result.points[-1].metrics.gain == Dezimal(1000)

    @pytest.mark.asyncio
    @pytest.mark.parametrize("from_date", [None, date(2024, 6, 2), date(2025, 1, 1)])
    async def test_a_coin_the_account_never_shows_is_not_brought_back(
        self, setup, from_date
    ):
        _, conn = setup
        entity_id = uuid4()
        self._coin_leg(conn, entity_id, "BUY", "2023-03-01", "25000", "USDT")
        for day in ("2024-06-01", "2025-01-01", "2025-01-02"):
            self._held(conn, entity_id, day, "1", "1000", coin="ETH")

        result = await self._timeline(setup, entity_id, from_date=from_date)

        assert result.points[-1].metrics.value == Dezimal(1000)

    @pytest.mark.asyncio
    @pytest.mark.parametrize("from_date", [None, date(2025, 1, 1)])
    @pytest.mark.parametrize("coin", ["USDT", "XYZ"])
    async def test_a_coin_held_without_a_price_is_not_gone(
        self, setup, coin, from_date
    ):
        _, conn = setup
        entity_id = uuid4()
        self._coin_leg(conn, entity_id, "BUY", "2024-01-10", "700", "EUR", coin=coin)
        for day in ("2025-01-01", "2025-01-02"):
            self._held(conn, entity_id, day, "1", None, currency=None, coin=coin)

        result = await self._timeline(setup, entity_id, from_date=from_date)

        assert result.points[-1].metrics.value == Dezimal(700)

    @pytest.mark.asyncio
    async def test_other_coins_and_later_legs_do_not_warn(self, setup):
        _, conn = setup
        entity_id = uuid4()
        self._coin_leg(conn, entity_id, "BUY", "2024-01-10", "30000", "EUR")
        self._coin_leg(conn, entity_id, "BUY", "2024-01-10", "1", "ETH", coin="ADA")
        self._coin_leg(conn, entity_id, "BUY", "2025-01-03", "20", "ETH")
        for day, amount in (("2025-01-01", "1"), ("2025-01-03", "2")):
            position_id = _insert_position(conn, entity_id, day)
            self._coin(conn, position_id, amount, "50000")
            self._coin(conn, position_id, "1", "10", coin="ADA")
        rates = {"EUR": {"ETH": Dezimal("0.0005")}, "USD": {"ETH": Dezimal("0.0004")}}

        result = await self._timeline(setup, entity_id, coins=["BTC"], rates=rates)

        assert result.points[-1].metrics.value == Dezimal(50000)
        assert GainsWarning.FX_AT_CURRENT_RATES not in result.warnings

    @pytest.mark.asyncio
    @pytest.mark.parametrize("from_date", [None, date(2025, 1, 1)])
    @pytest.mark.parametrize(
        "currency, source", [("USDT", "MANUAL"), ("USDT", "REAL"), ("USD", "REAL")]
    )
    async def test_follows_the_currency_of_the_save_that_shows_it(
        self, setup, currency, source, from_date
    ):
        _, conn = setup
        entity_id = uuid4()
        for day, amount, value, valued_in in (
            ("2024-06-01", "1", "25000", "USD"),
            ("2025-01-01", "1", "20000", "EUR"),
            ("2025-01-04", "2", "40000", "EUR"),
        ):
            if source == "MANUAL":
                position_id = _virtual_batch(conn, day, [entity_id])[entity_id]
            else:
                position_id = _insert_position(conn, entity_id, day)
            self._coin(conn, position_id, amount, value, valued_in)
        self._coin_leg(
            conn, entity_id, "BUY", "2025-01-02", "25000", currency, source=source
        )
        rates = {
            "EUR": {"USD": Dezimal("1.25"), "USDT": Dezimal("1.25")},
            "USD": {"EUR": Dezimal("0.8"), "USDT": Dezimal(1)},
        }

        result = await self._timeline(
            setup,
            entity_id,
            historic=False,
            from_date=from_date,
            to_date=date(2025, 1, 4),
            rates=rates,
        )

        metrics = result.points[-1].metrics
        assert metrics.value == Dezimal(40000)
        assert metrics.net_contributions == Dezimal(20000 if from_date else 40000)
        assert {point.metrics.value for point in result.points} == {
            Dezimal(20000),
            Dezimal(40000),
        }

    @pytest.mark.asyncio
    @pytest.mark.parametrize("bought_on", ["2024-01-10", "2024-06-01"])
    async def test_a_later_change_of_currency_does_not_reach_back(
        self, setup, bought_on
    ):
        _, conn = setup
        entity_id = uuid4()
        self._coin_leg(conn, entity_id, "BUY", bought_on, "10000", "EUR")
        self._held(conn, entity_id, "2024-06-01", "1", "25000", currency="USD")
        self._held(conn, entity_id, "2025-01-01", "1", "20000")

        result = await self._timeline(setup, entity_id, historic=False)

        values = {point.date: point.metrics.value for point in result.points}
        assert values[date(2024, 6, 1)] == Dezimal(20000)
        assert result.points[-1].metrics.value == Dezimal(20000)

    @pytest.mark.asyncio
    async def test_a_hand_typed_leg_skips_a_holding_no_longer_kept(self, setup):
        _, conn = setup
        entity_id = uuid4()
        by_hand = _virtual_batch(conn, "2023-06-01", [entity_id])[entity_id]
        self._coin(conn, by_hand, "1", "25000", currency="USD")
        self._held(conn, entity_id, "2025-01-01", "1", "50000")
        self._coin_leg(
            conn, entity_id, "BUY", "2025-01-02", "51000", "EUR", source="MANUAL"
        )
        self._held(conn, entity_id, "2025-01-02", "2", "102000")

        result = await self._timeline(
            setup, entity_id, historic=False, from_date=date(2025, 1, 1)
        )

        last, first = result.points[-1].metrics, result.points[0].metrics
        assert last.net_contributions - first.net_contributions == Dezimal(51000)

    @pytest.mark.asyncio
    @pytest.mark.parametrize("currency", ["EUR", "USD", "USDT"])
    @pytest.mark.parametrize("sold", ["MANUAL", "REAL"])
    async def test_a_sale_stays_where_it_was_recorded(self, setup, sold, currency):
        """The save that shows a coin sold out no longer has it, although the
        entity keeps it by hand and in the account at once."""
        _, conn = setup
        entity_id = uuid4()
        amount = "50000" if currency == "EUR" else "62500"
        self._coin_leg(
            conn, entity_id, "SELL", "2025-01-02", amount, currency, source=sold
        )
        for day in ("2025-01-01", "2025-01-02"):
            left = [] if day == "2025-01-02" else [("1", "40000")]
            for source in ("MANUAL", "REAL"):
                if source == "MANUAL":
                    position_id = _virtual_batch(conn, day, [entity_id])[entity_id]
                else:
                    position_id = _insert_position(conn, entity_id, day)
                for amount, value in left if source == sold else [("2", "80000")]:
                    self._coin(conn, position_id, amount, value)

        result = await self._timeline(setup, entity_id, historic=False)

        first, last = result.points[0].metrics, result.points[-1].metrics
        assert last.value == Dezimal(80000)
        assert last.net_contributions - first.net_contributions == Dezimal(-50000)
        assert last.gain - first.gain == Dezimal(10000)

    @pytest.mark.asyncio
    @pytest.mark.parametrize("source", ["MANUAL", "REAL"])
    async def test_a_coin_kept_in_both_currencies_keeps_them_apart(self, setup, source):
        _, conn = setup
        entity_id = uuid4()
        for day, dollars in (("2025-01-01", "1"), ("2025-01-02", "2")):
            if source == "MANUAL":
                position_id = _virtual_batch(conn, day, [entity_id])[entity_id]
            else:
                position_id = _insert_position(conn, entity_id, day)
            self._coin(conn, position_id, "1", "20000")
            self._coin(
                conn, position_id, dollars, str(25000 * int(dollars)), currency="USD"
            )
        self._coin_leg(
            conn, entity_id, "BUY", "2025-01-02", "25000", "USD", source=source
        )

        result = await self._timeline(setup, entity_id, historic=False)

        metrics = result.points[-1].metrics
        assert metrics.value == Dezimal(60000)
        assert metrics.net_contributions == Dezimal(60000)
        assert GainsWarning.UNRECONCILED_FLOWS not in result.warnings

    @pytest.mark.asyncio
    async def test_a_coin_bought_back_is_not_closed_by_an_earlier_sale(self, setup):
        """The units sold first came from a deposit the exchange did not record."""
        _, conn = setup
        entity_id = uuid4()
        self._coin_leg(conn, entity_id, "SELL", "2024-01-10", "22000", "USDT")
        self._coin_leg(conn, entity_id, "BUY", "2024-01-12", "12000", "USDT", "0.5")
        for day in ("2025-01-01", "2025-01-02"):
            self._held(conn, entity_id, day, "1", "1000", coin="ETH")

        result = await self._timeline(setup, entity_id)

        assert result.points[-1].metrics.value == Dezimal(1000)
        assert GainsWarning.UNRECONCILED_FLOWS in result.warnings

    @pytest.mark.asyncio
    async def test_a_coin_bought_back_and_sold_again_is_closed(self, setup):
        _, conn = setup
        entity_id = uuid4()
        for tx_type, day, amount, shares in (
            ("SELL", "2024-01-10", "22000", "1"),
            ("BUY", "2024-01-12", "12000", "0.5"),
            ("SELL", "2024-01-14", "14000", "0.5"),
        ):
            self._coin_leg(conn, entity_id, tx_type, day, amount, "USDT", shares)

        metrics = (await self._timeline(setup, entity_id)).points[-1].metrics

        assert metrics.value == Dezimal(0)
        assert metrics.gain == Dezimal(1000)

    @pytest.mark.asyncio
    @pytest.mark.parametrize("currency, rate", [("EUR", 1), ("USD", 2), ("USDT", 2)])
    @pytest.mark.parametrize(
        "legs, shown, contributed, gain",
        [
            # 3 of the 4 bought were moved out, worth 180000 when first seen
            ((("BUY", 4, 80000),), 1, -100000, 160000),
            # 2 more arrived, worth 120000
            ((("BUY", 1, 20000),), 3, 140000, 40000),
            # 2 arrived and 1 was sold before any purchase
            ((("SELL", 1, 20000),), 1, 60000, 0),
            # a deposit whose value the exchange does not know
            ((("TRANSFER_IN", 1, 0),), 1, 60000, 0),
            ((("BUY", 4, 80000),), 4, 80000, 160000),
        ],
    )
    @pytest.mark.parametrize("from_date", [None, date(2024, 6, 1), date(2025, 1, 2)])
    async def test_units_moved_before_the_first_snapshot(
        self, setup, currency, rate, legs, shown, contributed, gain, from_date
    ):
        _, conn = setup
        entity_id = uuid4()
        for tx_type, shares, amount in legs:
            self._coin_leg(
                conn,
                entity_id,
                tx_type,
                "2024-01-10",
                str(amount * rate),
                currency,
                str(shares),
            )
        for day in ("2025-01-01", "2025-01-02", "2025-01-03"):
            self._held(conn, entity_id, day, str(shown), str(60000 * shown))

        result = await self._timeline(
            setup, entity_id, from_date=from_date, to_date=date(2025, 1, 3)
        )

        metrics = result.points[-1].metrics
        assert metrics.value == Dezimal(60000 * shown)
        if from_date is None:
            assert metrics.net_contributions == Dezimal(contributed)
        assert metrics.gain == Dezimal(0 if from_date == date(2025, 1, 2) else gain)

    @pytest.mark.asyncio
    @pytest.mark.parametrize("bought_at", ["09:00:00", "18:00:00"])
    @pytest.mark.parametrize("moved_out", ["0", "1"])
    async def test_a_purchase_on_the_day_of_the_first_snapshot(
        self, setup, bought_at, moved_out
    ):
        _, conn = setup
        entity_id = uuid4()
        self._coin_leg(conn, entity_id, "BUY", "2024-01-10", "40000", "EUR", "2")
        self._coin_leg(
            conn, entity_id, "BUY", "2025-01-01", "50000", "EUR", at=bought_at
        )
        left = 2 - int(moved_out)
        for day, held in (
            ("2025-01-01", left + (bought_at == "09:00:00")),
            ("2025-01-02", left + 1),
        ):
            self._held(conn, entity_id, day, str(held), str(60000 * held))

        result = await self._timeline(setup, entity_id)

        metrics = result.points[-1].metrics
        assert metrics.value == Dezimal(60000 * (left + 1))
        assert metrics.net_contributions == Dezimal(90000 - 60000 * int(moved_out))
        assert metrics.gain == Dezimal(90000)
        assert GainsWarning.UNRECONCILED_FLOWS not in result.warnings

    @pytest.mark.asyncio
    async def test_purchases_made_after_each_snapshot_wait_for_the_next(self, setup):
        _, conn = setup
        entity_id = uuid4()
        self._coin_leg(conn, entity_id, "BUY", "2024-01-10", "20000", "EUR")
        for day in ("2025-01-01", "2025-01-02"):
            self._coin_leg(conn, entity_id, "BUY", day, "50000", "EUR", at="18:00:00")
        for held in (1, 2, 3):
            self._held(
                conn, entity_id, f"2025-01-0{held}", str(held), str(60000 * held)
            )

        result = await self._timeline(setup, entity_id, to_date=date(2025, 1, 3))

        gains = {point.date: point.metrics.gain for point in result.points}
        assert gains[date(2025, 1, 2)] == Dezimal(50000)
        assert gains[date(2025, 1, 3)] == Dezimal(60000)

    @pytest.mark.asyncio
    async def test_a_purchase_between_two_snapshots_of_the_first_day(self, setup):
        _, conn = setup
        entity_id = uuid4()
        self._coin_leg(conn, entity_id, "BUY", "2024-01-10", "20000", "EUR")
        self._coin_leg(
            conn, entity_id, "BUY", "2025-01-01", "50000", "EUR", at="18:00:00"
        )
        self._held(conn, entity_id, "2025-01-01", "1", "60000")
        self._held(conn, entity_id, "2025-01-01", "2", "120000")
        conn.execute(
            "UPDATE global_positions SET date = '2025-01-01T20:00:00' WHERE id IN "
            "(SELECT global_position_id FROM crypto_currency_positions "
            "WHERE amount = '2')"
        )
        self._held(conn, entity_id, "2025-01-02", "2", "120000")

        metrics = (await self._timeline(setup, entity_id)).points[-1].metrics

        assert metrics.value == Dezimal(120000)
        assert metrics.net_contributions == Dezimal(70000)

    @pytest.mark.asyncio
    async def test_shares_bought_that_day_may_settle_later(self, setup):
        repository, conn = setup
        entity_id = uuid4()
        for day, amount in (("2024-01-10", "1000"), ("2025-01-01", "1100")):
            _investment_tx(
                conn,
                entity_id,
                "BUY",
                f"{day}T09:00:00",
                amount,
                shares="10",
                source="REAL",
            )
        for day, shares, value in (
            ("2025-01-01", "10", "1500"),
            ("2025-01-02", "10", "1500"),
            ("2025-01-03", "20", "3200"),
        ):
            _stock_holding(
                conn, _insert_position(conn, entity_id, day), shares, value, None
            )
        conn.commit()

        result = await _use_case(repository).execute(
            GainsTimelineQuery(
                assets=[GainsAssetFilter(product_type=ProductType.STOCK_ETF)],
                entities=[entity_id],
                to_date=date(2025, 1, 3),
            )
        )

        assert result.points[-1].metrics.net_contributions == Dezimal(2100)

    @pytest.mark.asyncio
    @pytest.mark.parametrize("from_date", [None, date(2024, 6, 10)])
    async def test_a_purchase_moved_out_between_snapshots(self, setup, from_date):
        _, conn = setup
        entity_id = uuid4()
        self._coin_leg(conn, entity_id, "BUY", "2024-01-10", "20000", "EUR")
        self._coin_leg(conn, entity_id, "BUY", "2024-06-20", "60000", "EUR")
        for day in ("2024-06-01", "2025-01-01", "2025-01-02"):
            self._held(conn, entity_id, day, "1", "60000")

        result = await self._timeline(setup, entity_id, from_date=from_date)

        metrics = result.points[-1].metrics
        assert metrics.value == Dezimal(60000)
        assert metrics.gain == Dezimal(0 if from_date else 40000)

    @pytest.mark.asyncio
    async def test_a_purchase_while_the_holding_changes_currency(self, setup):
        _, conn = setup
        entity_id = uuid4()
        self._coin_leg(conn, entity_id, "BUY", "2024-01-10", "12500", "USD")
        self._held(conn, entity_id, "2024-06-01", "1", "12500", currency="USD")
        self._coin_leg(conn, entity_id, "BUY", "2024-09-01", "12500", "USDT")
        for day in ("2025-01-01", "2025-01-02"):
            self._held(conn, entity_id, day, "2", "20000")

        result = await self._timeline(setup, entity_id, historic=False)

        metrics = result.points[-1].metrics
        assert metrics.value == Dezimal(20000)
        assert metrics.gain == Dezimal(0)

    @pytest.mark.asyncio
    async def test_a_coin_reported_with_its_cost_contributes_that_cost(self, setup):
        _, conn = setup
        entity_id = uuid4()
        self._coin_leg(conn, entity_id, "BUY", "2024-01-10", "80000", "EUR", "4")
        for day in ("2025-01-01", "2025-01-02"):
            self._held(conn, entity_id, day, "1", "60000")
        conn.execute(
            "INSERT INTO crypto_currency_initial_investments "
            "SELECT id, id, 'EUR', '20000', '20000' FROM crypto_currency_positions"
        )

        metrics = (await self._timeline(setup, entity_id)).points[-1].metrics

        assert metrics.value == Dezimal(60000)
        assert metrics.net_contributions == Dezimal(20000)


class TestManualPositionReconciliation:
    @pytest.mark.asyncio
    async def test_manual_buys_replay_until_the_first_manual_snapshot(self, setup):
        repository, conn = setup
        entity_id = uuid4()
        _investment_tx(conn, entity_id, "BUY", "2025-01-10", "1000", shares="10")
        _investment_tx(conn, entity_id, "BUY", "2025-02-10", "1100", shares="10")
        first = _virtual_batch(conn, "2025-03-01", [entity_id])
        _stock_holding(conn, first[entity_id], "20", "2400", "2100")
        second = _virtual_batch(conn, "2025-04-01", [entity_id])
        _stock_holding(conn, second[entity_id], "20", "2500", "2100")
        conn.commit()
        history = _price_history(
            {"2025-01-10": "100", "2025-02-10": "110", "2025-02-28": "118"}
        )

        result = await _use_case(repository, history_provider=history).execute(
            _stock_query([entity_id])
        )

        by_day = _by_day(result)
        assert result.points[0].date == date(2025, 1, 10)
        assert result.points[-1].date == date(2025, 4, 1)
        assert by_day[date(2025, 1, 10)].value == Dezimal(1000)
        assert by_day[date(2025, 1, 10)].net_contributions == Dezimal(1000)
        assert by_day[date(2025, 2, 28)].value == Dezimal(2360)
        assert by_day[date(2025, 2, 28)].net_contributions == Dezimal(2100)
        assert by_day[date(2025, 3, 1)].value == Dezimal(2400)
        assert by_day[date(2025, 3, 1)].net_contributions == Dezimal(2100)
        assert by_day[date(2025, 3, 1)].period_return == Dezimal(2400) / Dezimal(
            2360
        ) - Dezimal(1)
        assert by_day[date(2025, 4, 1)].value == Dezimal(2500)
        assert by_day[date(2025, 4, 1)].net_contributions == Dezimal(2100)
        assert by_day[date(2025, 4, 1)].gain == Dezimal(400)
        assert GainsWarning.UNRECONCILED_FLOWS not in result.warnings
        assert GainsWarning.INFERRED_FLOWS not in result.warnings

    @pytest.mark.asyncio
    async def test_unexplained_shares_enter_at_market_value_without_a_jump(self, setup):
        repository, conn = setup
        entity_id = uuid4()
        _investment_tx(conn, entity_id, "BUY", "2025-01-10", "8000", shares="80")
        first = _virtual_batch(conn, "2025-03-01", [entity_id])
        _stock_holding(conn, first[entity_id], "120", "14400", "12400")
        conn.commit()
        history = _price_history({"2025-01-10": "100", "2025-02-28": "120"})

        result = await _use_case(repository, history_provider=history).execute(
            _stock_query([entity_id])
        )

        by_day = _by_day(result)
        assert by_day[date(2025, 2, 28)].value == Dezimal(9600)
        assert by_day[date(2025, 2, 28)].net_contributions == Dezimal(8000)
        assert by_day[date(2025, 3, 1)].value == Dezimal(14400)
        assert by_day[date(2025, 3, 1)].period_return == Dezimal(0)
        assert by_day[date(2025, 3, 1)].index == by_day[date(2025, 2, 28)].index
        assert by_day[date(2025, 3, 1)].net_contributions == Dezimal(12400)
        assert by_day[date(2025, 3, 1)].net_return_flows == Dezimal(12800)
        assert by_day[date(2025, 3, 1)].gain == Dezimal(2000)

    @pytest.mark.asyncio
    async def test_purchases_before_and_on_the_first_save_are_both_booked(self, setup):
        repository, conn = setup
        entity_id = uuid4()
        _investment_tx(conn, entity_id, "BUY", "2025-02-10", "3600", shares="80")
        _investment_tx(conn, entity_id, "BUY", "2025-03-01", "2000", shares="40")
        first = _virtual_batch(conn, "2025-03-01", [entity_id])
        _stock_holding(conn, first[entity_id], "120", "6000", "5600")
        later = _virtual_batch(conn, "2025-03-10", [entity_id])
        _stock_holding(conn, later[entity_id], "120", "6300", "5600")
        conn.commit()

        result = await _use_case(repository).execute(_stock_query([entity_id]))

        by_day = _by_day(result)
        assert by_day[date(2025, 2, 28)].net_contributions == Dezimal(3600)
        assert by_day[date(2025, 3, 1)].value == Dezimal(6000)
        assert by_day[date(2025, 3, 1)].net_contributions == Dezimal(5600)
        assert by_day[date(2025, 3, 10)].gain == Dezimal(700)
        assert GainsWarning.UNRECONCILED_FLOWS not in result.warnings
        assert GainsWarning.INFERRED_FLOWS not in result.warnings
        assert result.quality != GainsQuality.DEGRADED

    @pytest.mark.asyncio
    async def test_a_first_save_partly_explained_by_its_day_contributes_its_cost(
        self, setup
    ):
        repository, conn = setup
        entity_id = uuid4()
        _investment_tx(conn, entity_id, "BUY", "2025-03-01", "3600", shares="80")
        first = _virtual_batch(conn, "2025-03-01", [entity_id])
        _stock_holding(conn, first[entity_id], "120", "6000", "6000")
        later = _virtual_batch(conn, "2025-03-10", [entity_id])
        _stock_holding(conn, later[entity_id], "120", "6300", "6000")
        conn.commit()

        result = await _use_case(repository).execute(_stock_query([entity_id]))

        by_day = _by_day(result)
        # the 40 shares no purchase explains cost what the holding says
        assert by_day[date(2025, 3, 1)].net_contributions == Dezimal(6000)
        assert by_day[date(2025, 3, 1)].gain == Dezimal(0)
        # while the purchase below market still counts as a return that day
        assert by_day[date(2025, 3, 1)].net_return_flows == Dezimal(5600)
        assert by_day[date(2025, 3, 10)].gain == Dezimal(300)
        assert result.quality == GainsQuality.ESTIMATED

    @pytest.mark.asyncio
    async def test_later_trades_explain_the_manual_quantity_changes(self, setup):
        repository, conn = setup
        entity_id = uuid4()
        opening = _virtual_batch(conn, "2025-03-01", [entity_id])
        _stock_holding(conn, opening[entity_id], "100", "10000", "10000")
        _investment_tx(conn, entity_id, "BUY", "2025-03-10", "2100", shares="20")
        bought = _virtual_batch(conn, "2025-03-15", [entity_id])
        _stock_holding(conn, bought[entity_id], "120", "12600", "12100")
        _investment_tx(conn, entity_id, "SELL", "2025-04-02", "3300", shares="30")
        sold = _virtual_batch(conn, "2025-04-05", [entity_id])
        _stock_holding(conn, sold[entity_id], "90", "9450", "9075")
        conn.commit()

        result = await _use_case(repository).execute(_stock_query([entity_id]))

        by_day = _by_day(result)
        assert by_day[date(2025, 3, 9)].net_contributions == Dezimal(10000)
        # bought at 105, which is what the rest was worth that day too
        assert by_day[date(2025, 3, 10)].value == Dezimal(12600)
        assert by_day[date(2025, 3, 10)].net_contributions == Dezimal(12100)
        assert by_day[date(2025, 3, 10)].period_return == Dezimal(12600) / Dezimal(
            12100
        ) - Dezimal(1)
        assert by_day[date(2025, 3, 15)].value == Dezimal(12600)
        assert by_day[date(2025, 3, 15)].period_return == Dezimal(0)
        assert by_day[date(2025, 4, 1)].net_contributions == Dezimal(12100)
        assert by_day[date(2025, 4, 2)].value == Dezimal(9900)
        assert by_day[date(2025, 4, 2)].net_contributions == Dezimal(8800)
        assert by_day[date(2025, 4, 5)].value == Dezimal(9450)
        assert by_day[date(2025, 4, 5)].net_contributions == Dezimal(8800)
        assert result.points[-1].date == date(2025, 4, 5)
        assert result.quality == GainsQuality.COMPLETE
        assert result.warnings == []

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "older_shares, older_cash, first_booked",
        [
            ("10", "500", "6100"),
            # equal trades: the save showing one takes the older first
            ("20", "1000", "6000"),
        ],
    )
    async def test_a_trade_remembered_later_is_booked_by_the_save_showing_it(
        self, setup, older_shares, older_cash, first_booked
    ):
        repository, conn = setup
        entity_id = uuid4()
        opening = _virtual_batch(conn, "2025-03-01", [entity_id])
        _stock_holding(conn, opening[entity_id], "100", "5000", "5000")
        # bought on 03-19 and saved the next day
        _investment_tx(conn, entity_id, "BUY", "2025-03-19", "1100", shares="20")
        bought = _virtual_batch(conn, "2025-03-20", [entity_id])
        _stock_holding(conn, bought[entity_id], "120", "6200", "6100")
        # a purchase of 03-14 remembered and saved on 03-21
        _investment_tx(
            conn, entity_id, "BUY", "2025-03-14", older_cash, shares=older_shares
        )
        held = str(120 + int(older_shares))
        remembered = _virtual_batch(conn, "2025-03-21", [entity_id])
        _stock_holding(
            conn,
            remembered[entity_id],
            held,
            str(int(held) * 50),
            str(6100 + int(older_cash)),
        )
        conn.commit()

        result = await _use_case(repository).execute(_stock_query([entity_id]))

        by_day = _by_day(result)
        assert by_day[date(2025, 3, 20)].net_contributions == Dezimal(first_booked)
        assert by_day[date(2025, 3, 21)].net_contributions == Dezimal(6100) + Dezimal(
            older_cash
        )
        assert result.quality == GainsQuality.COMPLETE
        assert result.warnings == []
        full, bounded = await _full_and_bounded(
            repository, _stock_query([entity_id]).assets, entity_id, date(2025, 3, 16)
        )
        _assert_bounded_slice_of_full(full, bounded, date(2025, 3, 16))

    @pytest.mark.asyncio
    async def test_selling_everything_closes_the_removed_manual_holding(self, setup):
        repository, conn = setup
        entity_id = uuid4()
        opening = _virtual_batch(conn, "2025-03-01", [entity_id])
        _stock_holding(conn, opening[entity_id], "100", "10000", "10000")
        _investment_tx(conn, entity_id, "SELL", "2025-03-18", "11000", shares="100")
        removed = _virtual_batch(conn, "2025-03-20", [entity_id])
        _virtual_batch(conn, "2025-04-01", [entity_id], reuse=removed)
        conn.commit()

        result = await _use_case(repository).execute(_stock_query([entity_id]))

        by_day = _by_day(result)
        assert by_day[date(2025, 3, 17)].value == Dezimal(10000)
        assert by_day[date(2025, 3, 17)].net_contributions == Dezimal(10000)
        assert by_day[date(2025, 3, 18)].value == Dezimal(0)
        assert by_day[date(2025, 3, 18)].net_contributions == Dezimal(-1000)
        assert by_day[date(2025, 3, 20)].value == Dezimal(0)
        assert by_day[date(2025, 3, 20)].net_contributions == Dezimal(-1000)
        assert by_day[date(2025, 3, 20)].gain == Dezimal(1000)
        assert by_day[date(2025, 4, 1)].value == Dezimal(0)
        assert by_day[date(2025, 4, 1)].gain == Dezimal(1000)
        assert GainsWarning.ORPHAN_SELLS not in result.warnings
        assert result.quality == GainsQuality.COMPLETE

    @pytest.mark.asyncio
    async def test_manual_holding_without_transactions_opens_at_market_value(
        self, setup
    ):
        repository, conn = setup
        entity_id = uuid4()
        first = _virtual_batch(conn, "2025-03-01", [entity_id])
        _stock_holding(conn, first[entity_id], "100", "15000", "10000")
        second = _virtual_batch(conn, "2025-03-02", [entity_id])
        _stock_holding(conn, second[entity_id], "100", "15150", "10000")
        conn.commit()

        result = await _use_case(repository).execute(_stock_query([entity_id]))

        by_day = _by_day(result)
        assert by_day[date(2025, 3, 1)].value == Dezimal(15000)
        assert by_day[date(2025, 3, 1)].period_return == Dezimal(0)
        assert by_day[date(2025, 3, 1)].net_contributions == Dezimal(10000)
        assert by_day[date(2025, 3, 1)].net_return_flows == Dezimal(15000)
        assert by_day[date(2025, 3, 1)].gain == Dezimal(5000)
        assert by_day[date(2025, 3, 2)].net_return_flows == Dezimal(15000)
        assert by_day[date(2025, 3, 2)].period_return == Dezimal("0.01")
        assert by_day[date(2025, 3, 2)].index == Dezimal(101)
        assert result.quality == GainsQuality.COMPLETE

    @pytest.mark.asyncio
    async def test_reported_holding_without_transactions_still_opens_at_cost(
        self, setup
    ):
        repository, conn = setup
        entity_id = uuid4()
        for day, market_value in (("2025-03-01", "15000"), ("2025-03-02", "15150")):
            _stock_holding(
                conn,
                _insert_position(conn, entity_id, day),
                "100",
                market_value,
                "10000",
            )
        conn.commit()

        result = await _use_case(repository).execute(_stock_query([entity_id]))

        by_day = _by_day(result)
        assert by_day[date(2025, 3, 1)].period_return == Dezimal("0.5")
        assert by_day[date(2025, 3, 1)].net_contributions == Dezimal(10000)
        assert by_day[date(2025, 3, 1)].net_return_flows == Dezimal(10000)

    @pytest.mark.asyncio
    async def test_manual_buy_at_connected_entity_reconciles_with_reported_holding(
        self, setup
    ):
        repository, conn = setup
        entity_id = uuid4()
        account_id = uuid4()
        conn.execute(
            "INSERT INTO entity_accounts (id, entity_id, deleted_at) VALUES (?, ?, NULL)",
            (str(account_id), str(entity_id)),
        )
        _investment_tx(conn, entity_id, "BUY", "2025-02-01", "1000", shares="10")
        reported = _insert_position(conn, entity_id, "2025-03-01")
        conn.execute(
            "UPDATE global_positions SET entity_account_id = ? WHERE id = ?",
            (str(account_id), reported),
        )
        _stock_holding(conn, reported, "10", "1200", "1000")
        manual = _virtual_batch(conn, "2025-03-01", [entity_id])
        _stock_holding(
            conn,
            manual[entity_id],
            "5",
            "500",
            "500",
            isin="IE00OTHER001",
            name="Other",
        )
        conn.commit()

        result = await _use_case(repository).execute(_stock_query([entity_id]))

        by_day = _by_day(result)
        assert by_day[date(2025, 2, 28)].value == Dezimal(1000)
        assert by_day[date(2025, 3, 1)].value == Dezimal(1700)
        assert by_day[date(2025, 3, 1)].net_contributions == Dezimal(1500)
        assert result.points[-1].date == date(2025, 3, 1)

    @pytest.mark.asyncio
    async def test_same_asset_held_manually_in_two_entities(self, setup):
        repository, conn = setup
        first_entity = uuid4()
        second_entity = uuid4()
        _investment_tx(conn, first_entity, "BUY", "2025-02-01", "1000", shares="10")
        opening = _virtual_batch(conn, "2025-03-01", [first_entity, second_entity])
        _stock_holding(conn, opening[first_entity], "10", "1200", "1000")
        _stock_holding(conn, opening[second_entity], "5", "600", "500")
        later = _virtual_batch(conn, "2025-03-02", [first_entity, second_entity])
        _stock_holding(conn, later[first_entity], "10", "1210", "1000")
        _stock_holding(conn, later[second_entity], "5", "605", "500")
        conn.commit()
        history = _price_history({"2025-02-01": "100", "2025-02-28": "120"})

        snapshots = await repository.get_asset_snapshots(
            [GainsAssetFilter(product_type=ProductType.STOCK_ETF)],
            [str(first_entity), str(second_entity)],
        )
        result = await _use_case(repository, history_provider=history).execute(
            _stock_query([first_entity, second_entity])
        )

        opening_snapshots = [
            snapshot
            for snapshot in snapshots
            if snapshot.moment.date() == date(2025, 3, 1)
        ]
        assert len(opening_snapshots) == 2
        assert len({snapshot.holder for snapshot in opening_snapshots}) == 2
        by_day = _by_day(result)
        assert by_day[date(2025, 2, 28)].value == Dezimal(1200)
        assert by_day[date(2025, 3, 1)].value == Dezimal(1800)
        assert by_day[date(2025, 3, 1)].net_contributions == Dezimal(1500)
        assert by_day[date(2025, 3, 1)].period_return == Dezimal(0)
        assert by_day[date(2025, 3, 2)].value == Dezimal(1815)
        assert by_day[date(2025, 3, 2)].gain == Dezimal(315)

    @pytest.mark.asyncio
    async def test_manual_deposit_reconciles_investment_and_late_payout(self, setup):
        repository, conn = setup
        entity_id = uuid4()
        creation = _local_midnight(date(2025, 1, 1), hours_behind=2)
        added = _virtual_batch(conn, "2025-01-15", [entity_id])
        _deposit_holding(conn, added[entity_id], "5000", "0.02", creation, "2025-04-01")
        _investment_tx(
            conn,
            entity_id,
            "INVESTMENT",
            _local_midnight(date(2025, 1, 1)),
            "5000",
            product_type="DEPOSIT",
            name="Deposit",
        )
        for tx_type, amount, retentions in (
            ("REPAYMENT", "5000", "0"),
            ("INTEREST", "24.66", "4.68"),
        ):
            _investment_tx(
                conn,
                entity_id,
                tx_type,
                "2025-04-03",
                amount,
                product_type="DEPOSIT",
                name="Deposit",
                retentions=retentions,
            )
        _virtual_batch(conn, "2025-04-03", [entity_id])
        conn.commit()
        assets = [GainsAssetFilter(product_type=ProductType.DEPOSIT)]

        flows = await repository.get_flows(assets, [str(entity_id)])
        result = await _use_case(repository).execute(
            GainsTimelineQuery(assets=assets, entities=[entity_id])
        )

        deposit_key = f"DEPOSIT:{creation[:10]}:2025-04-01:5000:EUR"
        assert len(flows) == 3
        assert {flow.asset_key for flow in flows} == {deposit_key}
        by_day = _by_day(result)
        assert result.points[0].date == date(2025, 1, 1)
        assert by_day[date(2025, 1, 1)].value == Dezimal(5000)
        assert by_day[date(2025, 1, 1)].net_contributions == Dezimal(5000)
        assert by_day[date(2025, 1, 15)].period_return == Dezimal(0)
        assert by_day[date(2025, 4, 2)].value == Dezimal(5000)
        assert by_day[date(2025, 4, 3)].value == Dezimal(0)
        assert by_day[date(2025, 4, 3)].net_contributions == Dezimal("-19.98")
        assert by_day[date(2025, 4, 3)].gain == Dezimal("19.98")
        assert result.quality == GainsQuality.COMPLETE

    @pytest.mark.asyncio
    async def test_manual_deposits_created_the_same_day_are_told_apart(self, setup):
        repository, conn = setup
        entity_id = uuid4()
        creation = _local_midnight(date(2025, 1, 1))
        opened = _virtual_batch(conn, "2025-01-01", [entity_id])
        _deposit_holding(
            conn, opened[entity_id], "1000", "0.02", creation, "2025-04-01"
        )
        _deposit_holding(
            conn, opened[entity_id], "3000", "0.03", creation, "2025-07-01"
        )
        for amount in ("1000", "3000"):
            _investment_tx(
                conn,
                entity_id,
                "INVESTMENT",
                creation,
                amount,
                product_type="DEPOSIT",
                name="Deposit",
            )
        for tx_type, amount in (("REPAYMENT", "1000"), ("INTEREST", "4.93")):
            _investment_tx(
                conn,
                entity_id,
                tx_type,
                "2025-04-01",
                amount,
                product_type="DEPOSIT",
                name="Deposit",
            )
        settled = _virtual_batch(conn, "2025-04-01", [entity_id])
        _deposit_holding(
            conn, settled[entity_id], "3000", "0.03", creation, "2025-07-01"
        )
        conn.commit()
        assets = [GainsAssetFilter(product_type=ProductType.DEPOSIT)]

        flows = await repository.get_flows(assets, [str(entity_id)])
        result = await _use_case(repository).execute(
            GainsTimelineQuery(assets=assets, entities=[entity_id])
        )

        short_key = f"DEPOSIT:{creation[:10]}:2025-04-01:1000:EUR"
        long_key = f"DEPOSIT:{creation[:10]}:2025-07-01:3000:EUR"
        keys = {
            (flow.transaction_type.value, str(flow.amount)): flow.asset_key
            for flow in flows
        }
        assert keys == {
            ("INVESTMENT", "1000"): short_key,
            ("INVESTMENT", "3000"): long_key,
            ("REPAYMENT", "1000"): short_key,
            ("INTEREST", "4.93"): short_key,
        }
        by_day = _by_day(result)
        assert by_day[date(2025, 1, 1)].value == Dezimal(4000)
        assert by_day[date(2025, 1, 1)].net_contributions == Dezimal(4000)
        assert by_day[date(2025, 4, 1)].value == Dezimal(3000)
        assert by_day[date(2025, 4, 1)].net_contributions == Dezimal("2995.07")
        assert result.quality == GainsQuality.COMPLETE

    @pytest.mark.asyncio
    async def test_same_day_payouts_follow_amount_and_expected_interest(self, setup):
        repository, conn = setup
        entity_id = uuid4()
        creation = _local_midnight(date(2025, 1, 1))
        opened = _virtual_batch(conn, "2025-01-01", [entity_id])
        _deposit_holding(
            conn, opened[entity_id], "1000", "0.02", creation, "2025-07-01"
        )
        _deposit_holding(
            conn, opened[entity_id], "3000", "0.03", creation, "2025-07-01"
        )
        for tx_type, amount in (
            ("REPAYMENT", "3000"),
            ("INTEREST", "44.63"),
            ("REPAYMENT", "1000"),
            ("INTEREST", "9.92"),
        ):
            _investment_tx(
                conn,
                entity_id,
                tx_type,
                "2025-07-02",
                amount,
                product_type="DEPOSIT",
                name="Deposit",
            )
        conn.commit()

        flows = await repository.get_flows(
            [GainsAssetFilter(product_type=ProductType.DEPOSIT)], [str(entity_id)]
        )

        small_key = f"DEPOSIT:{creation[:10]}:2025-07-01:1000:EUR"
        large_key = f"DEPOSIT:{creation[:10]}:2025-07-01:3000:EUR"
        keys = {
            (flow.transaction_type.value, str(flow.amount)): flow.asset_key
            for flow in flows
        }
        assert keys == {
            ("REPAYMENT", "3000"): large_key,
            ("INTEREST", "44.63"): large_key,
            ("REPAYMENT", "1000"): small_key,
            ("INTEREST", "9.92"): small_key,
        }

    @pytest.mark.asyncio
    async def test_manual_factoring_reconciles_its_generated_transactions(self, setup):
        repository, conn = setup
        entity_id = uuid4()
        _settled_manual_factoring(conn, entity_id)
        conn.commit()

        result = await _use_case(repository).execute(
            GainsTimelineQuery(
                assets=[GainsAssetFilter(product_type=ProductType.FACTORING)],
                entities=[entity_id],
            )
        )

        by_day = _by_day(result)
        assert result.points[0].date == date(2025, 1, 10)
        assert by_day[date(2025, 1, 10)].value == Dezimal(1000)
        assert by_day[date(2025, 1, 10)].net_contributions == Dezimal(1000)
        assert by_day[date(2025, 1, 20)].period_return == Dezimal(0)
        assert by_day[date(2025, 3, 14)].value == Dezimal(1000)
        assert by_day[date(2025, 3, 14)].net_contributions == Dezimal(1000)
        assert by_day[date(2025, 3, 15)].value == Dezimal(0)
        assert by_day[date(2025, 3, 15)].net_contributions == Dezimal("-13.32")
        assert by_day[date(2025, 3, 15)].gain == Dezimal("13.32")
        assert result.quality == GainsQuality.COMPLETE

    @pytest.mark.asyncio
    async def test_manual_real_estate_cf_backfills_the_amount_repaid_on_creation(
        self, setup
    ):
        repository, conn = setup
        entity_id = uuid4()
        for day in ("2025-02-01", "2025-02-10"):
            batch = _virtual_batch(conn, day, [entity_id])
            conn.execute(
                "INSERT INTO real_estate_cf_positions "
                "(id, global_position_id, name, currency, pending_amount, interest_rate, "
                "start, maturity, extended_maturity, extended_interest_rate) "
                "VALUES (?, ?, 'Flats', 'EUR', '600', '0.08', ?, '2026-01-10', NULL, NULL)",
                (str(uuid4()), batch[entity_id], "2025-01-10T00:00:00"),
            )
        _investment_tx(
            conn,
            entity_id,
            "INVESTMENT",
            "2025-01-10T00:00:00",
            "1000",
            product_type="REAL_ESTATE_CF",
            name="Flats",
        )
        _investment_tx(
            conn,
            entity_id,
            "REPAYMENT",
            "2025-02-01T09:00:00",
            "400",
            product_type="REAL_ESTATE_CF",
            name="Flats",
        )
        conn.commit()

        result = await _use_case(repository).execute(
            GainsTimelineQuery(
                assets=[GainsAssetFilter(product_type=ProductType.REAL_ESTATE_CF)],
                entities=[entity_id],
            )
        )

        by_day = _by_day(result)
        assert result.points[0].date == date(2025, 1, 10)
        assert by_day[date(2025, 1, 31)].value == Dezimal(1000)
        assert by_day[date(2025, 1, 31)].net_contributions == Dezimal(1000)
        assert by_day[date(2025, 2, 1)].value == Dezimal(600)
        assert by_day[date(2025, 2, 1)].net_contributions == Dezimal(600)
        assert by_day[date(2025, 2, 1)].period_return == Dezimal(0)
        assert by_day[date(2025, 2, 10)].value == Dezimal(600)
        assert result.quality == GainsQuality.COMPLETE

    @pytest.mark.asyncio
    async def test_sheets_trades_reconcile_with_sheets_positions(self, setup):
        repository, conn = setup
        entity_id = uuid4()
        _investment_tx(
            conn, entity_id, "BUY", "2025-02-01", "1000", shares="10", source="SHEETS"
        )
        imported = _virtual_batch(conn, "2025-03-01", [entity_id], source="SHEETS")
        _stock_holding(conn, imported[entity_id], "10", "1100", "1000")
        conn.commit()

        result = await _use_case(repository).execute(_stock_query([entity_id]))

        by_day = _by_day(result)
        assert by_day[date(2025, 2, 28)].value == Dezimal(1000)
        assert by_day[date(2025, 3, 1)].value == Dezimal(1100)
        assert by_day[date(2025, 3, 1)].net_contributions == Dezimal(1000)
        assert result.points[-1].date == date(2025, 3, 1)

    @pytest.mark.asyncio
    async def test_backdated_manual_trade_recorded_today_is_not_unreconciled(
        self, setup
    ):
        repository, conn = setup
        entity_id = uuid4()
        today = date.today()
        opening = _virtual_batch(
            conn, (today - timedelta(days=30)).isoformat(), [entity_id]
        )
        _stock_holding(conn, opening[entity_id], "100", "10000", "10000")
        _investment_tx(
            conn,
            entity_id,
            "BUY",
            (today - timedelta(days=10)).isoformat(),
            "2000",
            shares="20",
        )
        updated = _virtual_batch(conn, today.isoformat(), [entity_id])
        _stock_holding(conn, updated[entity_id], "120", "12000", "12000")
        conn.commit()

        result = await _use_case(repository).execute(_stock_query([entity_id]))

        assert result.quality == GainsQuality.COMPLETE
        assert result.warnings == []

    @pytest.mark.asyncio
    async def test_observed_until_follows_each_manual_entity(self, setup):
        repository, conn = setup
        reported_entity = uuid4()
        kept_entity = uuid4()
        removed_entity = uuid4()
        day = date(2025, 3, 1)
        while day <= date(2025, 3, 20):
            _stock_holding(
                conn,
                _insert_position(conn, reported_entity, day.isoformat()),
                "10",
                "1000",
                "1000",
                isin="IE00REPORTED",
            )
            day += timedelta(days=1)
        opening = _virtual_batch(conn, "2025-03-01", [kept_entity, removed_entity])
        _stock_holding(conn, opening[kept_entity], "90", "9000", "9000")
        _stock_holding(conn, opening[removed_entity], "500", "50000", "50000")
        _virtual_batch(
            conn,
            "2025-03-10",
            [kept_entity, removed_entity],
            reuse={kept_entity: opening[kept_entity]},
        )
        conn.commit()

        result = await _use_case(repository).execute(
            _stock_query([reported_entity, kept_entity, removed_entity])
        )

        assert result.observed_until == date(2025, 3, 10)

    @pytest.mark.asyncio
    async def test_batched_imports_are_split_per_entity_and_close_absent_ones(
        self, setup
    ):
        repository, conn = setup
        first_entity = uuid4()
        second_entity = uuid4()
        opening = _virtual_batch(conn, "2025-03-01", [first_entity, second_entity])
        _stock_holding(conn, opening[first_entity], "1", "100", "100")
        _stock_holding(conn, opening[second_entity], "2", "200", "200")
        _virtual_batch(
            conn,
            "2025-03-02",
            [first_entity],
            reuse={first_entity: opening[first_entity]},
        )
        conn.commit()

        snapshots = await repository.get_asset_snapshots(
            [GainsAssetFilter(product_type=ProductType.STOCK_ETF)],
            [str(first_entity), str(second_entity)],
        )

        by_holder = {}
        for snapshot in sorted(snapshots, key=lambda item: item.moment):
            by_holder.setdefault(snapshot.holder, []).append(
                (
                    snapshot.moment.date(),
                    [valuation.market_value for valuation in snapshot.valuations],
                )
            )
        assert sorted(by_holder.values()) == [
            [(date(2025, 3, 1), [Dezimal(100)]), (date(2025, 3, 2), [Dezimal(100)])],
            [(date(2025, 3, 1), [Dezimal(200)]), (date(2025, 3, 2), [])],
        ]


async def _full_and_bounded(repository, assets, entity_id, start, history=None):
    full = await _use_case(repository, history_provider=history).execute(
        GainsTimelineQuery(assets=assets, entities=[entity_id])
    )
    bounded = await _use_case(repository, history_provider=history).execute(
        GainsTimelineQuery(assets=assets, entities=[entity_id], from_date=start)
    )
    return full, bounded


def _assert_bounded_slice_of_full(full, bounded, start):
    """A series started on ``start`` must tell the same story as the full one
    from that day on: same values, and gains, contributions and index measured
    from where the full series stood that day."""
    by_day = _by_day(full)
    base = by_day[start]
    assert bounded.points, "the bounded series is empty"
    assert bounded.points[0].date == start
    assert bounded.points[-1].date == full.points[-1].date
    assert bounded.opening_value == base.value
    for point in bounded.points:
        reference = by_day[point.date]
        assert point.metrics.value == reference.value, point.date
        assert point.metrics.gain == reference.gain - base.gain, point.date
        assert (
            point.metrics.net_contributions
            == reference.net_contributions - base.net_contributions
        ), point.date
        expected_index = reference.index / base.index * Dezimal(100)
        assert abs(point.metrics.index - expected_index) < Dezimal("0.0001"), point.date
    assert bounded.quality == full.quality
    assert bounded.warnings == full.warnings


class TestBoundedRangeAfterAPendingTrade:
    """Evolution charts query a bounded range. A trade dated after the last
    snapshot before the range, and confirmed by a snapshot inside it, has to
    count exactly as it does in the full series."""

    _STOCKS = [GainsAssetFilter(product_type=ProductType.STOCK_ETF)]

    @staticmethod
    def _buy_then_partial_sell(conn, entity_id, source):
        if source == "REAL":

            def snapshot(day):
                return _insert_position(conn, entity_id, day)
        else:

            def snapshot(day):
                return _virtual_batch(conn, day, [entity_id])[entity_id]

        _stock_holding(conn, snapshot("2025-03-01"), "100", "10000", "10000")
        _investment_tx(
            conn, entity_id, "BUY", "2025-03-10", "2100", shares="20", source=source
        )
        _stock_holding(conn, snapshot("2025-03-15"), "120", "12600", "12100")
        _investment_tx(
            conn, entity_id, "SELL", "2025-04-02", "3300", shares="30", source=source
        )
        _stock_holding(conn, snapshot("2025-04-05"), "90", "9450", "9075")
        conn.commit()

    @pytest.mark.asyncio
    @pytest.mark.parametrize("source", ["MANUAL", "REAL"])
    @pytest.mark.parametrize("start", ["2025-03-12", "2025-04-03", "2025-03-20"])
    async def test_buy_or_sell_confirmed_inside_the_range(self, setup, source, start):
        repository, conn = setup
        entity_id = uuid4()
        self._buy_then_partial_sell(conn, entity_id, source)

        full, bounded = await _full_and_bounded(
            repository, self._STOCKS, entity_id, date.fromisoformat(start)
        )

        assert full.quality == GainsQuality.COMPLETE
        _assert_bounded_slice_of_full(full, bounded, date.fromisoformat(start))

    @pytest.mark.asyncio
    @pytest.mark.parametrize("source", ["MANUAL", "REAL"])
    async def test_trade_weeks_before_the_range(self, setup, source):
        repository, conn = setup
        entity_id = uuid4()
        if source == "REAL":

            def snapshot(day):
                return _insert_position(conn, entity_id, day)
        else:

            def snapshot(day):
                return _virtual_batch(conn, day, [entity_id])[entity_id]

        _stock_holding(conn, snapshot("2025-01-01"), "100", "10000", "10000")
        _investment_tx(
            conn, entity_id, "BUY", "2025-02-01", "2100", shares="20", source=source
        )
        _stock_holding(conn, snapshot("2025-03-15"), "120", "12600", "12100")
        conn.commit()

        full, bounded = await _full_and_bounded(
            repository, self._STOCKS, entity_id, date(2025, 2, 25)
        )

        assert full.quality == GainsQuality.COMPLETE
        _assert_bounded_slice_of_full(full, bounded, date(2025, 2, 25))
        assert bounded.opening_value == Dezimal(12600)
        assert bounded.points[-1].metrics.net_contributions == Dezimal(0)

    @pytest.mark.asyncio
    async def test_buy_confirmed_inside_the_range_is_part_of_its_opening(self, setup):
        repository, conn = setup
        entity_id = uuid4()
        self._buy_then_partial_sell(conn, entity_id, "MANUAL")

        _, bounded = await _full_and_bounded(
            repository, self._STOCKS, entity_id, date(2025, 3, 12)
        )

        by_day = _by_day(bounded)
        assert bounded.opening_value == Dezimal(12600)
        assert by_day[date(2025, 3, 12)].value == Dezimal(12600)
        assert by_day[date(2025, 3, 12)].period_return == Dezimal(0)
        assert by_day[date(2025, 3, 15)].net_contributions == Dezimal(0)
        assert by_day[date(2025, 4, 5)].gain == Dezimal(150)

    @pytest.mark.asyncio
    @pytest.mark.parametrize("source", ["MANUAL", "REAL"])
    async def test_selling_everything_confirmed_by_a_later_save(self, setup, source):
        repository, conn = setup
        entity_id = uuid4()
        if source == "REAL":
            _stock_holding(
                conn,
                _insert_position(conn, entity_id, "2025-03-01"),
                "100",
                "10000",
                "10000",
            )
            _insert_position(conn, entity_id, "2025-03-20")
            _insert_position(conn, entity_id, "2025-04-01")
        else:
            opening = _virtual_batch(conn, "2025-03-01", [entity_id])
            _stock_holding(conn, opening[entity_id], "100", "10000", "10000")
            removed = _virtual_batch(conn, "2025-03-20", [entity_id])
            _virtual_batch(conn, "2025-04-01", [entity_id], reuse=removed)
        _investment_tx(
            conn, entity_id, "SELL", "2025-03-18", "11000", shares="100", source=source
        )
        conn.commit()

        full, bounded = await _full_and_bounded(
            repository, self._STOCKS, entity_id, date(2025, 3, 17)
        )

        assert full.quality == GainsQuality.COMPLETE
        _assert_bounded_slice_of_full(full, bounded, date(2025, 3, 17))
        assert bounded.points[-1].metrics.gain == Dezimal(1000)
        assert GainsWarning.ORPHAN_SELLS not in bounded.warnings
        _, after_the_sale = await _full_and_bounded(
            repository, self._STOCKS, entity_id, date(2025, 3, 19)
        )
        assert after_the_sale.points == []
        assert after_the_sale.quality == GainsQuality.COMPLETE
        assert after_the_sale.warnings == []

    @pytest.mark.asyncio
    async def test_new_holding_bought_before_the_range(self, setup):
        repository, conn = setup
        entity_id = uuid4()
        _stock_holding(
            conn,
            _insert_position(conn, entity_id, "2025-03-01"),
            "10",
            "1000",
            "1000",
            isin="IE00OTHER001",
            name="Other ETF",
        )
        _investment_tx(
            conn, entity_id, "BUY", "2025-03-10", "2000", shares="20", source="REAL"
        )
        position_id = _insert_position(conn, entity_id, "2025-03-15")
        _stock_holding(
            conn,
            position_id,
            "10",
            "1000",
            "1000",
            isin="IE00OTHER001",
            name="Other ETF",
        )
        _stock_holding(conn, position_id, "20", "2200", "2000")
        conn.commit()
        history = _price_history(
            {"2025-03-10": "100", "2025-03-12": "104", "2025-03-14": "108"}
        )

        full, bounded = await _full_and_bounded(
            repository, self._STOCKS, entity_id, date(2025, 3, 12), history
        )

        _assert_bounded_slice_of_full(full, bounded, date(2025, 3, 12))

    @pytest.mark.asyncio
    async def test_fixed_income_paid_out_before_the_range(self, setup):
        repository, conn = setup
        entity_id = uuid4()
        _settled_manual_factoring(conn, entity_id)
        conn.commit()

        full, bounded = await _full_and_bounded(
            repository,
            [GainsAssetFilter(product_type=ProductType.FACTORING)],
            entity_id,
            date(2025, 3, 13),
        )

        assert full.quality == GainsQuality.COMPLETE
        _assert_bounded_slice_of_full(full, bounded, date(2025, 3, 13))
        assert bounded.points[-1].metrics.gain == Dezimal("13.32")


class TestTradesShownOnTheirDay:
    """Between two saves nothing says what a holding was worth. When its trades
    add up to how much it moved, each one is shown on the day it was made."""

    _STOCKS = [GainsAssetFilter(product_type=ProductType.STOCK_ETF)]
    _OPENING = "2025-03-01"
    _CLOSING = "2025-03-31"

    def _saves(self, conn, entity_id, before, after):
        for day, held in ((self._OPENING, before), (self._CLOSING, after)):
            position_id = _insert_position(conn, entity_id, day)
            if held is not None:
                _stock_holding(conn, position_id, *held)

    async def _timeline(self, repository, conn, entity_id, bounded_from=()):
        conn.commit()
        full = await _use_case(repository).execute(_stock_query([entity_id]))
        for start in bounded_from:
            _, bounded = await _full_and_bounded(
                repository, self._STOCKS, entity_id, date.fromisoformat(start)
            )
            _assert_bounded_slice_of_full(full, bounded, date.fromisoformat(start))
        return _by_day(full), full

    @pytest.mark.asyncio
    async def test_several_trades_between_two_saves(self, setup):
        repository, conn = setup
        entity_id = uuid4()
        self._saves(
            conn, entity_id, ("100", "10000", "9000"), ("110", "13200", "10350")
        )
        for kind, day, amount, shares in (
            ("BUY", "2025-03-05", "2200", "20"),
            ("SELL", "2025-03-12", "2250", "20"),
            ("BUY", "2025-03-20", "1150", "10"),
        ):
            _investment_tx(
                conn, entity_id, kind, day, amount, shares=shares, source="REAL"
            )

        by_day, result = await self._timeline(
            repository,
            conn,
            entity_id,
            ["2025-03-04", "2025-03-08", "2025-03-25"],
        )

        values = {
            day: by_day[date.fromisoformat(day)].value
            for day in (
                "2025-03-04",
                "2025-03-05",
                "2025-03-12",
                "2025-03-20",
                "2025-03-31",
            )
        }
        assert values == {
            "2025-03-04": Dezimal(10000),
            "2025-03-05": Dezimal(120) * Dezimal(110),
            "2025-03-12": Dezimal(100) * Dezimal("112.5"),
            "2025-03-20": Dezimal(110) * Dezimal(115),
            "2025-03-31": Dezimal(13200),
        }
        assert by_day[date(2025, 3, 5)].net_contributions == Dezimal(11200)
        assert by_day[date(2025, 3, 12)].net_contributions == Dezimal(8950)
        assert by_day[date(2025, 3, 31)].net_contributions == Dezimal(10100)
        assert result.quality == GainsQuality.COMPLETE

    @pytest.mark.asyncio
    async def test_a_trade_the_next_save_does_not_show_waits(self, setup):
        repository, conn = setup
        entity_id = uuid4()
        self._saves(
            conn, entity_id, ("100", "10000", "10000"), ("120", "12000", "12000")
        )
        _stock_holding(
            conn, _insert_position(conn, entity_id, "2025-04-03"), "125", "12500", "0"
        )
        _investment_tx(
            conn, entity_id, "BUY", "2025-03-10", "2000", shares="20", source="REAL"
        )
        _investment_tx(
            conn, entity_id, "BUY", "2025-03-30", "500", shares="5", source="REAL"
        )

        by_day, _ = await self._timeline(
            repository, conn, entity_id, ["2025-03-15", "2025-03-31", "2025-04-02"]
        )

        assert by_day[date(2025, 3, 10)].value == Dezimal(12000)
        assert by_day[date(2025, 3, 30)].value == Dezimal(12000)
        # the save of 03-31 does not have the one of the day before
        assert by_day[date(2025, 4, 1)].value == Dezimal(12500)
        assert by_day[date(2025, 4, 1)].gain == by_day[date(2025, 3, 30)].gain

    @pytest.mark.asyncio
    async def test_a_trade_that_is_missing_leaves_them_all_waiting(self, setup):
        repository, conn = setup
        entity_id = uuid4()
        self._saves(
            conn, entity_id, ("100", "10000", "10000"), ("150", "15000", "15000")
        )
        _investment_tx(
            conn, entity_id, "BUY", "2025-03-10", "2000", shares="20", source="REAL"
        )

        by_day, _ = await self._timeline(repository, conn, entity_id, ["2025-03-20"])

        assert by_day[date(2025, 3, 10)].value == Dezimal(10000)
        assert by_day[date(2025, 3, 31)].value == Dezimal(15000)

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "amount, fees, bought_worth",
        [
            # a quote in pence, or a wrong amount: the holding keeps its value
            ("200000", "0", Dezimal(210000)),
            # what was paid is taken as is, fees are a cost
            ("2000", "5", Dezimal(12000)),
        ],
    )
    async def test_the_price_of_a_trade_has_to_make_sense(
        self, setup, amount, fees, bought_worth
    ):
        repository, conn = setup
        entity_id = uuid4()
        self._saves(
            conn, entity_id, ("100", "10000", "10000"), ("120", "12000", "12000")
        )
        _investment_tx(
            conn,
            entity_id,
            "BUY",
            "2025-03-10",
            amount,
            shares="20",
            fees=fees,
            source="REAL",
        )

        by_day, _ = await self._timeline(repository, conn, entity_id, ["2025-03-15"])

        assert by_day[date(2025, 3, 10)].value == bought_worth
        assert by_day[date(2025, 3, 31)].value == Dezimal(12000)

    @pytest.mark.asyncio
    async def test_units_given_for_free_are_not_a_contribution(self, setup):
        repository, conn = setup
        entity_id = uuid4()
        self._saves(
            conn, entity_id, ("100", "10000", "10000"), ("101", "10100", "10000")
        )
        _investment_tx(
            conn, entity_id, "REWARD", "2025-03-10", "100", shares="1", source="REAL"
        )

        by_day, _ = await self._timeline(repository, conn, entity_id, ["2025-03-15"])

        waiting = by_day[date(2025, 3, 9)]
        shown = by_day[date(2025, 3, 10)]
        assert shown.value == Dezimal(10100)
        assert (
            shown.net_contributions - waiting.net_contributions
            == by_day[date(2025, 3, 31)].net_contributions - waiting.net_contributions
        )

    @pytest.mark.asyncio
    async def test_a_holding_sold_and_bought_again(self, setup):
        repository, conn = setup
        entity_id = uuid4()
        self._saves(conn, entity_id, ("100", "10000", "10000"), None)
        _stock_holding(
            conn, _insert_position(conn, entity_id, "2025-04-20"), "50", "6000", "5500"
        )
        for kind, day, amount, shares in (
            ("BUY", "2025-02-20", "10000", "100"),
            ("SELL", "2025-03-10", "10500", "100"),
            ("BUY", "2025-04-10", "5500", "50"),
        ):
            _investment_tx(
                conn, entity_id, kind, day, amount, shares=shares, source="REAL"
            )

        by_day, result = await self._timeline(
            repository, conn, entity_id, ["2025-04-12"]
        )

        assert by_day[date(2025, 3, 9)].value == Dezimal(10000)
        assert by_day[date(2025, 3, 10)].value == Dezimal(0)
        assert by_day[date(2025, 3, 10)].gain == Dezimal(500)
        assert by_day[date(2025, 4, 9)].value == Dezimal(0)
        assert by_day[date(2025, 4, 10)].value == Dezimal(5500)
        assert by_day[date(2025, 4, 10)].gain == Dezimal(500)
        assert by_day[date(2025, 4, 20)].gain == Dezimal(1000)
        assert GainsWarning.ORPHAN_SELLS not in result.warnings

    @pytest.mark.asyncio
    async def test_a_coin(self, setup):
        repository, conn = setup
        entity_id = uuid4()
        for day, amount, value, cost in (
            ("2025-03-01", "1", "80000", "80000"),
            ("2025-03-31", "1.005", "85425", "80410"),
        ):
            coin_id = str(uuid4())
            conn.execute(
                "INSERT INTO crypto_currency_positions "
                "(id, global_position_id, name, symbol, amount, type, market_value, "
                "currency) VALUES (?, ?, 'Bitcoin', 'BTC', ?, 'COIN', ?, 'EUR')",
                (coin_id, _insert_position(conn, entity_id, day), amount, value),
            )
            conn.execute(
                "INSERT INTO crypto_currency_initial_investments (id, "
                "crypto_currency_position, currency, initial_investment) "
                "VALUES (?, ?, 'EUR', ?)",
                (str(uuid4()), coin_id, cost),
            )
        conn.execute(
            "INSERT INTO investment_transactions (id, ref, entity_id, source, "
            "product_type, type, date, amount, currency, shares, net_amount, fees, "
            "retentions, ticker, name) VALUES (?, 'btc', ?, 'REAL', 'CRYPTO', 'BUY', "
            "'2025-03-10T12:00:00', '410', 'EUR', '0.005', '410', '0', '0', 'BTC', "
            "'Bitcoin')",
            (str(uuid4()), str(entity_id)),
        )
        conn.commit()

        full, bounded = await _full_and_bounded(
            repository,
            [GainsAssetFilter(product_type=ProductType.CRYPTO)],
            entity_id,
            date(2025, 3, 20),
        )

        by_day = _by_day(full)
        assert by_day[date(2025, 3, 9)].value == Dezimal(80000)
        assert by_day[date(2025, 3, 10)].value == Dezimal("1.005") * Dezimal(82000)
        assert by_day[date(2025, 3, 10)].net_contributions == Dezimal(80410)
        _assert_bounded_slice_of_full(full, bounded, date(2025, 3, 20))


def _weekdays(start: date, end: date) -> list[date]:
    days = []
    day = start
    while day <= end:
        if day.weekday() < 5:
            days.append(day)
        day += timedelta(days=1)
    return days


_METAL_DAYS = _weekdays(date(2026, 2, 2), datetime.now(tzlocal()).date())
_METAL_EUR = {day: Dezimal(2000 + 10 * index) for index, day in enumerate(_METAL_DAYS)}


def _metal_rates(factor=Dezimal(1)):
    return HistoricMetalRates(
        unit=WeightUnit.TROY_OUNCE,
        days=tuple(_METAL_DAYS),
        prices={
            "EUR": tuple(_METAL_EUR[day] * factor for day in _METAL_DAYS),
            "USD": tuple(
                _METAL_EUR[day] * factor * Dezimal("1.1") for day in _METAL_DAYS
            ),
        },
    )


def _metal_history(types=(CommodityType.GOLD,)):
    """The metals/v1 history, on weekdays only like the published files."""
    rates = _metal_rates()
    provider = AsyncMock()
    provider.get_price_history.side_effect = lambda commodity_type: (
        rates if commodity_type in types else None
    )
    return provider


def _metal_close(day):
    while day not in _METAL_EUR:
        day -= timedelta(days=1)
    return _METAL_EUR[day]


class TestCommodityPurchaseDate:
    """A hand-entered piece with a purchase date is carried back to it."""

    ENTITY = uuid4()
    SAVED = date(2026, 9, 1)  # a Tuesday, after the historic cutoff
    BOUGHT = date(2026, 3, 2)

    @staticmethod
    def _save(conn, day, pieces):
        position_id = _insert_position(conn, TestCommodityPurchaseDate.ENTITY, day)
        for piece in pieces:
            name, value, cost, purchase_date = piece[:4]
            amount = piece[4] if len(piece) > 4 else "1"
            currency = piece[5] if len(piece) > 5 else "EUR"
            conn.execute(
                "INSERT INTO commodity_positions "
                "(id, global_position_id, name, type, currency, market_value, amount, unit, initial_investment, purchase_date) "
                "VALUES (?, ?, ?, 'GOLD', ?, ?, ?, 'TROY_OUNCE', ?, ?)",
                (
                    str(uuid4()),
                    position_id,
                    name,
                    currency,
                    value,
                    amount,
                    cost,
                    purchase_date.isoformat() if purchase_date else None,
                ),
            )
        conn.commit()

    async def _run(self, repository, history=None, exchange_rates=None, **query):
        use_case = _use_case(repository, metal=history or _metal_history())
        if exchange_rates is not None:
            use_case._exchange_rate_storage.get.return_value = exchange_rates
        return await use_case.execute(
            GainsTimelineQuery(
                assets=[GainsAssetFilter(product_type=ProductType.COMMODITY)],
                entities=[self.ENTITY],
                **query,
            )
        )

    @staticmethod
    def _by_day(timeline):
        return {point.date: point.metrics for point in timeline.points}

    def _carried(self, value, day, saved=None):
        """What a piece saved after the cutoff at ``value`` is carried back
        as: scaled to the last close before the save."""
        anchor = (saved or self.SAVED) - timedelta(days=1)
        while anchor not in _METAL_EUR:
            anchor -= timedelta(days=1)
        return Dezimal(value) * _metal_close(day) / _METAL_EUR[anchor]

    @pytest.mark.asyncio
    async def test_starts_on_the_purchase_and_hands_over_without_a_jump(self, setup):
        repository, conn = setup
        self._save(conn, self.SAVED, [("Coin", "3000", "2100", self.BOUGHT)])

        timeline = await self._run(repository)
        by_day = self._by_day(timeline)

        first = timeline.points[0]
        assert first.date == self.BOUGHT
        assert first.metrics.value == self._carried(3000, self.BOUGHT)
        assert first.metrics.net_contributions == Dezimal(2100)
        assert first.metrics.period_return == Dezimal(0)
        day_before = self.SAVED - timedelta(days=1)
        assert by_day[day_before].value == self._carried(3000, day_before)
        saved = by_day[self.SAVED]
        assert saved.value == Dezimal(3000)
        assert saved.net_contributions == Dezimal(2100)
        # only the purchase ever entered the return: the handover adds nothing
        assert saved.net_return_flows == first.metrics.value
        assert round(saved.index / Dezimal(100), 12) == round(
            Dezimal(3000) / first.metrics.value, 12
        )
        assert timeline.quality == GainsQuality.COMPLETE
        assert timeline.warnings == []

    @pytest.mark.asyncio
    async def test_a_piece_first_saved_today_shows_its_history(self, setup):
        repository, conn = setup
        today = datetime.now(tzlocal()).date()
        self._save(conn, today, [("Coin", "3000", "2100", self.BOUGHT)])

        timeline = await self._run(repository)

        assert timeline.points[0].date == self.BOUGHT
        assert timeline.points[-1].date == today - timedelta(days=1)
        assert timeline.points[-1].metrics.net_contributions == Dezimal(2100)

    @pytest.mark.asyncio
    async def test_a_range_ending_before_the_first_save_stops_there(self, setup):
        repository, conn = setup
        self._save(conn, self.SAVED, [("Coin", "3000", "2100", self.BOUGHT)])

        timeline = await self._run(repository, to_date=date(2026, 5, 29))

        assert timeline.points[0].date == self.BOUGHT
        assert timeline.points[-1].date == date(2026, 5, 29)

    @pytest.mark.asyncio
    async def test_a_weekend_purchase_uses_the_last_close(self, setup):
        repository, conn = setup
        saturday = date(2026, 3, 7)
        self._save(conn, self.SAVED, [("Coin", "3000", "2100", saturday)])

        timeline = await self._run(repository)

        assert timeline.points[0].date == saturday
        assert timeline.points[0].metrics.value == self._carried(3000, date(2026, 3, 6))

    @pytest.mark.asyncio
    async def test_without_an_investment_the_value_is_contributed(self, setup):
        repository, conn = setup
        self._save(conn, self.SAVED, [("Coin", "3000", None, self.BOUGHT)])

        timeline = await self._run(repository)

        first = timeline.points[0].metrics
        assert timeline.points[0].date == self.BOUGHT
        assert first.net_contributions == first.value
        assert self._by_day(timeline)[self.SAVED].net_contributions == first.value

    @pytest.mark.asyncio
    async def test_a_purchase_before_the_history_starts_on_its_first_price(self, setup):
        repository, conn = setup
        self._save(conn, self.SAVED, [("Coin", "3000", "1500", date(2025, 6, 2))])

        timeline = await self._run(repository)

        first = timeline.points[0]
        assert first.date == _METAL_DAYS[0]
        assert first.metrics.value == self._carried(3000, _METAL_DAYS[0])
        assert first.metrics.net_contributions == Dezimal(1500)
        assert first.metrics.period_return == Dezimal(0)

    @pytest.mark.asyncio
    async def test_without_metal_history_it_behaves_as_before_and_warns(self, setup):
        repository, conn = setup
        self._save(conn, self.SAVED, [("Coin", "3000", "2100", self.BOUGHT)])
        offline = _metal_history(types=())

        timeline = await self._run(repository, history=offline)

        first = timeline.points[0]
        assert first.date == self.SAVED
        assert first.metrics.value == Dezimal(3000)
        assert first.metrics.net_contributions == Dezimal(2100)
        assert GainsWarning.METAL_HISTORY_UNAVAILABLE in timeline.warnings
        assert timeline.quality == GainsQuality.ESTIMATED

    @pytest.mark.asyncio
    async def test_a_history_ending_long_before_the_save_warns(self, setup):
        repository, conn = setup
        self._save(conn, self.SAVED, [("Coin", "3000", "2100", self.BOUGHT)])
        days = [day for day in _METAL_DAYS if day <= date(2026, 8, 20)]
        stale = AsyncMock()
        stale.get_price_history.return_value = HistoricMetalRates(
            unit=WeightUnit.TROY_OUNCE,
            days=tuple(days),
            prices={"EUR": tuple(_METAL_EUR[day] for day in days)},
        )

        timeline = await self._run(repository, history=stale)

        # the piece cannot be carried back from a save with no close near it
        assert timeline.points[0].date == self.SAVED
        assert GainsWarning.METAL_HISTORY_UNAVAILABLE in timeline.warnings
        assert timeline.quality == GainsQuality.ESTIMATED

    @pytest.mark.asyncio
    async def test_a_missing_history_warns_only_when_it_was_needed(self, setup):
        repository, conn = setup
        self._save(conn, date(2026, 3, 2), [("Coin", "2500", "2100", None)])
        # silver first saved after the cutoff, dated after that save: nothing
        # about it is priced from the history
        self._save(
            conn,
            date(2026, 7, 1),
            [("Coin", "3000", "2100", None), ("Bar", "900", "800", None, "30")],
        )
        self._save(
            conn,
            self.SAVED,
            [
                ("Coin", "3000", "2100", None),
                ("Bar", "900", "800", date(2026, 8, 3), "30"),
            ],
        )
        conn.execute(
            "UPDATE commodity_positions SET type = 'SILVER' WHERE name = 'Bar'"
        )
        conn.commit()

        gold_only = await self._run(repository, history=_metal_history())
        offline = await self._run(repository, history=_metal_history(types=()))

        assert GainsWarning.METAL_HISTORY_UNAVAILABLE not in gold_only.warnings
        assert gold_only.quality == GainsQuality.COMPLETE
        assert GainsWarning.METAL_HISTORY_UNAVAILABLE in offline.warnings

    @pytest.mark.asyncio
    async def test_a_dated_piece_is_carried_back_once_its_prices_return(self, setup):
        repository, conn = setup
        self._save(conn, self.SAVED, [("Coin", "3000", "2100", self.BOUGHT)])
        metal = AsyncMock()
        metal.get_price_history.return_value = None
        use_case = _use_case(repository, metal=metal)
        query = GainsTimelineQuery(
            assets=[GainsAssetFilter(product_type=ProductType.COMMODITY)],
            entities=[self.ENTITY],
        )

        offline = await use_case.execute(query)
        metal.get_price_history.return_value = _metal_rates()
        online = await use_case.execute(query)

        assert offline.points[0].date == self.SAVED
        assert GainsWarning.METAL_HISTORY_UNAVAILABLE in offline.warnings
        # the timeline computed without them is not served for the next hour
        assert online.points[0].date == self.BOUGHT
        assert online.warnings == []

    @pytest.mark.asyncio
    async def test_a_piece_without_a_date_is_unchanged(self, setup):
        repository, conn = setup
        self._save(conn, self.SAVED, [("Coin", "3000", "2100", None)])

        timeline = await self._run(repository)

        assert timeline.points[0].date == self.SAVED
        assert timeline.points[0].metrics.net_contributions == Dezimal(2100)
        assert timeline.points[0].metrics.net_return_flows == Dezimal(3000)
        assert timeline.warnings == []

    @pytest.mark.asyncio
    async def test_a_date_added_later_carries_the_piece_back(self, setup):
        repository, conn = setup
        self._save(conn, self.SAVED, [("Coin", "3000", None, None)])
        self._save(conn, date(2026, 10, 1), [("Coin", "3100", "2100", self.BOUGHT)])

        timeline = await self._run(repository)
        by_day = self._by_day(timeline)

        assert timeline.points[0].date == self.BOUGHT
        assert timeline.points[0].metrics.value == self._carried(3000, self.BOUGHT)
        assert by_day[self.SAVED].value == Dezimal(3000)
        assert by_day[date(2026, 10, 1)].net_contributions == Dezimal(2100)
        assert timeline.points[-1].metrics.net_contributions == Dezimal(2100)

    @pytest.mark.asyncio
    async def test_a_date_after_the_first_save_is_ignored(self, setup):
        repository, conn = setup
        self._save(conn, self.SAVED, [("Coin", "3000", "2100", date(2026, 10, 1))])

        timeline = await self._run(repository)

        assert timeline.points[0].date == self.SAVED
        assert timeline.points[0].metrics.net_contributions == Dezimal(2100)

    @pytest.mark.asyncio
    async def test_a_removed_date_stops_carrying_the_piece_back(self, setup):
        repository, conn = setup
        self._save(conn, self.SAVED, [("Coin", "3000", "2100", self.BOUGHT)])
        self._save(conn, date(2026, 10, 1), [("Coin", "3100", "2100", None)])

        timeline = await self._run(repository)

        assert timeline.points[0].date == self.SAVED

    @pytest.mark.asyncio
    async def test_a_changed_date_moves_the_start(self, setup):
        repository, conn = setup
        self._save(conn, self.SAVED, [("Coin", "3000", "2100", self.BOUGHT)])
        self._save(
            conn, date(2026, 10, 1), [("Coin", "3100", "2100", date(2026, 5, 4))]
        )

        timeline = await self._run(repository)

        assert timeline.points[0].date == date(2026, 5, 4)

    @pytest.mark.asyncio
    async def test_weight_added_later_enters_when_saved(self, setup):
        repository, conn = setup
        self._save(conn, self.SAVED, [("Coin", "3000", "2100", self.BOUGHT)])
        self._save(
            conn,
            date(2026, 10, 1),
            [("Coin", "6200", "4400", self.BOUGHT, "2")],
        )

        timeline = await self._run(repository)
        by_day = self._by_day(timeline)

        first = timeline.points[0]
        assert first.date == self.BOUGHT
        # one ounce from the purchase and one when saved, each at half the
        # last cost: every ounce of a piece costs the same
        assert first.metrics.value == self._carried(3000, self.BOUGHT)
        assert first.metrics.net_contributions == Dezimal(2200)
        assert by_day[self.SAVED].value == Dezimal(3000)
        assert by_day[date(2026, 10, 1)].value == Dezimal(6200)
        assert by_day[date(2026, 10, 1)].net_contributions == Dezimal(4400)

    @pytest.mark.asyncio
    async def test_a_grown_piece_spreads_a_corrected_cost_over_its_ounces(self, setup):
        repository, conn = setup
        self._save(conn, self.SAVED, [("Coin", "3000", "2000", self.BOUGHT)])
        self._save(
            conn, date(2026, 10, 1), [("Coin", "6200", "4500", self.BOUGHT, "2")]
        )
        self._save(
            conn, date(2026, 11, 2), [("Coin", "6300", "2499", self.BOUGHT, "2")]
        )

        timeline = await self._run(repository)
        by_day = self._by_day(timeline)

        assert timeline.points[0].metrics.net_contributions == Dezimal("1249.5")
        assert by_day[date(2026, 10, 1)].net_contributions == Dezimal(2499)
        assert timeline.points[-1].metrics.net_contributions == Dezimal(2499)

    @pytest.mark.asyncio
    async def test_pieces_sharing_a_name_keep_their_own_dates(self, setup):
        repository, conn = setup
        later = date(2026, 6, 1)
        self._save(
            conn,
            self.SAVED,
            [
                ("Coin", "3000", "2100", self.BOUGHT),
                ("Coin", "3000", "2300", later),
            ],
        )

        timeline = await self._run(repository)
        by_day = self._by_day(timeline)

        assert timeline.points[0].date == self.BOUGHT
        assert timeline.points[0].metrics.value == self._carried(3000, self.BOUGHT)
        assert by_day[later].value == self._carried(6000, later)
        assert by_day[later].net_contributions == Dezimal(4400)
        # the new piece enters at its worth: only the price moved the return
        held = self._carried(3000, later - timedelta(days=3))
        entering = self._carried(3000, later)
        assert (
            by_day[later].period_return == Dezimal(2) * entering / (held + entering) - 1
        )
        assert by_day[self.SAVED].value == Dezimal(6000)
        assert by_day[self.SAVED].net_contributions == Dezimal(4400)

    @pytest.mark.asyncio
    async def test_an_undated_piece_sharing_the_name_enters_when_saved(self, setup):
        repository, conn = setup
        self._save(
            conn,
            self.SAVED,
            [("Coin", "3000", "2100", self.BOUGHT), ("Coin", "3000", "2900", None)],
        )

        timeline = await self._run(repository)
        by_day = self._by_day(timeline)

        assert timeline.points[0].metrics.value == self._carried(3000, self.BOUGHT)
        saved = by_day[self.SAVED]
        assert saved.value == Dezimal(6000)
        assert saved.net_contributions == Dezimal(5000)
        held = self._carried(3000, self.SAVED - timedelta(days=1))
        assert saved.period_return == Dezimal(6000) / (held + Dezimal(3000)) - 1

    @pytest.mark.asyncio
    async def test_a_piece_in_another_currency_is_priced_through_eur(self, setup):
        repository, conn = setup
        self._save(
            conn,
            self.SAVED,
            [("Coin", "2400", "1600", self.BOUGHT, "1", "GBP")],
        )
        rates = {
            "EUR": {"GBP": Dezimal("0.8")},
            "GBP": {"EUR": Dezimal("1.25")},
        }

        timeline = await self._run(repository, exchange_rates=rates)

        first = timeline.points[0].metrics
        assert timeline.points[0].date == self.BOUGHT
        assert first.value == self._carried(3000, self.BOUGHT)
        assert first.net_contributions == Dezimal(2000)
        assert self._by_day(timeline)[self.SAVED].value == Dezimal(3000)

    @pytest.mark.asyncio
    async def test_a_piece_saved_before_the_cutoff_follows_the_dataset(self, setup):
        repository, conn = setup
        saved = date(2026, 5, 5)
        self._save(conn, saved, [("Coin", "9999", "2100", self.BOUGHT)])

        timeline = await self._run(repository)
        by_day = self._by_day(timeline)

        # before the cutoff the stored value gives way to the day's price, so
        # the carried-back days and the snapshot read the same prices
        assert by_day[saved].value == _METAL_EUR[saved]
        assert by_day[self.BOUGHT].value == _METAL_EUR[self.BOUGHT]
        # weekends carry the Friday close
        assert by_day[date(2026, 5, 9)].value == _METAL_EUR[date(2026, 5, 8)]

    @pytest.mark.asyncio
    async def test_a_save_before_the_cutoff_follows_prices_until_the_next(self, setup):
        repository, conn = setup
        self._save(conn, date(2026, 3, 2), [("Coin", "2500", "2100", None)])
        self._save(conn, date(2026, 9, 1), [("Coin", "3000", "2100", None)])
        self._save(conn, date(2026, 10, 1), [("Coin", "3050", "2100", None)])

        timeline = await self._run(repository)
        by_day = self._by_day(timeline)

        assert timeline.points[0].date == date(2026, 3, 2)
        assert by_day[date(2026, 3, 10)].value == _METAL_EUR[date(2026, 3, 10)]
        assert by_day[date(2026, 3, 14)].value == _METAL_EUR[date(2026, 3, 13)]
        # still the March save after the cutoff: no fall back to its old value
        for day in (date(2026, 6, 12), date(2026, 6, 15), date(2026, 8, 31)):
            assert by_day[day].value == _metal_close(day)
        assert date(2026, 7, 15) in by_day
        # a save after the cutoff keeps its stored value until the next
        assert by_day[date(2026, 9, 1)].value == Dezimal(3000)
        assert by_day[date(2026, 9, 30)].value == Dezimal(3000)
        assert by_day[date(2026, 10, 1)].value == Dezimal(3050)

    @pytest.mark.asyncio
    async def test_a_range_opens_with_the_carried_value(self, setup):
        repository, conn = setup
        self._save(conn, self.SAVED, [("Coin", "3000", "2100", self.BOUGHT)])
        opening = date(2026, 7, 1)

        timeline = await self._run(repository, from_date=opening)

        assert timeline.points[0].date == opening
        assert timeline.opening_value == self._carried(3000, opening)
        assert timeline.points[-1].metrics.net_contributions == Dezimal(0)

    @pytest.mark.asyncio
    async def test_a_range_starting_on_the_purchase_day_opens_with_the_piece(
        self, setup
    ):
        repository, conn = setup
        later = date(2026, 6, 1)
        self._save(
            conn,
            self.SAVED,
            [("Coin", "3000", "2100", self.BOUGHT), ("Coin", "3000", "2300", later)],
        )

        # the second coin is bought inside the first range, before the second
        for opening, contributed in ((self.BOUGHT, Dezimal(2300)), (later, Dezimal(0))):
            timeline = await self._run(repository, from_date=opening)
            first = timeline.points[0].metrics

            assert timeline.points[0].date == opening
            assert timeline.opening_value == first.value
            assert first.gain == Dezimal(0)
            assert first.net_contributions == Dezimal(0)
            assert timeline.points[-1].metrics.net_contributions == contributed

    @pytest.mark.asyncio
    async def test_a_range_starting_on_the_first_save_opens_with_the_piece(self, setup):
        repository, conn = setup
        self._save(conn, self.SAVED, [("Coin", "3000", "2100", self.BOUGHT)])

        timeline = await self._run(repository, from_date=self.SAVED)

        first = timeline.points[0]
        assert first.date == self.SAVED
        assert timeline.opening_value == Dezimal(3000)
        assert first.metrics.value == Dezimal(3000)
        assert first.metrics.gain == Dezimal(0)
        assert first.metrics.net_contributions == Dezimal(0)

    @pytest.mark.asyncio
    async def test_the_carried_value_meets_the_save_on_the_last_close(self, setup):
        repository, conn = setup
        self._save(conn, self.SAVED, [("Coin", "3000", "2100", self.BOUGHT)])

        by_day = self._by_day(await self._run(repository))

        # scaled to the close before the save, which never changes again
        assert by_day[self.SAVED - timedelta(days=1)].value == Dezimal(3000)
        assert by_day[self.SAVED].period_return == Dezimal(0)

    async def _points_of(self, repository, days, **query):
        by_day = self._by_day(await self._run(repository, **query))
        return {day: by_day[day] for day in days}

    @pytest.mark.asyncio
    async def test_a_same_name_piece_added_later_leaves_the_first_alone(self, setup):
        repository, conn = setup
        earlier = (self.BOUGHT, date(2026, 6, 15), date(2026, 8, 31), self.SAVED)
        self._save(conn, self.SAVED, [("Coin", "3000", "2100", self.BOUGHT)])
        alone = await self._points_of(repository, earlier)
        second = date(2026, 10, 15)
        self._save(
            conn,
            date(2026, 10, 20),
            [("Coin", "3100", "2100", self.BOUGHT), ("Coin", "3100", "3200", second)],
        )

        timeline = await self._run(repository)
        by_day = self._by_day(timeline)

        assert {day: by_day[day] for day in earlier} == alone
        # the second coin counts from its own purchase, never before it
        assert by_day[second - timedelta(days=1)].net_contributions == Dezimal(2100)
        assert by_day[second].net_contributions == Dezimal(5300)
        assert by_day[second].value == Dezimal(3000) + self._carried(
            3100, second, saved=date(2026, 10, 20)
        )

    @pytest.mark.asyncio
    async def test_removing_a_same_name_piece_leaves_the_other_alone(self, setup):
        repository, conn = setup
        earlier = (self.BOUGHT, date(2026, 5, 29), date(2026, 6, 1), self.SAVED)
        pieces = [
            ("Coin", "3000", "2100", self.BOUGHT),
            ("Coin", "3000", "2300", date(2026, 6, 1)),
        ]
        self._save(conn, self.SAVED, pieces)
        both = await self._points_of(repository, earlier)
        self._save(conn, date(2026, 10, 1), [("Coin", "3100", "2100", self.BOUGHT)])

        by_day = self._by_day(await self._run(repository))

        assert {day: by_day[day] for day in earlier} == both
        assert by_day[date(2026, 5, 29)].net_contributions == Dezimal(2100)

    @pytest.mark.asyncio
    async def test_same_name_pieces_add_up_like_distinct_ones(self, setup):
        repository, conn = setup
        self._save(
            conn,
            self.SAVED,
            [("Coin", "3000", "2100", None), ("Coin", "3000", None, None)],
        )
        merged = await self._run(repository)

        other_repository, other_conn = await self._fresh(setup)
        self._save(
            other_conn,
            self.SAVED,
            [("Coin", "3000", "2100", None), ("Coin B", "3000", None, None)],
        )
        distinct = await self._run(other_repository)

        assert [point.metrics for point in merged.points] == [
            point.metrics for point in distinct.points
        ]
        assert merged.points[-1].metrics.net_contributions == Dezimal(5100)
        assert merged.quality == distinct.quality

    @staticmethod
    async def _fresh(setup):
        connection = sqlite3.connect(":memory:")
        connection.row_factory = sqlite3.Row
        connection.executescript(_SCHEMA)
        return GainsTimelineSQLRepository(DBClient(connection)), connection

    @pytest.mark.asyncio
    async def test_a_renamed_piece_continues_without_doubling(self, setup):
        repository, conn = setup
        saved = date(2026, 7, 1)
        self._save(conn, saved, [("Coin", "2900", "2100", self.BOUGHT)])
        before = await self._points_of(
            repository, (self.BOUGHT, date(2026, 6, 15), date(2026, 6, 30), saved)
        )
        self._save(
            conn, date(2026, 10, 1), [("Krugerrand", "3100", "2100", self.BOUGHT)]
        )

        timeline = await self._run(repository)
        by_day = self._by_day(timeline)

        assert {day: by_day[day] for day in before} == before
        assert by_day[date(2026, 10, 1)].value == Dezimal(3100)
        assert by_day[date(2026, 10, 1)].net_contributions == Dezimal(2100)
        assert timeline.quality == GainsQuality.COMPLETE

    @pytest.mark.asyncio
    async def test_a_currency_change_is_never_carried_back_twice(self, setup):
        repository, conn = setup
        saved = date(2026, 7, 1)
        self._save(conn, saved, [("Coin", "2900", "2100", self.BOUGHT)])
        self._save(
            conn,
            date(2026, 10, 1),
            [("Coin", "3410", "2310", self.BOUGHT, "1", "USD")],
        )
        rates = {
            "EUR": {"USD": Dezimal("1.1")},
            "USD": {"EUR": Dezimal(1) / Dezimal("1.1")},
        }

        by_day = self._by_day(await self._run(repository, exchange_rates=rates))

        assert by_day[self.BOUGHT].value == self._carried(2900, self.BOUGHT, saved)
        assert by_day[date(2026, 9, 30)].value == Dezimal(2900)

    @pytest.mark.asyncio
    async def test_a_base_currency_without_metal_prices_converts_each_day(self, setup):
        repository, conn = setup
        self._save(conn, self.SAVED, [("Coin", "2400", None, self.BOUGHT, "1", "GBP")])
        fx = AsyncMock()
        fx.get_historic_rates.return_value = HistoricExchangeRates(
            series={
                "GBP": HistoricExchangeRateSeries(
                    days=tuple(_METAL_DAYS),
                    units_per_eur=tuple(Dezimal("0.8") for _ in _METAL_DAYS),
                )
            }
        )
        use_case = _use_case(repository, metal=_metal_history())
        use_case._historic_fx_provider = fx

        timeline = await use_case.execute(
            GainsTimelineQuery(
                assets=[GainsAssetFilter(product_type=ProductType.COMMODITY)],
                entities=[self.ENTITY],
                base_currency="GBP",
            )
        )

        requested = fx.get_historic_rates.await_args.args[0]
        assert {"EUR", "GBP"} <= set(requested)
        assert GainsWarning.FX_AT_CURRENT_RATES not in timeline.warnings
        assert timeline.points[0].metrics.value == self._carried(2400, self.BOUGHT)

    @pytest.mark.asyncio
    async def test_unpublished_currencies_are_priced_through_eur_each_day(self, setup):
        repository, conn = setup
        saved = date(2026, 3, 2)
        self._save(conn, saved, [("Coin", "2400", None, None, "1", "GBP")])
        per_eur = {
            "GBP": [
                Dezimal("0.8") + Dezimal("0.001") * i for i in range(len(_METAL_DAYS))
            ],
            "CHF": [
                Dezimal("0.95") - Dezimal("0.001") * i for i in range(len(_METAL_DAYS))
            ],
        }
        fx = AsyncMock()
        fx.get_historic_rates.return_value = HistoricExchangeRates(
            series={
                currency: HistoricExchangeRateSeries(
                    days=tuple(_METAL_DAYS), units_per_eur=tuple(values)
                )
                for currency, values in per_eur.items()
            }
        )

        for base in ("CHF", "GBP"):
            use_case = _use_case(repository, metal=_metal_history())
            use_case._historic_fx_provider = fx
            timeline = await use_case.execute(
                GainsTimelineQuery(
                    assets=[GainsAssetFilter(product_type=ProductType.COMMODITY)],
                    entities=[self.ENTITY],
                    base_currency=base,
                    to_date=date(2026, 5, 29),
                )
            )
            by_day = self._by_day(timeline)

            for day in (saved, date(2026, 4, 1), date(2026, 5, 29)):
                rate = per_eur[base][_METAL_DAYS.index(day)]
                assert by_day[day].value == _METAL_EUR[day] * rate
            assert GainsWarning.FX_AT_CURRENT_RATES not in timeline.warnings
            assert GainsWarning.METAL_HISTORY_UNAVAILABLE not in timeline.warnings

    @pytest.mark.asyncio
    async def test_the_old_carried_stretch_is_weekly_with_the_same_return(
        self, setup, monkeypatch
    ):
        repository, conn = setup
        # the second piece starts inside the weekly stretch, between two steps
        self._save(
            conn,
            self.SAVED,
            [
                ("Coin", "3000", "2100", date(2026, 2, 2)),
                ("Bar", "6000", "4300", date(2026, 3, 4), "2"),
            ],
        )
        monkeypatch.setattr(
            "application.use_cases.get_gains_timeline._DAILY_CARRY_BACK",
            timedelta(days=60),
        )
        sparse = await self._run(repository)
        monkeypatch.setattr(
            "application.use_cases.get_gains_timeline._DAILY_CARRY_BACK",
            timedelta(days=3650),
        )
        daily = self._by_day(await self._run(repository))

        sparse_days = [point.date for point in sparse.points]
        assert sparse_days[0] == date(2026, 2, 2)
        assert sparse_days[1] == date(2026, 2, 9)
        assert len(sparse_days) < len(daily)
        assert date(2026, 3, 3) in sparse_days
        assert date(2026, 3, 4) in sparse_days
        for point in sparse.points:
            assert round(point.metrics.index, 12) == round(daily[point.date].index, 12)
            assert point.metrics.value == daily[point.date].value
            assert (
                point.metrics.net_contributions == daily[point.date].net_contributions
            )

    @pytest.mark.asyncio
    async def test_undated_snapshots_without_metal_prices_warn_until_they_return(
        self, setup
    ):
        repository, conn = setup
        self._save(conn, date(2026, 3, 2), [("Coin", "2500", "2100", None)])
        metal = AsyncMock()
        metal.get_price_history.return_value = None
        use_case = _use_case(repository, metal=metal)
        query = GainsTimelineQuery(
            assets=[GainsAssetFilter(product_type=ProductType.COMMODITY)],
            entities=[self.ENTITY],
        )

        offline = await use_case.execute(query)

        assert GainsWarning.METAL_HISTORY_UNAVAILABLE in offline.warnings
        assert offline.quality == GainsQuality.ESTIMATED
        metal.get_price_history.return_value = _metal_rates()

        online = await use_case.execute(query)

        assert GainsWarning.METAL_HISTORY_UNAVAILABLE not in online.warnings
        assert (
            self._by_day(online)[date(2026, 3, 10)].value
            == (_METAL_EUR[date(2026, 3, 10)])
        )


def _piece(
    name,
    value,
    cost,
    purchase_date=None,
    amount="1",
    key=None,
    unit="TROY_OUNCE",
    metal="GOLD",
):
    return {
        "metal": metal,
        "name": name,
        "value": value,
        "cost": cost,
        "purchase_date": purchase_date,
        "amount": amount,
        "key": key,
        "unit": unit,
    }


class TestCommodityPieceIdentity:
    """Pieces are followed by the key each save keeps; weight moved between
    pieces within one save is neither sold nor bought."""

    ENTITY = TestCommodityPurchaseDate.ENTITY
    FIRST = date(2026, 7, 1)
    SECOND = date(2026, 9, 1)

    @classmethod
    def _save(cls, conn, day, pieces):
        position_id = _insert_position(conn, cls.ENTITY, day)
        for piece in pieces:
            conn.execute(
                "INSERT INTO commodity_positions "
                "(id, global_position_id, name, type, currency, market_value, amount, "
                "unit, initial_investment, purchase_date, piece_key) "
                "VALUES (?, ?, ?, ?, 'EUR', ?, ?, ?, ?, ?, ?)",
                (
                    str(uuid4()),
                    position_id,
                    piece["name"],
                    piece["metal"],
                    piece["value"],
                    piece["amount"],
                    piece["unit"],
                    piece["cost"],
                    piece["purchase_date"].isoformat()
                    if piece["purchase_date"]
                    else None,
                    piece["key"],
                ),
            )
        conn.commit()

    async def _run(self, repository, **query):
        query.setdefault(
            "assets", [GainsAssetFilter(product_type=ProductType.COMMODITY)]
        )
        metals = _metal_history(types=(CommodityType.GOLD, CommodityType.SILVER))
        return await _use_case(repository, metal=metals).execute(
            GainsTimelineQuery(entities=[self.ENTITY], **query)
        )

    @staticmethod
    def _by_day(timeline):
        return {point.date: point.metrics for point in timeline.points}

    @staticmethod
    def _ounces(metrics, day, per_ounce, saved):
        """How many ounces a carried value stands for, with ``per_ounce`` the
        value of one ounce on the close before ``saved``."""
        anchor = saved - timedelta(days=1)
        return metrics.value / (per_ounce * _metal_close(day) / _metal_close(anchor))

    @pytest.mark.asyncio
    async def test_a_split_into_dated_pieces_takes_over_the_history(self, setup):
        repository, conn = setup
        self._save(
            conn, self.FIRST, [_piece("Maples", "15000", "10000", None, "5", "k0")]
        )
        bought = [
            date(2026, 3, 2),
            date(2026, 4, 1),
            date(2026, 5, 4),
            date(2026, 6, 1),
            date(2026, 6, 15),
        ]
        self._save(
            conn,
            self.SECOND,
            [
                _piece("Maples", "3100", "2000", day, "1", f"k{index + 1}")
                for index, day in enumerate(bought)
            ],
        )

        timeline = await self._run(repository)
        by_day = self._by_day(timeline)

        assert timeline.points[0].date == bought[0]
        for held, day in enumerate(bought, start=1):
            ounces = self._ounces(by_day[day], day, Dezimal(3000), self.FIRST)
            assert round(ounces, 9) == held
            assert by_day[day].net_contributions == Dezimal(2000 * held)
        for day in (self.FIRST, self.SECOND - timedelta(days=1), self.SECOND):
            assert by_day[day].net_contributions == Dezimal(10000)
        # nothing was sold: only the purchases entered the return
        assert by_day[self.SECOND].net_return_flows == sum(
            (
                by_day[day].net_return_flows
                - by_day[day - timedelta(days=1)].net_return_flows
                if day != bought[0]
                else by_day[day].net_return_flows
                for day in bought
            ),
            Dezimal(0),
        )
        assert by_day[self.SECOND].value == Dezimal(15500)
        assert timeline.quality == GainsQuality.COMPLETE

    @pytest.mark.asyncio
    async def test_a_split_in_two_stages_never_holds_more_than_was_entered(self, setup):
        repository, conn = setup
        self._save(
            conn, self.FIRST, [_piece("Bars", "30000", "20000", None, "10", "k")]
        )
        halves = [
            _piece("Bar", "15500", "10000", date(2026, 3, 2), "5", "a"),
            _piece("Bar", "15500", "10000", None, "5", "b"),
        ]
        self._save(conn, date(2026, 8, 3), halves)
        self._save(
            conn,
            self.SECOND,
            [halves[0]]
            + [
                _piece("Coin", "3100", "2000", date(2026, 4, 1 + day), "1", f"c{day}")
                for day in range(5)
            ],
        )

        timeline = await self._run(repository)
        by_day = self._by_day(timeline)

        for day, held in ((date(2026, 3, 2), 5), (date(2026, 4, 5), 10)):
            ounces = self._ounces(by_day[day], day, Dezimal(3000), self.FIRST)
            assert round(ounces, 9) == held, day
        assert by_day[self.FIRST].value == Dezimal(30000)
        assert by_day[self.SECOND].value == Dezimal(31000)
        assert max(
            round(self._ounces(point.metrics, point.date, Dezimal(3000), self.FIRST), 9)
            for point in timeline.points
            if point.date < self.FIRST
        ) == Dezimal(10)
        assert timeline.quality == GainsQuality.COMPLETE

    @pytest.mark.asyncio
    async def test_a_piece_weighing_less_later_is_carried_back_at_that_weight(
        self, setup
    ):
        repository, conn = setup
        self._save(
            conn,
            self.FIRST,
            [_piece("Bar", "6000", "4000", date(2026, 3, 2), "2", "a")],
        )
        self._save(
            conn,
            self.SECOND,
            [_piece("Bar", "3100", "2000", date(2026, 3, 2), "1", "a")],
        )

        by_day = self._by_day(await self._run(repository))

        # what was bought then is at most what it weighs now
        ounces = self._ounces(
            by_day[date(2026, 3, 2)], date(2026, 3, 2), Dezimal(3000), self.FIRST
        )
        assert round(ounces, 9) == 1
        assert by_day[date(2026, 3, 2)].net_contributions == Dezimal(2000)

    @pytest.mark.asyncio
    async def test_grams_split_in_halves_book_nothing(self, setup):
        repository, conn = setup
        self._save(
            conn, self.FIRST, [_piece("Bar", "8000", "7000", None, "250", "k", "GRAM")]
        )
        self._save(
            conn,
            self.SECOND,
            [
                _piece("Half", "4000", "3500", None, "125", "a", "GRAM"),
                _piece("Half", "4000", "3500", None, "125", "b", "GRAM"),
            ],
        )

        timeline = await self._run(repository)
        by_day = self._by_day(timeline)
        day_before = self.SECOND - timedelta(days=1)

        assert by_day[self.SECOND].net_contributions == Dezimal(7000)
        assert (
            by_day[self.SECOND].net_return_flows == by_day[day_before].net_return_flows
        )
        assert timeline.quality == GainsQuality.COMPLETE

    @pytest.mark.asyncio
    async def test_a_range_reads_the_saves_it_leaves_out(self, setup):
        repository, conn = setup
        self._save(conn, date(2026, 3, 10), [_piece("Old", "30000", None, amount="10")])
        self._save(conn, date(2026, 3, 20), [_piece("Old", "3000", None)])
        self._save(
            conn,
            date(2026, 5, 20),
            [_piece("Old", "3000", None), _piece("New", "6000", "5000", amount="2")],
        )
        self._save(
            conn,
            date(2026, 6, 3),
            [_piece("All", "15000", "9000", date(2026, 2, 2), amount="5")],
        )
        start = date(2026, 5, 4)

        full = self._by_day(await self._run(repository))
        bounded = self._by_day(await self._run(repository, from_date=start))

        assert bounded[start].value == full[start].value
        for day, metrics in bounded.items():
            assert metrics.value == full[day].value, day
            assert (
                metrics.net_contributions
                == full[day].net_contributions - full[start].net_contributions
            ), day

    @pytest.mark.asyncio
    async def test_a_range_prices_a_metal_held_only_before_it(self, setup):
        repository, conn = setup
        silver = _piece(
            "Ag", "900", "900", date(2026, 3, 2), "30", "ag", metal="SILVER"
        )
        self._save(conn, date(2026, 4, 1), [silver])
        gold = _piece("Au", "2000", "2000", key="au")
        self._save(conn, date(2026, 5, 4), [gold])
        self._save(
            conn,
            self.SECOND,
            [gold, _piece("Au2", "2100", "2100", date(2026, 6, 1), key="au2")],
        )

        bounded = await self._run(repository, from_date=self.FIRST)

        assert GainsWarning.METAL_HISTORY_UNAVAILABLE not in bounded.warnings

    @pytest.mark.asyncio
    async def test_weight_added_to_a_carried_purchase_is_an_estimate(self, setup):
        repository, conn = setup
        bar = _piece("Bar", "3000", None, key="b")
        self._save(conn, self.FIRST, [bar])
        coin = _piece("Coin", "3100", "2000", date(2026, 3, 2), key="c")
        self._save(conn, self.SECOND, [bar, coin])

        timeline = await self._run(repository)

        assert timeline.quality == GainsQuality.ESTIMATED
        assert timeline.warnings == [GainsWarning.INFERRED_FLOWS]

    @pytest.mark.asyncio
    async def test_a_dated_addition_without_a_cost_is_an_estimate(self, setup):
        repository, conn = setup
        coin = _piece("Coin", "3000", "2000", key="a")
        self._save(conn, self.FIRST, [coin])
        self._save(
            conn,
            self.SECOND,
            [
                _piece("Coin", "3100", "2000", key="a"),
                _piece("Bar", "3100", None, date(2026, 8, 3), key="b"),
            ],
        )

        timeline = await self._run(repository)

        assert self._by_day(timeline)[date(2026, 8, 3)].net_contributions > Dezimal(
            2000
        )
        assert timeline.quality == GainsQuality.ESTIMATED
        assert timeline.warnings == [GainsWarning.INFERRED_FLOWS]

    @pytest.mark.asyncio
    async def test_weight_added_without_a_cost_is_an_estimate(self, setup):
        repository, conn = setup
        coin = _piece("Coin", "3000", "2000", key="a")
        self._save(conn, self.FIRST, [coin])
        later = _piece("Coin", "3100", "2000", key="a")
        self._save(conn, self.SECOND, [later, _piece("Bar", "3100", None, key="b")])

        timeline = await self._run(repository)
        by_day = self._by_day(timeline)

        assert by_day[self.SECOND].net_contributions == Dezimal(5100)
        assert timeline.quality == GainsQuality.ESTIMATED
        assert timeline.warnings == [GainsWarning.INFERRED_FLOWS]

    @pytest.mark.asyncio
    async def test_weight_added_with_its_cost_is_not_an_estimate(self, setup):
        repository, conn = setup
        coin = _piece("Coin", "3000", "2000", key="a")
        self._save(conn, self.FIRST, [coin])
        later = _piece("Coin", "3100", "2000", key="a")
        self._save(conn, self.SECOND, [later, _piece("Bar", "3100", "2900", key="b")])

        timeline = await self._run(repository)
        by_day = self._by_day(timeline)

        assert by_day[self.SECOND].net_contributions == Dezimal(4900)
        assert timeline.quality == GainsQuality.COMPLETE
        assert timeline.warnings == []

    @pytest.mark.asyncio
    async def test_a_later_addition_bought_before_the_first_save_counts_from_then(
        self, setup
    ):
        repository, conn = setup
        coin = _piece("Coin", "3000", "2000", date(2026, 5, 4), key="a")
        self._save(conn, self.FIRST, [coin])
        self._save(
            conn,
            self.SECOND,
            [coin, _piece("Maple", "3100", "1800", date(2026, 3, 2), key="b")],
        )

        timeline = await self._run(repository)
        by_day = self._by_day(timeline)

        assert timeline.points[0].date == date(2026, 3, 2)
        assert by_day[date(2026, 3, 2)].net_contributions == Dezimal(1800)
        assert by_day[date(2026, 5, 4)].net_contributions == Dezimal(3800)
        assert by_day[self.SECOND].net_contributions == Dezimal(3800)
        assert timeline.quality == GainsQuality.COMPLETE

    @pytest.mark.asyncio
    async def test_a_legacy_coin_renamed_twice_between_refreshes_books_nothing(
        self, setup
    ):
        repository, conn = setup
        # saved before keys existed: every refresh writes new rows
        for day, name in (
            (self.FIRST, "Coin"),
            (date(2026, 7, 15), "Coin"),
            (date(2026, 8, 3), "Old coin"),
            (date(2026, 8, 17), "Old coin"),
            (self.SECOND, "Krugerrand"),
        ):
            self._save(conn, day, [_piece(name, "3000", "1300")])

        timeline = await self._run(repository)

        assert {point.metrics.net_contributions for point in timeline.points} == {
            Dezimal(1300)
        }
        assert timeline.quality == GainsQuality.COMPLETE

    @pytest.mark.asyncio
    async def test_a_merge_moves_the_weight_without_selling(self, setup):
        repository, conn = setup
        self._save(
            conn,
            self.FIRST,
            [
                _piece("Bar", "15000", "10500", date(2026, 3, 2), "5", "a"),
                _piece("Bar", "15000", "10500", date(2026, 3, 2), "5", "b"),
            ],
        )
        self._save(
            conn,
            self.SECOND,
            [_piece("Bar", "31000", "21000", date(2026, 3, 2), "10", "c")],
        )

        by_day = self._by_day(await self._run(repository))

        day_before = self.SECOND - timedelta(days=1)
        assert by_day[date(2026, 3, 2)].net_contributions == Dezimal(21000)
        assert by_day[day_before].net_contributions == Dezimal(21000)
        assert by_day[self.SECOND].net_contributions == Dezimal(21000)
        assert (
            by_day[self.SECOND].net_return_flows == by_day[day_before].net_return_flows
        )
        assert by_day[self.SECOND].value == Dezimal(31000)

    @pytest.mark.asyncio
    async def test_dating_one_of_two_cost_twins_keeps_both(self, setup):
        repository, conn = setup
        self._save(
            conn,
            self.FIRST,
            [
                _piece("Maple", "3000", "1000", key="a"),
                _piece("Maple", "3000", "2000", key="b"),
            ],
        )
        self._save(
            conn,
            self.SECOND,
            [
                _piece("Maple", "3100", "1000", key="a"),
                _piece("Maple", "3100", "2000", date(2026, 3, 2), key="b"),
            ],
        )

        timeline = await self._run(repository)
        by_day = self._by_day(timeline)

        assert timeline.points[0].date == date(2026, 3, 2)
        assert by_day[date(2026, 3, 2)].net_contributions == Dezimal(2000)
        assert by_day[self.FIRST].net_contributions == Dezimal(3000)
        assert by_day[self.SECOND].net_contributions == Dezimal(3000)
        assert timeline.quality == GainsQuality.COMPLETE

    @pytest.mark.asyncio
    async def test_a_replacement_of_the_same_weight_books_nothing(self, setup):
        repository, conn = setup
        self._save(conn, self.FIRST, [_piece("Maple", "3000", "1500", key="a")])
        self._save(conn, self.SECOND, [_piece("Britannia", "3100", "3150", key="b")])

        timeline = await self._run(repository)
        by_day = self._by_day(timeline)
        day_before = self.SECOND - timedelta(days=1)

        assert by_day[self.SECOND].net_contributions == Dezimal(1500)
        assert (
            by_day[self.SECOND].net_return_flows == by_day[day_before].net_return_flows
        )
        assert by_day[self.SECOND].value == Dezimal(3100)
        assert timeline.quality == GainsQuality.COMPLETE

    @pytest.mark.asyncio
    async def test_a_replacement_bought_later_keeps_the_first_history(self, setup):
        repository, conn = setup
        self._save(
            conn,
            self.FIRST,
            [_piece("Maple", "3000", "1500", date(2026, 3, 2), key="a")],
        )
        self._save(
            conn,
            self.SECOND,
            [_piece("Britannia", "3100", "3150", date(2026, 8, 3), key="b")],
        )

        timeline = await self._run(repository)
        by_day = self._by_day(timeline)
        day_before = self.SECOND - timedelta(days=1)

        assert timeline.points[0].date == date(2026, 3, 2)
        assert by_day[date(2026, 3, 2)].net_contributions == Dezimal(1500)
        assert by_day[self.SECOND].net_contributions == Dezimal(1500)
        assert (
            by_day[self.SECOND].net_return_flows == by_day[day_before].net_return_flows
        )
        assert by_day[self.SECOND].value == Dezimal(3100)
        assert timeline.quality == GainsQuality.COMPLETE

    @pytest.mark.asyncio
    async def test_a_reweigh_with_a_dated_addition_carries_the_addition(self, setup):
        repository, conn = setup
        self._save(conn, self.FIRST, [_piece("Bar", "15000", "10000", None, "5", "a")])
        self._save(
            conn,
            self.SECOND,
            [
                _piece("Bar", "9300", "6000", None, "3", "a"),
                _piece("Coin", "6200", "4000", date(2026, 3, 2), "2", "b"),
            ],
        )

        timeline = await self._run(repository)
        by_day = self._by_day(timeline)

        assert timeline.points[0].date == date(2026, 3, 2)
        assert (
            round(
                self._ounces(
                    by_day[date(2026, 3, 2)],
                    date(2026, 3, 2),
                    Dezimal(3000),
                    self.FIRST,
                ),
                9,
            )
            == 2
        )
        assert by_day[date(2026, 3, 2)].net_contributions == Dezimal(4000)
        assert by_day[self.FIRST].net_contributions == Dezimal(10000)
        assert by_day[self.SECOND].net_contributions == Dezimal(10000)
        assert by_day[self.SECOND].value == Dezimal(15500)
        assert timeline.quality == GainsQuality.COMPLETE

    @pytest.mark.asyncio
    async def test_an_empty_save_ends_every_piece(self, setup):
        repository, conn = setup
        self._save(
            conn,
            self.FIRST,
            [_piece("Coin", "3000", "1500", date(2026, 3, 2), key="a")],
        )
        self._save(conn, date(2026, 8, 3), [])
        self._save(
            conn,
            self.SECOND,
            [_piece("Coin", "3100", "3150", date(2026, 8, 17), key="a")],
        )

        timeline = await self._run(repository)
        by_day = self._by_day(timeline)

        # the key the page kept does not bring back what the empty save ended
        assert by_day[date(2026, 3, 2)].net_contributions == Dezimal(1500)
        assert by_day[date(2026, 8, 3)].value == Dezimal(0)
        assert by_day[date(2026, 8, 16)].value == Dezimal(0)
        # the second coin enters on its own purchase, not on the first one's
        assert by_day[date(2026, 8, 17)].net_contributions - by_day[
            date(2026, 8, 16)
        ].net_contributions == Dezimal(3150)
        assert by_day[self.SECOND].net_contributions == (
            by_day[date(2026, 8, 17)].net_contributions
        )

    @pytest.mark.asyncio
    async def test_rows_repeating_a_key_stay_separate_pieces(self, setup):
        repository, conn = setup
        self._save(
            conn,
            self.FIRST,
            [
                _piece("Coin", "3000", "2000", date(2026, 3, 2), key="a"),
                _piece("Coin", "3000", "2500", date(2026, 5, 4), key="a"),
            ],
        )

        by_day = self._by_day(await self._run(repository))

        assert by_day[date(2026, 3, 2)].net_contributions == Dezimal(2000)
        assert by_day[date(2026, 5, 4)].net_contributions == Dezimal(4500)
        assert by_day[self.FIRST].value == Dezimal(6000)

    @pytest.mark.asyncio
    async def test_any_edit_of_a_kept_piece_continues_it(self, setup):
        repository, conn = setup
        self._save(conn, self.FIRST, [_piece("Coin", "3000", None, key="a")])
        self._save(
            conn,
            self.SECOND,
            [_piece("Krugerrand", "3100", "2100", date(2026, 3, 2), key="a")],
        )

        timeline = await self._run(repository)
        by_day = self._by_day(timeline)

        assert timeline.points[0].date == date(2026, 3, 2)
        assert by_day[date(2026, 3, 2)].net_contributions == Dezimal(2100)
        assert by_day[self.SECOND].net_contributions == Dezimal(2100)
        assert by_day[self.SECOND].value == Dezimal(3100)
        assert timeline.quality == GainsQuality.COMPLETE

    @pytest.mark.asyncio
    async def test_a_named_filter_returns_every_piece_of_that_name(self, setup):
        repository, conn = setup
        self._save(
            conn,
            self.FIRST,
            [
                _piece("Coin", "3000", "2100", key="a"),
                _piece("Coin", "6000", "4200", amount="2", key="b"),
                _piece("Coin#2", "5000", "4000", amount="2", key="c"),
            ],
        )

        for asset_key, value in (("GOLD:Coin", 9000), ("GOLD:Coin#2", 5000)):
            timeline = await self._run(
                repository,
                assets=[
                    GainsAssetFilter(
                        product_type=ProductType.COMMODITY, asset_keys=[asset_key]
                    )
                ],
                from_date=self.FIRST + timedelta(days=5),
            )
            assert timeline.points[-1].metrics.value == Dezimal(value)

    @pytest.mark.asyncio
    async def test_legacy_rows_pair_only_when_unambiguous(self, setup):
        repository, conn = setup
        # saved by an older app: no keys, so the rows are paired by name
        self._save(
            conn,
            self.FIRST,
            [_piece("Coin", "3000", "2000"), _piece("Bar", "3000", "2000")],
        )
        self._save(
            conn,
            self.SECOND,
            [
                _piece("Coin", "3100", "2100", date(2026, 3, 2)),
                _piece("Bar", "3100", "2000"),
            ],
        )

        timeline = await self._run(repository)
        by_day = self._by_day(timeline)

        assert timeline.points[0].date == date(2026, 3, 2)
        assert by_day[date(2026, 3, 2)].net_contributions == Dezimal(2100)
        assert by_day[self.FIRST].net_contributions == Dezimal(4100)
        assert by_day[self.SECOND].net_contributions == Dezimal(4100)
        assert timeline.quality == GainsQuality.COMPLETE

    @pytest.mark.asyncio
    async def test_ambiguous_legacy_rows_move_no_money(self, setup):
        repository, conn = setup
        self._save(
            conn,
            self.FIRST,
            [_piece("Coin", "3000", "2000"), _piece("Coin", "3000", "1000")],
        )
        # both twins edited: nothing tells which row became which, so both are
        # first seen here; the dated one still explains the first save
        self._save(
            conn,
            self.SECOND,
            [
                _piece("Coin", "3100", "2000", date(2026, 3, 2)),
                _piece("Coin", "3100", "1100"),
            ],
        )

        timeline = await self._run(repository)
        by_day = self._by_day(timeline)
        day_before = self.SECOND - timedelta(days=1)

        assert timeline.points[0].date == date(2026, 3, 2)
        assert by_day[date(2026, 3, 2)].net_contributions == Dezimal(2000)
        assert (
            by_day[self.SECOND].net_contributions
            == by_day[day_before].net_contributions
        )
        assert (
            by_day[self.SECOND].net_return_flows == by_day[day_before].net_return_flows
        )
        assert by_day[self.SECOND].value == Dezimal(6200)
        assert timeline.quality == GainsQuality.COMPLETE

    @pytest.mark.asyncio
    async def test_keyed_twins_read_like_pieces_with_their_own_names(self, setup):
        repository, conn = setup
        twins = (
            [
                _piece("Coin", "3000", "2000", key="a"),
                _piece("Coin", "3000", "1000", key="b"),
            ],
            [
                _piece("Coin", "3100", "2000", date(2026, 4, 1), key="a"),
                _piece("Coin", "6200", "2200", None, "2", key="b"),
            ],
        )
        self._save(conn, self.FIRST, twins[0])
        self._save(conn, self.SECOND, twins[1])
        keyed = await self._run(repository)

        conn.execute("DELETE FROM commodity_positions")
        conn.execute("DELETE FROM global_positions")
        for day, pieces in zip((self.FIRST, self.SECOND), twins):
            self._save(
                conn,
                day,
                [dict(piece, name=f"Coin {piece['key']}") for piece in pieces],
            )
        named = await self._run(repository)

        assert [(p.date, p.metrics) for p in keyed.points] == [
            (p.date, p.metrics) for p in named.points
        ]
        assert keyed.quality == named.quality


def _account(conn, entity_id):
    account_id = str(uuid4())
    conn.execute(
        "INSERT INTO entity_accounts (id, entity_id, deleted_at) VALUES (?, ?, NULL)",
        (account_id, str(entity_id)),
    )
    return account_id


class TestFlowDetailsTakenFromSnapshots:
    """What a movement does not say about its asset comes from the snapshots."""

    @staticmethod
    def _fund(conn, position_id, *portfolio_names, isin=_MANUAL_ISIN):
        for name in portfolio_names:
            portfolio_id = None
            if name is not None:
                portfolio_id = str(uuid4())
                conn.execute(
                    "INSERT INTO fund_portfolios (id, global_position_id, name) "
                    "VALUES (?, ?, ?)",
                    (portfolio_id, position_id, name),
                )
            conn.execute(
                "INSERT INTO fund_positions "
                "(id, global_position_id, name, isin, currency, market_value, shares, "
                "initial_investment, portfolio_id) "
                "VALUES (?, ?, 'Fund', ?, 'EUR', '100', '1', '90', ?)",
                (str(uuid4()), position_id, isin, portfolio_id),
            )

    @staticmethod
    def _stock(conn, position_id, equity_type, isin=_MANUAL_ISIN):
        conn.execute(
            "INSERT INTO stock_positions "
            "(id, global_position_id, name, ticker, isin, currency, market_value, "
            "shares, initial_investment, type) "
            "VALUES (?, ?, 'Stock', NULL, ?, 'EUR', '100', '1', '90', ?)",
            (str(uuid4()), position_id, isin, equity_type),
        )

    @staticmethod
    async def _flows(repository, product_type, *entity_ids):
        return await repository.get_flows(
            [GainsAssetFilter(product_type=product_type)],
            [str(entity_id) for entity_id in entity_ids],
        )

    async def _portfolios(self, repository, *entity_ids):
        flows = await self._flows(repository, ProductType.FUND, *entity_ids)
        return [flow.portfolio_name for flow in flows]

    async def _equity_types(self, repository, *entity_ids):
        flows = await self._flows(repository, ProductType.STOCK_ETF, *entity_ids)
        return [flow.equity_type for flow in flows]

    @pytest.mark.asyncio
    async def test_portfolio_comes_from_the_next_snapshot_or_else_the_previous(
        self, setup
    ):
        repository, conn = setup
        entity_id = uuid4()
        for day, portfolio in (("2025-01-05", "First"), ("2025-01-15", "Second")):
            self._fund(conn, _insert_position(conn, entity_id, day), portfolio)
        for day in ("2025-01-01", "2025-01-05", "2025-01-10", "2025-01-20"):
            _investment_tx(
                conn, entity_id, "BUY", day, "1", product_type="FUND", source="REAL"
            )

        assert await self._portfolios(repository, entity_id) == [
            "First",
            "First",
            "Second",
            "Second",
        ]

    @pytest.mark.asyncio
    async def test_a_snapshot_with_the_fund_in_two_portfolios_is_skipped(self, setup):
        repository, conn = setup
        entity_id = uuid4()
        for day, portfolios in (
            ("2025-01-05", ("First",)),
            ("2025-01-15", ("First", "Second")),
            ("2025-01-25", ("Second", "Second")),
            ("2025-02-05", (None, "First")),
        ):
            self._fund(conn, _insert_position(conn, entity_id, day), *portfolios)
        for day in ("2025-01-10", "2025-01-30"):
            _investment_tx(
                conn, entity_id, "BUY", day, "1", product_type="FUND", source="REAL"
            )

        assert await self._portfolios(repository, entity_id) == ["Second", "Second"]

    @pytest.mark.asyncio
    async def test_the_portfolio_of_the_movement_wins(self, setup):
        repository, conn = setup
        entity_id = uuid4()
        self._fund(conn, _insert_position(conn, entity_id, "2025-01-05"), "Snapshot")
        for day, portfolio in (("2025-01-01", "Own"), ("2025-01-02", "")):
            _investment_tx(
                conn,
                entity_id,
                "BUY",
                day,
                "1",
                product_type="FUND",
                source="REAL",
                portfolio_name=portfolio,
            )

        assert await self._portfolios(repository, entity_id) == ["Own", "Snapshot"]

    @pytest.mark.asyncio
    async def test_equity_type_comes_from_the_next_snapshot_or_else_the_last(
        self, setup
    ):
        repository, conn = setup
        entity_id = uuid4()
        for day, equity_type in (
            ("2025-01-05", "STOCK"),
            ("2025-01-15", "CFD"),
            ("2025-01-25", "ETF"),
        ):
            self._stock(conn, _insert_position(conn, entity_id, day), equity_type)
        for day, subtype in (
            ("2025-01-01", None),
            ("2025-01-02", "ETF"),
            ("2025-01-03", "OTHER"),
            ("2025-01-10", None),
            ("2025-01-30", None),
        ):
            _investment_tx(
                conn, entity_id, "BUY", day, "1", source="REAL", subtype=subtype
            )

        assert await self._equity_types(repository, entity_id) == [
            EquityType.STOCK,
            EquityType.ETF,
            EquityType.STOCK,
            EquityType.ETF,
            EquityType.ETF,
        ]

    @pytest.mark.asyncio
    async def test_a_movement_of_an_asset_never_held_stays_without_details(self, setup):
        repository, conn = setup
        entity_id = uuid4()
        position_id = _insert_position(conn, entity_id, "2025-01-05")
        self._fund(conn, position_id, "Portfolio", isin="IE00OTHER001")
        self._stock(conn, position_id, "ETF", isin="IE00OTHER001")
        for product_type in ("FUND", "STOCK_ETF"):
            _investment_tx(
                conn,
                entity_id,
                "BUY",
                "2025-01-01",
                "1",
                product_type=product_type,
                source="REAL",
            )

        assert await self._portfolios(repository, entity_id) == [None]
        assert await self._equity_types(repository, entity_id) == [None]

    @pytest.mark.asyncio
    async def test_details_never_come_from_another_account_source_or_entity(
        self, setup
    ):
        repository, conn = setup
        entity_id, other_entity_id = uuid4(), uuid4()
        first, second = _account(conn, entity_id), _account(conn, entity_id)
        for owner, account_id, source, portfolio, equity_type in (
            (entity_id, first, "REAL", "First", "STOCK"),
            (entity_id, second, "REAL", "Second", "ETF"),
            (entity_id, first, "MANUAL", "Manual", "ETF"),
            (other_entity_id, None, "REAL", "Other", "STOCK"),
        ):
            position_id = _insert_position(
                conn, owner, "2025-01-05", source=source, account_id=account_id
            )
            self._fund(conn, position_id, portfolio)
            self._stock(conn, position_id, equity_type)
        for day, account_id, source in (
            ("2025-01-01", first, "REAL"),
            ("2025-01-02", second, "REAL"),
            ("2025-01-03", first, "MANUAL"),
            ("2025-01-04", second, "MANUAL"),
            ("2025-01-05", None, "REAL"),
        ):
            for product_type in ("FUND", "STOCK_ETF"):
                _investment_tx(
                    conn,
                    entity_id,
                    "BUY",
                    day,
                    "1",
                    product_type=product_type,
                    source=source,
                    account_id=account_id,
                )

        entities = (entity_id, other_entity_id)
        assert await self._portfolios(repository, *entities) == [
            "First",
            "Second",
            "Manual",
            None,
            None,
        ]
        assert await self._equity_types(repository, *entities) == [
            EquityType.STOCK,
            EquityType.ETF,
            EquityType.ETF,
            None,
            None,
        ]

    @pytest.mark.asyncio
    async def test_deposits_are_matched_by_account_and_date(self, setup):
        repository, conn = setup
        entity_id = uuid4()
        first, second = _account(conn, entity_id), _account(conn, entity_id)
        for day, account_id, amount in (
            ("2025-01-02", first, "100"),
            ("2025-01-03", first, "150"),
            ("2025-01-02", second, "200"),
        ):
            _deposit_holding(
                conn,
                _insert_position(conn, entity_id, day, account_id=account_id),
                amount,
                "0.02",
                "2025-01-01T09:00:00",
                "2025-02-01",
            )
        for tx_type, moment, account_id in (
            ("INVESTMENT", "2025-01-01T09:00:00", first),
            ("INVESTMENT", "2025-01-01T10:00:00", second),
            ("INVESTMENT", "2025-01-02T09:00:00", first),
            ("REPAYMENT", "2025-02-01T09:00:00", first),
            ("INTEREST", "2025-02-01T10:00:00", second),
            ("INTEREST", "2025-02-02T09:00:00", second),
        ):
            _investment_tx(
                conn,
                entity_id,
                tx_type,
                moment,
                "1",
                product_type="DEPOSIT",
                source="REAL",
                account_id=account_id,
            )

        flows = await self._flows(repository, ProductType.DEPOSIT, entity_id)

        of_first = "DEPOSIT:2025-01-01:2025-02-01:100:EUR"
        of_second = "DEPOSIT:2025-01-01:2025-02-01:200:EUR"
        assert [(flow.transaction_type, flow.asset_key) for flow in flows] == [
            (TxType.INVESTMENT, of_first),
            (TxType.INVESTMENT, of_second),
            (TxType.REPAYMENT, of_first),
            (TxType.INTEREST, of_second),
        ]

    @pytest.mark.asyncio
    async def test_the_snapshots_are_not_read_again_for_every_movement(self, setup):
        repository, conn = setup
        entity_id = uuid4()
        isins = [f"IE00{index:08d}" for index in range(10)]
        start = date(2025, 1, 1)
        for offset in range(120):
            position_id = _insert_position(
                conn, entity_id, (start + timedelta(days=offset)).isoformat()
            )
            for isin in isins:
                self._fund(conn, position_id, "Portfolio", isin=isin)
                self._stock(conn, position_id, "ETF", isin=isin)

        async def work(movements):
            conn.execute("DELETE FROM investment_transactions")
            for index in range(movements):
                for product_type in ("FUND", "STOCK_ETF"):
                    _investment_tx(
                        conn,
                        entity_id,
                        "BUY",
                        "2024-12-31",
                        "1",
                        product_type=product_type,
                        source="REAL",
                        isin=isins[index % len(isins)],
                    )
            steps = 0

            def count():
                nonlocal steps
                steps += 1

            conn.set_progress_handler(count, 1000)
            assert await self._portfolios(repository, entity_id) == (
                ["Portfolio"] * movements
            )
            assert await self._equity_types(repository, entity_id) == (
                [EquityType.ETF] * movements
            )
            conn.set_progress_handler(None, 0)
            return steps

        assert await work(200) < 3 * await work(20)


class TestSnapshotColumns:
    @pytest.mark.asyncio
    async def test_stocks_and_funds_read_the_same_alone_and_with_other_products(
        self, setup
    ):
        repository, conn = setup
        entity_id = uuid4()
        position_id = _insert_position(conn, entity_id, "2025-01-01")
        portfolio_id = str(uuid4())
        conn.execute(
            "INSERT INTO fund_portfolios (id, global_position_id, name) "
            "VALUES (?, ?, 'Portfolio')",
            (portfolio_id, position_id),
        )
        conn.execute(
            "INSERT INTO fund_positions "
            "(id, global_position_id, name, isin, currency, market_value, shares, "
            "initial_investment, portfolio_id) "
            "VALUES (?, ?, 'Fund', 'IE00FUND0001', 'USD', '100', NULL, NULL, ?)",
            (str(uuid4()), position_id, portfolio_id),
        )
        _stock_holding(conn, position_id, "2", "200", "150")
        _deposit_holding(
            conn, position_id, "1000", "0.02", "2025-01-01T09:00:00", "2025-02-01"
        )
        conn.execute(
            "INSERT INTO crypto_currency_positions "
            "(id, global_position_id, name, symbol, amount, type, market_value, currency) "
            "VALUES (?, ?, 'Bitcoin', 'BTC', '1', 'COIN', '300', 'EUR')",
            (str(uuid4()), position_id),
        )

        async def valuations(*product_types):
            (snapshot,) = await repository.get_asset_snapshots(
                [GainsAssetFilter(product_type=item) for item in product_types],
                [str(entity_id)],
            )
            return {item.product_type: item for item in snapshot.valuations}

        listed = (ProductType.STOCK_ETF, ProductType.FUND)
        others = (ProductType.DEPOSIT, ProductType.CRYPTO)
        alone = await valuations(*listed)
        together = await valuations(*listed, *others)

        assert alone == {item: together[item] for item in listed}
        assert alone[ProductType.FUND] == AssetValuation(
            product_type=ProductType.FUND,
            asset_key="IE00FUND0001",
            currency="USD",
            market_value=Dezimal(100),
            portfolio_name="Portfolio",
        )
        assert alone[ProductType.STOCK_ETF] == AssetValuation(
            product_type=ProductType.STOCK_ETF,
            asset_key=_MANUAL_ISIN,
            currency="EUR",
            market_value=Dezimal(200),
            equity_type=EquityType.ETF,
            quantity=Dezimal(2),
            cost_basis=Dezimal(150),
        )
        assert together[ProductType.DEPOSIT].interest_rate == Dezimal("0.02")
        assert together[ProductType.DEPOSIT].maturity == date(2025, 2, 1)
        assert together[ProductType.CRYPTO].quantity == Dezimal(1)
