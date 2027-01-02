import { expect, type Page } from '@playwright/test'
import { TEST_PASSWORD, TEST_USER } from './constants'

export const SESSION_STORAGE_KEY = 'finanze_api_session'

export async function sessionHeaders(
    page: Page,
): Promise<Record<string, string>> {
    const token = await page.evaluate(
        (key) => sessionStorage.getItem(key),
        SESSION_STORAGE_KEY,
    )
    return token ? { Authorization: `Bearer ${token}` } : {}
}

export async function lockBackend(backendUrl: string): Promise<void> {
    const logout = await fetch(`${backendUrl}/api/v1/logout`, {
        method: 'POST',
    }).catch(() => null)
    if (logout?.status !== 401) return

    const login = await fetch(`${backendUrl}/api/v1/login`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ username: TEST_USER, password: TEST_PASSWORD }),
    })
    if (login.status !== 200) return

    const { token } = await login.json()
    await fetch(`${backendUrl}/api/v1/logout`, {
        method: 'POST',
        headers: { Authorization: `Bearer ${token}` },
    })
}

/** Logs out and in again, as the positions are read when entering. */
export async function reenter(page: Page): Promise<void> {
    await page.getByRole('button', { name: 'Logout', exact: true }).click()
    await page.locator('button.text-red-500', { hasText: 'Logout' }).click()
    await page.locator('#password').fill(TEST_PASSWORD)
    await page.locator('button[type="submit"]').click()
    await expect(page.getByRole('heading', { name: 'Summary' })).toBeVisible()
}
