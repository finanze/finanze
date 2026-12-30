from datetime import date, timedelta
from unittest.mock import AsyncMock

import pytest

from domain.dezimal import Dezimal
from domain.fetch_result import FetchOptions
from domain.global_position import EquityType, ProductType
from domain.native_entities import IBKR
from domain.transactions import TxType
from infrastructure.client.entity.financial.ibkr import ibkr_fetcher
from infrastructure.client.entity.financial.ibkr.ibkr_fetcher import IBKRFetcher

ISIN = "US0000000010"
OTHER_ISIN = "GB0000000025"

INSTRUMENTS = f"""\
Financial Instrument Information,Header,Asset Category,Symbol,Description,Conid,Security ID,Multiplier,Type,Code
Financial Instrument Information,Data,Stocks,AAA,AAA CORP,1,{ISIN},1,COMMON,
Financial Instrument Information,Data,Stocks,BBB.RTS 2,BBB PLC,2,{OTHER_ISIN},1,RIGHT,
"""
TRADES = """\
Trades,Header,DataDiscriminator,Asset Category,Currency,Symbol,Date/Time,Quantity,T. Price,C. Price,Proceeds,Comm/Fee,Basis,Realized P/L,MTM P/L,Code
Trades,Data,Order,Stocks,USD,AAA,"2025-03-03, 10:00:00",10,5,5,-50,-1,51,0,0,O
Trades,SubTotal,,Stocks,USD,AAA,,10,,,-50,-1,51,0,0,
"""
INTEREST = """\
Interest,Header,Currency,Date,Description,Amount
Interest,Data,EUR,2025-02-05,EUR Credit Interest for Jan-2025,2.5
Interest,Data,Total,,,2.5
"""
DIVIDENDS_HEADER = "Dividends,Header,Currency,Date,Description,Amount\n"
TAX_HEADER = "Withholding Tax,Header,Currency,Date,Description,Amount,Code\n"


@pytest.fixture(autouse=True)
def today(monkeypatch):
    class Today(date):
        @classmethod
        def today(cls):
            return date(2025, 12, 1)

    monkeypatch.setattr(ibkr_fetcher, "date", Today)


def _dividend(amount, text="Cash Dividend USD 0.94 per Share (Ordinary Dividend)", **k):
    return _row("Dividends", text, amount, **k)


def _tax(amount, text="Cash Dividend USD 0.94 per Share - US Tax", **k):
    return _row("Withholding Tax", text, amount, **k).rstrip("\n") + ",\n"


def _row(section, text, amount, security=f"AAA({ISIN})", day="2025-04-10", cur="USD"):
    return f'{section},Data,{cur},{day},"{security} {text}","{amount}"\n'


def _statement(dividends="", taxes="", rest=INSTRUMENTS + TRADES + INTEREST):
    return rest + DIVIDENDS_HEADER + dividends + TAX_HEADER + taxes


async def _transactions(*statements, registered=frozenset()):
    fetcher = IBKRFetcher()
    fetcher._client = AsyncMock()
    fetcher._client.download_activity_statement.side_effect = [
        *statements,
        *[""] * (5 - len(statements)),
    ]
    txs = await fetcher.transactions(set(registered), FetchOptions())
    dividends = [tx for tx in txs.investment if tx.type == TxType.DIVIDEND]
    rest = [tx for tx in txs.investment if tx.type != TxType.DIVIDEND]
    return dividends, rest + txs.account, fetcher._client


def _amounts(dividends):
    return [(tx.amount, tx.retentions, tx.net_amount) for tx in dividends]


def _d(*values):
    return tuple(Dezimal(value) for value in values)


@pytest.mark.asyncio
async def test_reads_a_dividend_with_what_was_withheld():
    [dividend], rest, _ = await _transactions(
        _statement(_dividend("28.2"), _tax("-4.23"))
    )

    assert (dividend.name, dividend.ticker, dividend.isin) == ("AAA", "AAA", ISIN)
    assert _amounts([dividend]) == [_d("28.2", "4.23", "23.97")]
    assert dividend.currency == "USD"
    assert dividend.date.date() == date(2025, 4, 10)
    assert dividend.date.tzinfo is not None
    assert dividend.entity == IBKR
    assert dividend.product_type == ProductType.STOCK_ETF
    assert dividend.shares is None
    assert [tx.type for tx in rest] == [TxType.BUY, TxType.INTEREST]


@pytest.mark.asyncio
async def test_reads_a_dividend_without_withholding():
    dividends, _, _ = await _transactions(_statement(_dividend("28.2")))

    assert _amounts(dividends) == [_d("28.2", "0", "28.2")]


@pytest.mark.asyncio
async def test_adds_up_what_a_dividend_paid_in_several_rows():
    dividends, _, _ = await _transactions(
        _statement(
            _dividend("1,310.00")
            + _dividend("9.4", "Payment in Lieu of Dividend (Ordinary Dividend)")
            + _dividend("100", day="2025-07-10")
            + _dividend("50", cur="EUR"),
            _tax("-196.5")
            + _tax("-1.41", "Payment in Lieu of Dividend - US Tax")
            + _tax("-30", day="2025-07-10"),
        )
    )

    assert _amounts(dividends) == [
        _d("1319.4", "197.91", "1121.49"),
        _d("100", "30", "70"),
        _d("50", "0", "50"),
    ]


@pytest.mark.asyncio
async def test_applies_corrections_of_dividends_not_registered_yet():
    corrected = _dividend("-28.2", "Cash Dividend USD 0.94 per Share - Reversal")
    dividends, _, _ = await _transactions(
        _statement(
            corrected + _dividend("30"),
            _tax("8.46") + _tax("-4.5") + _tax("2", day="2019-01-02"),
        ),
        _statement(
            _dividend("28.2") + _dividend("10", day="2024-04-10"),
            _tax("-8.46"),
        ),
    )

    assert _amounts(dividends) == [_d("30", "4.5", "25.5"), _d("10", "0", "10")]


@pytest.mark.asyncio
async def test_ignores_a_reversed_dividend_totals_and_tax_on_interest():
    dividends, _, _ = await _transactions(
        _statement(
            _dividend("42.25", "Expire Dividend Right (Ordinary Dividend)")
            + _dividend("-42.25", "Expire Dividend Right - REVERSAL (Ordinary)")
            + "Dividends,Data,Total,,,0\n"
            + "Dividends,Data,Total in EUR,,,0\n",
            "Withholding Tax,Data,EUR,2025-02-05,"
            "Withholding @ 20% on Credit Interest for Jan-2025,-0.5,\n"
            "Withholding Tax,Data,Total,,,-0.5,\n",
        )
    )

    assert dividends == []


@pytest.mark.asyncio
async def test_reads_statements_of_several_accounts():
    dividends, _, _ = await _transactions(
        INSTRUMENTS
        + "Dividends,Header,Currency,Account,Date,Description,Amount\n"
        + f"Dividends,Data,USD,U1,2025-04-10,AAA({ISIN}) Cash Dividend,20\n"
        + f"Dividends,Data,USD,U2,2025-04-10,AAA({ISIN}) Cash Dividend,10\n"
    )

    assert _amounts(dividends) == [_d("30", "0", "30")]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("security", "ticker", "isin"),
    [
        (f"AAA ({ISIN})", "AAA", ISIN),
        ("BBB.RTS 2(574757080)", "BBB.RTS 2", OTHER_ISIN),
        ("CCC(574757081)", "CCC", None),
    ],
)
async def test_identifies_the_security(security, ticker, isin):
    [dividend], _, _ = await _transactions(
        _statement(_dividend("1", security=security))
    )

    assert (dividend.ticker, dividend.isin) == (ticker, isin)


@pytest.mark.asyncio
async def test_registered_dividends_are_not_read_again():
    statement = _statement(_dividend("28.2") + _dividend("10", day="2025-07-10"))
    (first, second), _, _ = await _transactions(statement)

    dividends, _, _ = await _transactions(statement, registered={first.ref})

    assert [tx.ref for tx in dividends] == [second.ref]


@pytest.mark.asyncio
async def test_goes_back_while_there_are_new_dividends_and_never_repeats_a_day():
    only_dividends = _statement(_dividend("10", day="2024-04-10"), rest="")
    dividends, _, client = await _transactions(
        _statement(_dividend("28.2")), only_dividends, _statement(rest="")
    )

    assert len(dividends) == 2
    ranges = [call.args for call in client.download_activity_statement.await_args_list]
    assert len(ranges) == 3
    assert all((to - since).days < 365 for since, to in ranges)
    assert [to for _, to in ranges[1:]] == [
        since - timedelta(days=1) for since, _ in ranges[:-1]
    ]


@pytest.mark.asyncio
async def test_a_dividend_cancelled_a_year_later_is_not_a_reason_to_go_on():
    cancelled = _dividend("-28.2", "Cash Dividend - Reversal", day="2024-10-10")
    _, _, client = await _transactions(
        _statement(cancelled),
        _statement(_dividend("28.2", day="2024-10-10"), rest=""),
        _statement(rest=""),
    )

    assert client.download_activity_statement.await_count == 2


@pytest.mark.asyncio
async def test_a_correction_without_its_dividend_is_not_one():
    old = {"day": "2015-03-10"}
    dividends, _, _ = await _transactions(
        _statement(
            _dividend("-100", "Cash Dividend - Reversal", **old)
            + _dividend("112", **old)
            + _dividend("10"),
            _tax("-1.8", **old),
        )
    )

    assert _amounts(dividends) == [_d("10", "0", "10")]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("dividends", "taxes"),
    [
        (_dividend("n/a"), _tax("-4.23")),
        (_dividend("28.2"), _tax("n/a")),
        (_dividend("28.2", day="10 April"), _tax("-4.23", day="10 April")),
        (_dividend("28.2"), _tax("-40")),
        (_dividend("28.2"), _tax("4.23")),
    ],
    ids=["amount", "tax", "date", "tax over the dividend", "only a refund"],
)
async def test_leaves_out_just_the_dividend_it_does_not_understand(dividends, taxes):
    read, rest, _ = await _transactions(
        _statement(dividends + _dividend("10", day="2025-07-10"), taxes)
    )

    assert _amounts(read) == [_d("10", "0", "10")]
    assert len(rest) == 2


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "sections",
    [
        "Dividends,Header,Moneda,Fecha,Texto,Importe\nDividends,Data,USD,x,y,1\n",
        DIVIDENDS_HEADER + _dividend("28.2") + "Withholding Tax,Header,Tax\n",
        DIVIDENDS_HEADER + _dividend("28.2") + _dividend("NaN"),
    ],
    ids=["other columns", "other tax columns", "not a number"],
)
async def test_everything_else_is_read_when_dividends_cannot_be(sections):
    statement = INSTRUMENTS + TRADES + sections + INTEREST

    dividends, rest, _ = await _transactions(statement)

    assert dividends == []
    assert [tx.type for tx in rest] == [TxType.BUY, TxType.INTEREST]


FUND_ISIN = "IE00B4L5Y983"
HELD = f"""\
Financial Instrument Information,Header,Asset Category,Symbol,Description,Conid,Security ID,Underlying,Listing Exch,Multiplier,Type,Code
Financial Instrument Information,Data,Stocks,AAA,AAA CORP,1,{ISIN},,NYSE,1,COMMON,
Financial Instrument Information,Data,Stocks,"FND, OLD",WORLD FUND,3,{FUND_ISIN},,AEB,1,ETF,
Financial Instrument Information,Data,Stocks,AAA.RTS,AAA CORP - RIGHTS,4,574757080,,NYSE,1,RIGHT,
Financial Instrument Information,Header,Asset Category,Symbol,Description,Conid,Security ID,Underlying,Listing Exch,Multiplier,Expiry,Delivery Month,Type,Strike,Code
Financial Instrument Information,Data,Equity and Index Options,AAA 19DEC25 50 C,AAA 19DEC25 50 C,5,,AAA,CBOE,100,2025-12-19,2025-12,C,50,
"""


def _fetcher(statement, conids=(1, 3, 4)):
    fetcher = IBKRFetcher()
    fetcher._client = AsyncMock(account_id="U1")
    fetcher._client.get_ledger.return_value = []
    fetcher._client.get_positions.return_value = [
        {
            "conid": conid,
            "secType": "STK",
            "position": 10,
            "avgPrice": 5,
            "marketValue": 60,
            "currency": "USD",
        }
        for conid in conids
    ]
    fetcher._client.get_secdef.return_value = [
        {"conid": 1, "ticker": "AAA", "name": "AAA CORP", "type": "COMMON"},
        {"conid": 3, "ticker": "FND", "name": "WORLD FUND", "type": "ETF"},
        {"conid": 4, "ticker": "AAA.RTS", "name": "AAA RIGHTS", "type": "RIGHT"},
    ]
    fetcher._client.download_activity_statement.side_effect = statement
    return fetcher


async def _held(fetcher):
    position = await fetcher.global_position()
    stocks = position.products[ProductType.STOCK_ETF].entries
    return [(stock.ticker, stock.isin, stock.type) for stock in stocks]


@pytest.mark.asyncio
async def test_a_position_gets_its_isin_and_type_from_the_statement():
    assert await _held(_fetcher([HELD])) == [
        ("AAA", ISIN, EquityType.STOCK),
        ("FND", FUND_ISIN, EquityType.ETF),
        # rights only have an identifier of the broker
        ("AAA.RTS", "", EquityType.STOCK),
    ]


@pytest.mark.asyncio
@pytest.mark.parametrize("statement", [RuntimeError("not ready"), ""])
async def test_a_position_is_read_without_the_statement(statement):
    assert await _held(_fetcher([statement])) == [
        ("AAA", "", EquityType.STOCK),
        ("FND", "", EquityType.ETF),
        ("AAA.RTS", "", EquityType.STOCK),
    ]


@pytest.mark.asyncio
async def test_no_statement_is_asked_for_without_stocks():
    fetcher = _fetcher([HELD], conids=())

    await fetcher.global_position()

    fetcher._client.download_activity_statement.assert_not_awaited()


@pytest.mark.asyncio
async def test_the_position_and_the_transactions_share_the_statement():
    fetcher = _fetcher([HELD + TRADES, "", HELD])

    await fetcher.global_position()
    await fetcher.transactions(set(), FetchOptions())

    assert fetcher._client.download_activity_statement.await_count == 2
    await fetcher.close()
    await fetcher.global_position()
    assert fetcher._client.download_activity_statement.await_count == 3


@pytest.mark.asyncio
async def test_trades_and_dividends_of_an_etf_are_of_an_etf():
    trades = TRADES.replace(",AAA,", ",OLD,")
    dividends = _dividend("5", security=f"FND({FUND_ISIN})") + _dividend("5")
    paid, [trade], _ = await _transactions(HELD + trades + DIVIDENDS_HEADER + dividends)

    assert (trade.isin, trade.equity_type) == (FUND_ISIN, EquityType.ETF)
    assert {(tx.isin, tx.equity_type) for tx in paid} == {
        (FUND_ISIN, EquityType.ETF),
        (ISIN, EquityType.STOCK),
    }


@pytest.mark.asyncio
async def test_a_trade_is_of_the_company_that_had_the_symbol_that_year():
    _, trades, _ = await _transactions(
        INSTRUMENTS + TRADES,
        INSTRUMENTS.replace(ISIN, OTHER_ISIN) + TRADES.replace("2025-", "2024-"),
    )

    assert [(tx.date.year, tx.isin) for tx in trades] == [
        (2025, ISIN),
        (2024, OTHER_ISIN),
    ]
