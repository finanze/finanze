import { expect, type Page } from '@playwright/test'
import { test } from '../../fixtures/auth'
import { TEST_PASSWORD, TEST_USER } from '../../helpers/constants'

const NEW_USER = 'renamed-user'

const openFromSidebar = async (page: Page) => {
    await page.locator('button[aria-label="Logout"]').click()
    await page.getByRole('button', { name: 'Change username' }).click()
    return page.getByRole('dialog', { name: 'Change username' })
}

test.describe('Change Username', () => {
    test('rejects an invalid name, then logs in with the new one', async ({
        authenticatedPage: page,
    }) => {
        const dialog = await openFromSidebar(page)
        const input = dialog.getByLabel('Username')
        await expect(input).toBeFocused()
        await expect(input).toHaveValue(TEST_USER)
        await expect(
            page.getByRole('button', { name: 'Change encryption key' }),
        ).toHaveCount(0)

        await input.fill('two words')
        await dialog.getByRole('button', { name: 'Save' }).click()
        await expect(dialog.getByRole('alert')).toBeVisible()

        await input.fill(NEW_USER)
        await dialog.getByRole('button', { name: 'Save' }).click()
        await expect(dialog).toHaveCount(0)
        await expect(page.getByText('Username changed')).toBeVisible()

        await page.locator('button[aria-label="Logout"]').click()
        await page.locator('button.text-red-500', { hasText: 'Logout' }).click()
        await expect(
            page.getByText(`Welcome back, ${NEW_USER}!`),
        ).toBeVisible({ timeout: 10_000 })

        await page.fill('#password', TEST_PASSWORD)
        await page.locator('button[type="submit"]').click()
        await expect(
            page.getByRole('heading', { name: 'Summary' }),
        ).toBeVisible({ timeout: 20_000 })

        // Restore the original name so other tests are not affected
        const restore = await openFromSidebar(page)
        await restore.getByLabel('Username').fill(TEST_USER)
        await restore.getByRole('button', { name: 'Save' }).click()
        await expect(restore).toHaveCount(0)
    })
})
