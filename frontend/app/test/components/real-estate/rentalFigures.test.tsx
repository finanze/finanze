import {
  cleanup,
  fireEvent,
  render,
  screen,
  within,
} from "@testing-library/react"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"

vi.mock("@/components/ui/Sensitive", () => ({
  Sensitive: ({ children }: { children: React.ReactNode }) => (
    <span>{children}</span>
  ),
}))

import { RealEstateStats } from "@/components/real-estate/RealEstateStats"
import { RentalCashflow } from "@/components/real-estate/RentalCashflow"
import { VacancyToggle } from "@/components/real-estate/VacancyToggle"
import { COUNT_VACANCY_KEY, setCountVacancy } from "@/hooks/useCountVacancy"
import { I18nProvider } from "@/i18n"
import type { RentalAnalysis, RentalReturns } from "@/types/rental"
import { customTax } from "@/utils/rentalTax"

const returns = (changes: Partial<RentalReturns> = {}): RentalReturns => ({
  income: 1000,
  cashflow: 310,
  tax_deductible: 500,
  taxable_base: 500,
  tax: 150,
  tax_detail: {
    costs: 90,
    interests: 325,
    amortizations: 85,
    reduction: 0,
    base: 500,
  },
  net_cashflow: 160,
  roi: 0.0552,
  coc: 0.0641,
  coc_with_amortization: 0.1366,
  net_coc: 0.0331,
  roe: 0.0531,
  debt_coverage: 1.52,
  payback_months: 362.5,
  payback_months_without_growth: null,
  ...changes,
})

const analysis = (changes: Partial<RentalAnalysis> = {}): RentalAnalysis => ({
  total_cost: 198000,
  financed: 140000,
  own_capital: 58000,
  market_value: 200000,
  debt: 130000,
  equity: 70000,
  costs: 90,
  loan_payments: 600,
  interests: 325,
  total_expenses: 690,
  full_occupancy: returns(),
  gross_yield: 0.0667,
  vacancy_rate: 0.05,
  vacancy_loss: 50,
  with_vacancy: returns({ income: 950, cashflow: 260, coc: 0.0538 }),
  projection: null,
  targets: null,
  pledged: 0,
  loans: [],
  affordability: null,
  financings: [],
  ...changes,
})

const show = (ui: React.ReactNode) => render(<I18nProvider>{ui}</I18nProvider>)

const stats = (
  props: Partial<React.ComponentProps<typeof RealEstateStats>> = {},
) => (
  <RealEstateStats
    currency="EUR"
    isRented
    analysis={analysis()}
    taxSettings={{ tax: customTax("ES"), rate: 0.3 }}
    {...props}
  />
)

const text = (container: HTMLElement) =>
  (container.textContent ?? "").replace(/\s/g, " ")

describe("rental figures", () => {
  beforeEach(() => setCountVacancy(false))
  afterEach(cleanup)

  it("leaves the vacancy out until it is counted, in every place at once", () => {
    const { container } = show(
      <>
        <div data-testid="card">
          <RentalCashflow analysis={analysis()} currency="EUR" />
        </div>
        {stats()}
      </>,
    )
    const card = within(screen.getByTestId("card"))
    expect(card.getByText(/310/)).toBeTruthy()
    expect(text(container)).toContain("6.41%")
    // the effect is announced before counting it
    expect(text(container)).toMatch(/Vacancy 5%-?.?50/)

    fireEvent.click(screen.getByRole("switch"))

    expect(card.getByText(/260/)).toBeTruthy()
    expect(text(container)).toContain("5.38%")
    expect(text(container)).not.toContain("6.41%")
    expect(localStorage.getItem(COUNT_VACANCY_KEY)).toBe("true")
  })

  it("keeps the figures of properties without a vacancy rate", () => {
    setCountVacancy(true)
    show(
      <RentalCashflow
        analysis={analysis({ with_vacancy: null, vacancy_rate: null })}
        currency="EUR"
      />,
    )
    expect(screen.getByText(/310/)).toBeTruthy()
  })

  it("offers no toggle in the panel without a vacancy rate", () => {
    show(stats({ analysis: analysis({ with_vacancy: null }) }))
    expect(screen.queryByRole("switch")).toBeNull()
  })

  it("can be labelled for a whole list", () => {
    show(<VacancyToggle />)
    expect(screen.getByLabelText("Count vacancy")).toBeTruthy()
  })

  it("shows amounts by month or by year, and never changes the ratios", () => {
    const { container } = show(stats())
    expect(text(container)).toContain("363 months (~30.2 years)")

    fireEvent.click(screen.getByText("Annual"))

    expect(text(container)).toContain("12,000")
    expect(text(container)).toContain("3,720")
    expect(text(container)).toContain("8,280")
    expect(text(container)).toContain("6.41%")
  })

  it("marks as not available the ratios over no own capital", () => {
    const { container } = show(
      stats({
        analysis: analysis({
          own_capital: 0,
          full_occupancy: returns({
            coc: null,
            coc_with_amortization: null,
            net_coc: null,
            payback_months: null,
          }),
        }),
      }),
    )
    expect(text(container)).toContain("CoCN/A")
    expect(text(container)).toContain("5.52%")
  })

  it("shows only capital and expenses of a property that is not rented", () => {
    const { container } = show(stats({ isRented: false }))
    expect(text(container)).toContain("690")
    expect(text(container)).not.toContain("ROI")
    expect(screen.queryByRole("switch")).toBeNull()
  })

  it("does not invent figures when there is no analysis", () => {
    const { container } = show(
      <>
        <RentalCashflow analysis={null} currency="EUR" />
        {stats({ analysis: null })}
      </>,
    )
    expect(text(container)).toContain("N/A")
    expect(text(container)).not.toMatch(/€\s?0|NaN/)
  })
})
