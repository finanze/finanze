import json
from datetime import date, datetime
from types import SimpleNamespace
from uuid import uuid4

import pytest
import pytest_asyncio
from dateutil.tz import tzlocal

from application.use_cases.position_snapshot_ids import regenerate_snapshot_ids
from domain.auto_contributions import (
    ContributionFrequency,
    ContributionTargetSubtype,
    ContributionTargetType,
    ManualPeriodicContribution,
    PeriodicContribution,
)
from domain.benchmark import (
    BenchmarkHistory,
    BenchmarkId,
    BenchmarkPoint,
    BenchmarkProxy,
)
from domain.crypto import CryptoAsset, CryptoCurrencyType
from domain.dezimal import Dezimal
from domain.exception.exceptions import (
    BenchmarkHistoryUnavailable,
    ManualHistoricEntryNotFinal,
)
from domain.fetch_record import DataSource
from domain.manual_entry_options import (
    AmountChangeKind,
    ManualAmountChange,
    ManualPurchase,
    ManualShareChange,
    ShareChangeKind,
)
from domain.manual_holdings import (
    CompleteManualHistoryResult,
    InvalidManualTrade,
    InvalidManualTradeReason,
    ManualTradeResult,
    TradeManualPositionRequest,
)
from domain.fetch_result import FetchResult, FetchResultCode
from domain.gains_timeline import GainsMetrics, GainsTimeline, GainsTimelinePoint
from domain.entity_login import LoginConfirmationType
from domain.global_position import (
    AlternativeCategory,
    AlternativeDetail,
    AlternativeInfo,
    AlternativeInvestments,
    AlternativeStructure,
    AlternativeValueSource,
    Account,
    Accounts,
    AccountType,
    Card,
    Cards,
    CardType,
    CreditDetail,
    Credits,
    CryptoCurrencies,
    CryptoCurrencyPosition,
    CryptoCurrencyWallet,
    Deposit,
    Deposits,
    EquityType,
    FactoringDetail,
    FactoringInvestments,
    FundDetail,
    FundInvestments,
    FundPortfolio,
    FundPortfolios,
    FundType,
    Loan,
    Loans,
    LoanType,
    ManualEntryData,
    ManualTransactionChanges,
    ProductType,
    RealEstateCFDetail,
    RealEstateCFInvestments,
    StockDetail,
    StockInvestments,
    UpdatePositionResult,
)
from domain.historic import (
    DeleteManualHistoricEntryRequest,
    HistoricTxDeletion,
    PartialAmortizeManualInvestmentRequest,
    SettleManualInvestmentRequest,
)
from domain.instrument_exposure import (
    ExposureDimension,
    ExposureHolding,
    ExposureQuery,
    ExposureSlice,
    ExposureSource,
    InstrumentExposure,
    InstrumentKind,
    PortfolioExposure,
)
from domain.manual_deposit import SettleManualDepositRequest
from domain.transactions import (
    TransactionQueryRequest,
    TransactionsResult,
    TransactionSortBy,
    TransactionSortOrder,
    TxType,
)

NOW = datetime(2025, 1, 15, 10, 30, tzinfo=tzlocal())
MANUAL = DataSource.MANUAL


class ToolCaller:
    def __init__(self, env, token: str):
        self._env = env
        self._token = token

    async def _call(self, tool: str, arguments: dict):
        async with self._env.connect(self._token) as mcp_client:
            return await mcp_client.call_tool(tool, arguments)

    async def ok(self, tool: str, **arguments):
        result = await self._call(tool, arguments)
        assert not result.is_error, result.content[0].text
        return json.loads(result.content[0].text)

    async def error(self, tool: str, **arguments) -> str:
        result = await self._call(tool, arguments)
        assert result.is_error
        return result.content[0].text


@pytest_asyncio.fixture
async def tools(mcp_env):
    token = (await mcp_env.configure(enabled=True, read_only=False))["token"]
    return ToolCaller(mcp_env, token)


def _manual_products():
    checking = Account(
        id=uuid4(),
        total=Dezimal("1000"),
        currency="EUR",
        type=AccountType.CHECKING,
        name="Main",
        iban="ES00",
        interest=Dezimal("0.01"),
        source=MANUAL,
    )
    cash = Account(
        id=uuid4(),
        total=Dezimal("0"),
        currency="EUR",
        type=AccountType.FUND_PORTFOLIO,
        name="Cash",
        source=MANUAL,
    )
    portfolio = FundPortfolio(
        id=uuid4(),
        name="Portfolio",
        currency="EUR",
        initial_investment=Dezimal("1000"),
        market_value=Dezimal("1100"),
        account_id=cash.id,
        account=Account(
            id=cash.id,
            total=Dezimal("0"),
            currency="EUR",
            type=AccountType.FUND_PORTFOLIO,
        ),
        source=MANUAL,
    )
    bitcoin = CryptoCurrencyPosition(
        id=uuid4(),
        symbol="BTC",
        amount=Dezimal("0.5"),
        type=CryptoCurrencyType.NATIVE,
        name="Bitcoin",
        crypto_asset=CryptoAsset(
            name="Bitcoin",
            symbol="BTC",
            icon_urls=None,
            external_ids={"COINGECKO": "bitcoin"},
        ),
        market_value=Dezimal("30000"),
        currency="EUR",
        source=MANUAL,
    )
    return {
        ProductType.ACCOUNT: Accounts([checking, cash]),
        ProductType.CARD: Cards(
            [
                Card(
                    id=uuid4(),
                    currency="EUR",
                    type=CardType.CREDIT,
                    used=Dezimal("50"),
                    limit=Dezimal("2000"),
                    name="Visa",
                    ending="1234",
                    related_account=checking.id,
                    source=MANUAL,
                )
            ]
        ),
        ProductType.FUND_PORTFOLIO: FundPortfolios([portfolio]),
        ProductType.FUND: FundInvestments(
            [
                FundDetail(
                    id=uuid4(),
                    name="Index Fund",
                    isin="IE00B03HCZ61",
                    market=None,
                    shares=Dezimal("10"),
                    market_value=Dezimal("500"),
                    currency="EUR",
                    type=FundType.MUTUAL_FUND,
                    initial_investment=Dezimal("400"),
                    portfolio=FundPortfolio(id=portfolio.id, name="Portfolio"),
                    source=MANUAL,
                )
            ]
        ),
        ProductType.STOCK_ETF: StockInvestments(
            [
                StockDetail(
                    id=uuid4(),
                    name="Apple",
                    ticker="AAPL",
                    isin="US0378331005",
                    shares=Dezimal("5"),
                    market_value=Dezimal("900"),
                    currency="USD",
                    type=EquityType.STOCK,
                    initial_investment=Dezimal("700"),
                    market="NASDAQ",
                    manual_data=ManualEntryData(tracker_key="US0378331005"),
                    source=MANUAL,
                )
            ]
        ),
        ProductType.DEPOSIT: Deposits(
            [
                Deposit(
                    id=uuid4(),
                    name="Deposit",
                    amount=Dezimal("5000"),
                    currency="EUR",
                    interest_rate=Dezimal("0.03"),
                    creation=NOW,
                    maturity=date(2026, 1, 15),
                    source=MANUAL,
                )
            ]
        ),
        ProductType.FACTORING: FactoringInvestments(
            [
                FactoringDetail(
                    id=uuid4(),
                    name="Invoice",
                    amount=Dezimal("1000"),
                    currency="EUR",
                    interest_rate=Dezimal("0.08"),
                    start=NOW,
                    maturity=date(2025, 6, 1),
                    type="INSURED",
                    state="FUNDED",
                    source=MANUAL,
                )
            ]
        ),
        ProductType.REAL_ESTATE_CF: RealEstateCFInvestments(
            [
                RealEstateCFDetail(
                    id=uuid4(),
                    name="Project",
                    amount=Dezimal("2000"),
                    pending_amount=Dezimal("2000"),
                    currency="EUR",
                    interest_rate=Dezimal("0.1"),
                    start=NOW,
                    maturity=date(2026, 1, 1),
                    type="LENDING",
                    state="FUNDED",
                    business_type="RESIDENTIAL",
                    source=MANUAL,
                )
            ]
        ),
        ProductType.ALTERNATIVE: AlternativeInvestments(
            [
                AlternativeDetail(
                    id=uuid4(),
                    key="stake-key",
                    name="Startup",
                    structure=AlternativeStructure.EQUITY,
                    category=AlternativeCategory.STARTUP,
                    amount=Dezimal("1000"),
                    market_value=Dezimal("1500"),
                    currency="EUR",
                    start=NOW,
                    info=AlternativeInfo(tax_relief=True),
                    source=MANUAL,
                )
            ]
        ),
        ProductType.LOAN: Loans(
            [
                Loan(
                    id=uuid4(),
                    type=LoanType.MORTGAGE,
                    currency="EUR",
                    current_installment=Dezimal("800"),
                    interest_rate=Dezimal("0.025"),
                    loan_amount=Dezimal("200000"),
                    creation=date(2020, 1, 1),
                    maturity=date(2050, 1, 1),
                    principal_outstanding=Dezimal("150000"),
                    name="Mortgage",
                    manual_data=ManualEntryData(track=True),
                    source=MANUAL,
                )
            ]
        ),
        ProductType.CREDIT: Credits(
            [
                CreditDetail(
                    id=uuid4(),
                    currency="EUR",
                    credit_limit=Dezimal("10000"),
                    drawn_amount=Dezimal("2000"),
                    interest_rate=Dezimal("0.05"),
                    name="Credit line",
                    source=MANUAL,
                )
            ]
        ),
        ProductType.CRYPTO: CryptoCurrencies([CryptoCurrencyWallet(assets=[bitcoin])]),
    }


def _entries(products, product_type):
    container = products[product_type]
    if product_type == ProductType.CRYPTO:
        return container.entries[0].assets
    return container.entries


@pytest.fixture
def manual(mcp_env):
    entity_id = uuid4()
    products = _manual_products()
    mcp_env.ucs.get_position.execute.return_value = SimpleNamespace(
        positions={
            str(entity_id): [
                SimpleNamespace(source=DataSource.REAL, products={}),
                SimpleNamespace(source=MANUAL, products=products),
            ]
        }
    )
    new_entity_id = uuid4()

    async def update(request):
        regenerate_snapshot_ids(SimpleNamespace(products=request.products))
        return UpdatePositionResult(
            entity_id=request.entity_id or new_entity_id,
            transactions=ManualTransactionChanges.empty(),
        )

    mcp_env.ucs.update_position.execute.side_effect = update
    return SimpleNamespace(
        entity_id=entity_id,
        new_entity_id=new_entity_id,
        products=products,
        request=lambda: mcp_env.ucs.update_position.execute.await_args.args[0],
    )


class TestMcpTools:
    @pytest.mark.asyncio
    async def test_context(self, tools):
        context = await tools.ok("get_context")

        assert context["default_currency"] == "EUR"
        assert context["read_only"] is False
        assert context["version"] == "0.0.0-test"

    @pytest.mark.asyncio
    async def test_label_and_periodic_flow_lifecycle(self, tools):
        label = await tools.ok("save_label", name="Salary", category="INCOME")

        created = await tools.ok(
            "save_periodic_flow",
            name="Salary",
            amount="3000.50",
            currency="eur",
            flow_type="EARNING",
            frequency="MONTHLY",
            since="2025-01-01",
            label_id=label["id"],
        )
        flow_id = created["created"]

        await tools.ok("save_periodic_flow", flow_id=flow_id, amount=3200)
        flows = await tools.ok("list_periodic_flows")

        assert len(flows) == 1
        assert flows[0]["id"] == flow_id
        assert flows[0]["name"] == "Salary"
        assert flows[0]["amount"] == 3200
        assert flows[0]["currency"] == "EUR"
        assert flows[0]["label_id"] == label["id"]

        await tools.ok("delete_periodic_flow", flow_id=flow_id)
        assert await tools.ok("list_periodic_flows") == []

    @pytest.mark.asyncio
    async def test_label_update_keeps_other_fields(self, tools):
        label = await tools.ok("save_label", name="Groceries", color="#22c55e")

        updated = await tools.ok("save_label", label_id=label["id"], name="Food")

        assert updated["name"] == "Food"
        assert updated["color"] == "#22c55e"
        assert updated["category"] == "EXPENSE"

    @pytest.mark.asyncio
    async def test_errors_are_reported_to_the_model(self, tools):
        missing = await tools.error("save_periodic_flow", name="Rent")
        assert "Missing required fields" in missing

        not_found = await tools.error(
            "save_periodic_flow", flow_id=str(uuid4()), amount=10
        )
        assert "Flow not found" in not_found

        invalid = await tools.error(
            "save_periodic_flow",
            name="Rent",
            amount=-5,
            currency="EUR",
            flow_type="EXPENSE",
            frequency="MONTHLY",
            since="2025-01-01",
        )
        assert "amount" in invalid

    @pytest.mark.asyncio
    async def test_real_estate_partial_update(self, tools):
        created = await tools.ok(
            "save_real_estate",
            basic_info={"name": "Flat", "is_residence": True},
            purchase_info={"date": "2020-05-01", "price": "200000"},
            valuation_info={
                "valuations": [
                    {"date": "2024-01-01", "amount": "250000", "market_value": True}
                ]
            },
            currency="EUR",
        )

        await tools.ok(
            "save_real_estate",
            real_estate_id=created["created"],
            basic_info={"name": "Beach flat", "is_residence": False},
        )
        [real_estate] = await tools.ok("list_real_estate")

        assert real_estate["id"] == created["created"]
        assert real_estate["basic_info"]["name"] == "Beach flat"
        assert real_estate["purchase_info"]["price"] == 200000
        assert real_estate["valuation_info"]["estimated_market_value"] == 250000
        assert real_estate["analysis"]["equity"] == 250000

    @pytest.mark.asyncio
    async def test_real_estate_keeps_its_taxes_unless_given(self, tools):
        created = await tools.ok(
            "save_real_estate",
            basic_info={"name": "Flat", "is_rented": True},
            purchase_info={"date": "2020-05-01", "price": "200000"},
            valuation_info={
                "valuations": [
                    {"date": "2024-01-01", "amount": "250000", "market_value": True}
                ]
            },
            currency="EUR",
            rental_data={
                "marginal_tax_rate": "0.3",
                "tax": {"country": "ES", "reduction_rate": "0.5"},
            },
        )

        await tools.ok(
            "save_real_estate",
            real_estate_id=created["created"],
            rental_data={"marginal_tax_rate": "0.37"},
        )
        [real_estate] = await tools.ok("list_real_estate")

        rental_data = real_estate["rental_data"]
        assert rental_data["marginal_tax_rate"] == 0.37
        assert rental_data["tax"]["country"] == "ES"
        assert rental_data["tax"]["reduction_rate"] == 0.5

    @pytest.mark.asyncio
    async def test_real_estate_requires_market_valuation(self, tools):
        error = await tools.error(
            "save_real_estate",
            basic_info={"name": "Flat"},
            purchase_info={"date": "2020-05-01", "price": "200000"},
            valuation_info={"valuations": [{"date": "2024-01-01", "amount": "250000"}]},
            currency="EUR",
        )

        assert "Invalid input" in error

    @pytest.mark.asyncio
    async def test_loan_calculation(self, tools):
        result = await tools.ok(
            "calculate_loan",
            interest_rate="0.03",
            interest_type="FIXED",
            start="2024-01-01",
            end="2049-01-01",
            loan_amount="200000",
        )

        assert 900 < result["current_installment_payment"] < 1000

    @pytest.mark.asyncio
    async def test_loan_simulation(self, tools):
        result = await tools.ok(
            "simulate_loan",
            principal="150000",
            interest_rate="0.03",
            first_installment="2027-01-01",
            installments=300,
            repayment_fee_rate="0.01",
            scenarios=[
                [{"amount": "15000", "date": "2030-01-01"}],
                [
                    {
                        "amount": "100",
                        "date": "2027-01-01",
                        "frequency": "MONTHLY",
                        "effect": "INSTALLMENT",
                    }
                ],
            ],
            returns=["0.02"],
        )

        assert result["loan"]["interests"] == 63394.69
        assert "periods" not in result["loan"]
        shorter, cheaper = result["scenarios"]
        assert shorter["installments_saved"] == 38
        assert shorter["advantages"] == [5077.69]
        assert cheaper["last_installment"] < 711.32

    @pytest.mark.asyncio
    async def test_loan_simulation_with_interests_only(self, tools):
        result = await tools.ok(
            "simulate_loan",
            principal="150000",
            interest_rate="0.03",
            first_installment="2027-01-01",
            installments=300,
            amortization="INTEREST_ONLY",
        )

        assert result["loan"]["first_installment"] == 375
        assert result["loan"]["interests"] == 112500

    @pytest.mark.asyncio
    async def test_loan_simulation_needs_the_term_or_the_installment(self, tools):
        message = await tools.error(
            "simulate_loan",
            principal="150000",
            interest_rate="0.03",
            first_installment="2027-01-01",
        )

        assert "installment" in message

    @pytest.mark.asyncio
    async def test_rental_calculation(self, tools):
        result = await tools.ok(
            "calculate_rental",
            currency="EUR",
            purchase_price="180000",
            purchase_expenses="18000",
            rents=[{"amount": "1000"}],
            costs=[{"amount": "360", "frequency": "YEARLY", "tax_deductible": True}],
            loans=[{"amount": "600", "loan_amount": "140000"}],
            vacancy_rate="0.05",
        )

        assert result["own_capital"] == 58000
        assert result["market_value"] == 180000
        assert result["full_occupancy"]["cashflow"] == 370
        assert result["with_vacancy"]["cashflow"] == 320

    @pytest.mark.asyncio
    async def test_rental_calculation_of_an_offer(self, tools):
        result = await tools.ok(
            "calculate_rental",
            currency="EUR",
            purchase_price="180000",
            purchase_expense_rate="0.1",
            rents=[{"amount": "1000"}],
            loans=[{"financed_rate": "0.8", "interest_rate": "0.03", "years": 30}],
            projection={"years": 10, "value_growth": "0.02"},
            target_coc="0.08",
        )

        assert result["own_capital"] == 54000
        assert result["loan_payments"] == pytest.approx(607.11, abs=0.01)
        assert len(result["projection"]["periods"]) == 10
        assert result["projection"]["irr"] > 0.1
        assert result["targets"]["max_purchase_price"] > 180000
        assert result["targets"]["min_rent"] < 1000

    @pytest.mark.asyncio
    async def test_rental_calculation_of_several_financings(self, tools):
        mortgage = {"financed_rate": "0.8", "interest_rate": "0.03", "years": 30}
        personal = {
            "loan_amount": "10000",
            "interest_rate": "0.06",
            "years": 8,
            "pledged": "12000",
        }
        result = await tools.ok(
            "calculate_rental",
            currency="EUR",
            purchase_price="180000",
            rents=[{"amount": "1000"}],
            buyer={"income": "2000", "available_cash": "30000"},
            financings=[[], [mortgage], [mortgage, personal]],
        )

        financings = result["financings"]
        assert [f["own_capital"] for f in financings] == [180000, 36000, 26000]
        assert financings[2]["pledged"] == 12000
        assert [f["affordability"]["within_limits"] for f in financings] == [
            False,
            False,
            True,
        ]

    @pytest.mark.asyncio
    async def test_fetch_requests_two_factor_without_leaking_details(
        self, tools, mcp_env
    ):
        mcp_env.ucs.fetch_financial_data.execute.return_value = FetchResult(
            FetchResultCode.CODE_REQUESTED,
            details={"message": "SMS sent", "processId": "p-1", "secret": "x"},
            confirmation_type=LoginConfirmationType.CHALLENGE,
        )

        result = await tools.ok("fetch_entity_data", account_id=str(uuid4()))

        assert result["code"] == "CODE_REQUESTED"
        assert result["process_id"] == "p-1"
        assert "secret" not in json.dumps(result)
        assert "code they received" in result["next_step"]

    @pytest.mark.asyncio
    async def test_net_worth_aggregates_positions_and_real_estate(self, tools, mcp_env):
        for name, is_residence, value in (
            ("Home", True, "300000"),
            ("Flat", False, "150000"),
        ):
            await tools.ok(
                "save_real_estate",
                basic_info={"name": name, "is_residence": is_residence},
                purchase_info={"date": "2020-01-15", "price": "100000"},
                valuation_info={
                    "valuations": [
                        {"date": "2024-01-15", "amount": value, "market_value": True}
                    ]
                },
                currency="EUR",
            )
        account = SimpleNamespace(total=Dezimal("2500.5"), currency="EUR")
        mcp_env.position_port.get_last_by_entity_broken_down.return_value = {
            uuid4(): [
                SimpleNamespace(
                    products={ProductType.ACCOUNT: SimpleNamespace(entries=[account])}
                )
            ]
        }

        result = await tools.ok("get_net_worth")

        assert result["currency"] == "EUR"
        assert result["total"] == 452500.5
        assert result["breakdown"] == {
            "ACCOUNT": 2500.5,
            "REAL_ESTATE": 150000,
            "REAL_ESTATE_RESIDENCE": 300000,
        }


def _gains_timeline(*points, observed_until=None):
    """Points as (day, index, value, return of the day), with nothing put in or
    taken out."""
    return GainsTimeline(
        currency="EUR",
        observed_until=observed_until,
        points=[
            GainsTimelinePoint(
                date=date.fromisoformat(day),
                metrics=GainsMetrics(
                    value=Dezimal(value),
                    net_contributions=Dezimal(1000),
                    index=Dezimal(index),
                    period_return=Dezimal(day_return),
                ),
                breakdown={
                    "FUND": GainsMetrics(
                        value=Dezimal(value), period_return=Dezimal(day_return)
                    )
                },
            )
            for day, index, value, day_return in points
        ],
    )


class TestGainsTimelineTool:
    _POINTS = (
        ("2026-01-10", "100", "1000", "0"),
        ("2026-01-20", "110", "1100", "0.1"),
        ("2026-01-31", "121", "1210", "0.1"),
        ("2026-02-15", "108.9", "1089", "-0.1"),
        ("2026-02-28", "119.79", "1197.9", "0.1"),
    )

    @staticmethod
    def _benchmark(mcp_env, *closes):
        mcp_env.ucs.get_benchmark_history.execute.return_value = BenchmarkHistory(
            benchmark=BenchmarkId.SP500,
            currency="EUR",
            updated_at=datetime.now(tzlocal()),
            stale=False,
            last_date=date.fromisoformat(closes[-1][0]),
            proxy=BenchmarkProxy(name="Tracker", isin="IE00B5BMR087"),
            points=[
                BenchmarkPoint(date=date.fromisoformat(day), value=Dezimal(value))
                for day, value in closes
            ],
        )

    @pytest.mark.asyncio
    async def test_returns_are_since_the_point_before(self, tools, mcp_env):
        mcp_env.ucs.get_gains_timeline.execute.return_value = _gains_timeline(
            *self._POINTS, observed_until=date(2026, 2, 28)
        )

        result = await tools.ok(
            "get_gains_timeline", product_types=["FUND"], include_breakdown=True
        )

        assert [point["date"] for point in result["points"]] == [
            "2026-01-10",
            "2026-01-31",
            "2026-02-28",
        ]
        for returns in (
            [point["metrics"]["period_return"] for point in result["points"]],
            [point["breakdown"]["FUND"]["period_return"] for point in result["points"]],
        ):
            assert returns == pytest.approx([0, 0.21, -0.01])
        assert result["observed_until"] == "2026-02-28"
        assert "comparison" not in result
        mcp_env.ucs.get_benchmark_history.execute.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_compares_with_a_benchmark(self, tools, mcp_env):
        mcp_env.ucs.get_gains_timeline.execute.return_value = _gains_timeline(
            *self._POINTS
        )
        self._benchmark(
            mcp_env,
            ("2026-01-09", "50"),
            ("2026-01-30", "55"),
            ("2026-02-15", "60"),
        )

        result = await tools.ok(
            "get_gains_timeline",
            product_types=["FUND"],
            currency="eur",
            benchmark="SP500",
        )

        query = mcp_env.ucs.get_benchmark_history.execute.await_args.args[0]
        assert (query.currency, query.from_date, query.to_date) == (
            "EUR",
            date(2026, 1, 10),
            date(2026, 2, 28),
        )
        comparison = result["comparison"]
        assert comparison["benchmark"] == "SP500"
        assert comparison["measured_with"]["name"] == "Tracker"
        assert comparison["from_date"] == "2026-01-10"
        assert comparison["to_date"] == "2026-02-15"
        assert comparison["ends_early_because_of"] == "BENCHMARK"
        assert comparison["portfolio_return"] == pytest.approx(0.089)
        assert comparison["benchmark_return"] == pytest.approx(0.2)
        assert comparison["difference"] == pytest.approx(-0.111)
        assert comparison["simulated_value"] == pytest.approx(1200)
        assert [point["date"] for point in comparison["points"]] == [
            "2026-01-10",
            "2026-01-31",
            "2026-02-15",
        ]

    @pytest.mark.asyncio
    async def test_says_when_there_is_nothing_to_compare(self, tools, mcp_env):
        mcp_env.ucs.get_gains_timeline.execute.return_value = _gains_timeline(
            *self._POINTS, observed_until=date(2026, 1, 10)
        )
        self._benchmark(mcp_env, ("2026-01-09", "50"), ("2026-02-27", "55"))

        result = await tools.ok(
            "get_gains_timeline", product_types=["FUND"], benchmark="SP500"
        )

        assert "no days to compare" in result["comparison"]["unavailable"]
        assert len(result["points"]) == 3

        mcp_env.ucs.get_gains_timeline.execute.return_value = _gains_timeline()
        result = await tools.ok(
            "get_gains_timeline", product_types=["FUND"], benchmark="SP500"
        )
        assert "no portfolio data" in result["comparison"]["unavailable"]

    @pytest.mark.asyncio
    async def test_narrows_down_to_some_holdings(self, tools, mcp_env):
        mcp_env.ucs.get_gains_timeline.execute.return_value = _gains_timeline()

        await tools.ok(
            "get_gains_timeline",
            product_types=["STOCK_ETF", "FUND"],
            assets=["IE00B5BMR087"],
            fund_portfolios=["Retirement"],
        )

        stocks, funds = mcp_env.ucs.get_gains_timeline.execute.await_args.args[0].assets
        assert stocks.asset_keys == funds.asset_keys == ["IE00B5BMR087"]
        assert stocks.portfolio_names == []
        assert funds.portfolio_names == ["Retirement"]

    @pytest.mark.asyncio
    async def test_errors(self, tools, mcp_env):
        assert "only available in EUR and USD, not in GBP" in await tools.error(
            "get_gains_timeline",
            product_types=["FUND"],
            currency="GBP",
            benchmark="GOLD",
        )
        assert "needs FUND" in await tools.error(
            "get_gains_timeline",
            product_types=["CRYPTO"],
            fund_portfolios=["Retirement"],
        )
        mcp_env.ucs.get_gains_timeline.execute.assert_not_awaited()

        mcp_env.ucs.get_gains_timeline.execute.return_value = _gains_timeline(
            *self._POINTS
        )
        mcp_env.ucs.get_benchmark_history.execute.side_effect = (
            BenchmarkHistoryUnavailable("No GOLD data available in EUR")
        )
        assert "No GOLD data available in EUR. Retry later." in await tools.error(
            "get_gains_timeline", product_types=["FUND"], benchmark="GOLD"
        )


class TestManualPositionTools:
    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "product_type, changes, expected",
        [
            (
                "ACCOUNT",
                {"total": "1500"},
                {"total": Dezimal("1500"), "iban": "ES00", "interest": Dezimal("0.01")},
            ),
            (
                "CARD",
                {"used": "75"},
                {"used": Dezimal("75"), "limit": Dezimal("2000"), "ending": "1234"},
            ),
            (
                "FUND_PORTFOLIO",
                {"market_value": "1200"},
                {
                    "market_value": Dezimal("1200"),
                    "initial_investment": Dezimal("1000"),
                },
            ),
            (
                "FUND",
                {"shares": "12"},
                {
                    "shares": Dezimal("12"),
                    "isin": "IE00B03HCZ61",
                    "average_buy_price": Dezimal("40"),
                    "initial_investment": Dezimal("480"),
                },
            ),
            (
                "STOCK_ETF",
                {"shares": "6"},
                {"shares": Dezimal("6"), "ticker": "AAPL", "market": "NASDAQ"},
            ),
            (
                "DEPOSIT",
                {"amount": "6000"},
                {
                    "amount": Dezimal("6000"),
                    "creation": NOW,
                    "maturity": date(2026, 1, 15),
                },
            ),
            (
                "FACTORING",
                {"state": "MANAGING_COLLECTION"},
                {
                    "state": "MANAGING_COLLECTION",
                    "start": NOW,
                    "amount": Dezimal("1000"),
                },
            ),
            (
                "REAL_ESTATE_CF",
                {"pending_amount": "1500"},
                {
                    "pending_amount": Dezimal("1500"),
                    "business_type": "RESIDENTIAL",
                    "start": NOW,
                },
            ),
            (
                "ALTERNATIVE",
                {"name": "Renamed"},
                {
                    "name": "Renamed",
                    "key": "stake-key",
                    "value_source": AlternativeValueSource.COST,
                    "info": AlternativeInfo(tax_relief=True),
                    "start": NOW,
                },
            ),
            ("ALTERNATIVE", {"category": "Farm land"}, {"category": "Farm land"}),
            (
                "ALTERNATIVE",
                {"market_value": "1800"},
                {
                    "market_value": Dezimal("1800"),
                    "value_source": AlternativeValueSource.VALUATION,
                },
            ),
            (
                "LOAN",
                {"principal_outstanding": "149000"},
                {
                    "principal_outstanding": Dezimal("149000"),
                    "creation": date(2020, 1, 1),
                    "name": "Mortgage",
                },
            ),
            (
                "CREDIT",
                {"drawn_amount": "2500"},
                {"drawn_amount": Dezimal("2500"), "credit_limit": Dezimal("10000")},
            ),
            (
                "CRYPTO",
                {"amount": "0.75"},
                {
                    "amount": Dezimal("0.75"),
                    "symbol": "BTC",
                    "market_value": Dezimal("30000"),
                },
            ),
        ],
    )
    async def test_update_keeps_other_fields(
        self, tools, manual, product_type, changes, expected
    ):
        ptype = ProductType(product_type)
        original = _entries(manual.products, ptype)[0]

        result = await tools.ok(
            "save_manual_position",
            entity_id=str(manual.entity_id),
            entry_id=str(original.id),
            position={"product_type": product_type, **changes},
        )

        request = manual.request()
        saved = _entries(request.products, ptype)
        assert len(saved) == len(_entries(manual.products, ptype))
        for attr, value in expected.items():
            assert getattr(saved[0], attr) == value, attr
        assert list(request.products) == [ptype]
        assert request.entity_id == manual.entity_id
        assert not any(
            options and options.create_transactions
            for options in request.entry_options.get(ptype, [])
        )
        assert result == {
            "updated": str(saved[0].id),
            "entity_id": str(manual.entity_id),
        }
        assert saved[0].id != original.id

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "changes, shares, initial_investment, average_buy_price",
        [
            ({"initial_investment": "800"}, "5", "800", "160"),
            ({"average_buy_price": "150"}, "5", "750", "150"),
            ({"shares": "10"}, "10", "1400", "140"),
            ({"shares": "10", "initial_investment": "1000"}, "10", "1000", "100"),
            ({"shares": "10", "average_buy_price": "120"}, "10", "1200", "120"),
        ],
    )
    async def test_update_keeps_cost_basis_consistent(
        self, tools, manual, changes, shares, initial_investment, average_buy_price
    ):
        stock = _entries(manual.products, ProductType.STOCK_ETF)[0]

        await tools.ok(
            "save_manual_position",
            entity_id=str(manual.entity_id),
            entry_id=str(stock.id),
            position={"product_type": "STOCK_ETF", **changes},
        )

        [saved] = manual.request().products[ProductType.STOCK_ETF].entries
        assert saved.shares == Dezimal(shares)
        assert saved.initial_investment == Dezimal(initial_investment)
        assert saved.average_buy_price == Dezimal(average_buy_price)

    @pytest.mark.asyncio
    async def test_more_capital_in_an_alternative_has_to_be_explained(
        self, tools, manual
    ):
        stake = _entries(manual.products, ProductType.ALTERNATIVE)[0]
        stake.pending_amount = Dezimal("700")
        sent = {
            "entity_id": str(manual.entity_id),
            "entry_id": str(stake.id),
            "position": {"product_type": "ALTERNATIVE", "amount": "1200"},
        }

        error = await tools.error("save_manual_position", **sent)
        assert "amount_change" in error

        await tools.ok(
            "save_manual_position",
            **sent,
            amount_change="CONTRIBUTION",
            trade_date="2025-03-01",
        )

        request = manual.request()
        [saved] = request.products[ProductType.ALTERNATIVE].entries
        assert (saved.amount, saved.pending_amount) == (1200, 900)
        # what it was worth before is not what it is worth now
        assert saved.value_source == AlternativeValueSource.COST
        options = request.options_for(ProductType.ALTERNATIVE, 0)
        assert options.amount_change == ManualAmountChange(
            AmountChangeKind.CONTRIBUTION, date(2025, 3, 1)
        )

    @pytest.mark.asyncio
    async def test_update_keeps_links_and_tracking(self, tools, manual):
        products = manual.products
        cash, portfolio, fund = (
            products[ProductType.ACCOUNT].entries[1],
            products[ProductType.FUND_PORTFOLIO].entries[0],
            products[ProductType.FUND].entries[0],
        )

        await tools.ok(
            "save_manual_position",
            entity_id=str(manual.entity_id),
            entry_id=str(portfolio.id),
            position={"product_type": "FUND_PORTFOLIO", "name": "Renamed"},
        )
        [saved_portfolio] = (
            manual.request().products[ProductType.FUND_PORTFOLIO].entries
        )
        assert saved_portfolio.account_id == cash.id

        await tools.ok(
            "save_manual_position",
            entity_id=str(manual.entity_id),
            entry_id=str(fund.id),
            position={"product_type": "FUND", "tracker_key": "IE00B03HCZ61"},
        )
        [saved_fund] = manual.request().products[ProductType.FUND].entries
        assert saved_fund.portfolio.id == portfolio.id
        assert saved_fund.manual_data.tracker_key == "IE00B03HCZ61"

    @pytest.mark.asyncio
    async def test_create_investment_appends_with_local_start(self, tools, manual):
        result = await tools.ok(
            "save_manual_position",
            entity_id=str(manual.entity_id),
            position={
                "product_type": "FACTORING",
                "name": "New invoice",
                "amount": "500",
                "currency": "eur",
                "interest_rate": "0.07",
                "start": "2025-02-01",
                "maturity": "2025-08-01",
                "type": "INSURED",
                "state": "FUNDED",
            },
        )

        request = manual.request()
        existing, created = request.products[ProductType.FACTORING].entries
        assert existing.name == "Invoice"
        assert created.currency == "EUR"
        assert created.amount == Dezimal("500")
        assert created.start == datetime(2025, 2, 1, tzinfo=tzlocal())
        assert created.start.tzinfo is not None
        assert request.options_for(ProductType.FACTORING, 1).create_transactions
        assert result["created"] == str(created.id)

    @pytest.mark.asyncio
    async def test_create_in_new_entity(self, tools, manual, mcp_env):
        result = await tools.ok(
            "save_manual_position",
            new_entity_name="Broker",
            create_investment_tx=True,
            position={
                "product_type": "STOCK_ETF",
                "name": "Microsoft",
                "ticker": "msft",
                "isin": "us5949181045",
                "type": "STOCK",
                "shares": "2",
                "currency": "usd",
                "average_buy_price": "300",
                "tracker_key": "US5949181045",
            },
        )

        request = manual.request()
        [stock] = request.products[ProductType.STOCK_ETF].entries
        mcp_env.ucs.get_position.execute.assert_not_awaited()
        assert request.entity_id is None
        assert request.new_entity_name == "Broker"
        # no purchases, so nothing is recorded and its return counts from today
        assert request.options_for(ProductType.STOCK_ETF, 0).purchases == []
        assert stock.initial_investment == Dezimal("600")
        assert stock.ticker == "MSFT"
        assert stock.isin == "US5949181045"
        assert stock.manual_data.tracker_key == "US5949181045"
        assert result == {
            "created": str(stock.id),
            "entity_id": str(manual.new_entity_id),
        }

    @pytest.mark.asyncio
    async def test_create_crypto_with_provider(self, tools, manual):
        await tools.ok(
            "save_manual_position",
            entity_id=str(manual.entity_id),
            position={
                "product_type": "CRYPTO",
                "symbol": "eth",
                "name": "Ethereum",
                "type": "NATIVE",
                "amount": "2",
                "provider": "COINGECKO",
                "provider_id": "ethereum",
                "initial_investment": "3000",
                "investment_currency": "usd",
            },
        )

        [wallet] = manual.request().products[ProductType.CRYPTO].entries
        bitcoin, ether = wallet.assets
        assert bitcoin.crypto_asset.external_ids == {"COINGECKO": "bitcoin"}
        assert ether.symbol == "ETH"
        assert ether.investment_currency == "USD"
        assert ether.crypto_asset.name == "Ethereum"
        assert ether.crypto_asset.external_ids == {"COINGECKO": "ethereum"}

    @pytest.mark.asyncio
    async def test_delete_account_unlinks_cards(self, tools, manual):
        checking, cash = manual.products[ProductType.ACCOUNT].entries

        result = await tools.ok(
            "delete_manual_position",
            entity_id=str(manual.entity_id),
            product_type="ACCOUNT",
            entry_id=str(checking.id),
        )

        request = manual.request()
        [remaining] = request.products[ProductType.ACCOUNT].entries
        [card] = request.products[ProductType.CARD].entries
        assert remaining.name == cash.name
        assert card.related_account is None
        assert card.name == "Visa"
        assert ProductType.FUND_PORTFOLIO not in request.products
        assert request.create_investment_txs is False
        assert result == {"deleted": str(checking.id)}

    @pytest.mark.asyncio
    async def test_create_deposit_records_its_investment(self, tools, manual):
        await tools.ok(
            "save_manual_position",
            entity_id=str(manual.entity_id),
            position={
                "product_type": "DEPOSIT",
                "name": "One year",
                "amount": "3000",
                "currency": "EUR",
                "interest_rate": "0.025",
                "creation": "2025-02-01",
                "maturity": "2026-02-01",
            },
        )

        request = manual.request()
        assert request.options_for(
            ProductType.DEPOSIT, len(request.products[ProductType.DEPOSIT].entries) - 1
        ).create_transactions

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "arguments, discarded",
        [({}, True), ({"added_by_mistake": False}, False)],
    )
    async def test_delete_deposit_takes_its_transactions_by_default(
        self, tools, manual, arguments, discarded
    ):
        deposit = manual.products[ProductType.DEPOSIT].entries[0]

        await tools.ok(
            "delete_manual_position",
            entity_id=str(manual.entity_id),
            product_type="DEPOSIT",
            entry_id=str(deposit.id),
            **arguments,
        )

        request = manual.request()
        assert request.products[ProductType.DEPOSIT].entries == []
        assert request.discard_transactions_of == ([deposit.id] if discarded else [])
        assert request.entries_added_by_mistake == ([deposit.id] if discarded else [])

    @pytest.mark.asyncio
    async def test_delete_portfolio_unlinks_funds(self, tools, manual):
        portfolio = manual.products[ProductType.FUND_PORTFOLIO].entries[0]

        await tools.ok(
            "delete_manual_position",
            entity_id=str(manual.entity_id),
            product_type="FUND_PORTFOLIO",
            entry_id=str(portfolio.id),
        )

        request = manual.request()
        [fund] = request.products[ProductType.FUND].entries
        assert request.products[ProductType.FUND_PORTFOLIO].entries == []
        assert fund.portfolio is None
        assert fund.isin == "IE00B03HCZ61"

    @pytest.mark.asyncio
    async def test_errors(self, tools, manual):
        entity_id = str(manual.entity_id)
        account = {"product_type": "ACCOUNT", "total": "10"}

        both = await tools.error(
            "save_manual_position",
            entity_id=entity_id,
            new_entity_name="Bank",
            position=account,
        )
        assert "Provide either entity_id or new_entity_name" in both

        missing = await tools.error(
            "save_manual_position", entity_id=entity_id, position=account
        )
        assert "Missing required fields: type, currency" in missing

        not_found = await tools.error(
            "save_manual_position",
            entity_id=entity_id,
            entry_id=str(uuid4()),
            position=account,
        )
        assert "Manual position entry not found" in not_found

        no_investment = await tools.error(
            "save_manual_position",
            entity_id=entity_id,
            position={
                "product_type": "FUND",
                "name": "Fund",
                "isin": "LU0000000000",
                "type": "MUTUAL_FUND",
                "shares": "1",
                "currency": "EUR",
            },
        )
        assert "Invalid input" in no_investment

        bitcoin = _entries(manual.products, ProductType.CRYPTO)[0]
        unpaired = await tools.error(
            "save_manual_position",
            entity_id=entity_id,
            entry_id=str(bitcoin.id),
            position={"product_type": "CRYPTO", "provider": "COINGECKO"},
        )
        assert "provider and provider_id must be provided together" in unpaired


class TestManualHoldingTools:
    @pytest.mark.asyncio
    async def test_create_records_the_purchases(self, tools, manual):
        await tools.ok(
            "save_manual_position",
            entity_id=str(manual.entity_id),
            position={
                "product_type": "STOCK_ETF",
                "name": "World ETF",
                "isin": "IE00WORLD001",
                "ticker": "WRLD",
                "type": "ETF",
                "shares": "120",
                "currency": "EUR",
                "average_buy_price": "50",
            },
            purchases=[
                {"date": "2025-01-10", "shares": "80", "price": "45"},
                {"date": "2025-02-10", "shares": "40", "price": "60", "fees": "2"},
            ],
        )

        request = manual.request()
        index = len(request.products[ProductType.STOCK_ETF].entries) - 1
        options = request.options_for(ProductType.STOCK_ETF, index)
        assert options.purchases == [
            ManualPurchase(date(2025, 1, 10), Dezimal(80), Dezimal(45)),
            ManualPurchase(date(2025, 2, 10), Dezimal(40), Dezimal(60), Dezimal(2)),
        ]

    @pytest.mark.asyncio
    async def test_a_share_change_can_be_a_trade(self, tools, manual):
        [stock] = manual.products[ProductType.STOCK_ETF].entries

        await tools.ok(
            "save_manual_position",
            entity_id=str(manual.entity_id),
            entry_id=str(stock.id),
            position={"product_type": "STOCK_ETF", "shares": "8"},
            share_change="TRADE",
            trade_date="2025-03-10",
            trade_price="150",
        )

        options = manual.request().options_for(ProductType.STOCK_ETF, 0)
        assert options.share_change == ManualShareChange(
            kind=ShareChangeKind.TRADE, date=date(2025, 3, 10), price=Dezimal(150)
        )

    @pytest.mark.asyncio
    async def test_a_trade_needs_its_date_and_price(self, tools, manual):
        [stock] = manual.products[ProductType.STOCK_ETF].entries

        message = await tools.error(
            "save_manual_position",
            entity_id=str(manual.entity_id),
            entry_id=str(stock.id),
            position={"product_type": "STOCK_ETF", "shares": "8"},
            share_change="TRADE",
        )

        assert "trade_date and trade_price" in message

    @pytest.mark.asyncio
    async def test_delete_a_holding_added_by_mistake(self, tools, manual):
        [stock] = manual.products[ProductType.STOCK_ETF].entries

        await tools.ok(
            "delete_manual_position",
            entity_id=str(manual.entity_id),
            product_type="STOCK_ETF",
            entry_id=str(stock.id),
        )

        request = manual.request()
        assert request.discard_transactions_of == [stock.id]
        assert request.entries_added_by_mistake == [stock.id]

    @pytest.mark.asyncio
    async def test_trade_maps_request_and_result(self, tools, mcp_env):
        entity_id, entry_id = uuid4(), uuid4()
        mcp_env.ucs.trade_manual_position.execute.return_value = ManualTradeResult(
            kind=TxType.SELL,
            shares=Dezimal(0),
            initial_investment=Dezimal(0),
            average_buy_price=None,
            market_value=Dezimal(0),
            closes_position=True,
            realized_gain=Dezimal(1000),
            cost_sold=Dezimal(5000),
            proceeds=Dezimal(6000),
        )

        result = await tools.ok(
            "trade_manual_position",
            entity_id=str(entity_id),
            product_type="FUND",
            entry_id=str(entry_id),
            kind="SELL",
            shares="100",
            price="60",
            trade_date="2025-03-15",
        )

        mcp_env.ucs.trade_manual_position.execute.assert_awaited_once_with(
            TradeManualPositionRequest(
                entity_id=entity_id,
                product_type=ProductType.FUND,
                entry_id=entry_id,
                kind=TxType.SELL,
                date=date(2025, 3, 15),
                shares=Dezimal(100),
                price=Dezimal(60),
            )
        )
        assert result["closes_position"] is True
        assert result["realized_gain"] == 1000

    @pytest.mark.asyncio
    async def test_coins_received_are_a_reward(self, tools, mcp_env):
        entity_id, entry_id = uuid4(), uuid4()
        mcp_env.ucs.trade_manual_position.execute.return_value = ManualTradeResult(
            kind=TxType.REWARD,
            shares=Dezimal("1.00000001"),
            initial_investment=None,
            average_buy_price=None,
            market_value=None,
            closes_position=False,
        )

        result = await tools.ok(
            "trade_manual_position",
            entity_id=str(entity_id),
            product_type="CRYPTO",
            entry_id=str(entry_id),
            kind="REWARD",
            shares="0.00000001",
            price="0",
            trade_date="2025-03-15",
        )

        request = mcp_env.ucs.trade_manual_position.execute.await_args.args[0]
        assert request.kind == TxType.REWARD
        assert request.product_type == ProductType.CRYPTO
        assert request.shares == Dezimal("0.00000001")
        assert request.price == Dezimal(0)
        # what is not known is not said to be zero
        assert "initial_investment" not in result
        assert "market_value" not in result

    @pytest.mark.asyncio
    async def test_a_new_coin_records_what_was_bought_and_received(self, tools, manual):
        await tools.ok(
            "save_manual_position",
            entity_id=str(manual.entity_id),
            position={
                "product_type": "CRYPTO",
                "name": "Solana",
                "symbol": "SOL",
                "type": "NATIVE",
                "provider": "COINGECKO",
                "provider_id": "solana",
                "amount": "10.5",
                "market_value": "1500",
                "currency": "EUR",
                "initial_investment": "1000",
                "investment_currency": "EUR",
            },
            purchases=[
                {"date": "2025-01-10", "shares": "10", "price": "100"},
                {
                    "date": "2025-02-10",
                    "shares": "0.5",
                    "price": "0",
                    "received": True,
                },
            ],
        )

        request = manual.request()
        assert [
            o.purchases
            for o in request.entry_options[ProductType.CRYPTO]
            if o is not None
        ] == [
            [
                ManualPurchase(date(2025, 1, 10), Dezimal(10), Dezimal(100)),
                ManualPurchase(
                    date(2025, 2, 10), Dezimal("0.5"), Dezimal(0), received=True
                ),
            ]
        ]

    @pytest.mark.asyncio
    async def test_delete_a_coin_added_by_mistake(self, tools, manual):
        coin = _entries(manual.products, ProductType.CRYPTO)[0]

        await tools.ok(
            "delete_manual_position",
            entity_id=str(manual.entity_id),
            product_type="CRYPTO",
            entry_id=str(coin.id),
        )

        request = manual.request()
        assert request.discard_transactions_of == [coin.id]
        assert request.entries_added_by_mistake == [coin.id]

    @pytest.mark.asyncio
    async def test_a_refused_trade_says_why(self, tools, mcp_env):
        mcp_env.ucs.trade_manual_position.execute.side_effect = InvalidManualTrade(
            InvalidManualTradeReason.BEFORE_FIRST_RECORD, date(2025, 3, 1)
        )

        message = await tools.error(
            "trade_manual_position",
            entity_id=str(uuid4()),
            product_type="STOCK_ETF",
            entry_id=str(uuid4()),
            kind="BUY",
            shares="1",
            price="1",
            trade_date="2025-02-01",
        )

        assert "after 2025-03-01" in message

    @pytest.mark.asyncio
    async def test_complete_history_maps_request(self, tools, mcp_env):
        entity_id, entry_id, created = uuid4(), uuid4(), uuid4()
        mcp_env.ucs.complete_manual_history.execute.return_value = (
            CompleteManualHistoryResult(
                explains_everything=False,
                cost=Dezimal(4000),
                current_cost=Dezimal(4000),
                transactions=ManualTransactionChanges(
                    created=[created], updated=[], deleted=[]
                ),
            )
        )

        result = await tools.ok(
            "complete_manual_history",
            entity_id=str(entity_id),
            product_type="STOCK_ETF",
            entry_id=str(entry_id),
            purchases=[{"date": "2025-01-10", "shares": "80", "price": "45"}],
            update_cost=True,
        )

        request = mcp_env.ucs.complete_manual_history.execute.await_args.args[0]
        assert request.purchases == [
            ManualPurchase(date(2025, 1, 10), Dezimal(80), Dezimal(45))
        ]
        assert request.update_cost is True
        assert result["transactions"]["created"] == [str(created)]

    @pytest.mark.asyncio
    async def test_transactions_follow_their_holding_by_default(self, tools, mcp_env):
        tx_id = uuid4()

        await tools.ok("delete_manual_transaction", tx_id=str(tx_id))
        await tools.ok(
            "add_transactions",
            transactions=[
                {
                    "entity_id": str(uuid4()),
                    "product_type": "STOCK_ETF",
                    "type": "BUY",
                    "name": "World ETF",
                    "date": "2025-03-10",
                    "amount": "500",
                    "currency": "EUR",
                    "shares": "10",
                    "price": "50",
                    "fees": "0",
                    "isin": "IE00WORLD001",
                }
            ],
        )

        mcp_env.ucs.delete_manual_transaction.execute.assert_awaited_once_with(
            tx_id, True
        )
        request = mcp_env.ucs.add_manual_transaction.execute.await_args.args[0]
        assert request.update_position is True


class TestContributionTools:
    @pytest.fixture
    def contributions(self, mcp_env):
        entity_id = uuid4()
        base = {
            "target": "IE00B03HCZ61",
            "target_name": "Index Fund",
            "target_type": ContributionTargetType.FUND,
            "target_subtype": ContributionTargetSubtype.MUTUAL_FUND,
            "amount": Dezimal("100"),
            "currency": "EUR",
            "since": date(2024, 1, 1),
            "until": None,
            "frequency": ContributionFrequency.MONTHLY,
            "active": True,
        }
        manual = PeriodicContribution(
            id=uuid4(), alias="Monthly fund", source=MANUAL, **base
        )
        real = PeriodicContribution(
            id=uuid4(), alias=None, source=DataSource.REAL, **base
        )
        mcp_env.ucs.get_contributions.execute.return_value = SimpleNamespace(
            contributions={str(entity_id): SimpleNamespace(periodic=[manual, real])}
        )
        return SimpleNamespace(
            entity_id=entity_id,
            manual=manual,
            real=real,
            saved=lambda: mcp_env.ucs.update_contributions.execute.await_args.args[0],
        )

    @pytest.mark.asyncio
    async def test_create_update_and_delete(self, tools, contributions):
        existing = ManualPeriodicContribution(
            entity_id=contributions.entity_id,
            name="Monthly fund",
            target="IE00B03HCZ61",
            target_name="Index Fund",
            target_type=ContributionTargetType.FUND,
            target_subtype=ContributionTargetSubtype.MUTUAL_FUND,
            amount=Dezimal("100"),
            currency="EUR",
            since=date(2024, 1, 1),
            until=None,
            frequency=ContributionFrequency.MONTHLY,
        )

        created = await tools.ok(
            "save_contribution",
            entity_id=str(contributions.entity_id),
            name="ETF plan",
            target_type="STOCK_ETF",
            target=" ie00b4l5 y983 ",
            target_subtype="ETF",
            amount="50",
            currency="eur",
            frequency="MONTHLY",
            since="2025-02-01",
        )
        first, new = contributions.saved()
        assert created == {"created": "ETF plan"}
        assert first == existing
        assert new.target == "IE00B4L5Y983"
        assert new.target_name == "ETF plan"
        assert new.currency == "EUR"
        assert new.amount == Dezimal("50")

        updated = await tools.ok(
            "save_contribution",
            contribution_id=str(contributions.manual.id),
            amount="200",
            target_type="CRYPTO",
        )
        [changed] = contributions.saved()
        assert updated == {"updated": "Monthly fund"}
        assert changed.amount == Dezimal("200")
        assert changed.target_type == ContributionTargetType.CRYPTO
        assert changed.target_subtype is None
        assert changed.since == existing.since

        deleted = await tools.ok(
            "delete_contribution", contribution_id=str(contributions.manual.id)
        )
        assert deleted == {"deleted": str(contributions.manual.id)}
        assert contributions.saved() == []

    @pytest.mark.asyncio
    async def test_errors(self, tools, contributions):
        real = await tools.error(
            "delete_contribution", contribution_id=str(contributions.real.id)
        )
        assert "Manual contribution not found" in real

        missing = await tools.error(
            "save_contribution", entity_id=str(contributions.entity_id), name="X"
        )
        assert (
            "Missing required fields: target_type, target, amount, currency, "
            "frequency, since" in missing
        )


class TestTransactionSearch:
    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        ("arguments", "sort_by", "sort_order"),
        [
            ({}, TransactionSortBy.DATE, TransactionSortOrder.DESC),
            ({"sort_order": "asc"}, TransactionSortBy.DATE, TransactionSortOrder.ASC),
            (
                {"sort_by": "amount"},
                TransactionSortBy.AMOUNT,
                TransactionSortOrder.DESC,
            ),
            (
                {"sort_by": "date", "sort_order": "desc"},
                TransactionSortBy.DATE,
                TransactionSortOrder.DESC,
            ),
            (
                {"sort_by": "amount", "sort_order": "asc", "page": 2, "limit": 3},
                TransactionSortBy.AMOUNT,
                TransactionSortOrder.ASC,
            ),
        ],
    )
    async def test_sorting_arguments(
        self, tools, mcp_env, arguments, sort_by, sort_order
    ):
        mcp_env.ucs.get_transactions.execute.return_value = TransactionsResult(
            transactions=[]
        )

        result = await tools.ok("search_transactions", **arguments)

        page = arguments.get("page", 1)
        limit = arguments.get("limit", 50)
        mcp_env.ucs.get_transactions.execute.assert_awaited_once_with(
            TransactionQueryRequest(
                page=page, limit=limit, sort_by=sort_by, sort_order=sort_order
            )
        )
        assert result == {"page": page, "limit": limit}

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "arguments",
        [
            {"sort_by": "name"},
            {"sort_by": "amount; DROP TABLE account_transactions"},
            {"sort_order": "ascending"},
            {"sort_order": "desc; DROP TABLE account_transactions"},
        ],
    )
    async def test_invalid_sorting_is_rejected(self, tools, mcp_env, arguments):
        error = await tools.error("search_transactions", **arguments)

        assert next(iter(arguments)) in error
        mcp_env.ucs.get_transactions.execute.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_schema_advertises_sorting(self, mcp_env):
        token = (await mcp_env.configure(enabled=True, read_only=True))["token"]
        async with mcp_env.connect(token) as client:
            result = await client.list_tools()

        tool = next(tool for tool in result.tools if tool.name == "search_transactions")
        schema = tool.model_dump(by_alias=True)["inputSchema"]
        for name, default, choices in [
            ("sort_by", "date", ["date", "amount"]),
            ("sort_order", "desc", ["asc", "desc"]),
        ]:
            field = schema["properties"][name]
            assert field["default"] == default
            assert name not in schema.get("required", [])
            definition = schema["$defs"][field["$ref"].removeprefix("#/$defs/")]
            assert definition["enum"] == choices


class TestExposureTool:
    EXPOSURE = PortfolioExposure(
        currency="USD",
        total=Dezimal(100),
        regions=[ExposureSlice("UNITED_STATES", Dezimal(100), Dezimal(100))],
        sectors=[ExposureSlice("UNKNOWN", Dezimal(100), Dezimal(100))],
        holdings=[
            ExposureHolding(
                key="US0378331005",
                kind=InstrumentKind.STOCK,
                name="Apple",
                value=Dezimal(100),
                region=InstrumentExposure(
                    ExposureDimension.REGION,
                    {"UNITED_STATES": Dezimal(100)},
                    ExposureSource.FINANCE_DATABASE,
                    NOW,
                ),
            )
        ],
    )

    @pytest.mark.asyncio
    async def test_gives_the_shares_and_the_holdings_only_when_asked(
        self, tools, mcp_env
    ):
        get_exposure = mcp_env.ucs.get_portfolio_exposure.execute
        get_exposure.return_value = self.EXPOSURE
        entity_id = uuid4()

        result = await tools.ok("get_investment_exposure")
        detailed = await tools.ok(
            "get_investment_exposure",
            currency="usd",
            entities=[str(entity_id)],
            product_types=["FUND"],
            include_holdings=True,
        )

        assert [call.args[0] for call in get_exposure.await_args_list] == [
            ExposureQuery(currency="EUR"),
            ExposureQuery(
                currency="USD", products=[ProductType.FUND], entities=[entity_id]
            ),
        ]
        assert result == {
            "currency": "USD",
            "total": 100,
            "regions": [{"code": "UNITED_STATES", "value": 100, "percentage": 100}],
            "sectors": [{"code": "UNKNOWN", "value": 100, "percentage": 100}],
        }
        [holding] = detailed["holdings"]
        assert holding["name"] == "Apple"
        assert holding["region"]["weights"] == {"UNITED_STATES": 100}


class TestHistoricTools:
    @pytest.mark.asyncio
    async def test_stake_sale_maps_request(self, tools, mcp_env):
        entity_id, entry_id = uuid4(), uuid4()
        stake = dict(
            entity_id=str(entity_id), entry_id=str(entry_id), product_type="ALTERNATIVE"
        )

        await tools.ok("settle_manual_investment", **stake, proceeds="2500")
        await tools.ok(
            "amortize_manual_investment", **stake, amount="400", remaining_value="900"
        )

        sold = mcp_env.ucs.settle_manual_investment.execute.await_args.args[0]
        assert sold.product_type == ProductType.ALTERNATIVE
        assert sold.proceeds == Dezimal("2500")
        part = mcp_env.ucs.partial_amortize_manual_investment.execute.await_args.args[0]
        assert part.amount == Dezimal("400")
        assert part.remaining_value == Dezimal("900")

    @pytest.mark.asyncio
    async def test_settle_maps_request(self, tools, mcp_env):
        entity_id, entry_id = uuid4(), uuid4()

        result = await tools.ok(
            "settle_manual_investment",
            entity_id=str(entity_id),
            entry_id=str(entry_id),
            product_type="FACTORING",
            maturity="2025-06-01",
            interests="12.5",
            pending_capital="100",
        )

        mcp_env.ucs.settle_manual_investment.execute.assert_awaited_once_with(
            SettleManualInvestmentRequest(
                entity_id=entity_id,
                entry_id=entry_id,
                product_type=ProductType.FACTORING,
                maturity=datetime(2025, 6, 1, tzinfo=tzlocal()),
                interests=Dezimal("12.5"),
                pending_capital=Dezimal("100"),
            )
        )
        assert result == {"settled": str(entry_id)}

    @pytest.mark.asyncio
    async def test_settle_deposit_maps_request(self, tools, mcp_env):
        entity_id, entry_id, created = uuid4(), uuid4(), uuid4()
        mcp_env.ucs.settle_manual_deposit.execute.return_value = (
            ManualTransactionChanges(created=[created], updated=[], deleted=[])
        )

        result = await tools.ok(
            "settle_manual_deposit",
            entity_id=str(entity_id),
            entry_id=str(entry_id),
            payout_date="2025-04-03",
            interests="24.66",
            retentions="4.68",
        )

        mcp_env.ucs.settle_manual_deposit.execute.assert_awaited_once_with(
            SettleManualDepositRequest(
                entity_id=entity_id,
                entry_id=entry_id,
                payout_date=date(2025, 4, 3),
                interests=Dezimal("24.66"),
                retentions=Dezimal("4.68"),
                create_investment_tx=True,
            )
        )
        assert result["settled"] == str(entry_id)
        assert result["transactions"]["created"] == [str(created)]

    @pytest.mark.asyncio
    async def test_amortize_maps_request(self, tools, mcp_env):
        entity_id, entry_id = uuid4(), uuid4()

        await tools.ok(
            "amortize_manual_investment",
            entity_id=str(entity_id),
            entry_id=str(entry_id),
            product_type="REAL_ESTATE_CF",
            amount="250",
            interests="5",
            create_investment_tx=True,
        )

        mcp_env.ucs.partial_amortize_manual_investment.execute.assert_awaited_once_with(
            PartialAmortizeManualInvestmentRequest(
                entity_id=entity_id,
                entry_id=entry_id,
                product_type=ProductType.REAL_ESTATE_CF,
                amount=Dezimal("250"),
                interests=Dezimal("5"),
                create_investment_tx=True,
            )
        )

    @pytest.mark.asyncio
    async def test_delete_and_errors(self, tools, mcp_env):
        historic_id = uuid4()

        await tools.ok(
            "delete_manual_historic_entry",
            historic_entry_id=str(historic_id),
            tx_deletion="ALL",
        )
        mcp_env.ucs.delete_manual_historic_entry.execute.assert_awaited_once_with(
            DeleteManualHistoricEntryRequest(
                entry_id=historic_id, tx_deletion=HistoricTxDeletion.ALL
            )
        )

        mcp_env.ucs.unsettle_manual_investment.execute.side_effect = (
            ManualHistoricEntryNotFinal(historic_id)
        )
        not_final = await tools.error(
            "unsettle_manual_investment", historic_entry_id=str(historic_id)
        )
        assert "Only completed or defaulted" in not_final

        wrong_type = await tools.error(
            "settle_manual_investment",
            entity_id=str(uuid4()),
            entry_id=str(uuid4()),
            product_type="STOCK_ETF",
        )
        assert "product_type" in wrong_type
