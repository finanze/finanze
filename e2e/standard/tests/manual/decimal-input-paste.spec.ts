import { expect, type Locator, type Page } from '@playwright/test'
import { test } from '../../fixtures/auth'
import { ensureEditMode } from '../../helpers/edit-mode'

async function copyToClipboard(page: Page, text: string) {
    await page.evaluate((value) => {
        const source = document.createElement('span')
        source.id = 'e2e-clipboard-source'
        source.textContent = value
        source.style.whiteSpace = 'pre'
        document.body.appendChild(source)
        const range = document.createRange()
        range.selectNodeContents(source)
        const selection = window.getSelection()
        selection?.removeAllRanges()
        selection?.addRange(range)
    }, text)
    await page.keyboard.press('ControlOrMeta+C')
    await page.evaluate(() =>
        document.getElementById('e2e-clipboard-source')?.remove(),
    )
}

async function paste(page: Page, field: Locator, text: string) {
    await copyToClipboard(page, text)
    await field.click()
    await field.press('ControlOrMeta+A')
    await page.keyboard.press('ControlOrMeta+V')
}

async function retype(field: Locator, text: string) {
    await field.click()
    await field.press('ControlOrMeta+A')
    await field.press('Backspace')
    await field.pressSequentially(text)
}

async function openNewCommodity(page: Page) {
    await page.getByRole('button', { name: 'My Assets' }).click()
    await page
        .getByRole('heading', { name: 'My Assets' })
        .first()
        .waitFor({ timeout: 10_000 })
    await page.getByRole('heading', { name: 'Commodities' }).click()
    await page.getByRole('button', { name: 'Add' }).click()
    await expect(page.getByText('Add new entry')).toBeVisible({
        timeout: 5_000,
    })
}

test.describe('Decimal input paste', () => {
    test.beforeEach(async ({ authenticatedPage: page }) => {
        await ensureEditMode(page, 'DRAFT')
    })

    test('reads pasted formatted numbers and keeps typing as before', async ({
        authenticatedPage: page,
    }) => {
        await openNewCommodity(page)
        const amount = page.locator('#amount')
        const investment = page.locator('#initial_investment')

        await retype(amount, '2,5')
        await expect(amount).toHaveValue('2.5')
        await retype(amount, '1.2.3')
        await expect(amount).toHaveValue('1.23')

        await paste(page, investment, '1.234,56 €')
        await expect(investment).toHaveValue('1234.56')
        await paste(page, investment, '€1,234.56')
        await expect(investment).toHaveValue('1234.56')
        await paste(page, investment, '1\u00a0234,5')
        await expect(investment).toHaveValue('1234.5')
        await paste(page, investment, "1'234.25")
        await expect(investment).toHaveValue('1234.25')
        await paste(page, investment, ' 12.5 ')
        await expect(investment).toHaveValue('12.5')

        await paste(page, investment, 'not a number')
        await expect(investment).toHaveValue('12.5')
        await paste(page, investment, '-1.234,56 €')
        await expect(investment).toHaveValue('12.5')

        await paste(page, amount, '1.250,5')
        await expect(amount).toHaveValue('1250.5')
        await paste(page, investment, '2.345,67 €')
        await expect(investment).toHaveValue('2345.67')

        await page.locator('#name').fill('E2E Pasted Gold')
        await page.locator('#currency').selectOption('EUR')
        const dialog = page.locator('.fixed.inset-0').last()
        await dialog.getByRole('button', { name: 'Add', exact: true }).click()

        const saveBtn = page.getByTestId('save-commodities')
        await expect(saveBtn).toBeEnabled({ timeout: 5_000 })
        await saveBtn.click()
        await expect(
            page.getByText('Commodities saved successfully'),
        ).toBeVisible({ timeout: 10_000 })
        await expect(page.getByText(/1250\.50/).first()).toBeVisible()

        const card = page.getByRole('button', { name: /E2E Pasted Gold/ })
        await card.click()
        await expect(card).toHaveAttribute('aria-expanded', 'true')
        await page.locator('button[aria-label="Delete"]').click()
        await expect(page.getByText('Delete commodity')).toBeVisible({
            timeout: 3_000,
        })
        await page
            .locator('.fixed.inset-0')
            .last()
            .getByRole('button', { name: 'Delete' })
            .click()
        await saveBtn.click()
        await expect(page.getByText('E2E Pasted Gold')).not.toBeVisible({
            timeout: 10_000,
        })
    })
})
