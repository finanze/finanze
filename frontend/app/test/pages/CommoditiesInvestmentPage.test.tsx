import type { ReactNode } from "react"
import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react"
import { MemoryRouter } from "react-router-dom"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"

import CommoditiesInvestmentPage from "@/pages/CommoditiesInvestmentPage"
import en from "@/i18n/locales/en.json"
import { ProductType, type CommodityPriceAnswer } from "@/types/position"

const state = vi.hoisted(() => ({
  positionsData: null as unknown,
  settings: {
    general: {
      defaultCurrency: "EUR",
      defaultCommodityWeightUnit: "TROY_OUNCE",
    },
  },
  exchangeRates: { EUR: { XAU: 1 / 2000 } },
  showToast: vi.fn(),
  refreshData: vi.fn(async () => {}),
}))
const api = vi.hoisted(() => ({
  getCommodityPrice: vi.fn(),
  saveCommodity: vi.fn(async () => {}),
}))
const timeline = vi.hoisted(() => ({
  props: null as Record<string, unknown> | null,
}))

vi.mock("@/services/api", () => api)
vi.mock("@/i18n", () => ({ useI18n: () => ({ t: en, locale: "en-US" }) }))
vi.mock("@/hooks/useModalBackHandler", () => ({
  useModalBackHandler: () => {},
}))
vi.mock("@/context/FinancialDataContext", () => ({
  useFinancialData: () => ({
    positionsData: state.positionsData,
    refreshData: state.refreshData,
  }),
}))
vi.mock("@/context/AppContext", () => ({ useAppContext: () => state }))
vi.mock("@/components/InvestmentEvolutionTimeline", () => ({
  InvestmentEvolutionTimeline: (props: Record<string, unknown>) => {
    timeline.props = props
    return null
  },
}))
vi.mock("@/components/InvestmentDistributionChart", () => ({
  InvestmentDistributionChart: () => null,
}))
vi.mock("@/components/ui/PinAssetButton", () => ({
  PinAssetButton: () => null,
}))
vi.mock("@/components/goals/CategoryGoalButton", () => ({
  AssetGoalButton: () => null,
  CategoryGoalButton: () => null,
}))
vi.mock("@/components/goals/AssetGoal", () => ({ AssetGoalLink: () => null }))
vi.mock("@/components/ui/Sensitive", () => ({
  Sensitive: ({ children }: { children: ReactNode }) => <>{children}</>,
}))
vi.mock("@/components/ui/DatePicker", () => ({
  DatePicker: ({
    id,
    value,
    onChange,
  }: {
    id: string
    value: string
    onChange: (value: string) => void
  }) => (
    <input
      id={id}
      data-testid="date-input"
      value={value}
      onChange={event => onChange(event.target.value)}
    />
  ),
}))

const piece = (overrides: Record<string, unknown> = {}) => ({
  id: "p1",
  name: "Old Coin",
  amount: 1,
  unit: "TROY_OUNCE",
  type: "GOLD",
  initial_investment: null,
  average_buy_price: null,
  currency: "EUR",
  market_value: 2000,
  purchase_date: null,
  ...overrides,
})
const positions = (entries: unknown[]) => ({
  positions: {
    e1: [
      {
        id: "pos",
        entity: { id: "e1" },
        products: { [ProductType.COMMODITY]: { entries } },
      },
    ],
  },
})
const answer = (date: string, price: number): CommodityPriceAnswer => ({
  suggestion: {
    date,
    quote_date: date,
    price,
    currency: "EUR",
    unit: "TROY_OUNCE" as never,
  },
  available: true,
  history_from: "2000-08-30",
})
const investment = () =>
  document.querySelector(
    '[id^="initial-investment-"], #initial_investment',
  ) as HTMLInputElement

const renderPage = () =>
  render(
    <MemoryRouter>
      <CommoditiesInvestmentPage />
    </MemoryRouter>,
  )

async function openAdd() {
  fireEvent.click(screen.getAllByRole("button", { name: /Add/ })[0])
  await screen.findByText("Add new entry")
  fireEvent.change(document.querySelector("#name")!, {
    target: { value: "Coin" },
  })
}

function type(element: Element, value: string) {
  fireEvent.focus(element)
  fireEvent.change(element, { target: { value } })
  fireEvent.blur(element)
}

async function pickDate(day: string) {
  if (!screen.queryByTestId("date-input")) {
    fireEvent.click(screen.getByTestId("commodity-add-purchase-date"))
  }
  fireEvent.change(screen.getByTestId("date-input"), {
    target: { value: day },
  })
}

afterEach(cleanup)
beforeEach(() => {
  api.getCommodityPrice.mockReset()
  api.saveCommodity.mockClear()
  state.positionsData = positions([])
})

describe("CommoditiesInvestmentPage purchase date", () => {
  it("fills a new piece's cost from spot until the cost is touched", async () => {
    api.getCommodityPrice.mockResolvedValue(answer("2018-03-13", 1000))
    renderPage()
    await openAdd()
    type(document.querySelector("#amount")!, "1")
    await pickDate("2018-03-13")
    await waitFor(() => expect(investment().value).toBe("1000"))

    type(investment(), "")
    type(document.querySelector("#amount")!, "2")
    await act(() => new Promise(resolve => setTimeout(resolve, 400)))

    // emptied on purpose, so never filled again
    expect(investment().value).toBe("")
    expect(screen.getByTestId("commodity-spot-use")).toHaveTextContent(
      "Use €2,000.00",
    )
  })

  it("lets a typed average price replace the cost filled from spot", async () => {
    api.getCommodityPrice.mockResolvedValue(answer("2020-03-13", 1400))
    renderPage()
    await openAdd()
    type(document.querySelector("#amount")!, "1")
    await pickDate("2020-03-13")
    await waitFor(() => expect(investment().value).toBe("1400"))

    type(document.querySelector("#average_buy_price")!, "1500")

    expect(investment().value).toBe("")
    expect(screen.getByTestId("commodity-spot-hint")).toHaveTextContent(
      "7.1% over spot on Mar 13, 2020",
    )
  })

  it("shows a cost filled while the field has focus", async () => {
    let resolve!: (value: CommodityPriceAnswer) => void
    api.getCommodityPrice.mockReturnValue(
      new Promise<CommodityPriceAnswer>(done => (resolve = done)),
    )
    renderPage()
    await openAdd()
    type(document.querySelector("#amount")!, "1")
    await pickDate("2019-05-06")
    await waitFor(() => expect(api.getCommodityPrice).toHaveBeenCalled())
    fireEvent.focus(investment())

    await act(async () => resolve(answer("2019-05-06", 1300)))

    await waitFor(() => expect(investment().value).toBe("1300"))
  })

  it("only offers the spot value when editing an existing piece", async () => {
    state.positionsData = positions([piece({ purchase_date: "2020-03-13" })])
    api.getCommodityPrice.mockResolvedValue(answer("2020-03-13", 1400))
    renderPage()
    fireEvent.click(await screen.findByRole("button", { name: /Old Coin/ }))
    fireEvent.click(await screen.findByLabelText("Edit"))

    await screen.findByTestId("commodity-spot-use")
    expect(investment().value).toBe("")
    fireEvent.click(screen.getByLabelText("Save"))
    fireEvent.click(await screen.findByTestId("save-commodities"))

    await waitFor(() => expect(api.saveCommodity).toHaveBeenCalled())
    const [request] = api.saveCommodity.mock.calls[0] as unknown as [
      { registers: { initial_investment: number | null }[] },
    ]
    expect(request.registers[0].initial_investment).toBeNull()
  })

  it("asks again when the history could not be loaded, and says so", async () => {
    api.getCommodityPrice.mockResolvedValue({
      suggestion: null,
      available: false,
      history_from: null,
    })
    renderPage()
    await openAdd()
    type(document.querySelector("#amount")!, "1")
    await pickDate("2017-03-13")

    expect(
      await screen.findByText(en.commodityManagement.purchase.unavailable),
    ).toBeInTheDocument()
    api.getCommodityPrice.mockResolvedValue(answer("2017-03-13", 900))
    await pickDate("2017-03-14")
    await pickDate("2017-03-13")

    await waitFor(() => expect(investment().value).toBe("900"))
  })

  it("says when the prices start for an earlier purchase", async () => {
    api.getCommodityPrice.mockResolvedValue({
      suggestion: null,
      available: true,
      history_from: "2000-08-30",
    })
    renderPage()
    await openAdd()
    type(document.querySelector("#amount")!, "1")
    await pickDate("1995-03-13")

    expect(
      await screen.findByText(
        "Prices start in August 2000; gains will count from then.",
      ),
    ).toBeInTheDocument()
  })

  it("charts the commodities' gains over their whole history", () => {
    state.positionsData = positions([piece()])
    renderPage()

    expect(timeline.props?.supportsGains).toBe(true)
    expect(timeline.props?.allTime).toBe(true)
  })
})

describe("CommoditiesInvestmentPage pieces", () => {
  it("keeps each saved piece's key and leaves new pieces without one", async () => {
    state.positionsData = positions([
      piece(),
      piece({ id: "p2", name: "Bar", piece_key: "k2" }),
    ])
    renderPage()
    await screen.findByRole("button", { name: /Old Coin/ })
    await openAdd()
    type(document.querySelector("#amount")!, "1")
    fireEvent.click(screen.getAllByLabelText("Add").at(-1)!)
    fireEvent.click(await screen.findByTestId("save-commodities"))

    await waitFor(() => expect(api.saveCommodity).toHaveBeenCalled())
    const [request] = api.saveCommodity.mock.calls[0] as unknown as [
      { registers: { name: string; piece_key: string | null }[] },
    ]
    const keys = Object.fromEntries(
      request.registers.map(register => [register.name, register.piece_key]),
    )
    // a piece saved before keys existed is known by its own id
    expect(keys).toEqual({ "Old Coin": "p1", Bar: "k2", Coin: null })
  })
})
