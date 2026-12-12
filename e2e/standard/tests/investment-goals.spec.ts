import { expect, type Page } from '@playwright/test'
import { test as authenticatedTest } from '../fixtures/auth'

const ETF_NAME = 'Goals e2e ETF'

const POSITIONS = {
    positions: {
        'goals-e2e': [
            {
                id: 'goals-e2e',
                entity: {
                    id: 'goals-e2e',
                    name: 'Goals e2e broker',
                    origin: 'MANUAL',
                },
                date: new Date().toISOString().split('T')[0],
                source: 'MANUAL',
                products: {
                    STOCK_ETF: {
                        entries: [
                            {
                                id: 'goals-e2e-etf',
                                name: ETF_NAME,
                                ticker: 'GOAL',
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
}

const EMPTY_TIMELINE = {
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
    points: [],
}

const test = authenticatedTest.extend({
    page: async ({ context }, use) => {
        const page = await context.newPage()
        await page.route('**/api/v1/positions*', async (route) => {
            if (route.request().method() !== 'GET') {
                await route.continue()
                return
            }
            await route.fulfill({
                status: 200,
                contentType: 'application/json',
                body: JSON.stringify(POSITIONS),
            })
        })
        await page.route('**/gains-timeline**', (route) =>
            route.fulfill({
                status: 200,
                contentType: 'application/json',
                body: JSON.stringify(EMPTY_TIMELINE),
            }),
        )
        await use(page)
    },
})

async function openMyAssets(page: Page) {
    await page.getByRole('button', { name: 'My Assets' }).click()
    await page
        .getByRole('heading', { name: 'My Assets' })
        .first()
        .waitFor({ timeout: 10_000 })
}

async function openStocks(page: Page) {
    await openMyAssets(page)
    await page.getByRole('heading', { name: 'Stocks & ETFs' }).click()
    await expect(page.getByTestId('category-goal-button')).toBeVisible({
        timeout: 15_000,
    })
}

async function expandAsset(page: Page) {
    await page.getByRole('heading', { name: ETF_NAME }).click()
    // Clicking while the card still grows scrolls its clipped details, which
    // jump back once it opens and drag the goal popover off screen
    await expect
        .poll(() =>
            page.getByTestId('asset-goal-link').evaluate((link) => {
                const details = link.closest('.overflow-hidden')
                return (
                    details !== null &&
                    details.clientHeight >= details.scrollHeight
                )
            }),
        )
        .toBe(true)
}

async function saveGoal(page: Page, amount: string) {
    const editor = page.getByTestId('goal-editor')
    await expect(editor).toBeVisible()
    await editor.getByTestId('goal-amount-input').fill(amount)
    await editor.getByTestId('goal-save').click()
}

test.describe('Investment goals', () => {
    test('sets, tracks and removes goals for a category and one asset', async ({
        authenticatedPage: page,
    }) => {
        await openStocks(page)
        const categoryButton = page.getByTestId('category-goal-button')
        await expect(categoryButton).toHaveAttribute('data-active', 'false')
        await expect(page.getByTestId('asset-goal-bar')).toHaveCount(0)

        await categoryButton.click()
        await saveGoal(page, '2200')
        await expect(page.getByTestId('goal-editor')).toHaveCount(0)
        await expect(categoryButton).toContainText('50%')
        await expect(categoryButton).toHaveAttribute('data-active', 'true')

        await expandAsset(page)
        await page.getByTestId('asset-goal-link').click()
        await saveGoal(page, '1000')
        await expect(page.getByTestId('asset-goal-summary')).toContainText(
            'Goal reached',
        )
        await expect(page.getByTestId('asset-goal-link')).toHaveText(
            'Edit goal',
        )
        await expect(page.getByTestId('asset-goal-bar')).toHaveCount(0)
        await page.getByRole('heading', { name: ETF_NAME }).click()
        await expect(page.getByTestId('asset-goal-bar')).toHaveAttribute(
            'aria-valuenow',
            '100',
        )

        await openMyAssets(page)
        await expect(page.getByTestId('category-goal-percent')).toHaveText(
            '50%',
        )
        await expect(page.getByTestId('category-goal-bar')).toHaveAttribute(
            'aria-valuenow',
            '50',
        )

        await page.getByRole('heading', { name: 'Stocks & ETFs' }).click()
        await expect(categoryButton).toContainText('50%', { timeout: 15_000 })
        await categoryButton.click()
        await expect(page.getByTestId('goal-editor-summary')).toContainText(
            '2,200',
        )
        const assetRow = page.getByTestId('goal-asset-row')
        await expect(assetRow).toContainText(ETF_NAME)
        const removeAsset = assetRow.getByRole('button')
        await expect(removeAsset).toHaveAccessibleName(`Delete: ${ETF_NAME}`)
        await removeAsset.click()
        await expect(removeAsset).toHaveText('Delete?')
        await expect(assetRow).toHaveCount(1)
        await removeAsset.click()
        await expect(assetRow).toHaveCount(0)
        await expect(page.getByTestId('asset-goal-bar')).toHaveCount(0)

        const deleteGoal = page.getByTestId('goal-delete')
        await deleteGoal.click()
        await expect(deleteGoal).toHaveText('Delete?')
        await deleteGoal.click()
        await expect(page.getByTestId('goal-editor')).toHaveCount(0)
        await expect(categoryButton).not.toContainText('%')
        await expect(categoryButton).toHaveAttribute('data-active', 'false')
    })

    test('explains invalid and rejected goals without losing the form', async ({
        authenticatedPage: page,
    }) => {
        await openStocks(page)
        const categoryButton = page.getByTestId('category-goal-button')
        await categoryButton.click()
        const editor = page.getByTestId('goal-editor')

        await editor.getByTestId('goal-save').click()
        await expect(editor.getByTestId('goal-error')).toHaveText(
            'Enter an amount greater than zero.',
        )

        await editor.getByTestId('goal-metric-CONTRIBUTED').click()
        await editor.getByTestId('goal-metric-VALUE').click()
        await expect(editor.getByTestId('goal-error')).toHaveCount(0)

        await page.route('**/api/v1/goals', async (route) => {
            if (route.request().method() !== 'POST') {
                await route.continue()
                return
            }
            await route.fulfill({
                status: 409,
                contentType: 'application/json',
                body: JSON.stringify({ code: 'GOAL_ALREADY_EXISTS' }),
            })
        })
        await saveGoal(page, '5000')
        await expect(editor.getByTestId('goal-error')).toHaveText(
            'There is already a goal here.',
        )
        await expect(editor.getByTestId('goal-amount-input')).toHaveValue(
            '5000',
        )
        await expect(categoryButton).not.toContainText('%')

        await page.unroute('**/api/v1/goals')
        await editor.getByTestId('goal-save').click()
        await expect(editor).toHaveCount(0)
        await expect(categoryButton).toContainText('22%')

        await categoryButton.click()
        await page.getByTestId('goal-delete').click()
        await page.getByTestId('goal-delete').click()
        await expect(categoryButton).not.toContainText('%')
    })
})
