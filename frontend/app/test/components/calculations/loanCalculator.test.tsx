import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react"
import {
  createMemoryRouter,
  RouterProvider,
  type InitialEntry,
} from "react-router-dom"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"

const api = vi.hoisted(() => ({
  getSavedCalculations: vi.fn(),
  createSavedCalculation: vi.fn(),
  updateSavedCalculation: vi.fn(),
  deleteSavedCalculation: vi.fn(),
  simulateLoan: vi.fn(),
}))
const state = vi.hoisted(() => ({ positionsData: null as unknown }))
vi.mock("@/services/api", () => api)
vi.mock("@/context/AppContext", () => ({
  useAppContext: () => ({
    settings: { general: { defaultCurrency: "EUR" } },
    exchangeRates: { EUR: { USD: 1.25 } },
    showToast: vi.fn(),
  }),
}))
vi.mock("@/context/FinancialDataContext", () => ({
  useFinancialData: () => state,
}))
vi.mock("@/context/DataDisplayModeContext", () => ({
  useDataDisplayMode: () => ({ mode: "NONE" }),
}))

import { LoanCalculator } from "@/components/calculations/loan/LoanCalculator"
import { CalculationsProvider } from "@/context/CalculationsContext"
import { ModalRegistryProvider } from "@/context/ModalRegistryContext"
import { I18nProvider } from "@/i18n"
import type {
  LoanPeriod,
  LoanSimulation,
  LoanSimulationRequest,
} from "@/types/loanSimulation"
import {
  InstallmentFrequency,
  InterestType,
  LoanType,
  ProductType,
} from "@/types/position"

const PERIOD: Omit<LoanPeriod, "date"> = {
  interests: 375,
  principal: 336.32,
  repaid: 0,
  fee: 0,
  outstanding: 149663.68,
}

/** Figures that tell which request they are the answer to. */
const simulate = ({
  principal,
  scenarios,
  returns,
}: LoanSimulationRequest): LoanSimulation => {
  const loan = {
    installments: 300,
    end: "2051-12-01",
    first_installment: principal / 100,
    last_installment: principal / 100,
    interests: 63394,
    total: principal + 63394,
    periods: [
      { ...PERIOD, date: "2027-01-01" },
      { ...PERIOD, date: "2027-02-01" },
    ],
  }
  return {
    start: "2026-12-01",
    loan,
    scenarios: scenarios.map(repayments => ({
      ...loan,
      end: "2048-10-01",
      repaid: repayments.reduce((sum, { amount }) => sum + amount, 0),
      fees: 0,
      savings: repayments[0]?.effect === "TERM" ? 12582 : 5485,
      installments_saved: 38,
      break_even_return: 0.0304,
      advantages: returns.map(rate => 3000 - rate * 100000),
    })),
  }
}

const loan = (id: string, changes = {}) => ({
  id,
  name: id,
  type: LoanType.MORTGAGE,
  currency: "EUR",
  interest_rate: 0.025,
  interest_type: InterestType.FIXED,
  loan_amount: 180000,
  principal_outstanding: 142000,
  creation: "2021-05-05",
  maturity: "2151-05-05",
  next_payment_date: "2127-01-05",
  installment_frequency: InstallmentFrequency.MONTHLY,
  ...changes,
})

const show = async (entry: InitialEntry = "/calculations?tab=loan") => {
  const router = createMemoryRouter(
    [{ path: "/calculations", element: <LoanCalculator /> }],
    { initialEntries: [entry] },
  )
  render(
    <I18nProvider>
      <ModalRegistryProvider>
        <CalculationsProvider>
          <RouterProvider router={router} />
        </CalculationsProvider>
      </ModalRegistryProvider>
    </I18nProvider>,
  )
  await screen.findByRole("heading", { name: "Loan" })
  return router
}
const button = (name: string | RegExp) => screen.getByRole("button", { name })
const press = (name: string | RegExp) => fireEvent.click(button(name))
const field = (name: string) => screen.getByLabelText(name)
const type = (name: string, value: string) =>
  fireEvent.change(field(name), { target: { value } })
const lastRequest = () =>
  api.simulateLoan.mock.lastCall?.[0] as LoanSimulationRequest
const tabs = () => screen.getAllByRole("tab").map(tab => tab.textContent)

beforeEach(() => {
  vi.resetAllMocks()
  vi.spyOn(console, "error").mockImplementation(() => {})
  localStorage.clear()
  api.getSavedCalculations.mockResolvedValue([])
  api.simulateLoan.mockImplementation(async request => simulate(request))
  state.positionsData = {
    positions: {
      bank: [
        {
          entity: { name: "Bank" },
          products: {
            [ProductType.LOAN]: {
              entries: [
                loan("Home"),
                loan("Car", { currency: "USD", principal_outstanding: 10000 }),
              ],
            },
          },
        },
      ],
    },
  }
})
afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
})

describe("the loan alone", () => {
  it("asks how much and then shows the installments, without repayments", async () => {
    await show()
    expect(screen.getByText("Type how much you borrow")).toBeInTheDocument()
    expect(api.simulateLoan).not.toHaveBeenCalled()

    type("Amount", "150000")

    expect(
      await screen.findByRole("tab", { name: "Installments" }),
    ).toHaveAttribute("aria-selected", "true")
    expect(tabs()).toEqual(["Installments", "Debt", "How much and when"])
    expect(button("By installment")).toHaveAttribute("aria-pressed", "true")
    expect(button("Early repayments")).toHaveAttribute("aria-expanded", "false")
    expect(api.simulateLoan).toHaveBeenCalledTimes(1)
    expect(lastRequest()).toMatchObject({
      principal: 150000,
      interest_rate: 0.03,
      installments: 300,
      scenarios: [],
    })
  })

  it("tells what is left to type", async () => {
    await show()
    type("Amount", "150000")
    type("Interest rate", "")

    expect(screen.getByText("Fill in the loan details")).toBeInTheDocument()
  })

  it("tells when the installment never pays the loan", async () => {
    api.simulateLoan.mockRejectedValue(new Error("too low"))
    await show()
    type("Amount", "150000")
    press("Already know the installment?")
    type("Installment", "300")

    // under the field, and where the figures would be
    expect(
      await screen.findAllByText(
        "With that installment the loan is not paid off in 50 years.",
      ),
    ).toHaveLength(2)
    expect(screen.queryByText("The loan could not be calculated.")).toBeNull()
  })

  it("tells when it cannot be worked out, and tries again", async () => {
    api.simulateLoan.mockRejectedValueOnce(new Error("failure"))
    await show()
    type("Amount", "150000")
    expect(
      await screen.findByText("The loan could not be calculated."),
    ).toBeInTheDocument()

    type("Amount", "160000")
    expect(
      await screen.findByRole("tab", { name: "Installments" }),
    ).toBeInTheDocument()
  })
})

describe("repayments", () => {
  const repay = async () => {
    await show()
    type("Amount", "150000")
    await screen.findByRole("tab", { name: "Installments" })
    press("Early repayments")
    press("Add a repayment")
    await screen.findByRole("tab", { name: "Worth it?" })
  }

  it("compares the same one with both effects", async () => {
    await repay()
    press("Compare with a lower installment")

    const [first, second] = await waitFor(() => {
      const rows = within(screen.getByRole("table")).getAllByRole("row")
      expect(rows).toHaveLength(3)
      return rows.slice(1)
    })
    expect(first).toHaveTextContent("12,582")
    expect(first).toHaveTextContent("3 years and 2 months sooner")
    expect(second).toHaveTextContent("5,485")
    // each scenario is asked on its own, with the repayments and the returns
    const { scenarios, returns } = lastRequest()
    expect(scenarios).toEqual([
      [expect.objectContaining({ amount: 15000, effect: "INSTALLMENT" })],
    ])
    expect(returns).toHaveLength(61)
  })

  it("goes back to the loan alone when the last one is removed", async () => {
    await repay()
    fireEvent.click(screen.getByRole("tab", { name: "Worth it?" }))
    press("Remove repayment")

    await waitFor(() =>
      expect(tabs()).toEqual(["Installments", "Debt", "How much and when"]),
    )
    expect(screen.queryByRole("table")).toBeNull()
  })
})

describe("the loans of the user", () => {
  const pick = async (name: string) => {
    press("Load a loan")
    fireEvent.click(await screen.findByText(name))
  }

  it("are brought in the currency of the calculator, asking only if something is lost", async () => {
    await show()
    await pick("Car")
    await waitFor(() => expect(field("Amount")).toHaveValue("8000"))

    // nothing was typed over it
    await pick("Home")
    await waitFor(() => expect(field("Amount")).toHaveValue("142000"))

    type("Amount", "100000")
    await pick("Car")
    press("Cancel")
    expect(field("Amount")).toHaveValue("100000")
    await pick("Car")
    press("Discard")
    await waitFor(() => expect(field("Amount")).toHaveValue("8000"))
  })

  it("arrive from other pages ready to repay, and only once", async () => {
    const router = await show({
      pathname: "/calculations",
      search: "?tab=loan",
      state: { loanId: "Home" },
    })

    expect(field("Amount")).toHaveValue("142000")
    expect(button("Early repayments")).toHaveAttribute("aria-expanded", "true")
    await waitFor(() => expect(router.state.location.state).toBeNull())
    expect(router.state.location.search).toBe("?tab=loan")
  })

  it("are not offered when there is none", async () => {
    state.positionsData = null
    await show()
    expect(screen.queryByText("Load a loan")).toBeNull()
  })
})
