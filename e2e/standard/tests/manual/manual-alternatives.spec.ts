import { expect, type Locator, type Page } from '@playwright/test'
import { test } from '../../fixtures/auth'
import { ensureEditMode } from '../../helpers/edit-mode'
import { selectEntity } from '../../helpers/entity-selector'

async function openAlternatives(page: Page) {
    const sidebarBtn = page.getByRole('button', {
        name: 'Alternatives',
        exact: true,
    })
    if (!(await sidebarBtn.isVisible({ timeout: 1_000 }).catch(() => false))) {
        await page.getByRole('button', { name: 'My Assets' }).click()
        await page.waitForTimeout(300)
    }
    // the sidebar only lists the types with something in them
    if (await sidebarBtn.isVisible({ timeout: 1_000 }).catch(() => false)) {
        await sidebarBtn.click()
    } else {
        await page.getByRole('heading', { name: 'Alternatives' }).click()
    }
    await expect(
        page.getByRole('heading', { name: 'Alternatives', level: 1 }),
    ).toBeVisible({ timeout: 10_000 })
}

const lastDialog = (page: Page) => page.locator('.fixed.inset-0').last()

async function pickStart(page: Page, monthsBack: number) {
    const dialog = lastDialog(page)
    await dialog
        .getByText('Investment date', { exact: true })
        .locator('..')
        .getByRole('button')
        .first()
        .click()
    for (let i = 0; i < monthsBack; i++) {
        await page.getByRole('button', { name: /previous month/i }).click()
        await page.waitForTimeout(200)
    }
    await page
        .locator('[role="gridcell"]:not([data-outside])')
        .filter({ hasText: /^1$/ })
        .first()
        .getByRole('button')
        .click()
    await page.waitForTimeout(200)
}

async function addAlternative(
    page: Page,
    {
        entityName,
        integration,
        name,
        amount,
        loanRate,
        category,
    }: {
        entityName?: string
        /** One that can be connected, instead of a new entity. */
        integration?: string
        name: string
        amount: string
        loanRate?: string
        category?: string
    },
) {
    await page.getByRole('button', { name: 'Add' }).click()
    await expect(page.getByText('Add alternative')).toBeVisible()
    const dialog = lastDialog(page)
    if (loanRate) {
        await dialog.getByRole('button', { name: 'Loan', exact: true }).click()
    }
    if (integration) {
        await selectEntity(page, integration, { inDialog: true })
    } else {
        if (!(await dialog.locator('#new_entity_name').isVisible())) {
            await dialog.getByRole('button', { name: 'Create entity' }).click()
        }
        await dialog.locator('#new_entity_name').fill(entityName ?? '')
    }
    await dialog.locator('#name').fill(name)

    // it asks for what is missing before adding anything
    await dialog.getByRole('button', { name: 'Save' }).click()
    await expect(dialog.locator('#name')).toBeVisible()

    await dialog.locator('#amount').fill(amount)
    if (loanRate) await dialog.locator('#interest_rate').fill(loanRate)
    if (category) {
        await expect(dialog.locator('#category_name')).toHaveCount(0)
        await dialog.getByRole('button', { name: 'Other', exact: true }).click()
        await dialog.locator('#category_name').fill(category)
    }
    await pickStart(page, 2)
    await dialog.getByRole('button', { name: 'Save' }).click()
    await expect(
        page.getByText('Manual positions saved successfully').first(),
    ).toBeVisible({ timeout: 10_000 })
}

const cardOf = (page: Page, name: string) =>
    page.getByTestId('alternative-card').filter({ hasText: name })

async function expandCard(page: Page, name: string) {
    const card = cardOf(page, name)
    const header = card.locator('[role="button"][aria-expanded]').first()
    if ((await header.getAttribute('aria-expanded')) !== 'true') {
        // the middle of the header may be over the button of the source
        await card.getByRole('heading', { name }).click()
    }
    return card
}

async function updateValue(page: Page, card: Locator, value: string) {
    await card.getByRole('button', { name: 'Update value' }).click()
    const valuation = page.getByRole('dialog', { name: 'Update value' })
    await valuation.getByLabel('Value of your stake').fill(value)
    await valuation.getByRole('button', { name: 'Save' }).click()
    await expect(valuation).toHaveCount(0)
}

async function sellPart(page: Page, card: Locator, amount: string) {
    await card.getByRole('button', { name: 'Record sale' }).click()
    const sale = page.getByRole('dialog', { name: 'Record sale' })
    await sale.getByRole('button', { name: 'Part of it' }).click()
    await sale.getByLabel(/Sale amount/).fill(amount)
    await sale.getByRole('button', { name: 'Record', exact: true }).click()
    await expect(sale).toHaveCount(0)
}

async function expectBadgesInLine(card: Locator, count: number) {
    const badges = card.getByTestId('alternative-badges').locator('> *')
    await expect(badges).toHaveCount(count)
    const boxes = await badges.evaluateAll(elements =>
        elements.map(element => {
            const { top, height } = element.getBoundingClientRect()
            return `${Math.round(top)} ${Math.round(height)}`
        }),
    )
    expect(new Set(boxes).size, boxes.join(' | ')).toBe(1)
}

async function showCompleted(page: Page) {
    const toggle = page.getByTestId('toggle-completed')
    if ((await toggle.getAttribute('aria-label')) === 'See completed') {
        await toggle.click()
    }
}

test.describe('Manual alternatives', () => {
    test('follows a stake from its purchase to its sale and undoes it', async ({
        authenticatedPage: page,
    }) => {
        await ensureEditMode(page, 'QUICK')
        await openAlternatives(page)

        const name = `E2E Startup ${Date.now()}`
        await addAlternative(page, {
            entityName: `E2E Venture ${Date.now()}`,
            name,
            amount: '1000',
        })
        const card = await expandCard(page, name)
        await expect(card).toContainText('at cost')
        await expect(card).toContainText('Not valued since the purchase')

        // a value that cannot be saved is told and nothing is lost
        await page.route('**/data/alternatives/valuations', route =>
            route.abort(),
        )
        await card.getByRole('button', { name: 'Update value' }).click()
        const valuation = page.getByRole('dialog', { name: 'Update value' })
        await valuation.getByLabel('Value of your stake').fill('1500')
        await expect(valuation.getByTestId('valuation-multiple')).toContainText(
            '1.5',
        )
        await valuation.getByRole('button', { name: 'Save' }).click()
        await expect(
            page.getByText('The value could not be updated'),
        ).toBeVisible()
        await expect(valuation.getByLabel('Value of your stake')).toHaveValue(
            '1500',
        )
        await page.unroute('**/data/alternatives/valuations')
        await valuation.getByRole('button', { name: 'Save' }).click()
        await expect(valuation).toHaveCount(0)
        await expect(card).toContainText(/€1,500\.?00/)
        await expect(card).toContainText('+€500.00')

        // sells a part of it; the decimals of a value go apart, without a point
        const keptValue = /€900\.?00/
        await card.getByRole('button', { name: 'Record sale' }).click()
        const sale = page.getByRole('dialog', { name: 'Record sale' })
        await sale.getByRole('button', { name: 'Part of it' }).click()
        await sale.getByRole('button', { name: 'Record', exact: true }).click()
        await expect(page.getByText('Enter a valid amount')).toBeVisible()
        await sale.getByLabel(/Sale amount/).fill('600')
        await expect(sale.getByLabel('Value of what you keep')).toHaveValue(
            '900',
        )
        await sale.getByRole('button', { name: 'Record', exact: true }).click()
        await expect(sale).toHaveCount(0)
        await expect(card).toContainText('Partly sold')
        await expect(card).toContainText(keptValue)
        await expect(card).toContainText('Payments received')

        // and then the rest
        await card.getByRole('button', { name: 'Record sale' }).click()
        await sale.getByLabel(/Sale amount/).fill('800')
        await sale.getByRole('button', { name: 'Record', exact: true }).click()
        await expect(sale).toHaveCount(0)
        await expect(card).toHaveCount(0)

        await showCompleted(page)
        const closed = page
            .getByTestId('closed-alternative-card')
            .filter({ hasText: name })
        await expect(closed).toContainText('Sold')
        await expect(closed).toContainText('+€400.00')

        await closed.getByRole('heading', { name }).click()
        await closed.getByRole('button', { name: 'Unsettle' }).click()
        await lastDialog(page).getByRole('button', { name: 'Unsettle' }).click()
        await expect(closed).toHaveCount(0)
        await expect(card).toContainText('Partly sold')
        await expect(card).toContainText(keptValue)
    })

    test('closes a stake that was lost', async ({
        authenticatedPage: page,
    }) => {
        await ensureEditMode(page, 'QUICK')
        await openAlternatives(page)

        const name = `E2E Failed Startup ${Date.now()}`
        await addAlternative(page, {
            entityName: `E2E Failed Venture ${Date.now()}`,
            name,
            amount: '700',
            category: 'Farm land',
        })
        const card = await expandCard(page, name)
        await expect(card).toContainText('Farm land')
        await card.getByRole('button', { name: 'Mark as lost' }).click()
        const loss = page.getByRole('dialog', { name: 'Mark as lost' })
        await expect(loss).toContainText('with a loss of €700.00')
        await loss.getByRole('button', { name: 'Mark as lost' }).click()
        await expect(loss).toHaveCount(0)
        await expect(card).toHaveCount(0)

        await showCompleted(page)
        const closed = page
            .getByTestId('closed-alternative-card')
            .filter({ hasText: name })
        await expect(closed).toContainText('Failed')
        await expect(closed).toContainText('Farm land')
        await expect(closed).toContainText('-€700.00')
    })

    test('keeps what was written down in an entity never connected', async ({
        authenticatedPage: page,
    }) => {
        await ensureEditMode(page, 'QUICK')
        await openAlternatives(page)

        const name = `E2E Unlinked Startup ${Date.now()}`
        await addAlternative(page, {
            integration: 'SEGO',
            name,
            amount: '1000',
        })
        const card = await expandCard(page, name)
        await updateValue(page, card, '1500')
        await sellPart(page, card, '600')
        await expect(card).toContainText('Partly sold')
        await expectBadgesInLine(card, 4)

        await card.getByRole('button', { name: 'Mark as lost' }).click()
        const loss = page.getByRole('dialog', { name: 'Mark as lost' })
        await loss.getByRole('button', { name: 'Mark as lost' }).click()
        await expect(card).toHaveCount(0)

        await showCompleted(page)
        const closed = page
            .getByTestId('closed-alternative-card')
            .filter({ hasText: name })
        await expect(closed).toContainText('Failed')
        await expect(closed).toContainText('-€400.00')
        await expectBadgesInLine(closed, 4)

        await closed.getByRole('heading', { name }).click()
        await closed.getByRole('button', { name: 'Unsettle' }).click()
        await lastDialog(page).getByRole('button', { name: 'Unsettle' }).click()
        await expect(closed).toHaveCount(0)
        await expect(card).toContainText('Partly sold')
        await expect(card).toContainText(/€900\.?00/)
    })

    test('tells new capital from an amount that was wrong', async ({
        authenticatedPage: page,
    }) => {
        await ensureEditMode(page, 'QUICK')
        await openAlternatives(page)

        const name = `E2E Growing Startup ${Date.now()}`
        await addAlternative(page, {
            entityName: `E2E Growing Venture ${Date.now()}`,
            name,
            amount: '1000',
        })
        const card = await expandCard(page, name)
        await updateValue(page, card, '1500')
        await expect(card).toContainText('+€500.00')
        await expect(card).not.toContainText('Contributions')

        const changeAmount = async (amount: string, meaning: string) => {
            await card.getByRole('button', { name: 'Edit' }).click()
            const dialog = lastDialog(page)
            await expect(dialog.locator('#amount')).toBeVisible()
            await expect(
                dialog.getByTestId('alternative-amount-change'),
            ).toHaveCount(0)
            await dialog.locator('#amount').fill(amount)
            // it is not saved until it says what the difference is
            await dialog.getByRole('button', { name: 'Save' }).click()
            await expect(
                dialog.getByText('Choose one of the two'),
            ).toBeVisible()
            await dialog.getByRole('button', { name: meaning }).click()
            await dialog.getByRole('button', { name: 'Save' }).click()
            await expect(dialog.locator('#amount')).toHaveCount(0)
        }

        const expectPutIn = async (amounts: string[]) => {
            await expandCard(page, name)
            const rows = card
                .getByText('Contributions', { exact: true })
                .locator('..')
                .getByRole('listitem')
            await expect(rows).toHaveText(amounts.map(a => new RegExp(a)))
            const days = await rows.locator('span:first-child').allInnerTexts()
            expect(new Set(days).size, days.join(' | ')).toBe(amounts.length)
        }

        // it is worth the 200 more that were put in
        await changeAmount('1200', 'A new contribution')
        await expect(card).toContainText(/€1,700\.?00/)
        await expect(card).toContainText('+€500.00')
        await expectPutIn(['€200.00', '€1,000.00'])

        // and still the same when only its cost was wrong
        await changeAmount('1250', 'A correction')
        await expect(card).toContainText('+€450.00')
        await expect(card).toContainText(/€1,700\.?00/)
        await expectPutIn(['€250.00', '€1,000.00'])
    })

    test('records the interests of a loan and closes it', async ({
        authenticatedPage: page,
    }) => {
        await ensureEditMode(page, 'QUICK')
        await openAlternatives(page)

        const name = `E2E Film Loan ${Date.now()}`
        await addAlternative(page, {
            entityName: `E2E Lender ${Date.now()}`,
            name,
            amount: '2000',
            loanRate: '9',
        })
        const card = await expandCard(page, name)
        await expect(card).toContainText('nothing collected yet')
        await expect(
            card.getByRole('button', { name: 'Update value' }),
        ).toHaveCount(0)

        await card.getByRole('button', { name: 'Record payment' }).click()
        const payment = lastDialog(page)
        await payment
            .getByText('Interests', { exact: true })
            .locator('..')
            .locator('input')
            .fill('45')
        await payment.getByRole('button', { name: 'Record payment' }).click()
        await expect(card).toContainText('€45.00 collected')
        await expect(card).toContainText('€2,000.00')

        await card.getByRole('button', { name: 'Settle' }).click()
        const settle = lastDialog(page)
        await settle.getByRole('button', { name: 'Settle' }).click()
        await expect(card).toHaveCount(0)

        await showCompleted(page)
        const closed = page
            .getByTestId('closed-alternative-card')
            .filter({ hasText: name })
        await expect(closed).toContainText('Paid back')
        await expect(closed).toContainText('+€45.00')
    })
})
