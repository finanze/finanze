import { expect, type Page } from '@playwright/test'
import { test } from '../../fixtures/auth'

const INTEGRATION_ID = 'ANTHROPIC'
const API_KEY = 'sk-ant-api03-e2e'
const WORKSPACE_ID = 'wrkspc_01E2E'

async function mockSetup(
    page: Page,
    responses: { status: number; body: unknown }[],
): Promise<unknown[]> {
    const bodies: unknown[] = []
    let connected = false

    await page.route(
        (url) => url.pathname === `/api/v1/integrations/${INTEGRATION_ID}`,
        async (route) => {
            const request = route.request()
            if (request.method() !== 'POST') return route.fallback()
            const response = responses[bodies.length] ?? responses.at(-1)!
            bodies.push(request.postDataJSON())
            connected = response.status < 400
            await route.fulfill({
                status: response.status,
                json: response.body,
            })
        },
    )

    await page.route(
        (url) => url.pathname === '/api/v1/integrations',
        async (route) => {
            if (route.request().method() !== 'GET' || !connected) {
                return route.fallback()
            }
            const fetched = await route.fetch()
            const body = await fetched.json()
            body.integrations = body.integrations.map(
                (integration: { id: string }) =>
                    integration.id === INTEGRATION_ID
                        ? { ...integration, status: 'ON' }
                        : integration,
            )
            return route.fulfill({ response: fetched, json: body })
        },
    )

    return bodies
}

async function openAnthropicCard(page: Page) {
    await page.getByRole('button', { name: 'Integrations' }).click()
    await page.getByRole('tab', { name: 'Providers' }).click()

    const family = page.getByTestId('ai-family-ANTHROPIC')
    await expect(family).toBeVisible()
    await expect(
        family.getByTestId('integration-card-CLAUDE_AGENT'),
    ).toBeVisible()

    const card = family.getByTestId(`integration-card-${INTEGRATION_ID}`)
    await card.getByText('API key', { exact: true }).click()
    await expect(card.getByText('Disabled', { exact: true })).toBeVisible()
    await expect(
        card.getByText(/to use Claude models on any device/),
    ).toBeVisible()
    return card
}

test.describe('Anthropic API key integration', () => {
    test('connects with an API key', async ({ authenticatedPage: page }) => {
        const bodies = await mockSetup(page, [{ status: 204, body: {} }])

        const card = await openAnthropicCard(page)
        await card.locator(`#${INTEGRATION_ID}-api_key`).fill(` ${API_KEY} `)
        await card.getByRole('button', { name: 'Setup' }).click()

        await expect(
            page.getByText('Anthropic integration enabled successfully'),
        ).toBeVisible({ timeout: 20_000 })
        await expect(card.getByText('Enabled', { exact: true })).toBeVisible()
        expect(bodies).toEqual([{ payload: { api_key: API_KEY } }])
    })

    test('asks for the workspace of an organization key', async ({
        authenticatedPage: page,
    }) => {
        const bodies = await mockSetup(page, [
            { status: 400, body: { code: 'WORKSPACE_REQUIRED' } },
            { status: 204, body: {} },
        ])

        const card = await openAnthropicCard(page)
        await card.locator(`#${INTEGRATION_ID}-api_key`).fill(API_KEY)
        await card.getByRole('button', { name: 'Setup' }).click()

        await expect(
            page.getByText(
                'This Anthropic API key works in several workspaces. Enter the ID of the workspace to use.',
            ),
        ).toBeVisible({ timeout: 20_000 })
        await expect(card.getByText('Disabled', { exact: true })).toBeVisible()

        await card.locator(`#${INTEGRATION_ID}-workspace_id`).fill(WORKSPACE_ID)
        await card.getByRole('button', { name: 'Setup' }).click()

        await expect(
            page.getByText('Anthropic integration enabled successfully'),
        ).toBeVisible({ timeout: 20_000 })
        expect(bodies).toEqual([
            { payload: { api_key: API_KEY } },
            { payload: { api_key: API_KEY, workspace_id: WORKSPACE_ID } },
        ])
    })

    test('rejects an invalid API key', async ({ authenticatedPage: page }) => {
        await mockSetup(page, [
            { status: 401, body: { code: 'INVALID_CREDENTIALS' } },
        ])

        const card = await openAnthropicCard(page)
        await card.locator(`#${INTEGRATION_ID}-api_key`).fill('sk-ant-wrong')
        await card.getByRole('button', { name: 'Setup' }).click()

        await expect(
            page.getByText('Invalid credentials for Anthropic'),
        ).toBeVisible({ timeout: 20_000 })
        await expect(card.getByText('Disabled', { exact: true })).toBeVisible()
    })
})
