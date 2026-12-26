import { expect, type Page } from '@playwright/test'
import { test } from '../fixtures/auth'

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
        await field(page, 'Interest').fill('3.0')
        await field(page, 'Interest').fill('3')
        await field(page, 'Price').fill('150001')
        await field(page, 'Price').fill('150000')
        await expect(figure(page, 'Monthly cashflow')).toContainText('€294.08')

        // a second option starts as a copy, and changing it leaves the first
        await page
            .getByRole('button', { name: 'Compare another option' })
            .click()
        await field(page, 'Interest').fill('4')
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
        await expect(field(page, 'Interest')).toHaveValue('4')

        await page.getByRole('button', { name: 'Year by year' }).click()
        await expect(
            page.getByRole('columnheader', { name: 'Profit if sold' }),
        ).toBeVisible()

        await page.getByRole('button', { name: 'Remove scenario' }).click()
        await expect(field(page, 'Interest')).toHaveValue('3')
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
})
