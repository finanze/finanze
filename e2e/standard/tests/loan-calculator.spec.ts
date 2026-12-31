import { expect, type Page } from '@playwright/test'
import { test } from '../fixtures/auth'
import { TEST_PASSWORD } from '../helpers/constants'
import { sessionHeaders } from '../helpers/session'

const CALCULATION = '**/api/v1/calculations/loan'
const NAME = 'E2E Mortgage'
const LOAN = 'E2E Home loan'
const BANK = 'E2E Loan Bank'

const goTo = (page: Page, section: string) =>
    page
        .getByRole('navigation')
        .getByRole('button', { name: section, exact: true })
        .click()

async function openCalculator(page: Page) {
    await goTo(page, 'Calculations')
    await page.getByRole('tab', { name: 'Loan', exact: true }).click()
}

const field = (page: Page, name: string) =>
    page.getByRole('textbox', { name, exact: true })

// the one of the loan goes before the ones of the repayments
const amount = (page: Page) => field(page, 'Amount').first()

const button = (page: Page, name: string) =>
    page.getByRole('button', { name, exact: true })

const view = (page: Page, name: string) =>
    page.getByRole('tab', { name, exact: true })

const figure = (page: Page, name: string) =>
    page
        .locator('dl > div')
        .filter({ has: page.getByText(name, { exact: true }) })

const chart = (page: Page, name: string | RegExp) =>
    page.getByRole('img', { name })

const list = (page: Page) =>
    page.locator(
        'button[aria-haspopup="dialog"]:has(.lucide-folder-open):visible',
    )

test.describe('Loan calculator', () => {
    test('shows the loan installment by installment, and what goes wrong', async ({
        authenticatedPage: page,
    }) => {
        await openCalculator(page)
        await expect(page.getByText('Type how much you borrow')).toBeVisible()

        await amount(page).fill('150000')
        await expect(figure(page, 'Monthly Installment')).toContainText(
            '€711.32',
        )
        await expect(figure(page, 'Interest')).toContainText('€63,395')
        await expect(figure(page, 'You pay in total')).toContainText('€213,395')
        await expect(figure(page, 'Last installment')).toContainText(
            '300 installments',
        )

        // the loan alone, with what is paid each month
        await expect(view(page, 'Installments')).toHaveAttribute(
            'aria-selected',
            'true',
        )
        await expect(chart(page, 'What you pay in each installment')).toHaveCount(
            1,
        )
        await expect(view(page, 'Worth it?')).toHaveCount(0)
        await chart(page, 'What you pay in each installment').hover({
            position: { x: 80, y: 120 },
        })
        await expect(page.getByText('Left to pay')).toBeVisible()
        await button(page, 'Amortization schedule').click()
        await expect(
            page.getByRole('row').filter({ hasText: '8,536' }).first(),
        ).toBeVisible()

        // the same amount from the price and the down payment
        await button(page, 'Making a down payment?').click()
        await expect(field(page, 'Price')).toHaveValue('187500')
        await field(page, 'Down payment').fill('10')
        await expect(page.getByText('You borrow €168,750')).toBeVisible()
        await button(page, 'No down payment').click()
        await expect(amount(page)).toHaveValue('168750')
        await amount(page).fill('150000')

        // four installments a year
        await page
            .getByRole('combobox', { name: 'Frequency' })
            .selectOption({ label: 'Quarterly' })
        await expect(figure(page, 'Last installment')).toContainText(
            '100 installments',
        )
        await page
            .getByRole('combobox', { name: 'Frequency' })
            .selectOption({ label: 'Monthly' })
        await expect(figure(page, 'Monthly Installment')).toContainText(
            '€711.32',
        )

        // a term that cannot be, and the backend failing
        await field(page, 'Term').fill('51')
        await expect(page.getByText('Between 0 and 50')).toBeVisible()
        await expect(page.getByText('Fill in the loan details')).toBeVisible()
        await page.route(CALCULATION, (route) => route.fulfill({ status: 500 }))
        await field(page, 'Term').fill('20')
        await expect(
            page.getByText('The loan could not be calculated.'),
        ).toBeVisible()
        await page.unroute(CALCULATION)
        await field(page, 'Term').fill('25')
        await expect(figure(page, 'Monthly Installment')).toContainText(
            '€711.32',
        )

        // an installment that does not pay the interests, and one that does
        await button(page, 'Already know the installment?').click()
        await field(page, 'Installment').fill('300')
        await expect(
            page
                .getByText(
                    'With that installment the loan is not paid off in 50 years.',
                )
                .first(),
        ).toBeVisible()
        await field(page, 'Installment').fill('1000')
        await expect(figure(page, 'Monthly Installment')).toContainText(
            '€1,000.00',
        )
        await expect(figure(page, 'Last installment')).toContainText(
            '189 installments',
        )
    })

    test('pays the loan back in other ways', async ({
        authenticatedPage: page,
    }) => {
        await openCalculator(page)
        await amount(page).fill('150000')
        const way = page.getByRole('combobox', { name: 'How it is paid back' })

        // the same principal each time, so the installment goes down
        await way.selectOption('CONSTANT_PRINCIPAL')
        await expect(figure(page, 'Monthly Installment')).toContainText(
            '€875.00',
        )
        await expect(page.getByText('€501.25 at the end')).toBeVisible()

        // only interests in the first year
        await button(page, 'Paying only interest at first?').click()
        await expect(figure(page, 'Monthly Installment')).toContainText(
            '€375.00',
        )
        await expect(page.getByText(/€895\.83 from/)).toBeVisible()

        // only interests until the end
        await way.selectOption('INTEREST_ONLY')
        await expect(figure(page, 'Interest')).toContainText('€112,500')
        await expect(
            page.getByText('You pay back €150,000 with the last one'),
        ).toBeVisible()
        await button(page, 'Early repayments').click()
        await button(page, 'Add a repayment').click()
        await expect(
            page.getByRole('row').filter({ hasText: '· installment' }),
        ).toContainText('€37.50 less')
        await expect(button(page, 'Shorter term')).toHaveCount(0)

        // the table of amounts and dates follows what can be lowered
        await view(page, 'How much and when').click()
        await expect(
            page.getByRole('button', { name: /€9,863/ }),
        ).toBeVisible()
        await expect(view(page, 'Lower installment')).toHaveCount(0)
        await way.selectOption('CONSTANT_INSTALLMENT')
        await expect(
            page.getByRole('button', { name: /€12,582/ }),
        ).toBeVisible()
        await view(page, 'Lower installment').click()
        await expect(
            page.getByRole('button', { name: /€5,485/ }),
        ).toBeVisible()
    })

    test('compares repayments, and saves them to come back', async ({
        authenticatedPage: page,
    }) => {
        await openCalculator(page)
        await amount(page).fill('150000')
        await expect(figure(page, 'Interest')).toContainText('€63,395')

        // a tenth of the loan after three years, to end sooner or to pay less
        await button(page, 'Early repayments').click()
        await button(page, 'Add a repayment').click()
        const row = (name: string) =>
            page.getByRole('row').filter({ hasText: name })
        await expect(row('· term')).toContainText('€12,582')
        await expect(row('· term')).toContainText(
            '3 years and 2 months sooner',
        )
        await button(page, 'Compare with a lower installment').click()
        await expect(row('· installment')).toContainText('€5,485')
        await expect(row('· installment')).toContainText('€633.42')
        await expect(chart(page, /What you pay in each installment/)).toHaveCount(
            3,
        )
        await view(page, 'Debt').click()
        await expect(chart(page, 'Debt')).toBeVisible()

        // it is worth it or not depending on what the money would yield
        await view(page, 'Worth it?').click()
        await expect(page.getByText('Better to repay').first()).toBeVisible()
        await page.getByRole('slider').focus()
        await page.keyboard.press('End')
        await expect(page.getByText('Better to invest it')).toHaveCount(2)

        // another amount and date, from the ones that are suggested
        await view(page, 'How much and when').click()
        await page.getByRole('button', { name: /€5,070/ }).click()
        await expect(row('€5,000 in')).toContainText('€5,070')

        // the fee is taken off from what is saved
        await field(page, 'Early repayment fee').fill('1')
        await expect(row('€5,000 in')).toContainText('€5,020')
        await expect(row('€5,000 in')).toContainText('After a €50 fee')

        await button(page, 'Save').click()
        await field(page, 'Save calculation').fill(NAME)
        await button(page, 'Save').last().click()
        await expect(list(page)).toHaveText(NAME)
        await list(page).click()
        await button(page, 'New calculation').click()
        await expect(amount(page)).toHaveValue('')
        await expect(page.getByText('Type how much you borrow')).toBeVisible()

        await list(page).click()
        const saved = page.getByRole('listitem').filter({ hasText: NAME })
        await expect(saved).toContainText('€150,000 · 3 scenarios')
        await expect(saved).toContainText('€711.32')
        await saved.getByRole('button').first().click()
        await expect(amount(page)).toHaveValue('150000')
        await expect(row('€5,000 in')).toContainText('€5,020')

        await list(page).click()
        await button(page, `Actions for ${NAME}`).click()
        await button(page, 'Delete').click()
        // the one of the question, as the menu is still closing
        await button(page, 'Delete').last().click()
        await expect(list(page)).toHaveCount(0)
    })

    test('starts from a loan of the user', async ({
        authenticatedPage: page,
        backend,
    }) => {
        const nextMonth = new Date()
        nextMonth.setMonth(nextMonth.getMonth() + 1, 1)
        const next = nextMonth.toISOString().slice(0, 10)
        const year = nextMonth.getFullYear()
        const positions = `${backend.backendUrl}/api/v1/data/manual/positions`
        const created = await page.request.post(positions, {
            headers: await sessionHeaders(page),
            data: {
                new_entity_name: BANK,
                products: {
                    LOAN: {
                        entries: [
                            {
                                name: LOAN,
                                type: 'MORTGAGE',
                                currency: 'EUR',
                                current_installment: 660,
                                interest_rate: 0.025,
                                interest_type: 'FIXED',
                                loan_amount: 180000,
                                principal_outstanding: 142000,
                                creation: `${year - 5}${next.slice(4)}`,
                                maturity: `${year + 20}${next.slice(4)}`,
                                next_payment_date: next,
                                installment_frequency: 'MONTHLY',
                            },
                        ],
                    },
                },
            },
        })
        expect(created.ok()).toBe(true)

        // the positions are read when entering
        await button(page, 'Logout').click()
        await page
            .locator('button.text-red-500', { hasText: 'Logout' })
            .click()
        await page.locator('#password').fill(TEST_PASSWORD)
        await page.locator('button[type="submit"]').click()
        await expect(
            page.getByRole('heading', { name: 'Summary' }),
        ).toBeVisible()

        await openCalculator(page)
        await amount(page).fill('150000')
        await button(page, 'Load a loan').click()
        await page.getByRole('button', { name: LOAN }).click()
        // what was typed is only lost if the user says so
        await button(page, 'Cancel').click()
        await expect(amount(page)).toHaveValue('150000')
        await button(page, 'Load a loan').click()
        await page.getByRole('button', { name: LOAN }).click()
        await button(page, 'Discard').click()
        await expect(amount(page)).toHaveValue('142000')
        await expect(field(page, 'Interest rate')).toHaveValue('2.5')
        await expect(field(page, 'Term')).toHaveValue('241')
        await expect(figure(page, 'Last installment')).toContainText(
            String(year + 20),
        )

        // or from the loan itself, over what was only brought
        await goTo(page, 'Banking')
        await button(page, 'Simulate a repayment').click()
        await expect(view(page, 'Installments')).toBeVisible()
        await expect(amount(page)).toHaveValue('142000')
        await button(page, 'Add a repayment').click()
        await expect(view(page, 'Worth it?')).toBeVisible()

        const { entity_id } = await created.json()
        const removed = await page.request.post(positions, {
            headers: await sessionHeaders(page),
            data: { entity_id, products: { LOAN: { entries: [] } } },
        })
        expect(removed.ok()).toBe(true)
    })
})
