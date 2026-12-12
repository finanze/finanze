import { expect, type Page } from '@playwright/test'
import { test } from '../../fixtures/auth'
import { ensureEditMode } from '../../helpers/edit-mode'

const CREDENTIALS = {
    user: 'test@example.com',
    password: 'MockPassword123',
}

async function connectEntityIfNeeded(
    page: Page,
    entityName: string,
    credentials: Record<string, string>,
) {
    await page.getByRole('button', { name: 'Integrations' }).click()
    await page
        .getByRole('heading', { name: 'Integrations' })
        .waitFor({ timeout: 15_000 })

    const cancelBtn = page.getByRole('button', { name: 'Cancel' })
    if (await cancelBtn.isVisible({ timeout: 1_000 }).catch(() => false)) {
        await cancelBtn.click()
        await page.waitForTimeout(500)
    }

    const entityCard = page
        .locator('h3', { hasText: entityName })
        .first()
        .locator('../..')
    const fetchBtn = entityCard.getByRole('button', { name: 'Fetch' })
    const isConnected = await fetchBtn
        .isVisible({ timeout: 3_000 })
        .catch(() => false)

    if (!isConnected) {
        await page.getByText(entityName).first().click()
        await page
            .getByText('Enter credentials for')
            .waitFor({ timeout: 10_000 })
        for (const [field, value] of Object.entries(credentials)) {
            await page.locator(`#${field}`).fill(value)
        }
        await page.getByRole('button', { name: 'Submit' }).click()
        await expect(
            page.getByText(`Successfully logged in to ${entityName}`),
        ).toBeVisible({ timeout: 15_000 })
    }
}

async function navigateToCommodities(page: Page) {
    // Sidebar hides Commodities when there's no data, so navigate via
    // My Assets dashboard → click the Commodities card
    const myAssets = page.getByRole('button', { name: 'My Assets' })
    await myAssets.click()
    await page
        .getByRole('heading', { name: 'My Assets' })
        .first()
        .waitFor({ timeout: 10_000 })
    // Click the Commodities card heading on the dashboard
    await page.getByRole('heading', { name: 'Commodities' }).click()
    await page.waitForTimeout(500)
}

async function navigateToCommoditiesOnNarrowScreen(page: Page) {
    await page.getByRole('button', { name: 'Investments' }).click()
    await page
        .getByRole('heading', { name: 'My Assets' })
        .first()
        .waitFor({ timeout: 10_000 })
    await page.getByRole('heading', { name: 'Commodities' }).click()
    await page.waitForTimeout(500)
}

async function saveToServer(page: Page) {
    const saveBtn = page.getByTestId('save-commodities')
    await expect(saveBtn).toBeVisible({ timeout: 5_000 })
    await expect(saveBtn).toBeEnabled({ timeout: 3_000 })
    await saveBtn.click()
    await expect(page.getByText('Commodities saved successfully')).toBeVisible({
        timeout: 10_000,
    })
}

async function dismissToasts(page: Page) {
    // Wait for the toast to disappear naturally or dismiss it
    await expect(
        page.getByText('Commodities saved successfully'),
    ).not.toBeVisible({ timeout: 10_000 })
}

async function createCommodity(page: Page, name: string) {
    await page.getByRole('button', { name: 'Add', exact: true }).click()
    await expect(page.getByText('Add new entry')).toBeVisible({
        timeout: 5_000,
    })

    await page.locator('#name').fill(name)
    // type defaults to GOLD and unit defaults to TROY_OUNCE (chip selectors)
    await page.locator('#amount').fill('1')
    await page.locator('#initial_investment').fill('2000')
    await page.locator('#currency').selectOption('EUR')

    const dialog = page.locator('.fixed.inset-0').last()
    await dialog.getByRole('button', { name: 'Add', exact: true }).click()
    await page.waitForTimeout(500)

    await saveToServer(page)

    await expect(page.getByText(name)).toBeVisible({
        timeout: 10_000,
    })

    // Dismiss success toast so it doesn't interfere with subsequent interactions
    await dismissToasts(page)
}

const MONTHS = [
    'January',
    'February',
    'March',
    'April',
    'May',
    'June',
    'July',
    'August',
    'September',
    'October',
    'November',
    'December',
]

function ordinal(day: number): string {
    if (day % 100 >= 11 && day % 100 <= 13) return `${day}th`
    return `${day}${['th', 'st', 'nd', 'rd'][day % 10] ?? 'th'}`
}

/** Picks a day in the open calendar: through the year list, then month by
 * month back to it. */
async function pickDate(page: Page, isoDate: string) {
    const [year, month, day] = isoDate.split('-').map(Number)
    const calendar = page.getByRole('dialog').last()
    await calendar
        .getByText(/^[A-Z][a-z]+ \d{4}$/)
        .first()
        .click()
    await calendar.getByRole('button', { name: String(year), exact: true }).click()
    const target = `${MONTHS[month - 1]} ${year}`
    for (let step = 0; step < 12; step++) {
        const caption = await calendar
            .getByText(/^[A-Z][a-z]+ \d{4}$/)
            .first()
            .textContent()
        if (caption === target) break
        await calendar.getByRole('button', { name: /previous month/i }).click()
    }
    await calendar
        .getByRole('button', {
            name: new RegExp(`${MONTHS[month - 1]} ${ordinal(day)}, ${year}`),
        })
        .click()
}

async function openCard(page: Page, name: string) {
    const card = page.getByRole('button', { name: new RegExp(name) })
    await expect(card).toBeVisible({ timeout: 5_000 })
    if ((await card.getAttribute('aria-expanded')) !== 'true') {
        await card.click()
    }
    await expect(card).toHaveAttribute('aria-expanded', 'true')
    return card.locator('..')
}

test.describe('Manual Commodities', () => {
    test.beforeEach(async ({ authenticatedPage: page }) => {
        await ensureEditMode(page, 'DRAFT')
    })

    test('create a commodity', async ({ authenticatedPage: page }) => {
        await connectEntityIfNeeded(page, 'Urbanitae', CREDENTIALS)
        await navigateToCommodities(page)

        // Empty state should show initially
        await expect(
            page
                .getByText('No investments registered')
                .filter({ visible: true }),
        ).toBeVisible({ timeout: 10_000 })

        await createCommodity(page, 'E2E Gold Coin')
    })

    test('edit a commodity', async ({ authenticatedPage: page }) => {
        await connectEntityIfNeeded(page, 'Urbanitae', CREDENTIALS)
        await navigateToCommodities(page)

        // Create a commodity first to ensure self-contained test
        const hasCommodity = await page
            .getByText('E2E Edit Coin')
            .isVisible({ timeout: 3_000 })
            .catch(() => false)
        if (!hasCommodity) {
            await createCommodity(page, 'E2E Edit Coin')
        }

        // Expand the commodity card to reveal its actions
        const editCoinCard = page.getByRole('button', {
            name: /E2E Edit Coin/,
        })
        await expect(editCoinCard).toBeVisible({ timeout: 5_000 })
        await editCoinCard.click()
        await expect(editCoinCard).toHaveAttribute('aria-expanded', 'true')

        const editBtn = page.locator('button[aria-label="Edit"]')
        await expect(editBtn).toBeVisible({ timeout: 3_000 })
        await editBtn.click()

        // Edit dialog — change amount (dynamic ID: amount-{id})
        await expect(page.locator('[id^="amount-"]')).toBeVisible({
            timeout: 5_000,
        })
        await page.locator('[id^="amount-"]').fill('2')

        // Click Save in the edit dialog
        const dialog = page.locator('.fixed.inset-0').last()
        await dialog.getByRole('button', { name: 'Save' }).click()
        await page.waitForTimeout(300)

        // Save to server
        await saveToServer(page)
    })

    test('delete a commodity', async ({ authenticatedPage: page }) => {
        await connectEntityIfNeeded(page, 'Urbanitae', CREDENTIALS)
        await navigateToCommodities(page)

        // Create a commodity first to ensure self-contained test
        const hasCommodity = await page
            .getByText('E2E Delete Coin')
            .isVisible({ timeout: 3_000 })
            .catch(() => false)
        if (!hasCommodity) {
            await createCommodity(page, 'E2E Delete Coin')
        }

        // Expand the commodity card to reveal its actions
        const deleteCoinCard = page.getByRole('button', {
            name: /E2E Delete Coin/,
        })
        await expect(deleteCoinCard).toBeVisible({ timeout: 5_000 })
        await deleteCoinCard.click()
        await expect(deleteCoinCard).toHaveAttribute('aria-expanded', 'true')

        const deleteButton = page.locator('button[aria-label="Delete"]')
        await expect(deleteButton).toBeVisible({ timeout: 3_000 })
        await deleteButton.click()
        await page.waitForTimeout(500)

        // Confirmation dialog at z-[19000]
        await expect(page.getByText('Delete commodity')).toBeVisible({
            timeout: 3_000,
        })

        // Confirm: click the Delete button inside the confirmation dialog
        const confirmDialog = page.locator('.fixed.inset-0').last()
        await confirmDialog.getByRole('button', { name: 'Delete' }).click()
        await page.waitForTimeout(300)

        // Save to server
        await saveToServer(page)

        // Verify the deleted commodity is gone
        await expect(page.getByText('E2E Delete Coin')).not.toBeVisible({
            timeout: 10_000,
        })
    })

    test('loads the evolution timeline only after expanding it on narrow screens', async ({
        authenticatedPage: page,
    }) => {
        const gainsRequests: URL[] = []
        let captureGainsRequests = false
        await page.route('**/gains-timeline**', async (route) => {
            if (captureGainsRequests) {
                gainsRequests.push(new URL(route.request().url()))
            }
            await route.fulfill({
                status: 200,
                contentType: 'application/json',
                body: JSON.stringify({
                    currency: 'EUR',
                    points: [
                        {
                            date: '2025-01-01',
                            value: 2000,
                            cost_basis: 2000,
                            net_contributions: 2000,
                            gain: 0,
                            period_return: 0,
                            index: 100,
                            breakdown: {},
                        },
                        {
                            date: '2025-02-01',
                            value: 2100,
                            cost_basis: 2000,
                            net_contributions: 2000,
                            gain: 100,
                            period_return: 0.05,
                            index: 105,
                            breakdown: {},
                        },
                    ],
                }),
            })
        })

        await connectEntityIfNeeded(page, 'Urbanitae', CREDENTIALS)
        await navigateToCommodities(page)

        const hasCommodity = await page
            .getByText('E2E Gains Coin')
            .isVisible({ timeout: 3_000 })
            .catch(() => false)
        if (!hasCommodity) {
            await createCommodity(page, 'E2E Gains Coin')
        }

        await page.getByRole('button', { name: 'My Assets' }).click()
        await page
            .getByRole('heading', { name: 'My Assets' })
            .first()
            .waitFor({ timeout: 10_000 })

        captureGainsRequests = true
        await page.setViewportSize({ width: 390, height: 844 })
        await navigateToCommoditiesOnNarrowScreen(page)

        const timeline = page.getByTestId('evolution-timeline')
        const toggle = timeline.getByTestId('evolution-timeline-toggle')
        await expect(toggle).toBeVisible({ timeout: 10_000 })
        await expect(
            timeline.getByTestId('evolution-timeline-period-1Y'),
        ).toHaveCount(0)
        await page.waitForTimeout(200)
        expect(gainsRequests).toHaveLength(0)

        await toggle.click()
        // commodities open on their whole history, back to the first purchase
        await expect(
            timeline.getByTestId('evolution-timeline-period-ALL'),
        ).toHaveAttribute('aria-pressed', 'true')
        await expect.poll(() => gainsRequests.length).toBe(1)
        expect(gainsRequests[0].searchParams.getAll('product_type')).toEqual([
            'COMMODITY',
        ])
        expect(gainsRequests[0].searchParams.get('from_date')).toBeNull()
        await expect(
            timeline.getByTestId('evolution-timeline-chart'),
        ).toBeVisible({
            timeout: 10_000,
        })
        const chartBounds = await timeline
            .getByTestId('evolution-timeline-chart')
            .boundingBox()
        expect(chartBounds?.width).toBeGreaterThan(350)
    })
    test('adds a piece with its purchase date and the spot value of that day', async ({
        authenticatedPage: page,
    }) => {
        await connectEntityIfNeeded(page, 'Urbanitae', CREDENTIALS)
        await navigateToCommodities(page)

        await page.getByRole('button', { name: 'Add', exact: true }).click()
        await expect(page.getByText('Add new entry')).toBeVisible()
        await page.locator('#name').fill('E2E Dated Coin')
        await page.locator('#amount').fill('1')
        await page.getByRole('button', { name: 'Troy Ounces' }).click()
        await page.locator('#currency').selectOption('EUR')

        // optional, and says what it is for
        const addDate = page.getByTestId('commodity-add-purchase-date')
        await expect(addDate).toHaveText(
            /Add purchase date\s+to count gains from that day/,
        )
        await addDate.click()
        await pickDate(page, '2024-03-04')

        // the investment is filled with the spot value of that day
        const hint = page.getByTestId('commodity-spot-hint')
        await expect(hint).toHaveText(
            'Spot value on Mar 4, 2024. Change it to what you paid.',
            { timeout: 15_000 },
        )
        const investment = page.locator('#initial_investment')
        await expect(investment).toHaveValue(/1[.,]?960[.,]45/)

        // paying more is a plain fact, with the spot value to take back
        await investment.fill('2079')
        await expect(hint).toContainText('6% over spot on Mar 4, 2024')
        await hint.getByTestId('commodity-spot-use').click()
        await expect(investment).toHaveValue(/1[.,]?960[.,]45/)
        await expect(hint).toHaveText('Paid at spot on Mar 4, 2024')
        await investment.fill('2079')

        const dialog = page.locator('.fixed.inset-0').last()
        await dialog.getByRole('button', { name: 'Add', exact: true }).click()
        await saveToServer(page)
        await dismissToasts(page)

        const details = await openCard(page, 'E2E Dated Coin')
        await expect(details.getByTestId('commodity-purchase-date')).toHaveText(
            /Purchase date\s*Mar 4, 2024/,
        )
    })

    test('adds the purchase date later and the chart starts on it', async ({
        authenticatedPage: page,
    }) => {
        await connectEntityIfNeeded(page, 'Urbanitae', CREDENTIALS)
        await navigateToCommodities(page)

        const hasCommodity = await page
            .getByText('E2E Old Coin')
            .isVisible({ timeout: 3_000 })
            .catch(() => false)
        if (!hasCommodity) {
            await createCommodity(page, 'E2E Old Coin')
        }

        const details = await openCard(page, 'E2E Old Coin')
        await expect(
            details.getByText('Gains will count from the day you bought it.'),
        ).toBeVisible()
        await details.getByTestId('commodity-add-purchase-date-later').click()

        // the edit form opens with the calendar already open
        await expect(page.getByRole('dialog').last()).toBeVisible()
        await pickDate(page, '2023-06-01')

        // an investment was already typed: only how it compares is said
        await expect(page.getByTestId('commodity-spot-hint')).toContainText(
            'over spot on Jun 1, 2023',
            { timeout: 15_000 },
        )
        await expect(page.locator('[id^="initial-investment-"]')).toHaveValue(
            /2[.,]?000/,
        )

        const dialog = page.locator('.fixed.inset-0').last()
        await dialog.getByRole('button', { name: 'Save' }).click()

        // saved today, the piece had no history until its purchase date
        const timelineResponse = page.waitForResponse(
            async (response) =>
                response.url().includes('/gains-timeline?') &&
                !response.url().includes('from_date') &&
                ((await response.json()).points?.length ?? 0) > 0,
            { timeout: 30_000 },
        )
        await saveToServer(page)
        const timeline = await (await timelineResponse).json()
        expect(timeline.points[0].date).toBe('2023-06-01')
        expect(timeline.warnings ?? []).not.toContain(
            'METAL_HISTORY_UNAVAILABLE',
        )

        await expect(
            page.getByTestId('evolution-timeline-period-ALL'),
        ).toHaveAttribute('aria-pressed', 'true')
        await expect(page.getByTestId('evolution-timeline-chart')).toBeVisible({
            timeout: 15_000,
        })

        const saved = await openCard(page, 'E2E Old Coin')
        await expect(saved.getByTestId('commodity-purchase-date')).toHaveText(
            /Purchase date\s*Jun 1, 2023/,
        )
    })
})
