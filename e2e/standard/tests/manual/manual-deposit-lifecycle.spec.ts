import { expect, type Page } from '@playwright/test'
import { test } from '../../fixtures/auth'
import { ensureEditMode } from '../../helpers/edit-mode'
import { deleteDepositAsMistake } from '../../helpers/deposits'

async function navigateToDeposits(page: Page) {
    const sidebarBtn = page.getByRole('button', { name: 'Deposits', exact: true })
    if (!(await sidebarBtn.isVisible({ timeout: 1_000 }).catch(() => false))) {
        await page.getByRole('button', { name: 'My Assets' }).click()
        await page.waitForTimeout(300)
    }
    if (await sidebarBtn.isVisible({ timeout: 1_000 }).catch(() => false)) {
        await sidebarBtn.click()
    } else {
        await page.getByText('Deposits').click()
    }
    await page
        .getByRole('heading', { name: 'Deposits' })
        .first()
        .waitFor({ timeout: 10_000 })
}

/**
 * Picks a day in the date picker labelled `label`, `monthsBack` months before
 * the current one (negative values move forward).
 */
async function pickDay(
    page: Page,
    label: string,
    day: number,
    monthsBack = 0,
) {
    const dialog = page.locator('.fixed.inset-0').last()
    await dialog
        .getByText(label, { exact: true })
        .locator('..')
        .getByRole('button')
        .first()
        .click()
    const step = monthsBack > 0 ? /previous month/i : /next month/i
    for (let i = 0; i < Math.abs(monthsBack); i++) {
        await page.getByRole('button', { name: step }).click()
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

async function addDeposit(
    page: Page,
    {
        entityName,
        name,
        amount,
        rate,
        start,
        maturity,
    }: {
        entityName: string
        name: string
        amount: string
        rate: string
        start: [day: number, monthsBack: number]
        maturity: [day: number, monthsBack: number]
    },
) {
    await page.getByRole('button', { name: 'Add' }).click()
    await expect(page.getByText('Add deposit')).toBeVisible({ timeout: 5_000 })
    const dialog = page.locator('.fixed.inset-0').last()
    if (!(await dialog.locator('#new_entity_name').isVisible())) {
        await dialog.getByRole('button', { name: 'Create entity' }).click()
    }
    await dialog.locator('#new_entity_name').fill(entityName)
    await dialog.locator('#name').fill(name)
    await dialog.locator('#amount').fill(amount)
    await dialog.locator('#interest_rate').fill(rate)
    await pickDay(page, 'Start date', ...start)
    await pickDay(page, 'Maturity', ...maturity)

    const toggle = dialog.getByTestId('create-investment-txs-toggle')
    await expect(toggle).toHaveAttribute('aria-checked', 'true')
    await dialog.getByRole('button', { name: 'Save' }).click()
}

test.describe('Manual deposits - transactions and settlement', () => {
    test('records the investment, links to it and settles a matured deposit', async ({
        authenticatedPage: page,
    }) => {
        await ensureEditMode(page, 'QUICK')
        await navigateToDeposits(page)

        const depositName = `E2E Matured Deposit ${Date.now()}`
        await addDeposit(page, {
            entityName: `E2E Deposit Bank ${Date.now()}`,
            name: depositName,
            amount: '10000',
            rate: '3',
            start: [1, 1],
            maturity: [28, 1],
        })

        await expect(
            page.getByText(
                'Manual positions saved successfully · 1 transaction recorded',
            ),
        ).toBeVisible({ timeout: 10_000 })
        await page.getByTestId('toast-view-transactions').click()

        await expect(page.getByTestId('transactions-id-filter')).toBeVisible({
            timeout: 10_000,
        })
        await expect(page.getByText(depositName).first()).toBeVisible()

        await navigateToDeposits(page)
        const card = page.locator('.border-l-4').filter({ hasText: depositName })
        await expect(card.getByTestId('deposit-matured-badge')).toHaveText(
            'Matured',
        )
        const desktop = page.viewportSize()
        await page.setViewportSize({ width: 360, height: 640 })
        const header = card.locator('[role="button"][aria-expanded]').first()
        await expect(header).toHaveAttribute('aria-expanded', 'false')
        await card.getByTestId('deposit-settle-matured').click()

        const settle = page.getByTestId('settle-deposit-dialog')
        await expect(settle.getByText('Settle deposit')).toBeVisible()
        // the first press settles; it never expands the card behind
        await expect(header).toHaveAttribute('aria-expanded', 'false')

        // on a small phone the footer stays reachable and nothing is cut off
        const confirm = settle.getByTestId('settle-deposit-confirm')
        await expect(confirm).toBeInViewport({ ratio: 1 })
        const net = settle.getByTestId('settle-deposit-net')
        await net.scrollIntoViewIfNeeded()
        await expect(net).toBeInViewport({ ratio: 1 })
        await expect(confirm).toBeInViewport({ ratio: 1 })
        const chipTops = await Promise.all(
            ['19', '26', '28', '31.4', '33'].map(async preset => {
                const box = await settle
                    .getByTestId(`settle-deposit-retention-${preset}`)
                    .boundingBox()
                return box?.y
            }),
        )
        expect(new Set(chipTops).size).toBe(1)
        const backdrop = await page
            .getByTestId('manual-dialog-backdrop')
            .boundingBox()
        expect(backdrop?.y).toBe(0)
        if (desktop) await page.setViewportSize(desktop)
        await expect(settle.getByTestId('settle-deposit-interest')).toHaveValue(
            '22.19',
        )
        await expect(
            settle.getByTestId('settle-deposit-create-investment'),
        ).toHaveCount(0)

        const retention = settle.getByTestId('settle-deposit-retention')
        await retention.fill('50')
        await retention.blur()
        await expect(
            settle.getByText('The withholding cannot exceed the interest.'),
        ).toBeVisible()
        await expect(settle.getByTestId('settle-deposit-confirm')).toBeDisabled()

        await settle.getByRole('button', { name: '19%' }).click()
        await expect(retention).toHaveValue('4.22')
        await expect(settle.getByTestId('settle-deposit-net')).toContainText(
            '10,017.97',
        )
        await settle.getByTestId('settle-deposit-confirm').click()

        await expect(
            page.getByText('Deposit settled · 2 transactions recorded'),
        ).toBeVisible({ timeout: 10_000 })
        await expect(card).toHaveCount(0)

        await page.getByTestId('toast-view-transactions').click()
        await expect(page.getByTestId('transactions-id-filter')).toBeVisible({
            timeout: 10_000,
        })
        await expect(
            page.getByText(depositName).filter({ visible: true }),
        ).toHaveCount(2)
    })

    test('deletes a deposit added by mistake with its transaction', async ({
        authenticatedPage: page,
    }) => {
        await ensureEditMode(page, 'DRAFT')
        await navigateToDeposits(page)

        const depositName = `E2E Mistaken Deposit ${Date.now()}`
        await addDeposit(page, {
            entityName: `E2E Mistake Bank ${Date.now()}`,
            name: depositName,
            amount: '5000',
            rate: '2',
            start: [1, 0],
            maturity: [28, -1],
        })
        const save = page.getByTestId('save-positions')
        await expect(save).toBeEnabled({ timeout: 5_000 })
        await save.click()
        await expect(
            page.getByText(
                'Manual positions saved successfully · 1 transaction recorded',
            ),
        ).toBeVisible({ timeout: 10_000 })

        const card = page.locator('.border-l-4').filter({ hasText: depositName })
        await expect(card.getByTestId('deposit-matured-badge')).toHaveCount(0)
        await card.locator('[role="button"]').first().click()
        await expect(card.getByTestId('deposit-settle')).toBeVisible()

        await deleteDepositAsMistake(page, depositName)
        await expect(save).toBeEnabled({ timeout: 5_000 })
        await save.click()

        await expect(
            page.getByText(
                'Manual positions saved successfully · 1 transaction deleted',
            ),
        ).toBeVisible({ timeout: 10_000 })
        await expect(card).toHaveCount(0)
    })
})
