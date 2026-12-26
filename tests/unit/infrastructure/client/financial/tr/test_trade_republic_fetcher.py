from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from domain.dezimal import Dezimal
from domain.entity_login import (
    EntityLoginParams,
    EntityLoginResult,
    LoginResultCode,
    TwoFactor,
)
from domain.fetch_result import FetchOptions
from domain.global_position import (
    FundType,
    ProductType,
    StockDetail,
)
from domain.public_keychain import PublicKeychain
from domain.status import FFStatus
from domain.transactions import StockTx, TxType
from infrastructure.client.entity.financial.tr.trade_republic_fetcher import (
    TradeRepublicFetcher,
)


def _make_fetcher():
    fetcher = TradeRepublicFetcher()
    fetcher._client = MagicMock()
    return fetcher


def _make_keychain():
    return MagicMock(spec=PublicKeychain)


class TestFetcherLogin:
    @pytest.mark.asyncio
    async def test_v2_code_completes_the_existing_login(self):
        fetcher = _make_fetcher()
        fetcher._client.complete_login = AsyncMock(
            return_value=EntityLoginResult(LoginResultCode.CODE_REQUESTED)
        )
        params = EntityLoginParams(
            credentials={"phone": "+49123", "password": "1234", "awsWafToken": "waf"},
            keychain=_make_keychain(),
            two_factor=TwoFactor(process_id="proc-123", code="654321"),
            feature_flags={"TR_V2_AUTH_API": FFStatus.ON},
        )

        await fetcher.login(params)

        fetcher._client.complete_login.assert_awaited_once_with(
            "proc-123", "waf", "654321"
        )
        fetcher._client.login.assert_not_called()

    @pytest.mark.asyncio
    async def test_login_delegates_to_client(self):
        fetcher = _make_fetcher()
        expected = EntityLoginResult(LoginResultCode.MANUAL_LOGIN)
        fetcher._client.login = AsyncMock(return_value=expected)

        params = EntityLoginParams(
            credentials={"phone": "+49123", "password": "1234"},
            keychain=_make_keychain(),
        )
        result = await fetcher.login(params)

        assert result.code == LoginResultCode.MANUAL_LOGIN
        fetcher._client.login.assert_called_once()

    @pytest.mark.asyncio
    async def test_login_with_process_id_and_no_code_calls_complete_login(self):
        fetcher = _make_fetcher()
        expected = EntityLoginResult(LoginResultCode.CREATED)
        fetcher._client.complete_login = AsyncMock(return_value=expected)

        params = EntityLoginParams(
            credentials={"phone": "+49123", "password": "1234", "awsWafToken": "waf"},
            keychain=_make_keychain(),
            two_factor=TwoFactor(process_id="proc-123"),
        )
        result = await fetcher.login(params)

        assert result.code == LoginResultCode.CREATED
        fetcher._client.complete_login.assert_called_once_with("proc-123", "waf")
        fetcher._client.login.assert_not_called()

    @pytest.mark.asyncio
    async def test_login_with_process_id_and_code_delegates_to_login(self):
        fetcher = _make_fetcher()
        expected = EntityLoginResult(LoginResultCode.CREATED)
        fetcher._client.login = AsyncMock(return_value=expected)

        params = EntityLoginParams(
            credentials={"phone": "+49123", "password": "1234", "awsWafToken": "waf"},
            keychain=_make_keychain(),
            two_factor=TwoFactor(process_id="proc-123", code="654321"),
        )
        result = await fetcher.login(params)

        assert result.code == LoginResultCode.CREATED
        fetcher._client.login.assert_called_once()


class TestFetcherCancelLogin:
    def test_cancel_login_delegates_to_client(self):
        fetcher = _make_fetcher()
        fetcher._client.cancel_login = MagicMock()

        fetcher.cancel_login()

        fetcher._client.cancel_login.assert_called_once()


def _stock_position(isin="US0378331005", instrument_type="STOCK"):
    return {
        "instrumentId": isin,
        "instrumentType": instrument_type,
        "averageBuyIn": "100",
        "netSize": "2",
        "netValue": "250.50",
    }


def _stock_details(
    isin="US0378331005",
    name="Apple Inc.",
    ticker="AAPL",
    stock_details=None,
    fund_details=None,
    etf_details=None,
):
    return SimpleNamespace(
        instrument={
            "name": name,
            "homeSymbol": ticker,
            "exchangeIds": ["LSX"],
            "isin": isin,
        },
        stock_details=stock_details
        if stock_details is not None
        else {"company": {"name": name, "tickerSymbol": ticker}},
        fund_details=fund_details,
        etf_details=etf_details,
    )


def _portfolio(positions, cash=None):
    return SimpleNamespace(
        cash=cash if cash is not None else [{"currencyId": "EUR", "amount": "1000"}],
        portfolio=positions,
    )


def _setup_position_client(fetcher, positions, details_by_isin, user_info=None):
    fetcher._client.get_user_info = AsyncMock(
        return_value=user_info if user_info is not None else {}
    )
    fetcher._client.get_portfolio = AsyncMock(return_value=_portfolio(positions))
    fetcher._client.get_active_interest_rate = AsyncMock(
        side_effect=Exception("unavailable")
    )
    fetcher._client.get_portfolio_by_type = AsyncMock(return_value={"categories": []})
    fetcher._client.get_private_markets_portfolio_status = AsyncMock(
        return_value={"hasInvested": False, "status": "INACTIVE"}
    )
    fetcher._client.close = AsyncMock()

    async def get_details(isin, types=None):
        details = details_by_isin.get(isin)
        if isinstance(details, Exception):
            raise details
        return details

    fetcher._client.get_details = AsyncMock(side_effect=get_details)


class TestFetcherGlobalPositionHardening:
    @pytest.mark.asyncio
    async def test_unsupported_and_unknown_positions_skipped_siblings_kept(self):
        fetcher = _make_fetcher()
        positions = [
            _stock_position("BOND1", "BOND"),
            _stock_position("DERIV1", "DERIVATIVE"),
            _stock_position("UNK1", "WARRANT"),
            _stock_position("US0378331005", "STOCK"),
        ]
        _setup_position_client(
            fetcher,
            positions,
            {"US0378331005": _stock_details()},
        )

        position = await fetcher.global_position()
        stocks = position.products[ProductType.STOCK_ETF].entries
        assert len(stocks) == 1
        assert stocks[0].isin == "US0378331005"
        assert stocks[0].market_value == Dezimal("250.5")
        assert position.products[ProductType.FUND].entries == []

    @pytest.mark.asyncio
    async def test_private_fund_position_mapped_as_private_equity(self):
        fetcher = _make_fetcher()
        positions = [
            {
                "instrumentId": "PE1",
                "instrumentType": "PRIVATEFUND",
                "averageBuyIn": "100",
                "netSize": "2",
                "pendingAmounts": [{"amount": "50"}],
            },
            _stock_position(),
        ]
        _setup_position_client(
            fetcher,
            positions,
            {"US0378331005": _stock_details()},
        )
        fetcher._client.get_instrument_details = AsyncMock(
            return_value={"name": "Private Markets Fund", "kidLink": "https://kid"}
        )

        position = await fetcher.global_position()
        funds = position.products[ProductType.FUND].entries
        assert len(funds) == 1
        assert funds[0].isin == "PE1"
        assert funds[0].type == FundType.PRIVATE_EQUITY
        assert funds[0].market_value == Dezimal("250")
        assert len(position.products[ProductType.STOCK_ETF].entries) == 1

    @pytest.mark.asyncio
    async def test_net_value_present_sets_market_value(self):
        fetcher = _make_fetcher()
        _setup_position_client(
            fetcher,
            [_stock_position()],
            {"US0378331005": _stock_details()},
        )

        position = await fetcher.global_position()
        stock = position.products[ProductType.STOCK_ETF].entries[0]
        assert isinstance(stock, StockDetail)
        assert stock.market_value == Dezimal("250.5")
        assert stock.shares == Dezimal("2")

    @pytest.mark.asyncio
    async def test_missing_stock_details_falls_back_to_instrument_identity(self):
        fetcher = _make_fetcher()
        _setup_position_client(
            fetcher,
            [_stock_position()],
            {
                "US0378331005": _stock_details(stock_details={}),
            },
        )

        position = await fetcher.global_position()
        stock = position.products[ProductType.STOCK_ETF].entries[0]
        assert stock.name == "Apple Inc."
        assert stock.ticker == "AAPL"

    @pytest.mark.asyncio
    async def test_missing_fund_type_and_crypto_symbol_skipped_siblings_kept(self):
        fetcher = _make_fetcher()
        positions = [
            {
                "instrumentId": "FUND1",
                "instrumentType": "MUTUALFUND",
                "averageBuyIn": "10",
                "netSize": "5",
                "netValue": "60",
            },
            {
                "instrumentId": "CRYPTO1",
                "instrumentType": "CRYPTO",
                "averageBuyIn": "10",
                "netSize": "1",
                "netValue": "20",
            },
            _stock_position(),
        ]
        _setup_position_client(
            fetcher,
            positions,
            {
                "FUND1": _stock_details(
                    isin="FUND1",
                    name="Broken Fund",
                    ticker=None,
                    stock_details={},
                    fund_details={"name": "Broken Fund"},
                ),
                "CRYPTO1": _stock_details(
                    isin="CRYPTO1",
                    name="Bitcoin",
                    ticker=None,
                    stock_details={},
                ),
                "US0378331005": _stock_details(),
            },
        )

        position = await fetcher.global_position()
        assert len(position.products[ProductType.STOCK_ETF].entries) == 1
        assert position.products[ProductType.FUND].entries == []
        assert position.products[ProductType.CRYPTO].entries[0].assets == []

    @pytest.mark.asyncio
    async def test_mapper_exception_does_not_abort_global_position(self):
        fetcher = _make_fetcher()
        positions = [
            _stock_position("BADISIN"),
            _stock_position("US0378331005"),
        ]
        _setup_position_client(
            fetcher,
            positions,
            {
                "BADISIN": RuntimeError("details failed"),
                "US0378331005": _stock_details(),
            },
        )

        position = await fetcher.global_position()
        stocks = position.products[ProductType.STOCK_ETF].entries
        assert [stock.isin for stock in stocks] == ["US0378331005"]

    @pytest.mark.asyncio
    async def test_private_markets_error_still_returns_position(self):
        fetcher = _make_fetcher()
        _setup_position_client(
            fetcher,
            [_stock_position()],
            {"US0378331005": _stock_details()},
            user_info={"securitiesAccountNumber": "sec-1"},
        )
        fetcher._client.get_private_markets_portfolio_status = AsyncMock(
            side_effect=Exception("private markets down")
        )

        position = await fetcher.global_position()
        assert len(position.products[ProductType.STOCK_ETF].entries) == 1

    @pytest.mark.asyncio
    async def test_by_type_categories_do_not_duplicate_existing_positions(self):
        fetcher = _make_fetcher()
        crypto_position = {
            "instrumentId": "CRYPTO1",
            "instrumentType": "CRYPTO",
            "averageBuyIn": "10",
            "netSize": "1",
            "netValue": "20",
        }
        stock_position = _stock_position()
        _setup_position_client(
            fetcher,
            [crypto_position, stock_position],
            {
                "CRYPTO1": _stock_details(
                    isin="CRYPTO1", name="Bitcoin", ticker="BTC", stock_details={}
                ),
                "US0378331005": _stock_details(),
            },
            user_info={"securitiesAccountNumber": "sec-1"},
        )
        # TR's "by type" feed re-exposes the same stock/crypto positions already
        # returned by get_portfolio - the fetcher must not add them a second time.
        fetcher._client.get_portfolio_by_type = AsyncMock(
            return_value={
                "categories": [
                    {"positions": [crypto_position]},
                    {"positions": [stock_position]},
                ]
            }
        )

        position = await fetcher.global_position()

        assert len(position.products[ProductType.CRYPTO].entries[0].assets) == 1
        assert len(position.products[ProductType.STOCK_ETF].entries) == 1
        assert fetcher._client.get_details.call_count == 2

    @pytest.mark.asyncio
    async def test_by_type_categories_mutual_fund_still_added(self):
        fetcher = _make_fetcher()
        _setup_position_client(
            fetcher,
            [_stock_position()],
            {"US0378331005": _stock_details()},
            user_info={"securitiesAccountNumber": "sec-1"},
        )
        mutual_fund_position = {
            "instrumentId": "FUND1",
            "instrumentType": "MUTUALFUND",
            "averageBuyIn": "10",
            "netSize": "5",
            "netValue": "60",
        }
        fetcher._client.get_portfolio_by_type = AsyncMock(
            return_value={"categories": [{"positions": [mutual_fund_position]}]}
        )
        details_by_isin = {
            "US0378331005": _stock_details(),
            "FUND1": _stock_details(
                isin="FUND1",
                name="Test Fund",
                ticker=None,
                stock_details={},
                fund_details={"name": "Test Fund", "fundType": "equity"},
            ),
        }
        fetcher._client.get_details = AsyncMock(
            side_effect=lambda isin, types=None: details_by_isin[isin]
        )

        position = await fetcher.global_position()

        funds = position.products[ProductType.FUND].entries
        assert len(funds) == 1
        assert funds[0].isin == "FUND1"

    @pytest.mark.asyncio
    async def test_by_type_categories_add_positions_missing_from_portfolio(self):
        # Regression for #194: raw_portfolio.portfolio (unscoped feed) may be
        # incomplete for some accounts. Crypto/ETF positions that only appear
        # in the by-type (scoped) feed must still be added, not dropped just
        # because their instrumentType isn't MUTUALFUND.
        fetcher = _make_fetcher()
        _setup_position_client(
            fetcher,
            [_stock_position()],
            {"US0378331005": _stock_details()},
            user_info={"securitiesAccountNumber": "sec-1"},
        )
        crypto_only_in_by_type = {
            "instrumentId": "CRYPTO2",
            "instrumentType": "CRYPTO",
            "averageBuyIn": "10",
            "netSize": "2",
            "netValue": "40",
        }
        fetcher._client.get_portfolio_by_type = AsyncMock(
            return_value={"categories": [{"positions": [crypto_only_in_by_type]}]}
        )
        details_by_isin = {
            "US0378331005": _stock_details(),
            "CRYPTO2": _stock_details(
                isin="CRYPTO2", name="Ethereum", ticker="ETH", stock_details={}
            ),
        }
        fetcher._client.get_details = AsyncMock(
            side_effect=lambda isin, types=None: details_by_isin[isin]
        )

        position = await fetcher.global_position()

        crypto_assets = position.products[ProductType.CRYPTO].entries[0].assets
        assert len(crypto_assets) == 1
        assert crypto_assets[0].symbol == "ETH"
        assert len(position.products[ProductType.STOCK_ETF].entries) == 1

    @pytest.mark.asyncio
    async def test_by_type_feed_wins_over_unscoped_feed_on_conflict(self):
        # The scoped (by_type) feed is more reliable than the unscoped one:
        # Portfolio.portfolio_loop() (backing get_portfolio()) can silently drop
        # a position's price data (e.g. missing exchangeIds -> no ticker
        # subscription -> sanitize step removes it, or stale values otherwise).
        # When the same ISIN appears in both feeds, the by_type value must win.
        fetcher = _make_fetcher()
        isin = "US0378331005"
        stale_position = _stock_position(isin)  # netValue 250.50 in unscoped feed
        fresh_position = {
            **_stock_position(isin),
            "netValue": "999.99",  # different value from the scoped feed
        }
        _setup_position_client(
            fetcher,
            [stale_position],
            {isin: _stock_details()},
            user_info={"securitiesAccountNumber": "sec-1"},
        )
        fetcher._client.get_portfolio_by_type = AsyncMock(
            return_value={"categories": [{"positions": [fresh_position]}]}
        )

        position = await fetcher.global_position()

        stocks = position.products[ProductType.STOCK_ETF].entries
        assert len(stocks) == 1
        assert stocks[0].market_value == Dezimal("999.99")


class TestFetcherTransactionsHardening:
    def _buy_tx(self, tx_id="tx-stock", isin="US0378331005"):
        return {
            "id": tx_id,
            "title": "Apple",
            "subtitle": "Buy",
            "status": "EXECUTED",
            "eventType": "ORDER_EXECUTED",
            "timestamp": "2024-01-15T10:00:00+00:00",
            "amount": {"currency": "EUR", "value": "-200.00"},
            "icon": f"logos/{isin}/v2",
            "details": {
                "sections": [
                    {
                        "title": "Transaction",
                        "data": [
                            {"title": "Shares", "detail": {"text": "2"}},
                            {"title": "Fee", "detail": {"text": "1.00"}},
                            {"title": "Tax", "detail": {"text": "0"}},
                        ],
                    }
                ]
            },
        }

    @staticmethod
    def _cash_event(value, overview=(), breakdown=()):
        def rows(pairs):
            return [{"title": k, "detail": {"text": v}} for k, v in pairs]

        return {
            "id": "tx-cash",
            "title": "National Grid",
            "subtitle": "Dividend option",
            "status": "EXECUTED",
            "eventType": "SSP_CORPORATE_ACTION_CASH",
            "timestamp": "2026-01-15T10:00:00+00:00",
            "amount": {"currency": "EUR", "value": value},
            "icon": "logos/GB00BDR05C01/v2",
            "details": {
                "sections": [
                    {"title": "Overview", "data": rows(overview)},
                    {"title": "Transaction", "data": rows(breakdown)},
                ]
            },
        }

    async def _map(self, raw_tx):
        fetcher = _make_fetcher()
        fetcher._client.get_instrument_details = AsyncMock(
            return_value={"typeId": "STOCK"}
        )
        fetcher._client.get_transactions = AsyncMock(return_value=[raw_tx])
        return (await fetcher.transactions(set(), FetchOptions())).investment

    @pytest.mark.asyncio
    async def test_dividend_without_shares_keeps_its_money(self):
        [dividend] = await self._map(
            self._cash_event(
                3.37,
                breakdown=[
                    ("Gross income", "4,65 €"),
                    ("Tax", "-1,28 €"),
                    ("Total", "3,37 €"),
                ],
            )
        )
        assert dividend.type == TxType.DIVIDEND
        assert dividend.shares is None
        assert dividend.price == Dezimal(0)
        assert dividend.amount == Dezimal("4.65")
        assert dividend.retentions == Dezimal("1.28")
        assert dividend.net_amount == Dezimal("3.37")

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "value, overview, breakdown",
        [
            # a redemption: the shares are gone
            (10, [("Shares removed", "100")], [("Total", "10,00 €")]),
            # tax on something that paid nothing
            (-0.19, [], [("Tax", "-0,19 €"), ("Total", "-0,19 €")]),
            # nothing says what was withheld
            (0.37, [("Asset", "A")], []),
        ],
    )
    async def test_other_cash_events_are_not_dividends(
        self, value, overview, breakdown
    ):
        assert await self._map(self._cash_event(value, overview, breakdown)) == []

    @pytest.mark.asyncio
    async def test_missing_overview_or_transaction_section_skips_tx(self):
        fetcher = _make_fetcher()
        raw_tx = self._buy_tx()
        raw_tx["details"] = {"sections": [{"title": "Übersicht", "data": []}]}
        fetcher._client.get_instrument_details = AsyncMock(
            return_value={"typeId": "STOCK"}
        )
        fetcher._client.get_transactions = AsyncMock(return_value=[raw_tx])
        fetcher._client.close = AsyncMock()

        txs = await fetcher.transactions(set(), FetchOptions())
        assert txs.investment == []
        assert txs.account == []

    @pytest.mark.asyncio
    async def test_bond_and_derivative_txs_skipped_not_stock_tx(self):
        fetcher = _make_fetcher()
        bond_tx = self._buy_tx("tx-bond", "DE0001102309")
        deriv_tx = self._buy_tx("tx-deriv", "DE000ABC1234")
        stock_tx = self._buy_tx()

        async def instrument_details(isin):
            mapping = {
                "DE0001102309": {"typeId": "BOND"},
                "DE000ABC1234": {"typeId": "DERIVATIVE"},
                "US0378331005": {"typeId": "STOCK"},
            }
            return mapping[isin]

        fetcher._client.get_instrument_details = AsyncMock(
            side_effect=instrument_details
        )
        fetcher._client.get_transactions = AsyncMock(
            return_value=[bond_tx, deriv_tx, stock_tx]
        )
        fetcher._client.close = AsyncMock()

        txs = await fetcher.transactions(set(), FetchOptions())
        assert len(txs.investment) == 1
        assert isinstance(txs.investment[0], StockTx)
        assert txs.investment[0].ref == "tx-stock"
        assert txs.investment[0].isin == "US0378331005"

    @pytest.mark.asyncio
    async def test_corporate_action_stock_split_mapped_to_swap_to(self):
        fetcher = _make_fetcher()
        split_tx = {
            "id": "tx-split-1",
            "title": "Chipotle Mexican Grill",
            "subtitle": "Aktiensplit",
            "status": "EXECUTED",
            "eventType": "SSP_CORPORATE_ACTION_INVOICE_SHARES",
            "timestamp": "2024-06-26T08:06:40.347+00:00",
            "amount": {"currency": "EUR", "value": "0"},
            "icon": "logos/US1696561059/v2",
            "details": {
                "sections": [
                    {
                        "title": "Overview",
                        "data": [
                            {"title": "Shares added", "detail": {"text": "49"}},
                        ],
                    }
                ]
            },
        }

        fetcher._client.get_instrument_details = AsyncMock(
            return_value={"typeId": "STOCK"}
        )
        fetcher._client.get_transactions = AsyncMock(return_value=[split_tx])
        fetcher._client.close = AsyncMock()

        txs = await fetcher.transactions(set(), FetchOptions())
        assert len(txs.investment) == 1
        inv = txs.investment[0]
        assert isinstance(inv, StockTx)
        assert inv.ref == "tx-split-1"
        assert inv.type == TxType.SWAP_TO
        assert inv.isin == "US1696561059"
        assert inv.shares == Dezimal("49")
        assert inv.amount == Dezimal(0)
        assert inv.net_amount == Dezimal(0)
        assert inv.price == Dezimal(0)
        assert inv.fees == Dezimal(0)
        assert inv.retentions == Dezimal(0)

    @pytest.mark.asyncio
    async def test_corporate_action_reverse_split_mapped_to_swap_from_and_swap_to(self):
        fetcher = _make_fetcher()
        reverse_split_tx = {
            "id": "tx-rev-split-1",
            "title": "Globalstar",
            "subtitle": "Reverse Split",
            "status": "EXECUTED",
            "eventType": "SSP_CORPORATE_ACTION_INVOICE_SHARES",
            "timestamp": "2025-02-11T08:13:48.877+00:00",
            "amount": {"currency": "EUR", "value": "0"},
            "icon": "logos/US3789734080/v2",
            "details": {
                "sections": [
                    {
                        "title": "Overview",
                        "data": [
                            {
                                "title": "Shares removed",
                                "detail": {"text": "110.403067"},
                            },
                            {"title": "Shares added", "detail": {"text": "7.360204"}},
                        ],
                    }
                ]
            },
        }

        fetcher._client.get_instrument_details = AsyncMock(
            return_value={"typeId": "STOCK"}
        )
        fetcher._client.get_transactions = AsyncMock(return_value=[reverse_split_tx])
        fetcher._client.close = AsyncMock()

        txs = await fetcher.transactions(set(), FetchOptions())
        assert len(txs.investment) == 2

        swap_from = txs.investment[0]
        assert isinstance(swap_from, StockTx)
        assert swap_from.ref == "tx-rev-split-1"
        assert swap_from.type == TxType.SWAP_FROM
        assert swap_from.isin == "US3789734080"
        assert swap_from.shares == Dezimal("110.403067")
        assert swap_from.amount == Dezimal(0)

        swap_to = txs.investment[1]
        assert isinstance(swap_to, StockTx)
        assert swap_to.ref == "tx-rev-split-1"
        assert swap_to.type == TxType.SWAP_TO
        assert swap_to.isin == "US3789734080"
        assert swap_to.shares == Dezimal("7.360204")
        assert swap_to.amount == Dezimal(0)


class TestFetcherAutoContributionsHardening:
    @pytest.mark.asyncio
    async def test_savings_plans_none_returns_empty(self):
        fetcher = _make_fetcher()
        fetcher._client.get_portfolio = AsyncMock(
            return_value=SimpleNamespace(cash=[], portfolio=[])
        )
        fetcher._client.get_saving_plans = AsyncMock(return_value=None)
        fetcher._client.close = AsyncMock()

        contributions = await fetcher.auto_contributions()
        assert contributions.periodic == []

    @pytest.mark.asyncio
    async def test_savings_plans_null_list_returns_empty(self):
        fetcher = _make_fetcher()
        fetcher._client.get_portfolio = AsyncMock(
            return_value=SimpleNamespace(cash=None, portfolio=[])
        )
        fetcher._client.get_saving_plans = AsyncMock(
            return_value={"savingsPlans": None}
        )
        fetcher._client.close = AsyncMock()

        contributions = await fetcher.auto_contributions()
        assert contributions.periodic == []


class TestFetcherCloseLifecycle:
    @pytest.mark.asyncio
    async def test_close_delegates_to_client(self):
        fetcher = _make_fetcher()
        fetcher._client.close = AsyncMock()

        await fetcher.close()

        fetcher._client.close.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_feature_methods_leave_client_open(self):
        fetcher = _make_fetcher()
        _setup_position_client(
            fetcher,
            [_stock_position()],
            {"US0378331005": _stock_details()},
        )
        fetcher._client.get_transactions = AsyncMock(return_value=[])
        fetcher._client.get_saving_plans = AsyncMock(return_value={"savingsPlans": []})

        await fetcher.global_position()
        await fetcher.transactions(set(), FetchOptions())
        await fetcher.auto_contributions()

        fetcher._client.close.assert_not_awaited()
