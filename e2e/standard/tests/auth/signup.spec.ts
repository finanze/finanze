import { expect } from '@playwright/test'
import { test } from '../../fixtures/backend'
import { TEST_USER, TEST_PASSWORD } from '../../helpers/constants'
import { lockBackend } from '../../helpers/session'

test.describe('Initial Setup - Signup', () => {
    test('first visit shows signup form when no user exists', async ({
        page,
        backend,
    }) => {
        await page.goto('/')

        await page.locator('#username').waitFor({ timeout: 20_000 })

        await expect(page.locator('#username')).toBeVisible()
        await expect(page.locator('#password')).toBeVisible()
        await expect(page.locator('#repeatPassword')).toHaveCount(0)

        await page.fill('#password', 'x')
        await expect(page.locator('#repeatPassword')).toBeVisible()
    })

    test('signup with mismatched passwords shows error', async ({
        page,
        backend,
    }) => {
        // Logout in case a previous test left backend unlocked
        await lockBackend(backend.backendUrl)

        await page.goto('/')
        await page.locator('#username').waitFor({ timeout: 20_000 })

        await page.fill('#username', TEST_USER)
        await page.fill('#password', 'Password1')
        await page.fill('#repeatPassword', 'Password2')
        await page.locator('button[type="submit"]').click()

        await expect(page.getByText("Encryption keys don't match")).toBeVisible(
            {
                timeout: 5_000,
            },
        )
    })

    test('signup with invalid username shows error', async ({
        page,
        backend,
    }) => {
        await lockBackend(backend.backendUrl)

        await page.goto('/')
        await page.locator('#username').waitFor({ timeout: 20_000 })

        await page.fill('#username', 'a')
        await page.fill('#password', TEST_PASSWORD)
        await page.fill('#repeatPassword', TEST_PASSWORD)
        await page.locator('button[type="submit"]').click()

        await expect(
            page.getByText('Username must be at least 2 characters'),
        ).toBeVisible({ timeout: 5_000 })
    })

    test('signup with invalid encryption key format shows error', async ({
        page,
        backend,
    }) => {
        await lockBackend(backend.backendUrl)

        await page.goto('/')
        await page.locator('#username').waitFor({ timeout: 20_000 })

        await page.fill('#username', TEST_USER)
        await page.fill('#password', 'short')
        await page.fill('#repeatPassword', 'short')
        await page.locator('button[type="submit"]').click()

        await expect(
            page.getByText('Encryption key must be at least 8 characters'),
        ).toBeVisible({ timeout: 5_000 })
    })

    test('signup with spaces in the encryption key explains the reason', async ({
        page,
        backend,
    }) => {
        await lockBackend(backend.backendUrl)

        await page.goto('/')
        await page.locator('#username').waitFor({ timeout: 20_000 })

        await page.fill('#username', TEST_USER)
        await page.fill('#password', 'correct horse battery')
        await page.fill('#repeatPassword', 'correct horse battery')
        await page.locator('button[type="submit"]').click()

        await expect(
            page.getByText(
                "Encryption key can't contain spaces or invisible characters",
            ),
        ).toBeVisible({ timeout: 5_000 })
        await expect(
            page.getByText('Encryption key must be at least 8 characters'),
        ).not.toBeVisible()
    })

    test('signup with valid credentials transitions to dashboard', async ({
        page,
        backend,
    }) => {
        // Logout in case a previous test left backend unlocked
        await lockBackend(backend.backendUrl)

        await page.goto('/')
        await page.locator('#username').waitFor({ timeout: 20_000 })

        // First attempt with invalid key to test error then retry
        await page.fill('#username', TEST_USER)
        await page.fill('#password', 'short')
        await page.fill('#repeatPassword', 'short')
        await page.locator('button[type="submit"]').click()

        await expect(
            page.getByText('Encryption key must be at least 8 characters'),
        ).toBeVisible({ timeout: 5_000 })

        // Retry with valid credentials
        await page.fill('#password', TEST_PASSWORD)
        await page.fill('#repeatPassword', TEST_PASSWORD)
        await page.locator('button[type="submit"]').click()

        await expect(page).not.toHaveURL(/login/, { timeout: 20_000 })

        // Dashboard shows "Summary" heading
        await expect(
            page.getByRole('heading', { name: 'Summary' }),
        ).toBeVisible({ timeout: 10_000 })

        // Lock the backend for subsequent tests
        await lockBackend(backend.backendUrl)
    })
})
