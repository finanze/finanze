import { expect, type Page } from '@playwright/test'
import { test } from '../../fixtures/auth'
import {
    chatCompletion,
    startAIMockServer,
    type AIMockServer,
} from '../../helpers/ai-mock-server'
import { BACKEND_URL } from '../../helpers/constants'
import { reenter, sessionHeaders } from '../../helpers/session'
import en from '../../../../frontend/app/src/i18n/locales/en.json' with { type: 'json' }

const INTEGRATION = 'OPENAI_COMPATIBLE'
const MODEL = 'e2e-model'
const FUND = 'E2E Unknown Fund'
const MARKET_VALUE = 73219
const copy = en.exposure.ai

async function call(page: Page, method: string, path: string, data?: unknown) {
    const response = await page.request.fetch(`${BACKEND_URL}/api/v1${path}`, {
        method,
        headers: await sessionHeaders(page),
        data,
    })
    expect(response.ok()).toBe(true)
    return response
}

async function openSettings(page: Page) {
    await page.goto('/#/settings')
    const settings = page.getByTestId('exposure-settings')
    await settings
        .getByRole('button', { name: en.exposure.settings.title })
        .click()
    return settings
}

test.describe('Regions and sectors with AI', () => {
    let server: AIMockServer
    let entityId: string

    test.beforeEach(async ({ authenticatedPage: page }) => {
        server = await startAIMockServer([MODEL])
        server.setReply(() =>
            chatCompletion({
                assets: [
                    { code: 'EQUITY', weight: 90 },
                    { code: 'CASH', weight: 10 },
                ],
                assets_basis: 'PUBLISHED',
                areas: [
                    { code: 'JP', weight: 60 },
                    { code: 'US', weight: 40 },
                ],
                areas_basis: 'PUBLISHED',
                sectors: [{ code: 'TECHNOLOGY', weight: 100 }],
                sectors_basis: 'ESTIMATE',
                as_of: null,
                sources: [],
            }),
        )
        await call(page, 'POST', `/integrations/${INTEGRATION}`, {
            payload: { base_url: server.url },
        })
        // what is known of a fund stays when its position is removed
        const id = Date.now().toString(36)
        const created = await call(page, 'POST', '/data/manual/positions', {
            new_entity_name: `E2E AI Broker ${id}`,
            products: {
                FUND: {
                    entries: [
                        {
                            name: FUND,
                            isin: `XX${id}`.toUpperCase(),
                            type: 'MUTUAL_FUND',
                            shares: 10,
                            currency: 'EUR',
                            initial_investment: MARKET_VALUE,
                            average_buy_price: MARKET_VALUE / 10,
                            market_value: MARKET_VALUE,
                            manual_data: {},
                        },
                    ],
                },
            },
        })
        entityId = (await created.json()).entity_id
        await reenter(page)
    })

    test.afterEach(async ({ authenticatedPage: page }) => {
        await call(page, 'POST', '/data/manual/positions', {
            entity_id: entityId,
            products: { FUND: { entries: [] } },
        })
        await call(page, 'DELETE', `/integrations/${INTEGRATION}`)
        await server.close()
    })

    test('fills in an investment with a model chosen on the spot', async ({
        authenticatedPage: page,
    }) => {
        const settings = await openSettings(page)
        const row = settings.getByRole('listitem').filter({ hasText: FUND })
        await expect(row).toContainText(en.exposure.settings.missing.REGION)
        await row.getByRole('button').click()

        const editor = page.getByTestId('exposure-editor')
        await editor.getByTestId('exposure-ai-fill').click()
        const ask = editor.getByTestId('exposure-ai-ask')
        await expect(ask).toBeDisabled()
        await editor.getByTestId('ai-model-picker').click()
        await page.getByRole('radio', { name: MODEL }).click()
        await ask.click()

        await expect(editor).toContainText(copy.proposed)
        await expect(
            editor.getByRole('textbox', { name: 'Japan' }),
        ).toHaveValue('54')
        // it read nothing that publishes the figures
        await expect(
            editor.getByTestId('exposure-ai-origin'),
        ).toContainText(copy.basis.ESTIMATE)
        const sent = JSON.stringify(server.calls[0].body)
        expect(sent).toContain(FUND)
        expect(sent).not.toContain(String(MARKET_VALUE))

        await editor.getByTestId('exposure-save').click()
        await expect(row).toContainText('Japan 54% +2')
        await expect(row).toContainText('Technology 90% +1')

        await row.getByRole('button').click()
        await editor
            .getByRole('button', { name: en.exposure.editor.backToAutomatic })
            .click()
        await editor.getByTestId('exposure-save').click()
        await expect(row).toContainText(en.exposure.settings.missing.REGION)
    })

    test('reviews what was asked for several ones', async ({
        authenticatedPage: page,
    }) => {
        const settings = await openSettings(page)
        const row = settings.getByRole('listitem').filter({ hasText: FUND })
        await settings.getByTestId('exposure-ai-open').click()

        const dialog = page.getByTestId('exposure-ai-dialog')
        await dialog.getByTestId('ai-model-picker').click()
        await page.getByRole('radio', { name: MODEL }).click()
        await dialog.getByRole('button', { name: /^Search \d/ }).click()

        const proposals = dialog.getByTestId('exposure-ai-proposals')
        await expect(proposals).toContainText(`${FUND} · Region`)
        const save = dialog.getByTestId('exposure-ai-save')
        await expect(save).toBeDisabled()
        await proposals
            .getByRole('listitem')
            .filter({ hasText: `${FUND} · Region` })
            .getByRole('checkbox')
            .click()
        await save.click()

        await expect(dialog).toBeHidden()
        await expect(row).toContainText('Japan 54% +2')
        await expect(row).toContainText(en.exposure.settings.missing.SECTOR)
    })
})
