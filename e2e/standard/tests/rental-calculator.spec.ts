import { expect, type Page } from '@playwright/test'
import { test } from '../fixtures/auth'

// where the taxes are paid while it is not set
test.use({ timezoneId: 'Europe/Madrid' })

const NAME = 'E2E Simulated Flat'
const CALCULATION = '**/api/v1/calculations/rental'

async function openCalculator(page: Page) {
    await page
        .getByRole('navigation')
        .getByRole('button', { name: 'Calculations', exact: true })
        .click()
    await page.getByRole('tab', { name: 'Rental', exact: true }).click()
}

const field = (page: Page, name: string) =>
    page.getByRole('textbox', { name, exact: true })

// the value of a figure while there is only one option
const figure = (page: Page, name: string) =>
    page.locator('dl > div').filter({ has: page.getByText(name, { exact: true }) })

const row = (page: Page, name: string) =>
    page.getByRole('row').filter({ hasText: name })

test.describe('Rental calculator', () => {
    test('compares options, finds the price for a target and creates the property', async ({
        authenticatedPage: page,
    }) => {
        await openCalculator(page)
        await expect(
            page.getByText('Enter the price and the rent'),
        ).toBeVisible()
        await expect(
            page.getByRole('button', { name: 'Create property' }),
        ).toBeDisabled()

        // 10% of expenses, 80% financed at 3% in 30 years: 505.92 a month
        await field(page, 'Price').fill('150000')
        await field(page, 'Monthly rent').fill('900')
        await field(page, 'Yearly costs').fill('1200')
        await field(page, 'Financed').fill('80')
        await field(page, 'Term').fill('30')
        await expect(figure(page, 'Money needed')).toContainText('€45,000')
        await expect(figure(page, 'Loan installment')).toContainText('€505.92')
        await expect(figure(page, 'Monthly cashflow')).toContainText('€294.08')
        await expect(figure(page, 'Gross yield')).toContainText('7.20%')
        await expect(figure(page, 'CoC').first()).toContainText('7.84%')

        // the price and the rent that give 10% with everything else as it is
        await field(page, 'For a CoC of').fill('10')
        await expect(figure(page, 'Maximum price')).toContainText('€136,220')
        await expect(figure(page, 'Minimum monthly rent')).toContainText(
            '€980.92',
        )

        // the same loan written as an amount
        await page.getByRole('button', { name: 'Financed: change to €' }).click()
        await expect(field(page, 'Financed')).toHaveValue('120000')
        await expect(figure(page, 'Loan installment')).toContainText('€505.92')

        // a term that cannot be, and the backend failing
        await field(page, 'Term').fill('0')
        await expect(page.getByText('Between 1 and 50')).toBeVisible()
        await expect(figure(page, 'Monthly cashflow')).toContainText('N/A')
        await page.route(CALCULATION, (route) => route.fulfill({ status: 500 }))
        await field(page, 'Term').fill('30')
        await expect(figure(page, 'Monthly cashflow')).toContainText('N/A')
        await expect(
            page.getByRole('button', { name: 'Create property' }),
        ).toBeDisabled()
        await page.unroute(CALCULATION)
        await field(page, 'Fixed interest rate').fill('3.0')
        await field(page, 'Fixed interest rate').fill('3')
        await field(page, 'Price').fill('150001')
        await field(page, 'Price').fill('150000')
        await expect(figure(page, 'Monthly cashflow')).toContainText('€294.08')

        // a new option starts empty, and once filled it can be emptied again
        await page.getByRole('button', { name: 'Add scenario' }).click()
        await expect(field(page, 'Price')).toHaveValue('')
        await expect(
            page.getByRole('button', { name: 'Duplicate scenario' }),
        ).toHaveCount(0)
        await field(page, 'Price').fill('90000')
        await field(page, 'Scenario name').fill('Another flat')
        await page.getByRole('button', { name: 'Clear scenario' }).click()
        await expect(field(page, 'Price')).toHaveValue('')
        await expect(field(page, 'Scenario name')).toHaveValue('')
        await expect(row(page, 'Loan installment')).toContainText('€505.92')
        await page.getByRole('button', { name: 'Remove scenario' }).click()
        await expect(field(page, 'Price')).toHaveValue('150000')

        // a duplicate has the same figures, and changing it leaves the first
        await page.getByRole('button', { name: 'Duplicate scenario' }).click()
        await field(page, 'Fixed interest rate').fill('4')
        await expect(row(page, 'Loan installment')).toContainText(
            /€505\.92.*€572\.90/,
        )
        await expect(row(page, 'Monthly cashflow')).toContainText(
            /€294\.08.*€227\.10/,
        )
        await expect(row(page, 'Maximum price')).toContainText('€1')
        await field(page, 'Scenario name').fill('Other bank')
        await expect(
            page.getByRole('columnheader', { name: 'Other bank' }),
        ).toBeVisible()

        // what was typed is still there after using the other calculator
        await page.getByRole('tab', { name: 'Savings', exact: true }).click()
        await expect(field(page, 'Price')).toBeHidden()
        await page.getByRole('tab', { name: 'Rental', exact: true }).click()
        await expect(field(page, 'Fixed interest rate')).toHaveValue('4')

        await page.getByRole('button', { name: 'Year by year' }).click()
        await expect(
            page.getByRole('columnheader', { name: 'Profit if sold' }),
        ).toBeVisible()

        await page.getByRole('button', { name: 'Remove scenario' }).click()
        await expect(field(page, 'Fixed interest rate')).toHaveValue('3')
        await expect(figure(page, 'Monthly cashflow')).toContainText('€294.08')

        // the property is saved with the installment that was worked out
        await page.getByRole('button', { name: 'Create property' }).click()
        const form = page.locator('.fixed.inset-0').last()
        await form.getByPlaceholder('Property name').fill(NAME)
        await form.getByRole('button', { name: 'Save', exact: true }).click()
        await expect(page).toHaveURL(/\/real-estate$/)
        await expect(page.getByRole('heading', { name: NAME })).toBeVisible()
        await expect(
            page
                .getByText('Monthly Cashflow', { exact: true })
                .first()
                .locator('..'),
        ).toContainText('+€294.08')

        // and a saved property is a starting point for a simulation
        await openCalculator(page)
        await page.getByRole('button', { name: 'Clear scenario' }).click()
        await page.getByRole('button', { name: 'Load a property' }).click()
        await page.getByRole('button', { name: NAME, exact: true }).click()
        await expect(field(page, 'Price')).toHaveValue('150000')
        await expect(field(page, 'Financed')).toHaveValue('120000')
        await expect(figure(page, 'Monthly cashflow')).toContainText('€294.08')

        await page
            .getByRole('navigation')
            .getByRole('button', { name: 'My Assets', exact: true })
            .click()
        await page
            .getByRole('heading', { name: 'Real Estate', exact: true })
            .click()
        await page.locator('button:has(svg.lucide-trash-2)').first().click()
        await page.getByRole('button', { name: 'Confirm', exact: true }).click()
        await expect(page.getByRole('heading', { name: NAME })).toHaveCount(0)
    })

    test('adds loans and a pledge, and combines ways of financing it', async ({
        authenticatedPage: page,
    }) => {
        await openCalculator(page)
        await field(page, 'Price').fill('150000')
        await field(page, 'Monthly rent').fill('900')
        await field(page, 'Yearly costs').fill('1200')
        // 70% at 3% in 25 years unless something else is asked for
        await expect(figure(page, 'Loan installment')).toContainText('€497.92')

        await page.getByRole('button', { name: 'Any pledged assets?' }).click()
        await field(page, 'Pledged assets').fill('20000')
        await expect(figure(page, 'Locked as security')).toContainText(
            '€20,000',
        )

        // 200.79 a month more, instead of 15,000 of own money
        await page.getByRole('button', { name: 'Add another loan' }).click()
        await field(page, 'Another loan').fill('15000')
        await field(page, 'Fixed interest rate').last().fill('6.5')
        await field(page, 'Term').last().fill('8')
        await expect(figure(page, 'Money needed')).toContainText('€45,000')
        await expect(figure(page, 'Loan installment')).toContainText('€698.72')
        await expect(figure(page, 'Monthly cashflow')).toContainText('€101.28')

        // nothing about the buyer until it is asked for
        await expect(page.getByText('Debt ratio', { exact: true })).toHaveCount(
            0,
        )
        await page.getByRole('button', { name: 'More options' }).click()
        await field(page, 'Monthly net income').fill('2800')
        await field(page, 'Installments you already pay').fill('300')
        await expect(figure(page, 'Debt ratio')).toContainText('30.73%')
        await expect(figure(page, 'Debt ratio without the rent')).toContainText(
            '35.67%',
        )

        // three mortgages, three terms, with and without the other loan
        await page
            .getByRole('button', { name: 'Combine financing options' })
            .click()
        await expect(
            page.getByRole('button', { name: /^\d+% at 3%.*€[\d,.]+\s*\w*$/ }),
        ).toHaveCount(18)
        await expect(
            page.getByRole('button', {
                name: /^70% at 3%, 25 years \+ €15,000.*€101$/,
                pressed: true,
            }),
        ).toBeVisible()
        await page
            .getByRole('button', { name: /^80% at 3%, 30 years\s+€294$/ })
            .click()
        const compared = page.getByRole('table').last().locator('tbody tr')
        await expect(compared).toHaveCount(3)
        await expect(compared.nth(1)).toContainText('€101.28')
        await expect(compared.nth(2)).toContainText('€505.92')

        // the same options by the money they need, and the chosen ones by year
        await page.getByRole('tab', { name: 'Map', exact: true }).click()
        await page
            .getByRole('button', { name: '60% at 3%, 30 years', exact: true })
            .click()
        await expect(compared).toHaveCount(4)
        await page.route(CALCULATION, (route) => route.fulfill({ status: 500 }))
        await page.getByRole('tab', { name: 'Over time', exact: true }).click()
        await expect(page.getByText('N/A', { exact: true }).last()).toBeVisible()
        await page.getByRole('tab', { name: 'Map', exact: true }).click()
        await page.unroute(CALCULATION)
        await page.getByRole('tab', { name: 'Over time', exact: true }).click()
        await expect(page.getByRole('img', { name: 'Cashflow' })).toBeVisible()
        await page.getByRole('button', { name: 'IRR', exact: true }).click()
        await expect(
            page.getByRole('img', { name: 'IRR' }).locator('.recharts-line'),
        ).toHaveCount(5)

        await page.getByRole('tab', { name: 'Table', exact: true }).click()
        const rows = page.getByRole('table').first().locator('tbody tr')
        await expect(rows).toHaveCount(19)
        await expect(rows.nth(0)).toContainText('Without a loan')
        await expect(rows.nth(1)).toContainText('60% at 3%, 30 years')
        await page.getByRole('button', { name: 'Needed' }).click()
        await expect(rows.nth(0)).toContainText('Without a loan')
        await expect(rows.nth(1)).toContainText(/80% at 3%.*€15,000|€30,000/)
        await page
            .getByRole('switch', { name: 'Only within my limits' })
            .click()
        await expect(page.getByText('Outside your limits')).toHaveCount(0)

        // the same table on all the screen, with its order and its options
        const within = await rows.count()
        const fullScreen = page.getByRole('dialog', {
            name: 'Combine financing options',
        })
        await page.getByRole('button', { name: 'Expand', exact: true }).click()
        const fullRows = fullScreen.locator('tbody tr')
        await expect(fullRows).toHaveCount(within)
        await expect(fullRows.nth(1)).toContainText('80% at 3%')
        await fullScreen.getByRole('button', { name: 'Options' }).click()
        await fullScreen
            .getByRole('button', { name: '20', exact: true })
            .click()
        await expect(
            fullScreen.getByRole('button', { name: /at 3%, 20 years/ }),
        ).toHaveCount(0)
        await page.keyboard.press('Escape')
        await expect(fullScreen).toHaveCount(0)
        await expect(
            page.getByRole('button', { name: /at 3%, 20 years/ }),
        ).toHaveCount(0)
        await expect(
            page.getByRole('button', {
                name: '70% at 3%, 30 years',
                exact: true,
            }),
        ).toBeVisible()

        await page.getByRole('button', { name: 'Expand', exact: true }).click()
        await fullScreen
            .getByRole('button', { name: '70% at 3%, 30 years', exact: true })
            .click()
        await expect(fullScreen).toHaveCount(0)
        await expect(
            page.getByRole('columnheader', { name: '70% at 3%, 30 years' }),
        ).toBeVisible()
        await expect(field(page, 'Term').first()).toHaveValue('30')
    })

    test('estimates the taxes with the rules of the country', async ({
        authenticatedPage: page,
    }) => {
        await openCalculator(page)
        await field(page, 'Price').fill('150000')
        await field(page, 'Monthly rent').fill('900')
        await field(page, 'Yearly costs').fill('1200')

        const section = page.getByRole('button', { name: /^Taxes/ })
        const tax = page.getByRole('button', { name: /^Tax per year/ })
        await expect(section).toContainText('Add your rate')
        await section.click()
        await expect(tax).toHaveCount(0)

        // half of 10,800 less costs, interests and 3% of the building
        await field(page, 'Your marginal tax rate').fill('36')
        await expect(tax).toContainText('€715.50')

        // a flat 21% of the rent, or of what is left when the costs count
        await page.getByTestId('country-select').click()
        await page.getByTestId('country-option-IT').click()
        await expect(field(page, 'Tax rate')).toHaveValue('21')
        await expect(tax).toContainText('€2,268.00')
        await page.getByRole('button', { name: /Adjust/ }).click()
        await page.getByRole('button', { name: 'Costs', exact: true }).click()
        await expect(tax).toContainText('€2,016.00')
        await expect(page.getByLabel('Kind of rental')).toHaveValue('custom')
        await section.click()
        await expect(section).toContainText('€2,016.00 a year')
    })
})
