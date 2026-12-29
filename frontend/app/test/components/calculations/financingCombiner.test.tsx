import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"

const calculateRental = vi.hoisted(() => vi.fn())
vi.mock("@/services/api", () => ({ calculateRental }))
vi.mock("@/components/ui/Sensitive", () => ({
  Sensitive: ({ children }: { children: React.ReactNode }) => <>{children}</>,
}))
vi.mock("@/context/DataDisplayModeContext", () => ({
  useDataDisplayMode: () => ({ mode: "NORMAL" }),
}))

import { useState } from "react"

import { FinancingCombiner } from "@/components/calculations/rental/FinancingCombiner"
import { I18nProvider } from "@/i18n"
import type {
  RentalCalculationRequest,
  RentalLoanRequest,
} from "@/types/rental"
import type { FinancingMix } from "@/utils/rentalCalculation"
import { DEFAULT_BUYER, DEFAULT_INPUTS } from "@/utils/rentalScenario"

const PRICE = 100000

/** 1,000 a month less 10 for each year that is missing until 40. */
const analyze = (
  [loan]: RentalLoanRequest[],
  { buyer, projection }: RentalCalculationRequest,
) => {
  const financed = PRICE * (loan?.financed_rate ?? 0)
  const cashflow = loan
    ? 1000 - (40 - loan.years!) * 10 - financed / 1000
    : 1000
  const ownCapital = PRICE - financed
  const cashLeft = (buyer?.available_cash ?? 0) - ownCapital
  return {
    own_capital: ownCapital,
    loan_payments: loan ? 500 : 0,
    pledged: 0,
    full_occupancy: {
      cashflow,
      coc: (cashflow * 12) / ownCapital,
      tax: null,
      debt_coverage: 1.5,
      payback_months: 120,
    },
    with_vacancy: null,
    affordability: buyer && {
      debt_ratio: null,
      cash_left: cashLeft,
      within_limits: cashLeft >= 0,
    },
    projection: projection && {
      periods: [{ net_cashflow: cashflow * 12, profit: 1 }],
      profit: cashflow * 100,
      cash_to_add: 0,
      irr: 0.05,
      yearly_returns: projection.yearly_returns
        ? [{ coc: 0.1, irr: -0.5 }]
        : null,
    },
  }
}

const INPUTS = { ...DEFAULT_INPUTS, price: String(PRICE), rent: "1000" }

type CombinerProps = Partial<React.ComponentProps<typeof FinancingCombiner>>

// what the calculator keeps of each mix
function WithMixes({ mixId = "flat", ...props }: CombinerProps) {
  const [mixes, setMixes] = useState<Record<string, FinancingMix>>({})
  return (
    <FinancingCombiner
      mixId={mixId}
      mix={mixes[mixId]}
      onMixChange={mix => setMixes({ ...mixes, [mixId]: mix })}
      name="Flat"
      inputs={INPUTS}
      buyer={DEFAULT_BUYER}
      currency="EUR"
      canOpen
      onOpen={vi.fn()}
      {...props}
    />
  )
}

const combiner = (props: CombinerProps) => (
  <I18nProvider>
    <WithMixes {...props} />
  </I18nProvider>
)

const show = async (props: Parameters<typeof combiner>[0] = {}) => {
  const { rerender } = render(combiner(props))
  fireEvent.click(
    screen.getByRole("button", { name: /^Combine financing options/ }),
  )
  await screen.findByRole("tab", { name: "Grid" })
  return (changes: typeof props) => rerender(combiner(changes))
}

// its box or its point, which come before the table with the chosen ones
const option = (name: string) =>
  screen.getAllByRole("button", { name: new RegExp(`^${name}`) })[0]
const choose = (name: string) => fireEvent.click(option(name))
const changeTo = (view: string) =>
  fireEvent.mouseDown(screen.getByRole("tab", { name: view }))
const rowsOfTable = () =>
  within(screen.getAllByRole("table").at(-1)!)
    .getAllByRole("rowheader")
    .map(row => row.textContent)

describe("FinancingCombiner", () => {
  beforeEach(() => {
    calculateRental.mockReset()
    calculateRental.mockImplementation(
      async (request: RentalCalculationRequest) => ({
        ...analyze(request.loans, request),
        financings: request.financings?.map(loans => analyze(loans, request)),
      }),
    )
  })
  afterEach(cleanup)

  it("starts with the option of the scenario and compares up to three", async () => {
    await show()
    expect(option("70% at 3%, 25 years").getAttribute("aria-pressed")).toBe(
      "true",
    )
    expect(rowsOfTable()).toEqual(["Without a loan", "170% at 3%, 25 years"])

    choose("60% at 3%, 20 years")
    choose("80% at 3%, 30 years")
    choose("60% at 3%, 30 years")
    expect(rowsOfTable()).toEqual([
      "Without a loan",
      "170% at 3%, 25 years",
      "260% at 3%, 20 years",
      "360% at 3%, 30 years",
    ])

    // the rest keep their number, and the next one takes the free place
    choose("70% at 3%, 25 years")
    expect(rowsOfTable()).toEqual([
      "Without a loan",
      "260% at 3%, 20 years",
      "360% at 3%, 30 years",
    ])
    choose("80% at 3%, 20 years")
    expect(rowsOfTable()[1]).toBe("180% at 3%, 20 years")
  })

  it("keeps the options of each property apart", async () => {
    const change = await show()
    choose("60% at 3%, 20 years")

    const house = {
      ...INPUTS,
      financed: "90",
      interestRate: "2.35",
      loanYears: "30",
    }
    change({ mixId: "house", name: "House", inputs: house })
    await waitFor(() =>
      expect(rowsOfTable()).toEqual([
        "Without a loan",
        "190% at 2.35%, 30 years",
      ]),
    )

    change({})
    await waitFor(() =>
      expect(rowsOfTable()).toEqual([
        "Without a loan",
        "170% at 3%, 25 years",
        "260% at 3%, 20 years",
      ]),
    )
  })

  it("points at the best one of each figure", async () => {
    await show()
    const best = () =>
      screen.getByText("highest").closest("button")!.textContent
    expect(best()).toContain("60% at 3%, 30 years")

    fireEvent.click(screen.getByRole("button", { name: "CoC" }))
    expect(best()).toContain("80% at 3%, 30 years")
  })

  it("does not count what is out of reach", async () => {
    await show({ buyer: { ...DEFAULT_BUYER, availableCash: "35000" } })
    expect(screen.getByText("Outside your limits")).toBeTruthy()
    expect(
      screen.getByText("highest").closest("button")!.textContent,
    ).toContain("70% at 3%, 30 years")

    changeTo("Map")
    expect(screen.getByText("You have €35,000")).toBeTruthy()
    expect(
      screen.getAllByRole("button", { name: /at 3%, 30 years$/ }),
    ).toHaveLength(3)

    fireEvent.click(screen.getByRole("switch"))
    expect(screen.queryByRole("button", { name: /^60% at 3%/ })).toBeNull()
    changeTo("Table")
    expect(rowsOfTable()).toHaveLength(7)
  })

  it("asks for the years of the chosen ones only when they are shown", async () => {
    await show()
    choose("80% at 3%, 30 years")
    expect(calculateRental).toHaveBeenCalledTimes(1)

    changeTo("Over time")
    await waitFor(() => expect(calculateRental).toHaveBeenCalledTimes(4))
    const asked = calculateRental.mock.calls
      .slice(1)
      .map(([request]) => request)
    expect(asked.map(({ loans }) => loans[0]?.years)).toEqual([
      undefined,
      25,
      30,
    ])
    expect(asked.every(({ projection }) => projection.yearly_returns)).toBe(
      true,
    )
    // it does not show the debt ratio, nor what the table has below
    expect(await screen.findByRole("img", { name: "Cashflow" })).toBeTruthy()
  })

  it("has no evolution without a year of sale", async () => {
    await show({
      inputs: {
        ...DEFAULT_INPUTS,
        price: String(PRICE),
        rent: "1000",
        saleYears: "",
      },
    })
    expect(screen.getAllByRole("tab").map(tab => tab.textContent)).toEqual([
      "Grid",
      "Map",
      "Table",
    ])
  })

  it("opens a chosen one as a scenario", async () => {
    const onOpen = vi.fn()
    await show({ onOpen })
    fireEvent.click(screen.getByTitle("Open as a scenario"))
    expect(onOpen).toHaveBeenCalledWith(
      expect.objectContaining({ financed: "70", loanYears: "25" }),
      "70% at 3%, 25 years",
    )
  })
})
