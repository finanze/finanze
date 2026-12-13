import { expect, type Page, type Route } from '@playwright/test'
import { test as authenticatedTest } from '../fixtures/auth'

type BenchmarkMock = {
    status: 200 | 503
    requests: URL[]
    gainsRequests: URL[]
}

function isoDaysAgo(days: number): string {
    const date = new Date()
    date.setDate(date.getDate() - days)
    return date.toISOString().split('T')[0]
}

const GAINS_POINTS = [
    { days: 600, index: 80, value: 800 },
    { days: 100, index: 100, value: 1000 },
    { days: 50, index: 110, value: 1100 },
]

const BENCHMARK_POINTS = [
    { days: 601, value: 40 },
    { days: 101, value: 50 },
    { days: 50, value: 52.5 },
]

async function fulfillGainsTimeline(route: Route) {
    const fromDate = new URL(route.request().url()).searchParams.get(
        'from_date',
    )
    const points = GAINS_POINTS.map((point) => ({
        date: isoDaysAgo(point.days),
        index: point.index,
        value: point.value,
    })).filter((point) => !fromDate || point.date >= fromDate)
    const baseIndex = points[0]?.index ?? 100

    await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
            currency: 'EUR',
            method: 'HYBRID_VALUE',
            basis: 'NET_CONTRIBUTIONS',
            quality: 'COMPLETE',
            basis_status: 'COMPLETE',
            xirr: null,
            annualized_xirr: null,
            opening_value: null,
            warnings: [],
            not_applicable_reasons: [],
            points: points.map((point) => ({
                date: point.date,
                value: point.value,
                cost_basis: 1000,
                net_contributions: 1000,
                gain: point.value - 1000,
                period_return: null,
                index: (point.index / baseIndex) * 100,
                breakdown: {},
            })),
        }),
    })
}

async function fulfillBenchmark(route: Route, mock: BenchmarkMock) {
    const url = new URL(route.request().url())
    mock.requests.push(url)

    if (mock.status === 503) {
        await route.fulfill({
            status: 503,
            contentType: 'application/json',
            body: JSON.stringify({
                code: 'BENCHMARK_UNAVAILABLE',
                message: 'No benchmark data available',
            }),
        })
        return
    }

    const fromDate = url.searchParams.get('from_date')
    const points = BENCHMARK_POINTS.map((point) => ({
        date: isoDaysAgo(point.days),
        value: point.value,
    }))
    const firstInRange = fromDate
        ? points.findIndex((point) => point.date >= fromDate)
        : 0
    await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
            id: 'SP500',
            currency: url.searchParams.get('currency'),
            source: 'justetf',
            updated_at: new Date().toISOString(),
            stale: false,
            last_date: points[points.length - 1].date,
            proxy: {
                isin: 'IE00B5BMR087',
                name: 'iShares Core S&P 500 UCITS ETF (Acc)',
            },
            points: points.slice(Math.max(0, firstInRange - 1)),
        }),
    })
}

const test = authenticatedTest.extend<{ benchmarkMock: BenchmarkMock }>({
    benchmarkMock: async ({}, use) => {
        await use({ status: 200, requests: [], gainsRequests: [] })
    },
    page: async ({ context, benchmarkMock }, use) => {
        const page = await context.newPage()
        await page.route('**/api/v1/positions*', async (route) => {
            if (route.request().method() !== 'GET') {
                await route.continue()
                return
            }
            await route.fulfill({
                status: 200,
                contentType: 'application/json',
                body: JSON.stringify({
                    positions: {
                        'benchmark-e2e': [
                            {
                                id: 'benchmark-e2e',
                                entity: {
                                    id: 'benchmark-e2e',
                                    name: 'Benchmark e2e broker',
                                    origin: 'MANUAL',
                                },
                                date: isoDaysAgo(0),
                                source: 'MANUAL',
                                products: {
                                    STOCK_ETF: {
                                        entries: [
                                            {
                                                id: 'benchmark-e2e-etf',
                                                name: 'Benchmark e2e ETF',
                                                ticker: 'BENCH',
                                                isin: 'IE00B4L5Y983',
                                                market: 'XETRA',
                                                shares: 10,
                                                initial_investment: 1000,
                                                average_buy_price: 100,
                                                market_value: 1100,
                                                currency: 'EUR',
                                                type: 'ETF',
                                                source: 'MANUAL',
                                            },
                                        ],
                                    },
                                },
                            },
                        ],
                    },
                }),
            })
        })
        await page.route('**/gains-timeline**', async (route) => {
            benchmarkMock.gainsRequests.push(new URL(route.request().url()))
            await fulfillGainsTimeline(route)
        })
        await page.route('**/benchmarks/**', (route) =>
            fulfillBenchmark(route, benchmarkMock),
        )
        await use(page)
    },
})

async function openReturnsView(page: Page) {
    const returnsToggle = page
        .getByTestId('networth-view-returns')
        .filter({ visible: true })
    await expect(returnsToggle).toBeVisible({ timeout: 15_000 })
    await returnsToggle.click()
    await expect(returnsToggle).toHaveAttribute('aria-selected', 'true')
    await expect(page.getByTestId('networth-returns-chart')).toBeVisible({
        timeout: 15_000,
    })
}

async function selectBenchmark(page: Page, name: string) {
    await page
        .getByTestId('benchmark-selector')
        .filter({ visible: true })
        .click()
    await page.getByRole('radio', { name }).click()
}

test.describe('Investment benchmark comparison', () => {
    test('compares returns with the S&P 500 and keeps the choice on Stocks & ETFs', async ({
        authenticatedPage: page,
        benchmarkMock,
    }) => {
        await openReturnsView(page)

        const gainsRequest = benchmarkMock.gainsRequests.at(-1)!
        expect(gainsRequest.searchParams.getAll('product_type')).toEqual([
            'STOCK_ETF',
            'FUND',
        ])
        expect(gainsRequest.searchParams.get('calculation_mode')).toBe(
            'HYBRID',
        )
        expect(gainsRequest.searchParams.get('from_date')).toBeNull()

        await selectBenchmark(page, 'S&P 500')

        const summary = page.getByTestId('networth-returns-summary')
        await expect(
            summary.getByTestId('benchmark-summary-portfolio'),
        ).toContainText('Your investments+10.0%')
        await expect(
            summary.getByTestId('benchmark-summary-benchmark'),
        ).toContainText('S&P 500+5.0%')
        await expect(
            summary.getByTestId('benchmark-summary-difference'),
        ).toContainText('+5.0 pp')
        await expect(summary.getByTestId('benchmark-what-if')).toContainText(
            'Same money in S&P 500: €1,050.00 vs your €1,100.00',
        )

        await summary.getByTestId('benchmark-info').click()
        await expect(page.getByTestId('networth-returns-scope')).toContainText(
            'Time-weighted return of all your stocks, ETFs and funds',
        )
        await expect(page.getByTestId('benchmark-info-proxy')).toBeVisible()
        await page.keyboard.press('Escape')
        await expect(page.getByTestId('networth-returns-scope')).toBeHidden()

        expect(benchmarkMock.requests).toHaveLength(1)
        expect(benchmarkMock.requests[0].pathname).toMatch(
            /\/benchmarks\/SP500\/history$/,
        )
        expect(benchmarkMock.requests[0].searchParams.get('currency')).toBe(
            'EUR',
        )
        expect(benchmarkMock.requests[0].searchParams.get('from_date')).toBeNull()

        await page.getByRole('button', { name: 'My Assets' }).click()
        await page
            .getByRole('heading', { name: 'My Assets' })
            .first()
            .waitFor({ timeout: 10_000 })
        await page.getByRole('heading', { name: 'Stocks & ETFs' }).click()

        const timeline = page.getByTestId('evolution-timeline')
        await expect(timeline.getByTestId('benchmark-selector')).toHaveText(
            'vs S&P 500',
            { timeout: 15_000 },
        )
        await expect(
            timeline.getByTestId('benchmark-summary-benchmark'),
        ).toContainText('S&P 500+5.0%')
        await expect(
            timeline.getByTestId('benchmark-summary-portfolio'),
        ).toContainText('You+10.0%')
        for (const request of benchmarkMock.requests) {
            expect(request.searchParams.get('currency')).toBe('EUR')
        }
    })

    test('shows the benchmark error while the returns chart stays', async ({
        authenticatedPage: page,
        benchmarkMock,
    }) => {
        benchmarkMock.status = 503
        await openReturnsView(page)
        await selectBenchmark(page, 'S&P 500')

        const summary = page.getByTestId('networth-returns-summary')
        await expect(summary.getByTestId('benchmark-error')).toContainText(
            'S&P 500 data is not available right now.',
        )
        await expect(page.getByTestId('networth-returns-chart')).toBeVisible()
        await expect(
            summary.getByTestId('benchmark-summary-portfolio'),
        ).toContainText('+10.0%')
        await expect(summary.getByTestId('benchmark-summary-benchmark')).toHaveCount(
            0,
        )

        benchmarkMock.status = 200
        await summary.getByTestId('benchmark-retry').click()

        await expect(
            summary.getByTestId('benchmark-summary-benchmark'),
        ).toContainText('S&P 500+5.0%')
        await expect(summary.getByTestId('benchmark-error')).toHaveCount(0)
        expect(benchmarkMock.requests).toHaveLength(2)
    })
})
