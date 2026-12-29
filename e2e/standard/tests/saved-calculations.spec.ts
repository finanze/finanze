import { expect, type Page } from '@playwright/test'
import { test } from '../fixtures/auth'

const SAVED = '**/api/v1/calculations/saved'
const FLAT = 'E2E Flat downtown'
const HOUSE = 'E2E House'
const PLAN = 'E2E Retirement plan'

const goTo = (page: Page, section: string) =>
    page
        .getByRole('navigation')
        .getByRole('button', { name: section, exact: true })
        .click()

const field = (page: Page, name: string) =>
    page.getByRole('textbox', { name, exact: true })

const button = (page: Page, name: string) =>
    page.getByRole('button', { name, exact: true })

const figure = (page: Page, name: string) =>
    page.locator('dl > div').filter({ has: page.getByText(name, { exact: true }) })

// the calculators opened before stay in the page, hidden
const list = (page: Page) =>
    page.locator('button[aria-haspopup="dialog"]:has(.lucide-folder-open):visible')

const saved = (page: Page, name: string) =>
    page.getByRole('listitem').filter({ hasText: name })

const save = (page: Page) =>
    page.getByRole('button', { name: 'Save', exact: true })

test.describe('Saved calculations', () => {
    test('keeps what is typed while the app is open, and saves rentals', async ({
        authenticatedPage: page,
    }) => {
        await goTo(page, 'Calculations')
        await page.getByRole('tab', { name: 'Rental', exact: true }).click()
        await expect(save(page)).toBeDisabled()
        await field(page, 'Price').fill('150000')
        await field(page, 'Monthly rent').fill('900')
        await field(page, 'Yearly costs').fill('1200')
        await expect(figure(page, 'Monthly cashflow')).toContainText('€302.08')

        // nothing was saved, and it is all there after going somewhere else
        await goTo(page, 'Transactions')
        await expect(page).toHaveURL(/\/transactions/)
        await goTo(page, 'Calculations')
        await expect(field(page, 'Price')).toHaveValue('150000')
        await expect(figure(page, 'Monthly cashflow')).toContainText('€302.08')

        // a failure leaves the name and the figures as they are
        await save(page).click()
        await field(page, 'Save calculation').fill(FLAT)
        await page.route(SAVED, (route) => route.fulfill({ status: 500 }))
        await save(page).last().click()
        await expect(
            page.getByText('The calculation could not be saved.'),
        ).toBeVisible()
        await expect(field(page, 'Save calculation')).toHaveValue(FLAT)
        await page.unroute(SAVED)
        await save(page).last().click()
        await expect(list(page)).toHaveText(FLAT)
        await expect(save(page)).toBeDisabled()

        // over the same one, now with two scenarios
        await button(page, 'Duplicate scenario').click()
        await field(page, 'Scenario name').fill('Cheaper')
        await field(page, 'Price').fill('140000')
        await expect(page.getByText('Unsaved changes')).toBeVisible()
        await save(page).click()
        await expect(page.getByText('Unsaved changes')).toHaveCount(0)

        // and as another one, which leaves the first as it was
        await field(page, 'Price').fill('300000')
        await button(page, 'Save as new').click()
        await field(page, 'Save calculation').fill(HOUSE)
        await page.keyboard.press('Enter')
        await expect(list(page)).toHaveText(HOUSE)

        await list(page).click()
        await expect(saved(page, FLAT)).toContainText('€140,000 · 2 scenarios')
        await expect(saved(page, FLAT)).toContainText(/€335\.\d\d\s*CoC/)
        await expect(saved(page, HOUSE)).toContainText('€300,000 · 2 scenarios')
        await saved(page, FLAT).getByRole('button').first().click()
        await expect(list(page)).toHaveText(FLAT)
        await expect(field(page, 'Price')).toHaveValue('140000')
        await expect(field(page, 'Scenario name')).toHaveValue('Cheaper')

        // changes over a saved one are still there, and still not saved in it
        await field(page, 'Price').fill('145000')
        await goTo(page, 'Transactions')
        await expect(page).toHaveURL(/\/transactions/)
        await goTo(page, 'Calculations')
        await expect(field(page, 'Price')).toHaveValue('145000')
        await expect(field(page, 'Scenario name')).toHaveValue('Cheaper')
        await expect(list(page)).toHaveText(FLAT)
        await expect(page.getByText('Unsaved changes')).toBeVisible()
        await list(page).click()
        await expect(saved(page, FLAT)).toContainText('€140,000 · 2 scenarios')
        await saved(page, FLAT).getByRole('button').first().click()
        await button(page, 'Discard').click()
        await expect(field(page, 'Price')).toHaveValue('140000')
        await expect(page.getByText('Unsaved changes')).toHaveCount(0)

        // asks before losing something
        await field(page, 'Price').fill('1')
        await list(page).click()
        await button(page, 'New calculation').click()
        await button(page, 'Cancel').click()
        await expect(field(page, 'Price')).toHaveValue('1')
        await list(page).click()
        await button(page, 'New calculation').click()
        await button(page, 'Discard').click()
        await expect(field(page, 'Price')).toHaveValue('')

        // flats saved apart, side by side
        for (const name of [FLAT, HOUSE]) {
            await list(page).click()
            await button(page, `Actions for ${name}`).click()
            await button(page, 'Add to the comparison').click()
        }
        await expect(
            page.getByRole('row').filter({ hasText: 'Money needed' }),
        ).toContainText(/€56,000.*€120,000/)

        await list(page).click()
        await button(page, `Actions for ${HOUSE}`).click()
        await button(page, 'Rename').click()
        await field(page, 'Rename').fill(`${HOUSE} 2`)
        await save(page).last().click()
        for (const name of [`${HOUSE} 2`, FLAT]) {
            await list(page).click()
            await button(page, `Actions for ${name}`).click()
            await button(page, 'Delete').click()
            // the one of the question, as the menu is still closing
            await button(page, 'Delete').last().click()
            await expect(button(page, 'Delete')).toHaveCount(0)
        }
        await expect(list(page)).toHaveCount(0)
        await expect(
            page.getByText('Save it to come back to it another day.'),
        ).toBeVisible()
    })

    test('brings back the savings with their results', async ({
        authenticatedPage: page,
    }) => {
        await goTo(page, 'Calculations')
        await expect(save(page)).toBeDisabled()
        await page.locator('#baseAmount').fill('10000')
        await page.locator('#years').fill('10')
        await button(page, 'Calculate').click()
        const total = page.getByText('Total contributions', { exact: true }).locator('..')
        await expect(total).toContainText('€60,000.00')

        await goTo(page, 'Transactions')
        await goTo(page, 'Calculations')
        await expect(page.locator('#years')).toHaveValue('10')
        await expect(total).toContainText('€60,000.00')

        await save(page).click()
        await field(page, 'Save calculation').fill(PLAN)
        await save(page).last().click()
        await expect(list(page)).toHaveText(PLAN)

        await list(page).click()
        await button(page, 'New calculation').click()
        await expect(page.locator('#years')).toHaveValue('')
        await expect(total).toHaveCount(0)

        await list(page).click()
        await expect(saved(page, PLAN)).toContainText(
            '€10,000 · 10 years · 1 scenario',
        )
        await saved(page, PLAN).getByRole('button').first().click()
        await expect(page.locator('#years')).toHaveValue('10')
        await expect(total).toContainText('€60,000.00')

        // changes over a saved one are still there, and still not saved in it
        await page.locator('#years').fill('20')
        await goTo(page, 'Transactions')
        await expect(page).toHaveURL(/\/transactions/)
        await goTo(page, 'Calculations')
        await expect(page.locator('#years')).toHaveValue('20')
        await expect(list(page)).toHaveText(PLAN)
        await expect(page.getByText('Unsaved changes')).toBeVisible()
        await list(page).click()
        await expect(saved(page, PLAN)).toContainText('€10,000 · 10 years')
        await saved(page, PLAN).getByRole('button').first().click()
        await button(page, 'Discard').click()
        await expect(page.locator('#years')).toHaveValue('10')

        // each calculator has its own ones
        await page.getByRole('tab', { name: 'Rental', exact: true }).click()
        await expect(list(page)).toHaveCount(0)
        await page.getByRole('tab', { name: 'Savings', exact: true }).click()
        await list(page).click()
        await button(page, `Actions for ${PLAN}`).click()
        await button(page, 'Delete').click()
        // the one of the question, as the menu is still closing
        await button(page, 'Delete').last().click()
        await expect(list(page)).toHaveCount(0)
        // what was on the screen is not deleted with it
        await expect(page.locator('#years')).toHaveValue('10')
    })
})
