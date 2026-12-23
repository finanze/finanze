import { expect, type Page } from '@playwright/test'
import { test } from '../../fixtures/auth'
import en from '../../../../frontend/app/src/i18n/locales/en.json' with { type: 'json' }

const copy = en.settings.taxResidence
const SETTINGS_PATH = '/api/v1/settings'

const field = (page: Page) => page.getByTestId('tax-residence')
const country = (page: Page) => field(page).getByTestId('country-select')
const confirm = (page: Page) =>
    field(page).getByRole('button', { name: en.common.confirm, exact: true })

test.use({ timezoneId: 'Europe/Madrid' })

const openSettings = async (page: Page) => {
    await page.locator('button[aria-label="Settings"]').first().click()
    await expect(field(page)).toBeVisible()
}

const openIntegrations = async (page: Page) => {
    await page
        .getByRole('navigation')
        .getByRole('button', { name: 'Integrations', exact: true })
        .click()
    await expect(page.getByRole('heading', { name: 'Integrations' }).first()).toBeVisible()
}

const isSettingsSave = (method: string, url: string) =>
    method === 'POST' && new URL(url).pathname.endsWith(SETTINGS_PATH)

const savedCountry = (page: Page, code: string | undefined) =>
    page.waitForResponse(response => {
        const request = response.request()
        return (
            isSettingsSave(request.method(), response.url()) &&
            request.postDataJSON()?.general?.taxResidenceCountry === code
        )
    })

const expectDetectedSpain = async (page: Page) => {
    await expect(country(page)).toContainText('Spain')
    await expect(country(page)).toContainText(copy.detected)
    await expect(confirm(page)).toBeVisible()
}

const chooseCountry = async (page: Page, search: string, code: string) => {
    const saved = savedCountry(page, code)
    await country(page).click()
    await page.getByRole('combobox', { name: copy.label }).fill(search)
    await page.getByTestId(`country-option-${code}`).click()
    expect((await saved).status()).toBe(204)
}

const clearCountry = async (page: Page) => {
    const saved = savedCountry(page, undefined)
    await field(page).getByRole('button', { name: copy.clear }).click()
    expect((await saved).status()).toBe(204)
    await expectDetectedSpain(page)
}

const mockBanks = async (page: Page, requestedCountries: (string | null)[]) => {
    await page.route(
        url => url.pathname === '/api/v1/integrations',
        async route => {
            if (route.request().method() !== 'GET') return route.fallback()
            const response = await route.fetch()
            const body = await response.json()
            body.integrations = body.integrations.map((integration: { id: string }) =>
                integration.id === 'ENABLE_BANKING'
                    ? { ...integration, status: 'ON', available: true }
                    : integration,
            )
            await route.fulfill({ response, json: body })
        },
    )
    await page.route(
        url => url.pathname === '/api/v1/entities/external/candidates',
        async route => {
            const code = new URL(route.request().url()).searchParams.get('country')
            requestedCountries.push(code)
            await route.fulfill({
                json: {
                    entities: [
                        {
                            id: `${code}:Mock Bank`,
                            name: `Mock Bank ${code}`,
                            bic: 'MOCKBANK',
                            type: 'FINANCIAL_INSTITUTION',
                            icon: null,
                            psu_types: ['personal'],
                        },
                    ],
                },
            })
        },
    )
}

test('confirms the detected country, changes it and goes back to it', async ({
    authenticatedPage: page,
}) => {
    await openSettings(page)
    await expectDetectedSpain(page)

    const confirmed = savedCountry(page, 'ES')
    await confirm(page).click()
    expect((await confirmed).status()).toBe(204)
    await expect(country(page)).not.toContainText(copy.detected)
    await expect(confirm(page)).toHaveCount(0)

    await chooseCountry(page, 'switz', 'CH')
    await openIntegrations(page)
    await openSettings(page)
    await expect(country(page)).toContainText('Switzerland')
    await country(page).click()
    await expect(page.getByTestId('country-option-CH')).toBeInViewport()
    await page.keyboard.press('Escape')

    await clearCountry(page)
    await openIntegrations(page)
    await openSettings(page)
    await expectDetectedSpain(page)
})

test('keeps the country unconfirmed when saving fails', async ({ authenticatedPage: page }) => {
    await page.route('**/api/v1/settings*', route =>
        isSettingsSave(route.request().method(), route.request().url())
            ? route.fulfill({ status: 500, json: { code: 'UNEXPECTED_ERROR' } })
            : route.fallback(),
    )

    await openSettings(page)
    await confirm(page).click()
    await expect(page.getByText(en.settings.saveError, { exact: true })).toBeVisible()

    await page.unroute('**/api/v1/settings*')
    await openIntegrations(page)
    await openSettings(page)
    await expectDetectedSpain(page)
})

test('preselects the country when connecting a bank', async ({ authenticatedPage: page }) => {
    const requestedCountries: (string | null)[] = []
    await mockBanks(page, requestedCountries)
    const addBank = page.getByText(en.entities.moreFinancialInstitutionsCard, { exact: true })
    const changeCountry = page.getByRole('button', { name: en.entities.changeCountry, exact: true })
    const closeDialog = () =>
        page.getByRole('button', { name: en.common.close, exact: true }).click()

    await openSettings(page)
    await chooseCountry(page, 'portugal', 'PT')
    await openIntegrations(page)
    await addBank.click()
    await expect(page.getByText('Mock Bank PT')).toBeVisible()
    expect(requestedCountries).toEqual(['PT'])

    await changeCountry.click()
    await page.getByRole('button', { name: 'ES', exact: true }).click()
    await expect(page.getByText('Mock Bank ES')).toBeVisible()
    await closeDialog()

    await openSettings(page)
    await expect(country(page)).toContainText('Portugal')
    await clearCountry(page)
    await openIntegrations(page)
    await addBank.click()
    await expect(page.getByText('Mock Bank ES')).toBeVisible()
    expect(requestedCountries).toEqual(['PT', 'ES', 'ES'])
    await closeDialog()
})
