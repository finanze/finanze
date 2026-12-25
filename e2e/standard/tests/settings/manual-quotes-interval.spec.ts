import { expect, type Page } from '@playwright/test'
import { test } from '../../fixtures/auth'
import en from '../../../../frontend/app/src/i18n/locales/en.json' with { type: 'json' }

const copy = en.settings.dataSettings.trackedQuotes
const SETTINGS_PATH = '/api/v1/settings'

const openSettings = async (page: Page) => {
    await page.locator('button[aria-label="Settings"]').first().click()
    await page.getByRole('button', { name: new RegExp(copy.title) }).click()
}

const leaveSettings = async (page: Page) => {
    await page
        .getByRole('navigation')
        .getByRole('button', { name: 'Integrations', exact: true })
        .click()
    await expect(page.getByRole('heading', { name: 'Integrations' }).first()).toBeVisible()
}

const slider = (page: Page) => page.getByRole('slider', { name: copy.intervalLabel })
const option = (page: Page, interval: string) =>
    page.getByTestId(`tracked-quotes-interval-option-${interval}`)
const warning = (page: Page) => page.getByTestId('tracked-quotes-interval-warning')

const isSettingsSave = (method: string, url: string) =>
    method === 'POST' && new URL(url).pathname.endsWith(SETTINGS_PATH)

const savedInterval = (page: Page, interval: string) =>
    page.waitForResponse(response => {
        const request = response.request()
        return (
            isSettingsSave(request.method(), response.url()) &&
            request.postDataJSON()?.data?.trackedQuotes?.interval === interval
        )
    })

test('chooses how often manual asset prices update and warns on short intervals', async ({
    authenticatedPage: page,
}) => {
    await openSettings(page)
    await expect(page.getByText(copy.intervalDescription, { exact: true })).toBeVisible()
    await expect(slider(page)).toHaveAttribute('aria-valuetext', '8 h')
    await expect(warning(page)).toHaveCount(0)

    const fiveMinutes = savedInterval(page, 'FIVE_MINUTES')
    await option(page, 'FIVE_MINUTES').click()
    expect((await fiveMinutes).status()).toBe(204)
    await expect(slider(page)).toHaveAttribute('aria-valuetext', '5 min')
    await expect(warning(page)).toHaveText(copy.warning)

    const thirtyMinutes = savedInterval(page, 'THIRTY_MINUTES')
    await slider(page).focus()
    await slider(page).press('ArrowRight')
    expect((await thirtyMinutes).status()).toBe(204)
    await expect(slider(page)).toHaveAttribute('aria-valuetext', '30 min')
    await expect(warning(page)).toHaveText(copy.warning)

    await leaveSettings(page)
    await openSettings(page)
    await expect(slider(page)).toHaveAttribute('aria-valuetext', '30 min')
    await expect(warning(page)).toHaveText(copy.warning)

    const eightHours = savedInterval(page, 'EIGHT_HOURS')
    await option(page, 'EIGHT_HOURS').click()
    expect((await eightHours).status()).toBe(204)
    await expect(slider(page)).toHaveAttribute('aria-valuetext', '8 h')
    await expect(warning(page)).toHaveCount(0)
})

test('keeps the saved interval when saving it fails', async ({ authenticatedPage: page }) => {
    await page.route('**/api/v1/settings*', route =>
        isSettingsSave(route.request().method(), route.request().url())
            ? route.fulfill({ status: 500, json: { code: 'UNEXPECTED_ERROR' } })
            : route.fallback(),
    )

    await openSettings(page)
    await expect(slider(page)).toHaveAttribute('aria-valuetext', '8 h')
    await option(page, 'ONE_HOUR').click()
    await expect(page.getByText(en.settings.saveError, { exact: true })).toBeVisible()

    await page.unroute('**/api/v1/settings*')
    await leaveSettings(page)
    await openSettings(page)
    await expect(slider(page)).toHaveAttribute('aria-valuetext', '8 h')
    await expect(warning(page)).toHaveCount(0)
})
