import { expect, type Locator, type Page } from '@playwright/test'
import { test } from '../fixtures/auth'
import { sessionHeaders } from '../helpers/session'

// where the taxes are paid while it is not set
test.use({ timezoneId: 'Europe/Madrid' })

const NAME = 'E2E Rented Flat'
const CALCULATION = '**/api/v1/calculations/rental'

const flow = (
    flow_subtype: string,
    amount: number,
    payload: Record<string, unknown> = {},
    until?: string,
) => ({
    flow_subtype,
    description: `E2E ${flow_subtype}`,
    payload,
    periodic_flow: {
        name: `E2E ${flow_subtype}`,
        amount,
        currency: 'EUR',
        flow_type: flow_subtype === 'RENT' ? 'EARNING' : 'EXPENSE',
        frequency: 'MONTHLY',
        category: NAME,
        enabled: true,
        since: '2024-01-01',
        until,
    },
})

// 1,000 of rent, 90 of costs and 600 of loan leave 310, or 260 with 5% vacancy
const PROPERTY = {
    currency: 'EUR',
    basic_info: {
        name: NAME,
        is_residence: false,
        is_rented: true,
        bedrooms: 2,
        bathrooms: 1,
    },
    location: {},
    purchase_info: {
        date: '2024-01-01',
        price: 180000,
        expenses: [{ concept: 'Transfer tax', amount: 18000 }],
    },
    valuation_info: {
        estimated_market_value: 200000,
        valuations: [
            { date: '2026-01-01', amount: 200000, market_value: true },
        ],
    },
    flows: [
        flow('RENT', 1000),
        flow('COST', 90, { tax_deductible: true }),
        flow(
            'LOAN',
            600,
            {
                type: 'MORTGAGE',
                loan_amount: 140000,
                interest_rate: 0.03,
                interest_type: 'FIXED',
                principal_outstanding: 130000,
                monthly_interests: 350,
            },
            '2054-01-01',
        ),
    ],
    rental_data: {
        marginal_tax_rate: 0.3,
        vacancy_rate: 0.05,
        amortizations: [
            {
                concept: 'Building',
                base_amount: 140000,
                percentage: 3,
                amount: 4200,
            },
        ],
    },
}

async function openRealEstate(page: Page) {
    await page
        .getByRole('navigation')
        .getByRole('button', { name: 'My Assets', exact: true })
        .click()
    const title = { name: 'Real Estate', exact: true }
    await page.getByRole('heading', title).click()
    await expect(
        page.getByRole('heading', { ...title, level: 1 }),
    ).toBeVisible()
}

const cashflowOf = (page: Page) =>
    page.getByText('Monthly Cashflow', { exact: true }).first().locator('..')

test.describe('Real estate', () => {
    test('shows the profitability with and without vacancy, also while editing', async ({
        authenticatedPage: page,
        backend,
    }) => {
        const created = await page.request.post(
            `${backend.backendUrl}/api/v1/real-estate`,
            {
                headers: await sessionHeaders(page),
                multipart: { data: JSON.stringify(PROPERTY) },
            },
        )
        expect(created.ok()).toBe(true)

        await openRealEstate(page)
        await expect(cashflowOf(page)).toContainText('+€310.00')

        await page.getByLabel('Count vacancy').click()
        await expect(cashflowOf(page)).toContainText('+€260.00')

        // the choice follows the user to the property and its panel
        await page.getByRole('heading', { name: NAME }).click()
        await expect(page).toHaveURL(/\/real-estate\/.+/)
        await expect(cashflowOf(page)).toContainText('+€260.00')
        await expect(page.getByText('5.38%', { exact: true })).toBeVisible()

        await page.getByRole('switch').last().click()
        await expect(cashflowOf(page)).toContainText('+€310.00')
        await expect(page.getByText('6.41%', { exact: true })).toBeVisible()

        // the figures follow what is typed, before saving it
        await page.locator('button:has(svg.lucide-square-pen)').click()
        const form = page.locator('.fixed.inset-0').last()
        const summary = form
            .getByRole('heading', { name: 'Summary' })
            .locator('..')
        await expect(summary).toContainText('€310.00')
        await form.getByRole('button', { name: 'Purchase' }).click()
        const price = form
            .locator('label')
            .filter({ hasText: /^Purchase price/i })
            .locator('..')
            .getByRole('textbox')
        await price.fill('190000')
        await expect(summary).toContainText('€208,000.00')
        await expect(summary).toContainText('5.47%')

        // and are not made up when they cannot be calculated
        await page.route(CALCULATION, (route) => route.fulfill({ status: 500 }))
        await price.fill('200000')
        await expect(summary).toContainText('Total purchase cost:N/A')
        await page.unroute(CALCULATION)
        await price.fill('190000')
        await expect(summary).toContainText('€208,000.00')

        // 30% of 210, until half of it is left out as in a main home in Spain
        const tax = (scope: Page | Locator) =>
            scope.getByRole('button', { name: /^Tax per month/ })
        const kind = form.getByLabel('Kind of rental')
        await expect(kind).toHaveValue('custom')
        await expect(tax(form)).toContainText('€63.00')
        await kind.selectOption({ label: 'Main home of the tenant' })
        await expect(tax(form)).toContainText('€31.50')

        await form.getByRole('button', { name: 'Save', exact: true }).click()
        await expect(form).toBeHidden()
        await expect(page.getByText('5.47%', { exact: true })).toBeVisible()
        await expect(tax(page)).toContainText('€31.50')
        await expect(
            page.getByText('Main home of the tenant', { exact: true }),
        ).toBeVisible()

        await page.locator('button:has(svg.lucide-trash-2)').first().click()
        await page.getByRole('button', { name: 'Confirm', exact: true }).click()
        await expect(page.getByRole('heading', { name: NAME })).toHaveCount(0)
    })
})
