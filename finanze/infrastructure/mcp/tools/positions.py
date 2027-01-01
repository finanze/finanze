from dataclasses import replace
from typing import Annotated, Optional

from domain.auto_contributions import ContributionQueryRequest
from domain.benchmark import (
    BENCHMARK_CURRENCIES,
    BenchmarkHistoryQuery,
    BenchmarkId,
)
from domain.benchmark_comparison import compare_with_benchmark
from domain.dezimal import Dezimal
from domain.gains_timeline import (
    GainsAssetFilter,
    GainsMetrics,
    GainsTimeline,
    GainsTimelinePoint,
    GainsTimelineQuery,
)
from domain.global_position import PositionQueryRequest, ProductType
from domain.historic import HistoricQueryRequest, HistoricSortBy, SortOrder
from domain.instrument_exposure import ExposureQuery
from domain.networth_summary import NetworthSummaryQuery
from domain.networth_timeline import NetworthTimelineQuery
from pydantic import Field

from infrastructure.mcp.registry import ToolRegistry
from infrastructure.mcp.tools.common import (
    CurrencyCode,
    EntityIds,
    FromDate,
    Granularity,
    Page,
    PointsGranularity,
    ProductTypes,
    ToDate,
    resolve_currency,
    sample,
)
from infrastructure.mcp.use_cases import McpUseCases

RealFilter = Annotated[
    Optional[bool],
    Field(
        description="true: only data fetched from entities, false: only manually added or imported data. Omit for both."
    ),
]


def _with_returns_per_period(
    points: list[GainsTimelinePoint], sampled: list[GainsTimelinePoint]
) -> list[GainsTimelinePoint]:
    """The sampled points, each with the return since the one before it instead
    of the one of its day alone."""
    sampled_ids = {id(point) for point in sampled}
    growth: dict[Optional[str], Dezimal] = {}

    def since_last(key: Optional[str], metrics: GainsMetrics) -> GainsMetrics:
        grown = growth.pop(key, None)
        return replace(metrics, period_return=grown - 1 if grown is not None else None)

    result = []
    for point in points:
        for key, metrics in ((None, point.metrics), *point.breakdown.items()):
            if metrics.period_return is not None:
                growth[key] = growth.get(key, Dezimal(1)) * (1 + metrics.period_return)
        if id(point) in sampled_ids:
            result.append(
                replace(
                    point,
                    metrics=since_last(None, point.metrics),
                    breakdown={
                        key: since_last(key, metrics)
                        for key, metrics in point.breakdown.items()
                    },
                )
            )
    return result


async def _compare(
    ucs: McpUseCases,
    timeline: GainsTimeline,
    benchmark: BenchmarkId,
    granularity: Granularity,
) -> dict:
    result = {"benchmark": benchmark}
    if not timeline.points:
        return {**result, "unavailable": "There is no portfolio data in these dates."}
    history = await ucs.get_benchmark_history.execute(
        BenchmarkHistoryQuery(
            benchmark=benchmark,
            currency=timeline.currency,
            from_date=timeline.points[0].date,
            to_date=timeline.points[-1].date,
        )
    )
    result["measured_with"] = history.proxy
    comparison = compare_with_benchmark(
        timeline.points, history.points, timeline.observed_until
    )
    if comparison is None:
        return {
            **result,
            "unavailable": "The portfolio and the benchmark have no days to compare in these dates.",
        }
    last = comparison.rows[-1]
    if last.date < timeline.points[-1].date:
        result["ends_early_because_of"] = comparison.end_reason
    return {
        **result,
        "from_date": comparison.rows[0].date,
        "to_date": last.date,
        "portfolio_return": last.portfolio_return,
        "benchmark_return": last.benchmark_return,
        "difference": last.portfolio_return - last.benchmark_return,
        "portfolio_value": last.portfolio_value,
        "simulated_value": last.simulated_value,
        "points": sample(comparison.rows, granularity, lambda row: row.date),
    }


def register(registry: ToolRegistry, ucs: McpUseCases):
    @registry.read("Get net worth", category="positions")
    async def get_net_worth(currency: CurrencyCode = None):
        """Get the current total net worth and its breakdown by asset bucket (product types, plus REAL_ESTATE and REAL_ESTATE_RESIDENCE), converted to one currency. Loans and credits are subtracted."""
        base_currency = await resolve_currency(ucs, currency)
        return await ucs.get_networth_summary.execute(
            NetworthSummaryQuery(base_currency=base_currency)
        )

    @registry.read("Get positions", category="positions")
    async def get_positions(
        entities: EntityIds = None,
        product_types: ProductTypes = None,
        real: RealFilter = None,
    ):
        """Get the detailed current positions (accounts, cards, loans, stocks/ETFs, funds, deposits, crypto, commodities, etc.) grouped by entity ID, in their original currencies."""
        return await ucs.get_position.execute(
            PositionQueryRequest(entities=entities, products=product_types, real=real)
        )

    @registry.read("Get periodic contributions", category="budget")
    async def get_contributions(entities: EntityIds = None, real: RealFilter = None):
        """Get the periodic automatic contributions (recurring investment orders, e.g. monthly fund or ETF purchases) grouped by entity ID."""
        return await ucs.get_contributions.execute(
            ContributionQueryRequest(entities=entities, real=real)
        )

    @registry.read("Get historic positions", category="positions")
    async def get_historic_positions(
        entities: EntityIds = None,
        product_types: ProductTypes = None,
        page: Page = 1,
        limit: Annotated[int, Field(ge=1, le=100)] = 20,
        sort_by: HistoricSortBy = HistoricSortBy.MATURITY,
        sort_order: SortOrder = SortOrder.DESC,
    ):
        """Get past completed Real Estate Crowdfunding, Factoring and Alternative investments with invested amounts, returns, and related transactions."""
        return await ucs.get_historic.execute(
            HistoricQueryRequest(
                entities=entities,
                product_types=product_types,
                page=page,
                limit=limit,
                sort_by=sort_by,
                sort_order=sort_order,
            )
        )

    @registry.read("Get net worth timeline", category="positions")
    async def get_net_worth_timeline(
        currency: CurrencyCode = None,
        from_date: FromDate = None,
        to_date: ToDate = None,
        granularity: PointsGranularity = Granularity.MONTH,
    ):
        """Get the historical net worth evolution, with total and breakdown by asset bucket per point."""
        base_currency = await resolve_currency(ucs, currency)
        timeline = await ucs.get_networth_timeline.execute(
            NetworthTimelineQuery(
                base_currency=base_currency, from_date=from_date, to_date=to_date
            )
        )
        return {
            "currency": timeline.currency,
            "points": sample(timeline.points, granularity, lambda p: p.date),
        }

    @registry.read("Get investment exposure", category="positions")
    async def get_investment_exposure(
        currency: CurrencyCode = None,
        entities: EntityIds = None,
        product_types: Annotated[
            Optional[list[ProductType]],
            Field(description="STOCK_ETF and/or FUND. Omit for both."),
        ] = None,
        include_holdings: Annotated[
            bool,
            Field(
                description="Include every stock, ETF and fund with its own weights by region and sector, their source and their date."
            ),
        ] = False,
    ):
        """Get where the companies behind the current stocks, ETFs and funds are (region) and what they do (sector), looking through what each fund holds. Bonds, cash, commodities and crypto held by them count apart, and UNKNOWN is the part nobody could tell."""
        exposure = await ucs.get_portfolio_exposure.execute(
            ExposureQuery(
                currency=await resolve_currency(ucs, currency),
                products=product_types,
                entities=entities,
            )
        )
        result = {
            "currency": exposure.currency,
            "total": exposure.total,
            "regions": exposure.regions,
            "sectors": exposure.sectors,
        }
        if include_holdings:
            result["holdings"] = exposure.holdings
        return result

    @registry.read("Get gains timeline", category="positions")
    async def get_gains_timeline(
        product_types: Annotated[
            list[ProductType],
            Field(
                description="Investment product types to analyze, e.g. STOCK_ETF, FUND, CRYPTO.",
                min_length=1,
            ),
        ],
        currency: CurrencyCode = None,
        entities: EntityIds = None,
        from_date: FromDate = None,
        to_date: ToDate = None,
        granularity: PointsGranularity = Granularity.MONTH,
        include_breakdown: Annotated[
            bool,
            Field(
                description="Include the metrics of each product type in each point."
            ),
        ] = False,
        assets: Annotated[
            Optional[list[str]],
            Field(
                description="Only these holdings. Stocks, ETFs and funds by ISIN, or by ticker if they have none; coins by contract address, or by symbol if they have none; commodities by type, e.g. GOLD."
            ),
        ] = None,
        fund_portfolios: Annotated[
            Optional[list[str]],
            Field(
                description="Only the funds in the portfolios with these names. Needs FUND in product_types."
            ),
        ] = None,
        benchmark: Annotated[
            Optional[BenchmarkId],
            Field(
                description="Compare the result with an index, or with the price of gold. Only in EUR and USD."
            ),
        ] = None,
    ):
        """Get investment performance over time: value, cost basis, net contributions, net return flows (money in and out as the return counts it), gain, period return and index per point, plus XIRR and data quality warnings.

        Returns are time-weighted: they do not depend on when money was added or withdrawn. The index is 100 at the start of the dates asked for, so an index of 112 is a return of 12% since then. period_return is the one since the previous point returned. After observed_until the values are the last known ones, repeated.

        With benchmark, comparison has the return of both since from_date, the difference between them, and simulated_value: what the portfolio would be worth if the same money had been invested in the benchmark on the same days."""
        base_currency = await resolve_currency(ucs, currency)
        if benchmark is not None and base_currency not in BENCHMARK_CURRENCIES:
            raise ValueError(
                f"benchmarks are only available in {' and '.join(sorted(BENCHMARK_CURRENCIES))}, not in {base_currency}"
            )
        if fund_portfolios and ProductType.FUND not in product_types:
            raise ValueError("fund_portfolios needs FUND in product_types")
        timeline = await ucs.get_gains_timeline.execute(
            GainsTimelineQuery(
                assets=[
                    GainsAssetFilter(
                        product_type=product_type,
                        asset_keys=assets or [],
                        portfolio_names=(
                            fund_portfolios or []
                            if product_type == ProductType.FUND
                            else []
                        ),
                    )
                    for product_type in product_types
                ],
                base_currency=base_currency,
                entities=entities,
                from_date=from_date,
                to_date=to_date,
            )
        )
        points = _with_returns_per_period(
            timeline.points,
            sample(timeline.points, granularity, lambda p: p.date),
        )
        if not include_breakdown:
            points = [
                {"date": p.date, "metrics": p.metrics, "estimated": p.estimated}
                for p in points
            ]
        return {
            "currency": timeline.currency,
            "method": timeline.method,
            "basis": timeline.basis,
            "quality": timeline.quality,
            "basis_status": timeline.basis_status,
            "xirr": timeline.xirr,
            "annualized_xirr": timeline.annualized_xirr,
            "opening_value": timeline.opening_value,
            "observed_until": timeline.observed_until,
            "warnings": timeline.warnings,
            "not_applicable_reasons": timeline.not_applicable_reasons,
            "comparison": (
                await _compare(ucs, timeline, benchmark, granularity)
                if benchmark is not None
                else None
            ),
            "points": points,
        }
