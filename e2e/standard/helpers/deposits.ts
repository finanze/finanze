import { expect, type Page } from '@playwright/test'

/**
 * Deletes a saved manual deposit through the "what happened?" dialog as one
 * added by mistake. The card must be visible; edit mode is entered by the
 * caller when the edit actions require it.
 */
export async function deleteDepositAsMistake(
    page: Page,
    depositName: string,
    { keepTransactions = false }: { keepTransactions?: boolean } = {},
) {
    const card = page.locator('.border-l-4').filter({ hasText: depositName })
    const header = card.locator('[role="button"]').first()
    if ((await header.getAttribute('aria-expanded')) !== 'true') {
        await header.click()
    }
    await card.getByRole('button', { name: 'Delete', exact: true }).click()

    const dialog = page.getByTestId('delete-deposit-dialog')
    await expect(
        dialog.getByText('What happened to this deposit?'),
    ).toBeVisible({ timeout: 5_000 })
    await dialog.getByTestId('delete-deposit-mistake').click()
    const transactionsSwitch = dialog.getByTestId('delete-deposit-transactions')
    if (
        await transactionsSwitch
            .isVisible({ timeout: 2_000 })
            .catch(() => false)
    ) {
        await expect(transactionsSwitch).toHaveAttribute('aria-checked', 'true')
        if (keepTransactions) await transactionsSwitch.click()
    }
    await dialog.getByTestId('delete-deposit-confirm').click()
    await expect(dialog).not.toBeVisible({ timeout: 5_000 })
}
