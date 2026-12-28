import { useState } from "react"
import { cleanup, fireEvent, render, screen } from "@testing-library/react"
import { afterEach, describe, expect, it, vi } from "vitest"

vi.mock("@/components/ui/Sensitive", () => ({
  Sensitive: ({ children }: { children: React.ReactNode }) => (
    <span>{children}</span>
  ),
}))

import { RentalTaxFields } from "@/components/real-estate/RentalTaxFields"
import { RentalTaxResult } from "@/components/real-estate/RentalTaxResult"
import { I18nProvider } from "@/i18n"
import type { RentalReturns } from "@/types/rental"
import { defaultTaxSettings, type RentalTaxSettings } from "@/utils/rentalTax"

const onChange = vi.fn()

function Form({
  initial,
  isBuildingAmortized = false,
}: {
  initial: RentalTaxSettings
  isBuildingAmortized?: boolean
}) {
  const [settings, setSettings] = useState(initial)
  return (
    <I18nProvider>
      <RentalTaxFields
        settings={settings}
        onChange={next => {
          onChange(next)
          setSettings(next)
        }}
        hasBuildingAmortized={isBuildingAmortized}
      />
    </I18nProvider>
  )
}

const last = () => onChange.mock.lastCall![0] as RentalTaxSettings
const regime = () =>
  screen.getByLabelText("Kind of rental") as HTMLSelectElement

const openRules = () =>
  fireEvent.click(screen.getByRole("button", { name: /Adjust/ }))

describe("RentalTaxFields", () => {
  afterEach(() => {
    cleanup()
    onChange.mockClear()
  })

  it("says what the regime does without opening anything", () => {
    render(<Form initial={defaultTaxSettings("ES", null)} />)
    expect(regime().value).toBe("home")
    const adjust = screen.getByRole("button", { name: /Adjust/ })
    expect(adjust.getAttribute("aria-expanded")).toBe("false")
    expect(adjust.textContent).toContain(
      "Minus costs, interests, and depreciation · 50% of the profit tax-free",
    )
  })

  it("asks for the marginal rate only where there is not a fixed one", () => {
    render(<Form initial={defaultTaxSettings("IT", null)} />)
    const rate = screen.getByLabelText("Tax rate") as HTMLInputElement
    expect(rate.value).toBe("21")

    fireEvent.change(regime(), { target: { value: "ordinary" } })

    expect(screen.queryByLabelText("Tax rate")).toBeNull()
    expect(screen.getByLabelText("Your marginal tax rate")).toBeTruthy()
    expect(last()).toMatchObject({ rate: null, tax: { reduction_rate: 0.05 } })
  })

  it("becomes custom when a rule is changed, and keeps the rest", () => {
    render(<Form initial={defaultTaxSettings("ES", 0.37)} />)
    openRules()
    fireEvent.click(screen.getByRole("button", { name: "Interests" }))

    expect(regime().value).toBe("custom")
    expect(last()).toMatchObject({
      rate: 0.37,
      tax: {
        country: "ES",
        regime: null,
        deduct_costs: true,
        deduct_interests: false,
        reduction_rate: 0.5,
      },
    })
  })

  it("keeps the regime when only the building is described better", () => {
    render(<Form initial={defaultTaxSettings("ES", 0.37)} />)
    openRules()
    fireEvent.change(screen.getByLabelText("Building share"), {
      target: { value: "80" },
    })
    expect(regime().value).toBe("home")
    expect(last().tax.building_share).toBe(0.8)
  })

  it("lets the losses count or not, in the way of the country", () => {
    render(<Form initial={defaultTaxSettings("ES", 0.37)} />)
    openRules()
    const losses = screen.getByRole("switch", { name: /^Losses/ })
    expect(losses.getAttribute("aria-checked")).toBe("true")
    fireEvent.click(losses)
    expect(last().tax.losses).toBe("NOT_COMPENSATED")
    fireEvent.click(losses)
    expect(last().tax.losses).toBe("COMPENSATED_EXCEPT_INTERESTS")
  })

  it("deducts nothing while vacant in Spain, unless it is changed", () => {
    render(<Form initial={defaultTaxSettings("ES", 0.37)} />)
    openRules()
    const vacant = screen.getByRole("switch", { name: /vacant/ })
    expect(vacant.getAttribute("aria-checked")).toBe("false")
    fireEvent.click(vacant)
    expect(last().tax).toMatchObject({
      regime: null,
      deduct_while_vacant: true,
    })
  })

  it("says why the building is not amortized again", () => {
    render(
      <Form
        initial={defaultTaxSettings("ES", 0.37, { hasBuildingAmortized: true })}
        isBuildingAmortized
      />,
    )
    openRules()
    expect(screen.getByText(/already deducted/)).toBeTruthy()
    fireEvent.change(regime(), { target: { value: "homeOld" } })
    expect(last().tax.building_amortization_rate).toBeNull()
    fireEvent.change(screen.getByLabelText("Yearly depreciation"), {
      target: { value: "3" },
    })
    expect(screen.queryByText(/already deducted/)).toBeNull()
  })

  it("explains that the rent is not what Belgium taxes", () => {
    render(<Form initial={defaultTaxSettings("BE", null)} />)
    expect(screen.getByText(/cadastral income/)).toBeTruthy()
  })

  it("can be set by hand where the rules are not known", () => {
    render(<Form initial={defaultTaxSettings("PL", null)} />)
    expect(screen.queryByLabelText("Kind of rental")).toBeNull()
    expect(screen.getByText(/don't have the rules/)).toBeTruthy()
    openRules()
    fireEvent.click(screen.getByRole("button", { name: "Costs" }))
    expect(last().tax).toMatchObject({ country: "PL", deduct_costs: false })
  })
})

describe("RentalTaxResult", () => {
  afterEach(cleanup)

  const show = (changes: Partial<RentalReturns>) =>
    render(
      <I18nProvider>
        <RentalTaxResult
          returns={
            {
              income: 1000,
              tax: 55.5,
              tax_detail: {
                costs: 100,
                interests: 300,
                amortizations: 300,
                reduction: 150,
                base: 150,
              },
              ...changes,
            } as RentalReturns
          }
          settings={defaultTaxSettings("ES", 0.37)}
          currency="EUR"
          months={12}
        />
      </I18nProvider>,
    )
  const text = () => (document.body.textContent ?? "").replace(/\s/g, " ")

  it("goes from the rent to the tax", () => {
    show({})
    expect(text()).toMatch(/Tax per year.*666/)
    fireEvent.click(screen.getByRole("button"))
    expect(text()).toMatch(/Rent.*12,000.*Costs−.*1,200/)
    expect(text()).toMatch(/Tax-free part \(50%\)−.*1,800/)
    expect(text()).toMatch(/Taxable base.*1,800.*Rate applied37%/)
  })

  it("tells a saving from a payment", () => {
    show({ tax: -20 })
    expect(text()).toMatch(/Tax saved per year.*240/)
    fireEvent.click(screen.getByRole("button"))
    expect(text()).toContain("Only if you have other income")
  })
})
