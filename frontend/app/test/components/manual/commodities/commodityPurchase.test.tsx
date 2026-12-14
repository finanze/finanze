import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"

import en from "@/i18n/locales/en.json"
import { localDay } from "@/components/manual/depositDates"
import {
  PurchaseDateField,
  SpotValueHint,
  localDate,
  nextAutoInvestment,
  useSpotValue,
  type SpotValue,
} from "@/components/manual/commodities/commodityPurchase"
import { CommodityType, WeightUnit } from "@/types/position"

const api = vi.hoisted(() => ({ getCommodityPrice: vi.fn() }))
const context = vi.hoisted(() => ({
  exchangeRates: { EUR: { XAU: 1 / 2000 } } as Record<
    string,
    Record<string, number>
  >,
}))

vi.mock("@/services/api", () => api)
vi.mock("@/i18n", () => ({ useI18n: () => ({ t: en, locale: "en-US" }) }))
vi.mock("@/context/AppContext", () => ({ useAppContext: () => context }))
vi.mock("@/components/ui/DatePicker", () => ({
  DatePicker: ({
    id,
    value,
    onChange,
    maxDate,
    defaultOpen,
  }: {
    id: string
    value: string
    onChange: (value: string) => void
    maxDate?: string
    defaultOpen?: boolean
  }) => (
    <input
      id={id}
      data-testid="date-input"
      data-max={maxDate}
      data-open={defaultOpen ? "true" : "false"}
      value={value}
      onChange={event => onChange(event.target.value)}
    />
  ),
}))

const copy = en.commodityManagement.purchase
const SPOT: SpotValue = { value: 2000, quoteDate: "2020-03-13", isToday: false }

function SpotProbe(props: Parameters<typeof useSpotValue>[0]) {
  const { spot, loading } = useSpotValue(props)
  return (
    <span data-testid="probe">
      {loading ? "loading" : spot ? `${spot.value}@${spot.quoteDate}` : "none"}
    </span>
  )
}

afterEach(cleanup)
beforeEach(() => api.getCommodityPrice.mockReset())

describe("nextAutoInvestment", () => {
  const untouched = { touched: false, filled: null, investment: null }

  it("fills an untouched investment with the spot value", () => {
    expect(nextAutoInvestment({ ...untouched, spot: SPOT })).toBe(2000)
  })

  it("follows the spot value while it still shows the filled one", () => {
    expect(
      nextAutoInvestment({
        ...untouched,
        investment: 2000,
        filled: 2000,
        spot: { ...SPOT, value: 2100 },
      }),
    ).toBe(2100)
  })

  it("clears what it filled once the date is gone", () => {
    expect(
      nextAutoInvestment({
        ...untouched,
        investment: 2000,
        filled: 2000,
        spot: null,
      }),
    ).toBeNull()
  })

  it("never fills again once the cost or the price was touched", () => {
    expect(
      nextAutoInvestment({ ...untouched, touched: true, spot: SPOT }),
    ).toBeUndefined()
    expect(
      nextAutoInvestment({
        ...untouched,
        investment: 2400,
        filled: 2000,
        spot: SPOT,
      }),
    ).toBeUndefined()
  })

  it("leaves an empty investment alone without a spot value", () => {
    expect(nextAutoInvestment({ ...untouched, spot: null })).toBeUndefined()
  })
})

describe("localDate", () => {
  it("reads a stored day as that local day", () => {
    const day = localDate("2024-03-04")
    expect([day.getFullYear(), day.getMonth(), day.getDate()]).toEqual([
      2024, 2, 4,
    ])
    expect(day.getHours()).toBe(0)
  })
})

describe("SpotValueHint", () => {
  const renderHint = (paid: number | null, autoFilled = false) => {
    const onUse = vi.fn()
    render(
      <SpotValueHint
        state={{ spot: SPOT, loading: false }}
        paid={paid}
        autoFilled={autoFilled}
        currency="EUR"
        onUse={onUse}
      />,
    )
    return onUse
  }

  it("says the filled investment is the spot value and to change it", () => {
    renderHint(2000, true)
    expect(screen.getByTestId("commodity-spot-hint")).toHaveTextContent(
      "Spot value on Mar 13, 2020. Change it to what you paid.",
    )
    expect(screen.queryByTestId("commodity-spot-use")).toBeNull()
  })

  it("states the premium paid over spot as a fact, with the spot to use", () => {
    const onUse = renderHint(2120)
    const hint = screen.getByTestId("commodity-spot-hint")
    expect(hint).toHaveTextContent("6% over spot on Mar 13, 2020")
    expect(hint.className).toContain("text-muted-foreground")
    fireEvent.click(screen.getByTestId("commodity-spot-use"))
    expect(onUse).toHaveBeenCalledWith(2000)
  })

  it("states a price under spot", () => {
    renderHint(1700)
    expect(screen.getByTestId("commodity-spot-hint")).toHaveTextContent(
      "15% under spot on Mar 13, 2020",
    )
  })

  it("reads a price within half a percent as spot", () => {
    renderHint(2005)
    expect(screen.getByTestId("commodity-spot-hint")).toHaveTextContent(
      "Paid at spot on Mar 13, 2020",
    )
    expect(screen.queryByTestId("commodity-spot-use")).toBeNull()
  })

  it("offers the spot value when nothing was paid yet", () => {
    renderHint(null)
    expect(screen.getByTestId("commodity-spot-use")).toHaveTextContent(
      "Use €2,000.00",
    )
  })

  it("points out a cost far beyond any dealer premium", () => {
    renderHint(62000)
    const hint = screen.getByTestId("commodity-spot-hint")
    expect(hint).toHaveAttribute("data-far", "true")
    expect(hint.className).toContain("text-amber-600")
    expect(hint).toHaveTextContent(copy.checkWeight)
  })

  it("keeps a large premium on small pieces a quiet fact", () => {
    renderHint(3600)
    expect(screen.getByTestId("commodity-spot-hint")).not.toHaveAttribute(
      "data-far",
    )
  })

  it.each([
    [{ unavailable: true }, "2020-03-13", copy.unavailable],
    [
      { historyFrom: "2010-03-01" },
      "2008-05-01",
      "Prices start in March 2010; gains will count from then.",
    ],
    [{ historyFrom: "2000-08-30" }, "2020-03-13", copy.noPrice],
  ])("explains a missing price", (extra, date, message) => {
    render(
      <SpotValueHint
        state={{ spot: null, loading: false, ...extra }}
        date={date}
        paid={null}
        autoFilled={false}
        currency="EUR"
        onUse={vi.fn()}
      />,
    )
    expect(screen.getByTestId("commodity-spot-missing")).toHaveTextContent(
      message,
    )
  })

  it("shows it is looking the price up", () => {
    render(
      <SpotValueHint
        state={{ spot: null, loading: true }}
        paid={null}
        autoFilled={false}
        currency="EUR"
        onUse={vi.fn()}
      />,
    )
    expect(screen.getByTestId("commodity-spot-loading")).toHaveTextContent(
      copy.lookingUp,
    )
  })
})

describe("PurchaseDateField", () => {
  it("starts as a short optional link that explains its benefit", () => {
    const onChange = vi.fn()
    render(<PurchaseDateField id="date" value={null} onChange={onChange} />)

    const link = screen.getByTestId("commodity-add-purchase-date")
    expect(link).toHaveTextContent(`${copy.add} ${copy.addBenefit}`)
    expect(screen.queryByTestId("date-input")).toBeNull()

    fireEvent.click(link)
    const input = screen.getByTestId("date-input")
    expect(input).toHaveAttribute("data-max", localDay())
    expect(input).toHaveAttribute("data-open", "true")
    expect(screen.getByText(copy.optional)).toBeInTheDocument()
    fireEvent.change(input, { target: { value: "2020-03-02" } })
    expect(onChange).toHaveBeenCalledWith("2020-03-02")
  })

  it("shows a saved date as a field", () => {
    render(
      <PurchaseDateField id="date" value="2020-03-02" onChange={vi.fn()} />,
    )
    expect(screen.getByTestId("date-input")).toHaveValue("2020-03-02")
    expect(screen.getByText(copy.hint)).toBeInTheDocument()
  })

  it("goes back to the link when the date is cleared", () => {
    const onChange = vi.fn()
    const { rerender } = render(
      <PurchaseDateField id="date" value="2020-03-02" onChange={onChange} />,
    )
    fireEvent.change(screen.getByTestId("date-input"), {
      target: { value: "" },
    })
    expect(onChange).toHaveBeenCalledWith(null)
    rerender(<PurchaseDateField id="date" value={null} onChange={onChange} />)
    expect(
      screen.getByTestId("commodity-add-purchase-date"),
    ).toBeInTheDocument()
  })
})

describe("useSpotValue", () => {
  const props = {
    type: CommodityType.GOLD,
    amount: 31.1034768,
    unit: WeightUnit.GRAM,
    currency: "eur",
  }

  it("values the weight at the published price of a past day", async () => {
    api.getCommodityPrice.mockResolvedValue({
      suggestion: {
        date: "2020-03-14",
        quote_date: "2020-03-13",
        price: 1412.5,
        currency: "EUR",
        unit: "TROY_OUNCE",
      },
      available: true,
      history_from: "2000-08-30",
    })
    render(<SpotProbe {...props} date="2020-03-14" />)

    expect(screen.getByTestId("probe")).toHaveTextContent("loading")
    await waitFor(() =>
      expect(screen.getByTestId("probe")).toHaveTextContent(
        "1412.5@2020-03-13",
      ),
    )
    expect(api.getCommodityPrice).toHaveBeenCalledWith({
      type: CommodityType.GOLD,
      date: "2020-03-14",
      currency: "EUR",
    })
  })

  it("uses today's price for today, without asking", () => {
    render(<SpotProbe {...props} date={localDay()} />)
    expect(screen.getByTestId("probe")).toHaveTextContent(`2000@${localDay()}`)
    expect(api.getCommodityPrice).not.toHaveBeenCalled()
  })

  it("has nothing to say without a date, a weight or a known price", async () => {
    const { rerender } = render(<SpotProbe {...props} date={null} />)
    expect(screen.getByTestId("probe")).toHaveTextContent("none")
    rerender(<SpotProbe {...props} amount={0} date="2020-03-14" />)
    expect(screen.getByTestId("probe")).toHaveTextContent("none")

    api.getCommodityPrice.mockResolvedValue({
      suggestion: null,
      available: true,
      history_from: "2000-08-30",
    })
    rerender(<SpotProbe {...props} date="1980-01-02" />)
    await waitFor(() =>
      expect(screen.getByTestId("probe")).toHaveTextContent("none"),
    )
  })
})
