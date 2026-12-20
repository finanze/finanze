import { expect, type Locator, type Page } from '@playwright/test'
import { test } from '../../fixtures/auth'
import { ensureEditMode } from '../../helpers/edit-mode'

function formDialog(page: Page) {
    return page.locator('.fixed.inset-0').last()
}

async function navigateToStocks(page: Page) {
    const sidebarBtn = page.getByRole('button', {
        name: 'Stocks & ETFs',
        exact: true,
    })
    if (!(await sidebarBtn.isVisible({ timeout: 1_000 }).catch(() => false))) {
        await page.getByRole('button', { name: 'My Assets' }).click()
        await page.waitForTimeout(300)
    }
    if (await sidebarBtn.isVisible({ timeout: 1_000 }).catch(() => false)) {
        await sidebarBtn.click()
    } else {
        await page.getByText('Stocks & ETFs', { exact: true }).first().click()
    }
    await expect(
        page.getByRole('heading', { name: 'Stocks & ETFs', level: 1 }),
    ).toBeVisible({ timeout: 10_000 })
    await page.waitForTimeout(300)
}

/** Picks a day in the date picker whose trigger is `trigger`. */
async function pickDay(
    page: Page,
    trigger: Locator,
    day: number,
    monthsBack = 0,
) {
    await trigger.click()
    for (let i = 0; i < monthsBack; i++) {
        await page.getByRole('button', { name: /previous month/i }).click()
        await page.waitForTimeout(200)
    }
    await page
        .locator('[role="gridcell"]:not([data-outside])')
        .filter({ hasText: new RegExp(`^${day}$`) })
        .first()
        .getByRole('button')
        .click()
    await page.waitForTimeout(200)
}

interface StockInput {
    entityName: string
    name: string
    isin: string
    shares: string
    averagePrice: string
    marketValue: string
}

async function openAddStock(page: Page, stock: StockInput) {
    await page.getByRole('button', { name: 'Add', exact: true }).click()
    await expect(page.getByText('Add stock')).toBeVisible({ timeout: 5_000 })
    const dialog = formDialog(page)
    if (!(await dialog.locator('#new_entity_name').isVisible())) {
        await dialog.getByRole('button', { name: 'Create entity' }).click()
    }
    await dialog.locator('#new_entity_name').fill(stock.entityName)
    await dialog.locator('#name').fill(stock.name)
    await page.keyboard.press('Escape')
    await dialog.locator('#isin').fill(stock.isin)
    await page.keyboard.press('Escape')
    await dialog.locator('#shares').fill(stock.shares)
    await dialog
        .getByText('Average buy price', { exact: true })
        .locator('..')
        .locator('input')
        .fill(stock.averagePrice)
    await dialog.locator('#market_value').fill(stock.marketValue)
    return dialog
}

async function saveForm(dialog: Locator) {
    await dialog.getByRole('button', { name: 'Save', exact: true }).click()
}

function stockCard(page: Page, name: string) {
    return page.locator('.border-l-4').filter({ hasText: name })
}

async function expand(page: Page, name: string) {
    const card = stockCard(page, name)
    const header = card.locator('[role="button"][aria-expanded]').first()
    if ((await header.getAttribute('aria-expanded')) !== 'true') {
        await header.click()
    }
    await expect(card.getByTestId('holding-row-actions')).toBeVisible({
        timeout: 5_000,
    })
    return card
}

const unique = () => `${Date.now()}`

function stock(overrides: Partial<StockInput> = {}): StockInput {
    const id = unique()
    return {
        entityName: `E2E Holding Broker ${id}`,
        name: `E2E Holding ${id}`,
        isin: `XX${id.slice(-10)}`,
        shares: '100',
        averagePrice: '50',
        marketValue: '5000',
        ...overrides,
    }
}

const PRICE_ROUTE = '**/assets/instruments/price?**'

test.describe('Manual stocks - transactions from their changes', () => {
    test.beforeEach(async ({ authenticatedPage: page }) => {
        // no provider is asked for the close of a day: none is known
        await page.route(PRICE_ROUTE, route =>
            route.fulfill({ json: { suggestion: null } }),
        )
        await ensureEditMode(page, 'QUICK')
        await navigateToStocks(page)
    })

    test('adding one with a purchase date records the purchase', async ({
        authenticatedPage: page,
    }) => {
        const input = stock()
        const dialog = await openAddStock(page, input)
        await expect(dialog.getByTestId('holding-purchase-hint')).toHaveText(
            'Without a date no purchase is recorded and its return counts from today.',
        )
        await dialog.getByTestId('holding-purchase-today').click()
        await expect(dialog.getByTestId('holding-purchase-hint')).toHaveText(
            'Records one purchase of everything at the average price.',
        )
        await saveForm(dialog)

        await expect(
            page.getByText(
                'Manual positions saved successfully · 1 transaction recorded',
            ),
        ).toBeVisible({ timeout: 10_000 })
        const card = await expand(page, input.name)
        await expect(card.getByTestId('holding-transactions')).toHaveAccessibleName(
            '1 transaction',
            { timeout: 10_000 },
        )
        await card.getByTestId('holding-transactions').click()
        const filter = page.getByTestId('transactions-holding-filter')
        await expect(filter).toBeVisible({ timeout: 10_000 })
        await expect(filter).toContainText(`Transactions of ${input.name}`)
        await expect(
            page.getByTestId('expand-tx').filter({ visible: true }),
        ).toHaveCount(1)
    })

    test('adding one with two purchases takes its totals from them', async ({
        authenticatedPage: page,
    }) => {
        const input = stock({ marketValue: '5500' })
        const dialog = await openAddStock(page, input)
        await dialog.getByTestId('holding-add-purchase').click()
        await expect(dialog.getByTestId('holding-purchase-lot-0-shares')).toHaveValue(
            '100',
        )
        await dialog.getByTestId('holding-purchase-lot-0-shares').fill('60')
        const second = dialog.getByTestId('holding-purchase-lot-1')
        await pickDay(page, second.locator('#holding-purchase-lot-1-date'), 1, 1)
        await dialog.getByTestId('holding-purchase-lot-1-shares').fill('40')
        await dialog.getByTestId('holding-purchase-lot-1-price').fill('45')

        await expect(dialog.getByTestId('holding-purchase-totals')).toContainText(
            '100 shares · €4,800.00 invested · average €48.00',
        )
        await expect(dialog.locator('#shares')).toHaveValue('100')
        await saveForm(dialog)

        await expect(
            page.getByText(
                'Manual positions saved successfully · 2 transactions recorded',
            ),
        ).toBeVisible({ timeout: 10_000 })
        const card = await expand(page, input.name)
        await expect(card.getByTestId('holding-transactions')).toHaveAccessibleName(
            '2 transactions',
            { timeout: 10_000 },
        )
        // every share is explained, nothing is left to complete
        await expect(card.getByTestId('holding-history')).toHaveCount(0)
    })

    test('adding one partly explained by its purchases', async ({
        authenticatedPage: page,
    }) => {
        const input = stock({ shares: '120', marketValue: '6000' })
        const dialog = await openAddStock(page, input)
        await dialog.getByTestId('holding-add-purchase').click()
        await dialog.getByTestId('holding-purchase-lot-0-shares').fill('80')
        await dialog.getByTestId('holding-purchase-lot-0-price').fill('45')
        await dialog.getByTestId('holding-purchase-lot-1-remove').click()
        await dialog.getByTestId('holding-hold-more').click()
        await dialog.locator('#shares').fill('120')
        await dialog
            .getByText('Average buy price', { exact: true })
            .locator('..')
            .locator('input')
            .fill('50')

        await expect(
            dialog.getByTestId('holding-purchase-explained'),
        ).toContainText('80 of 120 shares explained by these purchases')
        await saveForm(dialog)

        await expect(
            page.getByText(
                'Manual positions saved successfully · 1 transaction recorded',
            ),
        ).toBeVisible({ timeout: 10_000 })
        await expect(stockCard(page, input.name)).toContainText('120')
    })

    test('buying more and selling follow the lots, and selling everything closes it', async ({
        authenticatedPage: page,
    }) => {
        const input = stock()
        await saveForm(await openAddStock(page, input))
        await expect(
            page.getByText(/Manual positions saved successfully/),
        ).toBeVisible({ timeout: 10_000 })

        let card = await expand(page, input.name)
        await card.getByTestId('holding-buy').click()
        let trade = page.getByTestId('trade-dialog')
        await expect(trade.getByTestId('trade-price')).toHaveValue('50')
        await trade.getByTestId('trade-shares').fill('20')
        await trade.getByTestId('trade-price').fill('55')
        await expect(trade.getByTestId('trade-amount')).toHaveValue('1100')
        await expect(trade.getByTestId('trade-summary')).toContainText(
            'You will hold 120 shares, €6,100.00 invested at an average of €50.83.',
        )
        await trade.getByTestId('trade-confirm').click()
        await expect(
            page.getByText('Purchase recorded · 1 transaction recorded'),
        ).toBeVisible({ timeout: 10_000 })
        await expect(stockCard(page, input.name)).toContainText('120')
        // the card stays open after the trade
        await expect(
            stockCard(page, input.name).getByTestId('holding-row-actions'),
        ).toBeVisible()

        card = await expand(page, input.name)
        await card.getByTestId('holding-sell').click()
        trade = page.getByTestId('trade-dialog')
        await trade.getByTestId('trade-shares').fill('60')
        await trade.getByTestId('trade-price').fill('60')
        // the 100 shares without history go first, at €50 each
        await expect(trade.getByTestId('trade-gain')).toHaveText('€600.00', {
            timeout: 10_000,
        })
        await expect(trade.getByTestId('trade-summary')).toContainText(
            'What you sell cost €3,000.00, the oldest first, and brings in €3,600.00.',
        )
        await expect(trade.getByTestId('trade-summary')).toContainText(
            '60 shares left, €3,100.00 invested.',
        )
        await trade.getByTestId('trade-confirm').click()
        await expect(
            page.getByText('Sale recorded · 1 transaction recorded'),
        ).toBeVisible({ timeout: 10_000 })

        card = await expand(page, input.name)
        await expect(card.getByTestId('holding-transactions')).toHaveAccessibleName(
            '2 transactions',
            { timeout: 10_000 },
        )
        await card.getByTestId('holding-sell').click()
        trade = page.getByTestId('trade-dialog')
        await trade.getByTestId('trade-sell-all').click()
        await expect(trade.getByTestId('trade-shares')).toHaveValue('60')
        await expect(trade.getByTestId('trade-summary')).toContainText(
            'This sells everything and closes the position.',
            { timeout: 10_000 },
        )
        await trade.getByTestId('trade-confirm').click()
        await expect(
            page.getByText('Sale recorded · 1 transaction recorded'),
        ).toBeVisible({ timeout: 10_000 })
        await expect(stockCard(page, input.name)).toHaveCount(0, {
            timeout: 10_000,
        })
    })

    test('deleting one added by mistake takes its transactions along', async ({
        authenticatedPage: page,
    }) => {
        const input = stock()
        const dialog = await openAddStock(page, input)
        await dialog.getByTestId('holding-purchase-today').click()
        await saveForm(dialog)
        await expect(
            page.getByText(
                'Manual positions saved successfully · 1 transaction recorded',
            ),
        ).toBeVisible({ timeout: 10_000 })

        const card = await expand(page, input.name)
        await card.getByRole('button', { name: 'Delete', exact: true }).click()
        const remove = page.getByTestId('delete-holding-dialog')
        await expect(remove.getByText('What happened?')).toBeVisible()
        await remove.getByTestId('delete-holding-mistake').click()
        await expect(remove.getByTestId('delete-holding-transactions')).toHaveAttribute(
            'aria-checked',
            'true',
        )
        await expect(remove.getByText('Also delete its transaction')).toBeVisible()
        await remove.getByTestId('delete-holding-confirm').click()

        await expect(
            page.getByText(
                'Manual positions saved successfully · 1 transaction deleted',
            ),
        ).toBeVisible({ timeout: 10_000 })
        await expect(stockCard(page, input.name)).toHaveCount(0)
    })

    test('a new share count can be a correction that records nothing', async ({
        authenticatedPage: page,
    }) => {
        const input = stock()
        await saveForm(await openAddStock(page, input))
        await expect(
            page.getByText(/Manual positions saved successfully/),
        ).toBeVisible({ timeout: 10_000 })

        const card = await expand(page, input.name)
        await card.getByRole('button', { name: 'Edit', exact: true }).click()
        const dialog = formDialog(page)
        await expect(dialog.getByText('Edit stock')).toBeVisible()
        await dialog.locator('#shares').fill('110')

        const change = dialog.getByTestId('holding-share-change')
        await expect(change).toContainText('+10 shares: purchase')
        await expect(dialog.getByTestId('holding-share-change-price')).toHaveValue(
            '50',
        )
        await expect(
            dialog.getByTestId('holding-share-change-result'),
        ).toHaveText('Invested becomes €5,500.00, average €50.00.', {
            timeout: 10_000,
        })
        await dialog.getByTestId('holding-share-change-correction').click()
        await expect(change).toContainText(
            'Only the count changes; no transaction is recorded.',
        )
        await saveForm(dialog)

        await expect(
            page.getByText('Manual positions saved successfully.', {
                exact: true,
            }),
        ).toBeVisible({ timeout: 10_000 })
        const saved = await expand(page, input.name)
        await expect(saved).toContainText('110')
        await expect(saved.getByTestId('holding-transactions')).toHaveAccessibleName(
            'No transactions',
        )
    })

    test('the transactions page keeps the holding in step', async ({
        authenticatedPage: page,
    }) => {
        const input = stock({ shares: '120', marketValue: '6000' })
        const dialog = await openAddStock(page, input)
        await dialog.getByTestId('holding-purchase-today').click()
        await saveForm(dialog)
        await expect(
            page.getByText(
                'Manual positions saved successfully · 1 transaction recorded',
            ),
        ).toBeVisible({ timeout: 10_000 })

        let card = await expand(page, input.name)
        await expect(card.getByTestId('holding-transactions')).toHaveAccessibleName(
            '1 transaction',
            { timeout: 10_000 },
        )
        await card.getByTestId('holding-transactions').click()
        await expect(
            page.getByTestId('transactions-holding-filter'),
        ).toBeVisible({ timeout: 10_000 })

        const expandRow = page.getByTestId('expand-tx').filter({ visible: true })
        await expect(expandRow).toHaveCount(1)
        await expandRow.click()
        await page.getByRole('button', { name: 'Edit', exact: true }).click()
        await expect(page.getByText('Edit transaction')).toBeVisible()
        await page.locator('#transaction-shares').fill('100')
        const follow = page.getByTestId('manual-tx-holding')
        await expect(follow).toContainText(
            `Also change ${input.name} by −20 shares`,
        )
        await expect(page.getByTestId('manual-tx-follow-holding')).toHaveAttribute(
            'aria-checked',
            'true',
        )
        await formDialog(page).getByRole('button', { name: 'Save' }).click()
        await expect(
            page.getByText('Manual transaction updated successfully'),
        ).toBeVisible({ timeout: 10_000 })
        await expect(
            page.getByText('Manual transaction updated successfully'),
        ).toBeHidden({ timeout: 10_000 })

        await expandRow.click()
        await page.getByRole('button', { name: 'Delete', exact: true }).click()
        const holding = page.getByTestId('delete-tx-holding')
        await expect(holding).toContainText(
            `Also take 100 shares off ${input.name}`,
        )
        // keep the position this time
        await page.getByTestId('delete-tx-follow-holding').click()
        await formDialog(page).getByRole('button', { name: 'Delete' }).click()
        await expect(
            page.getByText('Manual transaction deleted successfully'),
        ).toBeVisible({ timeout: 10_000 })

        await navigateToStocks(page)
        card = stockCard(page, input.name)
        await expect(card).toContainText('100')
        await expand(page, input.name)
        await expect(card.getByTestId('holding-transactions')).toHaveAccessibleName(
            'No transactions',
            { timeout: 10_000 },
        )
    })
    test('in draft mode purchases are recorded with the save, and trades wait for it', async ({
        authenticatedPage: page,
    }) => {
        await ensureEditMode(page, 'DRAFT')
        await navigateToStocks(page)
        const input = stock()
        const dialog = await openAddStock(page, input)
        await dialog.getByTestId('holding-purchase-today').click()
        await saveForm(dialog)

        const save = page.getByTestId('save-positions')
        await expect(save).toBeEnabled({ timeout: 5_000 })
        await save.click()
        await expect(
            page.getByText(
                'Manual positions saved successfully · 1 transaction recorded',
            ),
        ).toBeVisible({ timeout: 10_000 })
        let card = await expand(page, input.name)
        await expect(card.getByTestId('holding-buy')).toBeEnabled()

        // another holding left unsaved: trades need the saved one, so they wait
        await saveForm(await openAddStock(page, stock()))
        await expect(save).toBeEnabled({ timeout: 5_000 })
        card = await expand(page, input.name)
        await expect(card.getByTestId('holding-buy')).toBeDisabled()
        await expect(card.getByTestId('holding-sell')).toBeDisabled()
        await expect(card.getByTestId('holding-buy')).toHaveAttribute(
            'title',
            'Save or discard your changes first.',
        )
    })
})

test.describe('Manual stocks - the price of a trade day', () => {
    test.beforeEach(async ({ authenticatedPage: page }) => {
        await ensureEditMode(page, 'QUICK')
        await navigateToStocks(page)
    })

    test('suggests the close of the day picked, never over a typed price', async ({
        authenticatedPage: page,
    }) => {
        const asked: string[] = []
        // a close of 41.37 every day but the 2nd, when nothing is known
        await page.route(PRICE_ROUTE, async route => {
            const date = new URL(route.request().url()).searchParams.get(
                'date',
            )!
            asked.push(date)
            await route.fulfill({
                json: {
                    suggestion: date.endsWith('-02')
                        ? null
                        : {
                              date,
                              quote_date: date,
                              price: 41.37,
                              currency: 'EUR',
                              quote_price: 41.37,
                              quote_currency: 'EUR',
                              source: 'yfinance',
                          },
                },
            })
        })
        const input = stock()
        await saveForm(await openAddStock(page, input))
        await expect(
            page.getByText(/Manual positions saved successfully/),
        ).toBeVisible({ timeout: 10_000 })

        const card = await expand(page, input.name)
        await card.getByTestId('holding-buy').click()
        const trade = page.getByTestId('trade-dialog')
        const price = trade.getByTestId('trade-price')
        const hint = trade.getByTestId('trade-price-suggestion-hint')
        await expect(price).toHaveValue('50')

        // a past day takes its close while no price was typed
        await pickDay(page, trade.locator('#trade-date'), 10, 1)
        await expect(price).toHaveValue('41.37', { timeout: 10_000 })
        await expect(hint).toContainText('Close on')
        expect(asked.at(-1)).toMatch(/-10$/)

        // a typed price stays, far from the close it is pointed out
        await price.fill('60')
        await pickDay(page, trade.locator('#trade-date'), 12)
        await expect(hint).toContainText('Far from the close on', {
            timeout: 10_000,
        })
        await expect(price).toHaveValue('60')

        // and the close is one tap away
        await trade.getByTestId('trade-price-suggestion-use').click()
        await expect(price).toHaveValue('41.37')
        await trade.getByTestId('trade-shares').fill('10')
        await expect(trade.getByTestId('trade-amount')).toHaveValue('413.7')

        // a day without a known close leaves the field as it is
        await pickDay(page, trade.locator('#trade-date'), 2)
        await expect.poll(() => asked.at(-1)).toMatch(/-02$/)
        await expect(hint).toHaveCount(0)
        await expect(price).toHaveValue('41.37')
    })
})
