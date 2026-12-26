import {
    expect,
    type Locator,
    type Page,
    type Route,
} from '@playwright/test'
import { test } from '../../fixtures/auth'
import { ensureEditMode } from '../../helpers/edit-mode'

const SEARCH_ROUTE = /\/data\/manual\/holdings\/[^/]+\/dividends\?/
const SPLITS_ROUTE = /\/data\/manual\/holdings\/[^/]+\/splits\?/
const APPLY_SPLIT_ROUTE = /\/data\/manual\/holdings\/splits$/
const RECORD_ROUTE = /\/data\/manual\/holdings\/dividends$/
const PRICE_ROUTE = '**/assets/instruments/price?**'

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

/** Picks a day of an earlier month in the date picker of `trigger`. */
async function pickDay(
    page: Page,
    trigger: Locator,
    day: number,
    monthsBack: number,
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
}

async function addStock(page: Page, entityName: string, name: string) {
    await page.getByRole('button', { name: 'Add', exact: true }).click()
    await expect(page.getByText('Add stock')).toBeVisible({ timeout: 5_000 })
    const dialog = formDialog(page)
    if (!(await dialog.locator('#new_entity_name').isVisible())) {
        await dialog.getByRole('button', { name: 'Create entity' }).click()
    }
    await dialog.locator('#new_entity_name').fill(entityName)
    await dialog.locator('#name').fill(name)
    await page.keyboard.press('Escape')
    await dialog.locator('#isin').fill(`XX${name.slice(-10)}`)
    await page.keyboard.press('Escape')
    await dialog.locator('#shares').fill('100')
    await dialog
        .getByText('Average buy price', { exact: true })
        .locator('..')
        .locator('input')
        .fill('50')
    await dialog.locator('#market_value').fill('5000')
    await dialog.getByRole('button', { name: 'Save', exact: true }).click()
    const saved = page.getByText(/Manual positions saved successfully/)
    await expect(saved).toBeVisible({ timeout: 10_000 })
    await expect(saved).toBeHidden({ timeout: 10_000 })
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

const APRIL = {
    ex_date: '2025-04-10',
    date: '2025-04-24',
    pay_date_known: true,
    shares: 100,
    certainty: 'KNOWN',
    per_share: 0.25,
    per_share_currency: 'EUR',
    amount: 25,
    price: 0.25,
    currency: 'EUR',
    discarded: false,
    withholding: [],
}
const OCTOBER = {
    ...APRIL,
    ex_date: '2025-10-09',
    date: '2025-10-23',
    amount: 30,
    per_share: 0.3,
    price: 0.3,
}

const found = (overrides: object = {}) => ({
    status: 'DONE',
    suggestions: [APRIL, OCTOBER],
    already_recorded: 0,
    unknown_shares: 0,
    first_recorded: '2025-03-01',
    searched_since: '2025-03-01',
    retention_rate: null,
    retention_as_estimated: false,
    source: 'yfinance',
    symbol: 'E2E.MC',
    ...overrides,
})

const split = (overrides: object = {}) => ({
    date: '2025-06-10',
    new: 10,
    old: 1,
    shares: 100,
    shares_after: 1000,
    market_value: 5000,
    market_value_after: 5000,
    currency: 'EUR',
    discarded: false,
    ...overrides,
})

/** Answers each call with the next result, and the last one from then on: no
 * provider is asked for them. */
async function answer(page: Page, url: RegExp, results: object[]) {
    await page.route(url, (route: Route) =>
        route.fulfill({
            json: results.length > 1 ? results.shift() : results[0],
        }),
    )
}

const answerSearches = (page: Page, ...results: object[]) =>
    answer(page, SEARCH_ROUTE, results)

const answerSplits = (page: Page, ...found: object[][]) =>
    answer(
        page,
        SPLITS_ROUTE,
        found.map(suggestions => ({ suggestions })),
    )

test.describe('Manual stocks - finding their dividends', () => {
    let name: string
    let entityName: string

    test.beforeEach(async ({ authenticatedPage: page }) => {
        const id = `${Date.now()}`
        name = `E2E Dividends ${id}`
        entityName = `E2E Dividends Broker ${id}`
        await page.route(PRICE_ROUTE, route =>
            route.fulfill({ json: { suggestion: null } }),
        )
        await answerSplits(page, [])
        await ensureEditMode(page, 'QUICK')
        await navigateToStocks(page)
        await addStock(page, entityName, name)
    })

    test('records the confirmed ones as transactions, net of what was withheld', async ({
        authenticatedPage: page,
    }) => {
        await answerSearches(page, found())
        const card = await expand(page, name)
        await card.getByTestId('holding-dividends').click()

        const dialog = page.getByTestId('dividends-dialog')
        await expect(dialog.getByTestId('dividends-0')).toContainText(
            'Yahoo Finance · E2E.MC',
        )
        await expect(dialog.getByTestId('dividends-rate')).toHaveValue('')
        await dialog.getByTestId('dividends-rate').fill('19')
        await expect(dialog.getByTestId('dividends-0-totals')).toHaveText(
            '€55.00 gross · €10.45 withheld · €44.55 net',
        )
        await dialog.getByTestId('dividends-0-2025-04-10-details').click()
        await dialog.getByTestId('dividends-0-2025-04-10-amount').fill('20')
        await expect(
            dialog.getByTestId('dividends-0-2025-04-10-net'),
        ).toHaveText('€16.20 net')
        // one of them can have its own
        const ownRate = dialog.getByTestId('dividends-0-2025-04-10-rate')
        await ownRate.click()
        await ownRate.fill('10')
        await ownRate.press('Enter')
        await expect(ownRate).toHaveText('10%')
        await expect(
            dialog.getByTestId('dividends-0-2025-04-10-net'),
        ).toHaveText('€18.00 net')
        await dialog.getByTestId('dividends-confirm').click()

        await expect(
            page.getByText('Dividends recorded · 2 transactions recorded'),
        ).toBeVisible({ timeout: 10_000 })
        await expect(dialog).toHaveCount(0)
        await expect(
            card.getByTestId('holding-transactions'),
        ).toHaveAccessibleName('2 transactions', { timeout: 10_000 })
        await card.getByTestId('holding-transactions').click()
        await expect(
            page.getByTestId('transactions-holding-filter'),
        ).toBeVisible({ timeout: 10_000 })
        const rows = page.getByTestId('expand-tx').filter({ visible: true })
        await expect(rows).toHaveCount(2)
        // the decimals are set apart from the units
        await expect(page.locator('main')).toContainText(/€\s*18\s*00/)
        await expect(page.locator('main')).toContainText(/€\s*24\s*30/)
    })

    test('leaves out the unchecked or not received ones', async ({
        authenticatedPage: page,
    }) => {
        await answerSearches(page, found())
        const card = await expand(page, name)
        await card.getByTestId('holding-dividends').click()
        const dialog = page.getByTestId('dividends-dialog')
        const confirm = dialog.getByTestId('dividends-confirm')
        await expect(confirm).toHaveText('Record 2 dividends')

        await dialog.getByTestId('dividends-0-2025-10-09-include').click()
        await expect(confirm).toHaveText('Record 1 dividend')
        const discarded = page.waitForResponse(
            response =>
                response.url().endsWith('/dividends/discarded') &&
                response.request().method() === 'PUT',
        )
        await dialog.getByTestId('dividends-0-2025-04-10-details').click()
        await dialog.getByTestId('dividends-0-2025-04-10-not-received').click()
        expect((await discarded).status()).toBe(204)

        await expect(
            dialog.getByTestId('dividends-0-2025-04-10'),
        ).toHaveCount(0)
        await expect(dialog.getByTestId('dividends-0-discarded')).toContainText(
            '1 not received',
        )
        await expect(confirm).toBeDisabled()
    })

    test('can be tried again when the search or the save fails', async ({
        authenticatedPage: page,
    }) => {
        await answerSearches(
            page,
            found({ status: 'UNAVAILABLE', suggestions: [] }),
            found({ suggestions: [APRIL] }),
        )
        const card = await expand(page, name)
        await card.getByTestId('holding-dividends').click()
        const dialog = page.getByTestId('dividends-dialog')
        await expect(
            dialog.getByText('Its dividends could not be looked up.'),
        ).toBeVisible()
        await expect(dialog.getByTestId('dividends-confirm')).toBeDisabled()
        await dialog.getByTestId('dividends-retry').click()
        await expect(
            dialog.getByTestId('dividends-0-2025-04-10'),
        ).toBeVisible()

        await page.route(RECORD_ROUTE, route => route.abort(), { times: 1 })
        await dialog.getByTestId('dividends-confirm').click()
        await expect(dialog.getByTestId('dividends-0-error')).toHaveText(
            'The dividends could not be recorded.',
        )
        await dialog.getByTestId('dividends-confirm').click()
        await expect(
            page.getByText('Dividends recorded · 1 transaction recorded'),
        ).toBeVisible({ timeout: 10_000 })
        await expect(dialog).toHaveCount(0)
    })

    test('asks since when it was held to look for the earlier ones', async ({
        authenticatedPage: page,
    }) => {
        await answerSearches(
            page,
            found({ suggestions: [], unknown_shares: 2 }),
            found(),
        )
        const card = await expand(page, name)
        await card.getByTestId('holding-dividends').click()
        const dialog = page.getByTestId('dividends-dialog')
        await expect(dialog.getByTestId('dividends-0-unknown')).toContainText(
            'There are 2 earlier dividends. Say when you bought your shares to include them.',
        )
        await dialog.getByTestId('dividends-0-complete-history').click()

        const history = page.getByTestId('complete-history-dialog')
        await history.getByTestId('complete-history-lot-0-shares').fill('100')
        await history.getByTestId('complete-history-lot-0-price').fill('50')
        await history.getByTestId('complete-history-confirm').click()

        await expect(history).toHaveCount(0)
        await expect(
            dialog.getByTestId('dividends-0-2025-04-10'),
        ).toBeVisible({ timeout: 10_000 })
        await dialog.getByTestId('dividends-confirm').click()
        await expect(
            page.getByText('Dividends recorded · 2 transactions recorded'),
        ).toBeVisible({ timeout: 10_000 })
    })

    test('applies a split its shares do not show, and then its dividends', async ({
        authenticatedPage: page,
    }) => {
        const card = await expand(page, name)
        await card.getByTestId('holding-history').click()
        const history = page.getByTestId('complete-history-dialog')
        await pickDay(
            page,
            history.locator('#complete-history-lot-0-date'),
            10,
            3,
        )
        await history.getByTestId('complete-history-lot-0-shares').fill('100')
        await history.getByTestId('complete-history-lot-0-price').fill('50')
        await history.getByTestId('complete-history-confirm').click()
        await expect(history).toHaveCount(0)

        const lastMonth = new Date()
        lastMonth.setMonth(lastMonth.getMonth() - 1, 10)
        const date = [
            lastMonth.getFullYear(),
            `${lastMonth.getMonth() + 1}`.padStart(2, '0'),
            '10',
        ].join('-')
        await answerSplits(page, [split({ date })], [])
        await answerSearches(page, found({ suggestions: [APRIL] }))
        await card.getByTestId('holding-dividends').click()
        const dialog = page.getByTestId('dividends-dialog')
        const notice = dialog.getByTestId('dividends-0-split')
        await expect(notice).toContainText('Split 10:1')
        await expect(notice).toContainText('100 → 1,000 shares')
        await expect(dialog.getByTestId('dividends-confirm')).toBeDisabled()
        await dialog.getByTestId('dividends-0-split-apply').click()

        await expect(
            page.getByText('Split applied · 1 transaction recorded'),
        ).toBeVisible({ timeout: 10_000 })
        await expect(notice).toHaveCount(0)
        await expect(
            dialog.getByTestId('dividends-0-2025-04-10'),
        ).toBeVisible()
        // it stays applied
        await expect(dialog.getByTestId('dividends-close')).toHaveText('Close')
        await dialog.getByTestId('dividends-close').click()
        await expect(dialog).toHaveCount(0)
        await expect(card).toContainText('1,000', { timeout: 10_000 })
        await expect(
            card.getByTestId('holding-transactions'),
        ).toHaveAccessibleName('2 transactions', { timeout: 10_000 })
    })

    test('a split that cannot be applied is left, and can be dismissed', async ({
        authenticatedPage: page,
    }) => {
        await answerSplits(page, [split()], [split({ discarded: true })])
        await answerSearches(page, found({ suggestions: [APRIL] }))
        const card = await expand(page, name)
        await card.getByTestId('holding-dividends').click()
        const dialog = page.getByTestId('dividends-dialog')

        await page.route(APPLY_SPLIT_ROUTE, route => route.abort(), {
            times: 1,
        })
        await dialog.getByTestId('dividends-0-split-apply').click()
        await expect(dialog.getByTestId('dividends-0-error')).toHaveText(
            'The split could not be applied.',
        )

        const discarded = page.waitForResponse(
            response =>
                response.url().endsWith('/splits/discarded') &&
                response.request().method() === 'PUT',
        )
        await dialog.getByTestId('dividends-0-split-discard').click()
        expect((await discarded).status()).toBe(204)
        await expect(
            dialog.getByTestId('dividends-0-splits-discarded'),
        ).toContainText('1 split dismissed')
        await expect(
            dialog.getByTestId('dividends-0-2025-04-10'),
        ).toBeVisible()
        await expect(dialog.getByTestId('dividends-confirm')).toBeEnabled()
    })

    test('looks for those of every position at once', async ({
        authenticatedPage: page,
    }) => {
        const other = `E2E Growth ${Date.now()}`
        await addStock(page, `${entityName} 2`, other)
        await answerSearches(
            page,
            found({
                retention_rate: 19,
                suggestions: [
                    // not the ones other tests record, whatever comes first
                    { ...APRIL, ex_date: '2025-07-10', date: '2025-07-24' },
                    { ...APRIL, ex_date: '2025-08-14', date: '2025-08-28' },
                ],
            }),
            found({ suggestions: [] }),
        )
        await page.getByTestId('find-all-dividends').click()

        const dialog = page.getByTestId('dividends-dialog')
        await expect(dialog.getByTestId('dividends-searching')).toHaveCount(0, {
            timeout: 10_000,
        })
        await expect(dialog.getByTestId('dividends-rest')).toContainText(
            'Without dividends left to record:',
        )
        await expect(dialog.getByTestId('dividends-confirm')).toHaveText(
            'Record 2 dividends',
        )
        await dialog.getByTestId('dividends-confirm').click()
        await expect(
            page.getByText('Dividends recorded · 2 transactions recorded'),
        ).toBeVisible({ timeout: 10_000 })
    })
})
