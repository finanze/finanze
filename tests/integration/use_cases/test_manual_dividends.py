"""Dividends of hand-kept stocks, ETFs and funds that nobody recorded: found with
a provider's list, confirmed and saved through the real use cases on a migrated
database."""

from datetime import date
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
import pytest_asyncio

from application.use_cases.discard_manual_dividend import DiscardManualDividendImpl
from application.use_cases.find_manual_dividends import FindManualDividendsImpl
from application.use_cases.record_manual_dividends import RecordManualDividendsImpl
from domain.dezimal import Dezimal
from domain.dividends import (
    DiscardManualDividendRequest,
    DividendSearchStatus,
    FindManualDividendsRequest,
    NewManualDividend,
    RecordManualDividendsRequest,
    SharesCertainty,
)
from domain.exception.exceptions import (
    InstrumentProviderUnavailable,
    ManualInvestmentNotFound,
)
from domain.exchange_rate import HistoricExchangeRates, HistoricExchangeRateSeries
from domain.global_position import ProductType
from domain.instrument import InstrumentType
from domain.instrument_history import (
    InstrumentDividend,
    InstrumentDividends,
    InstrumentSplit,
)
from domain.manual_entry_options import ManualPurchase
from domain.manual_holdings import (
    CompleteManualHistoryRequest,
    InvalidManualTrade,
    InvalidManualTradeReason,
)
from domain.native_entities import MY_INVESTOR, TRADE_REPUBLIC
from domain.settings import GeneralConfig, PartialSettings
from domain.transactions import (
    AddManualTransactionRequest,
    TxType,
    UpdateManualTransactionRequest,
)
from infrastructure.controller.mappers.transaction_mapper import (
    map_manual_transaction,
)
from infrastructure.repository.settings.settings_repository import SettingsRepository
from infrastructure.repository.suggestion.discarded_suggestion_repository import (
    DiscardedSuggestionRepository,
)
from infrastructure.repository.instrument_history.instrument_price_history_repository import (
    InstrumentPriceHistorySQLRepository,
)
from infrastructure.tax.bundled_dividend_withholding_rules import (
    BundledDividendWithholdingRules,
)
from tests.integration.use_cases.test_manual_holding_flow import (  # noqa: F401
    ISIN,
    _by_day,
    _fund,
    _holding,
    _purchase,
    _stock,
    _trade,
    env,
)

D = Dezimal


class _Provider:
    def __init__(self):
        self.answer = InstrumentDividends([], "yfinance", "SYM")
        self.splits = []
        self.asked = []

    def pays(self, *dividends):
        self.answer = InstrumentDividends(
            [
                InstrumentDividend(
                    ex_date=date.fromisoformat(ex_date),
                    amount=D(amount),
                    currency=currency,
                    pay_date=date.fromisoformat(pay_date) if pay_date else None,
                )
                for ex_date, amount, currency, pay_date in (
                    (*item, *("EUR", None)[len(item) - 2 :]) for item in dividends
                )
            ],
            "yfinance",
            "SYM",
        )

    async def get_dividends(self, request, from_date, symbol=None, source=None):
        self.asked.append((request, from_date, symbol, source))
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer

    async def get_splits(self, request, from_date, to_date, symbol=None, source=None):
        return self.splits


class _Rates:
    """A euro is worth two dollars, until the last day known."""

    def __init__(self):
        self.days = (date(2025, 3, 3), date(2025, 6, 2), date(2025, 6, 9))

    async def get_historic_rates(self, currencies):
        return HistoricExchangeRates(
            {
                "USD": HistoricExchangeRateSeries(
                    self.days, tuple(D(2) for _ in self.days)
                )
            }
        )


@pytest_asyncio.fixture
async def dividends(env):  # noqa: F811
    provider = _Provider()
    discarded = DiscardedSuggestionRepository(env.db)
    prices = InstrumentPriceHistorySQLRepository(env.db)
    settings = SettingsRepository(env.db, AsyncMock())
    receipts = AsyncMock()
    receipts.get_isins.return_value = frozenset({"US8740391003"})

    async def request_of(entity_id, product_type=ProductType.STOCK_ETF, assumed=None):
        entry = await env.entry(entity_id, product_type)
        return FindManualDividendsRequest(entity_id, product_type, entry.id, assumed)

    async def resident(country):
        await settings.save(
            PartialSettings(general=GeneralConfig(taxResidenceCountry=country))
        )

    find = FindManualDividendsImpl(
        env.holdings,
        env.transactions,
        discarded,
        provider,
        prices,
        _Rates(),
        BundledDividendWithholdingRules(receipts),
        settings,
    )
    record = RecordManualDividendsImpl(env.holdings, env.labeler, env.handler)
    discard = DiscardManualDividendImpl(env.holdings, discarded)

    async def search(entity_id, product_type=ProductType.STOCK_ETF, assumed=None):
        return await find.execute(await request_of(entity_id, product_type, assumed))

    async def confirm(entity_id, *new, product_type=ProductType.STOCK_ETF):
        request = await request_of(entity_id, product_type)
        return await record.execute(
            RecordManualDividendsRequest(
                entity_id=entity_id,
                product_type=product_type,
                entry_id=request.entry_id,
                dividends=list(new),
            )
        )

    async def set_discarded(entity_id, ex_date, value=True):
        request = await request_of(entity_id)
        await discard.execute(
            DiscardManualDividendRequest(
                entity_id=entity_id,
                product_type=ProductType.STOCK_ETF,
                entry_id=request.entry_id,
                ex_date=date.fromisoformat(ex_date),
                discarded=value,
            )
        )

    yield type(
        "Dividends",
        (),
        dict(
            provider=provider,
            prices=prices,
            find=find,
            record=record,
            search=staticmethod(search),
            confirm=staticmethod(confirm),
            discard=staticmethod(set_discarded),
            resident=staticmethod(resident),
        ),
    )


def _new(ex_date, amount, shares="100", **extra):
    day = date.fromisoformat(ex_date)
    return NewManualDividend(
        **{
            "ex_date": day,
            "date": day,
            "shares": D(shares),
            "amount": D(amount),
            "currency": "EUR",
            **extra,
        }
    )


def _found(result):
    return [
        (suggestion.ex_date.isoformat(), suggestion.shares, suggestion.amount)
        for suggestion in result.suggestions
    ]


def _typed(entity_id, day, amount, retentions=0, isin=ISIN, tx_id=None, **extra):
    """As the transaction form sends it."""
    return map_manual_transaction(
        {
            "ref": f"manual-{uuid4()}",
            "name": "Manual ETF",
            "amount": amount,
            "currency": "EUR",
            "type": "DIVIDEND",
            "date": day,
            "entity_id": str(entity_id),
            "product_type": "STOCK_ETF",
            "shares": 0,
            "price": 0,
            "fees": 0,
            "retentions": retentions,
            "isin": isin,
            **extra,
        },
        tx_id,
    )


async def _add_dividend(env, *args, **extra):  # noqa: F811
    await env.add_tx.execute(AddManualTransactionRequest(txs=[_typed(*args, **extra)]))


class TestFinding:
    @pytest.mark.asyncio
    async def test_those_paid_since_it_is_held_and_not_recorded(self, env, dividends):  # noqa: F811
        entity_id = await _holding(env)
        env.at("2025-12-01")
        dividends.provider.pays(
            ("2025-04-10", "0.25", "EUR", "2025-04-24"),
            ("2025-10-09", "0.3"),
            # announced, not paid yet
            ("2025-11-27", "0.3", "EUR", "2025-12-12"),
        )

        result = await dividends.search(entity_id)

        assert result.status == DividendSearchStatus.DONE
        assert (result.source, result.symbol) == ("yfinance", "SYM")
        first, second = result.suggestions
        assert first.ex_date == date(2025, 4, 10)
        assert (first.date, first.pay_date_known) == (date(2025, 4, 24), True)
        assert (first.shares, first.amount) == (D(100), D(25))
        assert (first.price, first.currency) == (D("0.25"), "EUR")
        assert first.certainty == SharesCertainty.KNOWN
        assert (second.date, second.pay_date_known) == (date(2025, 10, 9), False)
        assert result.retention_rate is None
        request, since, _, _ = dividends.provider.asked[0]
        assert (request.isin, request.type) == (ISIN, InstrumentType.ETF)
        assert request.name is None
        assert since == date(2020, 3, 1)

    @pytest.mark.asyncio
    async def test_follow_the_shares_held_each_time(self, env, dividends):  # noqa: F811
        entity_id = await _holding(env)
        env.at("2025-06-20")
        await env.trade.execute(
            _trade(
                entity_id, await env.entry(entity_id), TxType.BUY, "2025-05-10", 50, 55
            )
        )
        env.at("2025-12-01")
        dividends.provider.pays(
            ("2025-05-10", "0.1"), ("2025-05-20", "0.1"), ("2025-10-09", "0.1")
        )

        assert _found(await dividends.search(entity_id)) == [
            ("2025-05-10", D(100), D(10)),
            ("2025-05-20", D(150), D(15)),
            ("2025-10-09", D(150), D(15)),
        ]

    @pytest.mark.asyncio
    async def test_before_its_first_save_they_wait_for_its_purchases(
        self,
        env,  # noqa: F811
        dividends,
    ):
        entity_id = await _holding(env)
        env.at("2025-12-01")
        dividends.provider.pays(
            ("2024-04-10", "0.1"), ("2024-10-10", "0.1"), ("2025-04-10", "0.1")
        )

        result = await dividends.search(entity_id)
        assert _found(result) == [("2025-04-10", D(100), D(10))]
        assert result.unknown_shares == 2
        assert result.first_recorded == date(2025, 3, 1)
        assert result.searched_since == date(2020, 3, 1)

        entry = await env.entry(entity_id)
        await env.history.execute(
            CompleteManualHistoryRequest(
                entity_id=entity_id,
                product_type=ProductType.STOCK_ETF,
                entry_id=entry.id,
                purchases=[
                    ManualPurchase(date=date(2024, 6, 3), shares=D(100), price=D(50))
                ],
            )
        )

        result = await dividends.search(entity_id)
        assert _found(result) == [
            ("2024-10-10", D(100), D(10)),
            ("2025-04-10", D(100), D(10)),
        ]
        assert result.unknown_shares == 0

    @pytest.mark.asyncio
    async def test_a_split_leaves_the_shares_of_each_day(self, env, dividends):  # noqa: F811
        env.at("2025-03-01")
        created = await env.save(
            {
                "STOCK_ETF": [
                    _stock(
                        "100",
                        "5000",
                        "5200",
                        tx_options={"purchases": [_purchase("2024-02-10", 10, 500)]},
                    )
                ]
            }
        )
        dividends.provider.splits = [
            InstrumentSplit(date=date(2024, 6, 3), ratio=D(10)),
            # a spin-off, which gave no shares
            InstrumentSplit(date=date(2024, 9, 2), ratio=D("1.0435")),
        ]
        dividends.provider.pays(("2024-04-10", "1"), ("2024-10-10", "0.1"))

        assert _found(await dividends.search(created.entity_id)) == [
            ("2024-04-10", D(10), D(10)),
            ("2024-10-10", D(100), D(10)),
        ]

    @pytest.mark.asyncio
    async def test_purchases_listed_in_the_shares_of_today(self, env, dividends):  # noqa: F811
        env.at("2025-03-01")
        created = await env.save(
            {
                "STOCK_ETF": [
                    _stock(
                        "100",
                        "5000",
                        "5200",
                        tx_options={"purchases": [_purchase("2024-02-10", 100, 50)]},
                    )
                ]
            }
        )
        dividends.provider.splits = [
            InstrumentSplit(date=date(2024, 6, 3), ratio=D(10)),
        ]
        dividends.provider.pays(("2024-04-10", "1"), ("2024-10-10", "0.1"))

        result = await dividends.search(created.entity_id)

        # the first was paid before the split, for each of ten shares
        assert _found(result) == [
            ("2024-04-10", D(100), D(10)),
            ("2024-10-10", D(100), D(10)),
        ]
        assert [found.per_share for found in result.suggestions] == [D("0.1")] * 2

    @pytest.mark.asyncio
    async def test_another_asset_with_the_same_name_says_nothing(self, env, dividends):  # noqa: F811
        entity_id = await _holding(env)
        env.at("2025-12-01")
        await _add_dividend(env, entity_id, "2025-04-24", 25, 5, isin="FR0000120578")
        dividends.provider.pays(("2025-04-10", "0.25"))

        result = await dividends.search(entity_id)

        assert _found(result) == [("2025-04-10", D(100), D(25))]
        assert result.retention_rate is None

    @pytest.mark.asyncio
    async def test_recorded_ones_are_left_out(self, env, dividends):  # noqa: F811
        entity_id = await _holding(env)
        env.at("2025-12-01")
        await _add_dividend(env, entity_id, "2025-04-24", 25, 4.75)
        # without the ISIN, the name still tells what it is of
        await _add_dividend(env, entity_id, "2025-07-15", 25, isin="")
        dividends.provider.pays(
            ("2025-04-10", "0.25"), ("2025-07-10", "0.25"), ("2025-10-09", "0.25")
        )

        result = await dividends.search(entity_id)

        assert _found(result) == [("2025-10-09", D(100), D(25))]
        assert result.already_recorded == 2
        assert result.retention_rate == D(19)

    @pytest.mark.asyncio
    async def test_what_is_withheld_is_taken_from_the_same_country(
        self,
        env,  # noqa: F811
        dividends,
    ):
        entity_id = await _holding(env)
        env.at("2025-12-01")
        await _add_dividend(
            env, entity_id, "2025-05-02", 100, 30, isin="US0000000001", name="Other"
        )
        assert (await dividends.search(entity_id)).retention_rate is None

        await _add_dividend(
            env, entity_id, "2025-04-02", 100, 15, isin="IE0000000001", name="Another"
        )
        assert (await dividends.search(entity_id)).retention_rate == D(15)

    @pytest.mark.asyncio
    async def test_other_currencies_at_the_rate_of_the_day(self, env, dividends):  # noqa: F811
        entity_id = await _holding(env)
        env.at("2025-12-01")
        dividends.provider.pays(
            ("2025-05-20", "0.5", "USD", "2025-06-03"),
            # no rate is known around that day
            ("2025-09-10", "0.5", "USD", None),
        )

        converted, announced = (await dividends.search(entity_id)).suggestions

        assert (converted.amount, converted.currency) == (D(25), "EUR")
        assert converted.price == D("0.25")
        assert (converted.per_share, converted.per_share_currency) == (D("0.5"), "USD")
        assert (announced.amount, announced.currency) == (D(50), "USD")

    @pytest.mark.asyncio
    async def test_a_fund(self, env, dividends):  # noqa: F811
        env.at("2025-03-01")
        created = await env.save({"FUND": [_fund("12.5", "1000", "1100")]})
        env.at("2025-12-01")
        dividends.provider.pays(("2025-06-10", "2"))

        result = await dividends.search(created.entity_id, ProductType.FUND)
        await dividends.confirm(
            created.entity_id,
            _new("2025-06-10", "25", "12.5"),
            product_type=ProductType.FUND,
        )

        assert _found(result) == [("2025-06-10", D("12.5"), D(25))]
        assert dividends.provider.asked[0][0].type == InstrumentType.MUTUAL_FUND
        assert (
            await dividends.search(created.entity_id, ProductType.FUND)
        ).suggestions == []

    @pytest.mark.asyncio
    async def test_the_listing_its_prices_come_from_is_passed_on(self, env, dividends):  # noqa: F811
        entity_id = await _holding(env)
        await dividends.prices.save_resolved_symbol(
            f"STOCK_ETF:{ISIN}", "SYM.MC", "yfinance"
        )

        await dividends.search(entity_id)

        assert dividends.provider.asked[0][2:] == ("SYM.MC", "yfinance")


async def _in_entity(env, native=None, isin="US0378331005", kind="STOCK"):  # noqa: F811
    env.at("2025-03-01")
    stock = _stock("100", "5000", "5000", name="Apple Inc.", isin=isin)
    created = await env.save(
        {"STOCK_ETF": [{**stock, "type": kind}]},
        entity_id=native.id if native else None,
    )
    env.at("2025-12-01")
    return native.id if native else created.entity_id


def _withheld(result):
    return [
        [estimate.rate for estimate in suggestion.withholding]
        for suggestion in result.suggestions
    ]


class TestWithholding:
    @pytest.mark.asyncio
    async def test_is_estimated_for_the_residence_of_the_user(self, env, dividends):  # noqa: F811
        entity_id = await _in_entity(env, TRADE_REPUBLIC)
        dividends.provider.pays(
            # what counts is the day it is paid
            ("2025-05-12", "0.26", "EUR", "2025-05-15"),
            ("2025-06-02", "0.26", "EUR", "2025-06-12"),
        )

        assert _withheld(await dividends.search(entity_id)) == [[], []]
        await dividends.resident("ES")
        result = await dividends.search(entity_id)

        assert _withheld(result) == [[D(15)], [D("31.15")]]
        ((estimate,), _) = [found.withholding for found in result.suggestions]
        assert (estimate.origin.country, estimate.residence.country) == ("US", "ES")
        assert (result.retention_rate, result.retention_as_estimated) == (None, False)

    @pytest.mark.asyncio
    async def test_one_to_be_confirmed_only_counts_without_another(
        self,
        env,  # noqa: F811
        dividends,
    ):
        entity_id = await _in_entity(env, MY_INVESTOR)
        dividends.provider.pays(("2025-06-02", "0.26"))

        assumed = await dividends.search(entity_id, assumed="ES")
        await dividends.resident("PT")
        confirmed = await dividends.search(entity_id, assumed="ES")

        assert _withheld(assumed) == [[D("31.15")]]
        assert _withheld(confirmed) == [[]]

    @pytest.mark.asyncio
    async def test_funds_are_not_taxed_as_shares(self, env, dividends):  # noqa: F811
        entity_id = await _in_entity(env, MY_INVESTOR, "IE00B3RBWM25", "ETF")
        await dividends.resident("ES")
        dividends.provider.pays(("2025-06-02", "0.26"))

        assert _withheld(await dividends.search(entity_id)) == [[D(19)]]

    @pytest.mark.asyncio
    async def test_nothing_is_estimated_for_a_depositary_receipt(self, env, dividends):  # noqa: F811
        entity_id = await _in_entity(env, MY_INVESTOR, "US8740391003")
        await dividends.resident("ES")
        dividends.provider.pays(("2025-06-02", "0.26"))

        assert _withheld(await dividends.search(entity_id)) == [[]]

    @pytest.mark.asyncio
    async def test_the_last_one_tells_whether_it_goes_on_as_estimated(
        self,
        env,  # noqa: F811
        dividends,
    ):
        entity_id = await _in_entity(env, MY_INVESTOR)
        await dividends.resident("ES")
        dividends.provider.pays(("2025-04-10", "0.26"), ("2025-07-10", "0.26"))
        await dividends.confirm(
            entity_id, _new("2025-04-10", "26", retentions=D("8.10"))
        )

        result = await dividends.search(entity_id)
        assert (result.retention_rate, result.retention_as_estimated) == (
            D("31.15"),
            True,
        )

        dividends.provider.pays(("2025-07-10", "0.26"), ("2025-10-10", "0.26"))
        await dividends.confirm(
            entity_id, _new("2025-07-10", "26", retentions=D("7.80"))
        )

        result = await dividends.search(entity_id)
        assert (result.retention_rate, result.retention_as_estimated) == (D(30), False)
        assert _withheld(result) == [[D("31.15")]]

    @pytest.mark.asyncio
    async def test_an_entity_of_their_own_keeps_doing_what_it_did(
        self,
        env,  # noqa: F811
        dividends,
    ):
        entity_id = await _in_entity(env)
        await dividends.resident("ES")
        dividends.provider.pays(("2025-07-10", "0.26"))
        assert _withheld(await dividends.search(entity_id)) == [[D(15), D("31.15")]]

        # told by one of another country
        await _add_dividend(
            env,
            entity_id,
            "2025-05-02",
            100,
            39.25,
            isin="FR0000120271",
            name="Other",
            equity_type="STOCK",
        )
        result = await dividends.search(entity_id)

        assert _withheld(result) == [[D("31.15")]]
        assert (result.retention_rate, result.retention_as_estimated) == (None, False)

    @pytest.mark.asyncio
    async def test_zero_is_only_known_when_it_was_confirmed(self, env, dividends):  # noqa: F811
        entity_id = await _in_entity(env, isin="GB00BP6MXD84")
        dividends.provider.pays(
            ("2025-04-10", "0.26"), ("2025-07-10", "0.26"), ("2025-10-10", "0.26")
        )
        await _add_dividend(env, entity_id, "2025-04-12", 26, 0, isin="GB00BP6MXD84")
        assert (await dividends.search(entity_id)).retention_rate is None

        await dividends.confirm(entity_id, _new("2025-07-10", "26", retentions=None))
        assert (await dividends.search(entity_id)).retention_rate is None

        await dividends.resident("ES")
        await dividends.confirm(entity_id, _new("2025-10-10", "26", retentions=D(0)))
        dividends.provider.pays(("2025-11-10", "0.26"))
        result = await dividends.search(entity_id)
        assert (result.retention_rate, result.retention_as_estimated) == (D(0), True)
        assert _withheld(result) == [[D(0)]]

    @pytest.mark.asyncio
    async def test_another_kind_of_the_same_country_tells_nothing(self, env, dividends):  # noqa: F811
        entity_id = await _in_entity(env, isin="IE00B4BNMY34")
        dividends.provider.pays(("2025-07-10", "0.26"))
        other = dict(isin="IE00B3RBWM25", name="Other")
        await _add_dividend(
            env, entity_id, "2025-05-02", 100, 19, equity_type="ETF", **other
        )
        assert (await dividends.search(entity_id)).retention_rate is None

        await _add_dividend(
            env, entity_id, "2025-05-02", 100, 25, equity_type="STOCK", **other
        )
        assert (await dividends.search(entity_id)).retention_rate == D(25)

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        ("isin", "other"),
        [
            ("US0378331005", dict(isin="US0000000001", name="Taiwan Semi ADR")),
            ("US0378331005", dict(isin="US8740391003", name="Taiwan Semi")),
            ("NL0000235190", dict(isin="NL0011585146", name="Ferrari")),
            ("NL0011585146", dict(isin="NL0000235190", name="Airbus")),
        ],
    )
    async def test_nor_does_one_not_taxed_as_its_country(
        self,
        env,  # noqa: F811
        dividends,
        isin,
        other,
    ):
        entity_id = await _in_entity(env, isin=isin)
        dividends.provider.pays(("2025-07-10", "0.26"))

        await _add_dividend(
            env, entity_id, "2025-05-02", 100, 36.01, equity_type="STOCK", **other
        )

        assert (await dividends.search(entity_id)).retention_rate is None

    @pytest.mark.asyncio
    async def test_one_typed_in_the_transaction_form_counts_too(self, env, dividends):  # noqa: F811
        isin = "US0378331005"
        entity_id = await _in_entity(env, TRADE_REPUBLIC, isin)
        await dividends.resident("ES")
        dividends.provider.pays(("2025-06-12", "0.26"))

        await _add_dividend(env, entity_id, "2025-03-13", 100, 15, isin=isin)
        result = await dividends.search(entity_id)

        assert (result.retention_rate, result.retention_as_estimated) == (D(15), True)
        assert _withheld(result) == [[D("31.15")]]

    @pytest.mark.asyncio
    async def test_editing_one_keeps_what_was_known_of_it(self, env, dividends):  # noqa: F811
        isin = "US0378331005"
        entity_id = await _in_entity(env, MY_INVESTOR, isin)
        await dividends.resident("ES")
        recorded = await dividends.confirm(
            entity_id, _new("2025-04-10", "26", retentions=None)
        )
        (tx_id,) = recorded.transactions.created
        before = await env.transactions.get_by_id(tx_id)
        dividends.provider.pays(("2025-07-10", "0.26"))

        await env.update_tx.execute(
            UpdateManualTransactionRequest(
                _typed(entity_id, "2025-04-11", 26, None, isin, tx_id, ref=before.ref)
            )
        )

        after = await env.transactions.get_by_id(tx_id)
        assert after.date.date() == date(2025, 4, 11)
        assert (after.retentions, after.equity_type) == (None, before.equity_type)
        result = await dividends.search(entity_id)
        assert result.retention_rate is None
        assert _withheld(result) == [[D("31.15")]]


class TestNotKnowing:
    @pytest.mark.asyncio
    async def test_a_provider_failure_is_not_paying_none(self, env, dividends):  # noqa: F811
        entity_id = await _holding(env)
        dividends.provider.answer = InstrumentProviderUnavailable("down")

        result = await dividends.search(entity_id)

        assert result.status == DividendSearchStatus.UNAVAILABLE
        assert result.suggestions == []

    @pytest.mark.asyncio
    async def test_an_instrument_no_provider_knows(self, env, dividends):  # noqa: F811
        entity_id = await _holding(env)
        dividends.provider.answer = None

        result = await dividends.search(entity_id)

        assert result.status == DividendSearchStatus.NOT_IDENTIFIED

    @pytest.mark.asyncio
    async def test_it_is_never_looked_up_by_its_name(self, env, dividends):  # noqa: F811
        env.at("2025-03-01")
        created = await env.save({"STOCK_ETF": [_stock("1", "10", "10", isin="")]})

        result = await dividends.search(created.entity_id)

        assert result.status == DividendSearchStatus.NOT_IDENTIFIED
        assert dividends.provider.asked == []

    @pytest.mark.asyncio
    async def test_a_holding_that_is_not_there(self, env, dividends):  # noqa: F811
        entity_id = await _holding(env)

        with pytest.raises(ManualInvestmentNotFound):
            await dividends.find.execute(
                FindManualDividendsRequest(entity_id, ProductType.STOCK_ETF, uuid4())
            )

    @pytest.mark.asyncio
    async def test_coins_pay_none(self, env, dividends):  # noqa: F811
        with pytest.raises(ValueError):
            await dividends.find.execute(
                FindManualDividendsRequest(uuid4(), ProductType.CRYPTO, uuid4())
            )


class TestRecording:
    @pytest.mark.asyncio
    async def test_adds_what_was_received_to_the_gain(self, env, dividends):  # noqa: F811
        entity_id = await _holding(env)
        env.at("2025-12-01")
        before = _by_day(await env.timeline(entity_id, calculation_mode="HYBRID"))

        result = await dividends.confirm(
            entity_id,
            _new(
                "2025-04-10",
                "25",
                date=date(2025, 4, 24),
                retentions=D("4.75"),
                price=D("0.25"),
            ),
        )

        (tx_id,) = result.transactions.created
        tx = await env.transactions.get_by_id(tx_id)
        assert tx.type == TxType.DIVIDEND
        assert tx.date.date() == date(2025, 4, 24)
        assert (tx.isin, tx.shares, tx.price) == (ISIN, D(100), D("0.25"))
        assert (tx.amount, tx.retentions, tx.net_amount) == (
            D(25),
            D("4.75"),
            D("20.25"),
        )
        # the holding itself stays as it was
        assert (await env.entry(entity_id)).shares == D(100)
        after = _by_day(await env.timeline(entity_id, calculation_mode="HYBRID"))
        last = max(after)
        assert after[last].gain - before[max(before)].gain == D("20.25")
        env.labeler.link_settlements.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_they_are_not_suggested_again_even_if_edited(self, env, dividends):  # noqa: F811
        entity_id = await _holding(env)
        env.at("2025-12-01")
        dividends.provider.pays(("2025-04-10", "0.25"), ("2025-10-09", "0.25"))
        # dated long after the ex-date, further than payments usually are
        await dividends.confirm(
            entity_id, _new("2025-04-10", "20", date=date(2025, 7, 30))
        )

        result = await dividends.search(entity_id)

        assert _found(result) == [("2025-10-09", D(100), D(25))]
        assert result.already_recorded == 1

    @pytest.mark.asyncio
    async def test_nor_when_a_source_moves_their_ex_date(self, env, dividends):  # noqa: F811
        entity_id = await _holding(env)
        env.at("2025-12-01")
        await dividends.confirm(entity_id, _new("2025-04-10", "25"))
        await dividends.discard(entity_id, "2025-07-10")
        dividends.provider.pays(("2025-04-11", "0.25"), ("2025-07-09", "0.25"))

        result = await dividends.search(entity_id)

        assert result.already_recorded == 1
        assert [
            (found.ex_date.isoformat(), found.discarded) for found in result.suggestions
        ] == [("2025-07-09", True)]

    @pytest.mark.asyncio
    async def test_confirming_twice_records_once(self, env, dividends):  # noqa: F811
        entity_id = await _holding(env)
        env.at("2025-12-01")

        first = await dividends.confirm(entity_id, _new("2025-04-10", "25"))
        again = await dividends.confirm(entity_id, _new("2025-04-10", "25"))

        assert len(first.transactions.created) == 1
        assert again.transactions.created == []
        assert len(await env.manual_txs(entity_id)) == 1

    @pytest.mark.asyncio
    async def test_the_price_follows_an_amount_typed(self, env, dividends):  # noqa: F811
        entity_id = await _holding(env)
        env.at("2025-12-01")

        result = await dividends.confirm(
            entity_id, _new("2025-04-10", "24", price=D("0.25"))
        )

        tx = await env.transactions.get_by_id(result.transactions.created[0])
        assert (tx.amount, tx.price) == (D(24), D("0.24"))

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "changes, reason",
        [
            ({"amount": "0"}, InvalidManualTradeReason.NOT_POSITIVE),
            ({"shares": "0"}, InvalidManualTradeReason.NOT_POSITIVE),
            ({"retentions": D(26)}, InvalidManualTradeReason.NOT_POSITIVE),
            ({"retentions": D(-1)}, InvalidManualTradeReason.NOT_POSITIVE),
            ({"currency": " "}, InvalidManualTradeReason.MISSING_CURRENCY),
            ({"date": date(2025, 12, 2)}, InvalidManualTradeReason.IN_FUTURE),
        ],
    )
    async def test_a_wrong_one_leaves_all_unrecorded(
        self,
        env,  # noqa: F811
        dividends,
        changes,
        reason,
    ):
        entity_id = await _holding(env)
        env.at("2025-12-01")

        wrong = _new("2025-10-09", **{"amount": "25", **changes})
        with pytest.raises(InvalidManualTrade) as error:
            await dividends.confirm(entity_id, _new("2025-04-10", "25"), wrong)

        assert error.value.reason == reason
        assert await env.manual_txs(entity_id) == []


class TestDiscarding:
    @pytest.mark.asyncio
    async def test_is_remembered_and_can_be_undone(self, env, dividends):  # noqa: F811
        entity_id = await _holding(env)
        env.at("2025-12-01")
        dividends.provider.pays(("2025-04-10", "0.25"), ("2025-10-09", "0.25"))

        await dividends.discard(entity_id, "2025-04-10")
        # saying it twice changes nothing
        await dividends.discard(entity_id, "2025-04-10")
        result = await dividends.search(entity_id)
        assert [suggestion.discarded for suggestion in result.suggestions] == [
            True,
            False,
        ]

        await dividends.discard(entity_id, "2025-04-10", False)
        result = await dividends.search(entity_id)
        assert not any(suggestion.discarded for suggestion in result.suggestions)
