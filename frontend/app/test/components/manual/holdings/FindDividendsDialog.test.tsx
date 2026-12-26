import type { ReactNode } from "react"
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"

import en from "@/i18n/locales/en.json"
import { FindDividendsDialog } from "@/components/manual/holdings/FindDividendsDialog"
import type { HoldingTarget } from "@/components/manual/holdings/TradeHoldingDialog"
import {
  ProductType,
  type DividendSuggestion,
  type ManualDividends,
  type SplitSuggestion,
  type WithheldTax,
  type WithholdingEstimate,
} from "@/types/position"

const api = vi.hoisted(() => ({
  applyManualSplit: vi.fn(),
  discardManualDividend: vi.fn(),
  discardManualSplit: vi.fn(),
  findManualDividends: vi.fn(),
  findManualSplits: vi.fn(),
  recordManualDividends: vi.fn(),
}))
const showToast = vi.hoisted(() => vi.fn())
const saveSettings = vi.hoisted(() => vi.fn())
const general = vi.hoisted(
  (): { defaultCurrency: string; taxResidenceCountry: string | null } => ({
    defaultCurrency: "EUR",
    taxResidenceCountry: "ES",
  }),
)
const detectCountry = vi.hoisted(() => vi.fn())

vi.mock("@/services/api", () => api)
vi.mock("@/i18n", () => ({ useI18n: () => ({ t: en, locale: "en-US" }) }))
vi.mock("@/hooks/useModalBackHandler", () => ({
  useModalBackHandler: () => {},
}))
vi.mock("@/context/AppContext", () => ({
  useAppContext: () => ({ showToast, saveSettings, settings: { general } }),
}))
vi.mock("@/lib/deviceCountry", () => ({ detectCountry }))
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
      data-testid={id}
      value={value}
      onChange={event => onChange(event.target.value)}
    />
  ),
}))
vi.mock("@/components/ui/Sensitive", () => ({
  Sensitive: ({ children }: { children: ReactNode }) => <>{children}</>,
}))

const copy = en.management.manualPositions.holdings.dividends

const target = (overrides: Partial<HoldingTarget> = {}): HoldingTarget => ({
  entityId: "entity-1",
  entityName: "My broker",
  productType: ProductType.STOCK_ETF,
  entryId: "entry-1",
  name: "Big Bank",
  isin: "ES01",
  currency: "EUR",
  shares: 100,
  marketValue: 1000,
  initialInvestment: 900,
  ...overrides,
})

const suggestion = (
  overrides: Partial<DividendSuggestion> = {},
): DividendSuggestion => ({
  ex_date: "2025-04-10",
  date: "2025-04-24",
  pay_date_known: true,
  shares: 100,
  certainty: "KNOWN",
  per_share: 0.25,
  per_share_currency: "EUR",
  amount: 25,
  price: 0.25,
  currency: "EUR",
  discarded: false,
  withholding: [],
  ...overrides,
})

const OCTOBER = suggestion({
  ex_date: "2025-10-09",
  date: "2025-10-23",
  amount: 30,
  price: 0.3,
  per_share: 0.3,
})

const result = (overrides: Partial<ManualDividends> = {}): ManualDividends => ({
  status: "DONE",
  suggestions: [suggestion(), OCTOBER],
  already_recorded: 0,
  unknown_shares: 0,
  first_recorded: "2025-03-01",
  searched_since: "2025-03-01",
  retention_rate: null,
  retention_as_estimated: false,
  source: "yfinance",
  symbol: "BIG.MC",
  ...overrides,
})

const tax = (
  country: string,
  rate: number,
  overrides: Partial<WithheldTax> = {},
): WithheldTax => ({
  country,
  rate,
  evidence: "ENTITY",
  source: null,
  note: null,
  since: null,
  until: null,
  ...overrides,
})

const estimate = (
  rate: number,
  origin: WithheldTax,
  residence: WithheldTax | null = null,
): WithholdingEstimate => ({
  rate,
  origin,
  residence,
  checked_on: "2025-12-26",
})

const US = tax("US", 15, { source: "https://example.com/us", note: "W8BEN" })
const US_AND_ES = estimate(31.15, US, tax("ES", 19, { evidence: "USUAL" }))
const ONLY_US = estimate(15, US, tax("ES", 0))

const split = (overrides: Partial<SplitSuggestion> = {}): SplitSuggestion => ({
  date: "2024-06-10",
  new: 10,
  old: 1,
  shares: 100,
  shares_after: 1000,
  market_value: 1210,
  market_value_after: 12100,
  currency: "EUR",
  discarded: false,
  ...overrides,
})

const saved = (...created: string[]) => ({
  transactions: { created, updated: [], deleted: [] },
})

const type = (testId: string, value: string) => {
  const input = screen.getByTestId(testId)
  fireEvent.focus(input)
  fireEvent.change(input, { target: { value } })
  fireEvent.blur(input)
}

// the text of a percentage turns into its field
const typeRate = (testId: string, value: string) => {
  fireEvent.click(screen.getByTestId(testId))
  type(testId, value)
}

const renderDialog = (targets: HoldingTarget[] = [target()]) => {
  const handlers = {
    onClose: vi.fn(),
    onRecorded: vi.fn(),
    onSplitApplied: vi.fn(),
    onCompleteHistory: vi.fn(),
  }
  const view = render(
    <FindDividendsDialog targets={targets} changed={null} {...handlers} />,
  )
  return {
    ...handlers,
    open: (others: HoldingTarget[] | null) =>
      view.rerender(
        <FindDividendsDialog targets={others} changed={null} {...handlers} />,
      ),
    change: (changed: HoldingTarget) =>
      view.rerender(
        <FindDividendsDialog
          targets={[changed]}
          changed={changed}
          {...handlers}
        />,
      ),
  }
}

const confirmButton = () => screen.getByTestId("dividends-confirm")

describe("FindDividendsDialog", () => {
  beforeEach(() => {
    vi.spyOn(console, "error").mockImplementation(() => {})
    api.findManualDividends.mockResolvedValue(result())
    api.findManualSplits.mockResolvedValue({ suggestions: [] })
    api.discardManualSplit.mockResolvedValue(undefined)
    api.recordManualDividends.mockResolvedValue(saved("tx-1", "tx-2"))
    api.discardManualDividend.mockResolvedValue(undefined)
    general.taxResidenceCountry = "ES"
    detectCountry.mockResolvedValue({ code: "ES", isFallback: false })
    saveSettings.mockResolvedValue(true)
  })

  afterEach(() => {
    cleanup()
    vi.resetAllMocks()
    vi.restoreAllMocks()
  })

  it("lists what was found, the last one first, and records it", async () => {
    const { onRecorded, onClose } = renderDialog()

    const asset = await screen.findByTestId("dividends-0")
    expect(asset).toHaveTextContent("Yahoo Finance · BIG.MC")
    expect(
      within(asset)
        .getAllByRole("listitem")
        .map(row => row.dataset.testid),
    ).toEqual(["dividends-0-2025-10-09", "dividends-0-2025-04-10"])
    expect(screen.getByTestId("dividends-0-2025-04-10")).toHaveTextContent(
      "Apr 24, 2025100 shares × €0.25€25.00",
    )
    // not knowing what was withheld is not taken as nothing
    expect(screen.getByTestId("dividends-rate")).toHaveValue("")
    expect(screen.getByTestId("dividends-0-2025-04-10-rate")).toHaveTextContent(
      copy.withholdingUnknown,
    )
    expect(screen.getByTestId("dividends-0-totals")).toHaveTextContent(
      "€55.00 gross",
    )

    fireEvent.click(confirmButton())

    await waitFor(() => expect(onClose).toHaveBeenCalled())
    expect(api.recordManualDividends).toHaveBeenCalledExactlyOnceWith({
      entity_id: "entity-1",
      product_type: ProductType.STOCK_ETF,
      entry_id: "entry-1",
      dividends: [
        {
          ex_date: "2025-10-09",
          date: "2025-10-23",
          shares: 100,
          amount: 30,
          currency: "EUR",
          retentions: null,
          price: 0.3,
        },
        {
          ex_date: "2025-04-10",
          date: "2025-04-24",
          shares: 100,
          amount: 25,
          currency: "EUR",
          retentions: null,
          price: 0.25,
        },
      ],
    })
    expect(onRecorded).toHaveBeenCalledExactlyOnceWith([target()], {
      created: ["tx-1", "tx-2"],
      updated: [],
      deleted: [],
    })
  })

  it("starts with what was withheld the last time and applies what is typed", async () => {
    api.findManualDividends.mockResolvedValue(result({ retention_rate: 19 }))
    renderDialog()

    expect(await screen.findByTestId("dividends-rate")).toHaveValue("19")
    // the general one is all there is to change with a single asset
    expect(screen.queryByTestId("dividends-0-rate")).toBeNull()
    expect(screen.getByTestId("dividends-0-2025-04-10-net")).toHaveTextContent(
      "€20.25 net",
    )
    expect(screen.getByTestId("dividends-0-totals")).toHaveTextContent(
      "€55.00 gross · €10.45 withheld · €44.55 net",
    )

    type("dividends-rate", "101")
    expect(confirmButton()).toBeDisabled()
    type("dividends-rate", "")
    expect(screen.getByTestId("dividends-0-totals")).toHaveTextContent(
      "€55.00 gross · €10.45 withheld · €44.55 net",
    )
    type("dividends-rate", "15")
    fireEvent.click(confirmButton())

    await waitFor(() => expect(api.recordManualDividends).toHaveBeenCalled())
    expect(
      api.recordManualDividends.mock.calls[0][0].dividends.map(
        (dividend: { retentions: number }) => dividend.retentions,
      ),
    ).toEqual([4.5, 3.75])
  })

  it("lets one dividend have its own withholding", async () => {
    api.findManualDividends.mockResolvedValue(result({ retention_rate: 19 }))
    renderDialog()
    const april = "dividends-0-2025-04-10-rate"
    expect(await screen.findByTestId(april)).toHaveTextContent(/^19%$/)

    typeRate(april, "101")
    expect(confirmButton()).toBeDisabled()
    typeRate(april, "10")
    // its details stay closed
    expect(screen.queryByTestId("dividends-0-2025-04-10-amount")).toBeNull()
    type("dividends-rate", "20")

    expect(screen.getByTestId(april)).toHaveTextContent(/^10%$/)
    expect(screen.getByTestId("dividends-0-2025-10-09-rate")).toHaveTextContent(
      /^20%$/,
    )
    expect(screen.getByTestId("dividends-0-totals")).toHaveTextContent(
      "€55.00 gross · €8.50 withheld · €46.50 net",
    )
    typeRate(april, "")
    expect(screen.getByTestId(april)).toHaveTextContent(/^20%$/)
    typeRate(april, "0")
    fireEvent.click(confirmButton())

    await waitFor(() => expect(api.recordManualDividends).toHaveBeenCalled())
    expect(
      api.recordManualDividends.mock.calls[0][0].dividends.map(
        (dividend: { retentions: number }) => dividend.retentions,
      ),
    ).toEqual([6, 0])
  })

  it("names a single share in the singular", async () => {
    api.findManualDividends.mockResolvedValue(
      result({ suggestions: [suggestion({ shares: 1, amount: 0.25 })] }),
    )
    renderDialog()

    expect(
      await screen.findByTestId("dividends-0-2025-04-10-details"),
    ).toHaveTextContent("1 share × €0.25")
  })

  it("leaves out the unchecked ones", async () => {
    renderDialog()
    await screen.findByTestId("dividends-0")
    const all = screen.getByTestId("dividends-0-include-all")
    const april = screen.getByTestId("dividends-0-2025-04-10-include")
    expect(confirmButton()).toHaveTextContent("Record 2 dividends")
    expect(all).toBeChecked()

    fireEvent.click(april)
    expect(confirmButton()).toHaveTextContent("Record 1 dividend")
    expect(all).toBePartiallyChecked()
    fireEvent.click(all)
    expect(confirmButton()).toHaveTextContent("Record 2 dividends")
    expect(all).toBeChecked()
    expect(april).toBeChecked()
    fireEvent.click(all)

    expect(all).not.toBeChecked()
    expect(all).not.toBePartiallyChecked()
    expect(april).not.toBeChecked()
    expect(confirmButton()).toHaveTextContent("Record dividends")
    expect(confirmButton()).toBeDisabled()
  })

  it("has a count nobody is sure of looked at before recording it", async () => {
    api.findManualDividends.mockResolvedValue(
      result({
        suggestions: [
          suggestion({ certainty: "CHANGED_BETWEEN_SAVES" }),
          suggestion({ ...OCTOBER, certainty: "PARTIAL_HISTORY" }),
        ],
      }),
    )
    renderDialog()

    expect(
      await screen.findByTestId("dividends-0-2025-04-10-doubt"),
    ).toHaveTextContent(
      "How many shares you held changed around this date. Check the count.",
    )
    expect(
      screen.getByTestId("dividends-0-2025-10-09-doubt"),
    ).toHaveTextContent("Some of your shares have no purchase date")
    expect(confirmButton()).toBeDisabled()

    fireEvent.click(screen.getByTestId("dividends-0-2025-04-10-details"))
    type("dividends-0-2025-04-10-shares", "60")

    expect(
      screen.getByTestId("dividends-0-2025-04-10-gross"),
    ).toHaveTextContent("€15.00")
    fireEvent.click(confirmButton())
    await waitFor(() => expect(api.recordManualDividends).toHaveBeenCalled())
    expect(api.recordManualDividends.mock.calls[0][0].dividends).toEqual([
      expect.objectContaining({ shares: 60, amount: 15 }),
    ])
  })

  it("does not record an amount of nothing", async () => {
    renderDialog()
    fireEvent.click(await screen.findByTestId("dividends-0-2025-04-10-details"))

    type("dividends-0-2025-04-10-amount", "")

    expect(
      screen.getByTestId("dividends-0-2025-04-10-problem"),
    ).toHaveTextContent(copy.invalidAmount)
    expect(confirmButton()).toBeDisabled()
    fireEvent.click(screen.getByTestId("dividends-0-2025-04-10-include"))
    expect(confirmButton()).toBeEnabled()
  })

  it("tells the ex-dates that stand in for a payment date", async () => {
    api.findManualDividends.mockResolvedValue(
      result({ suggestions: [suggestion({ pay_date_known: false })] }),
    )
    renderDialog()

    expect(await screen.findByText(copy.noPayDate)).toBeInTheDocument()
  })

  it("sets aside the ones not received, and takes it back", async () => {
    renderDialog()
    fireEvent.click(await screen.findByTestId("dividends-0-2025-04-10-details"))
    fireEvent.click(screen.getByTestId("dividends-0-2025-04-10-not-received"))

    expect(screen.queryByTestId("dividends-0-2025-04-10")).toBeNull()
    expect(confirmButton()).toHaveTextContent("Record 1 dividend")
    const request = {
      entity_id: "entity-1",
      product_type: ProductType.STOCK_ETF,
      entry_id: "entry-1",
      ex_date: "2025-04-10",
    }
    expect(api.discardManualDividend).toHaveBeenLastCalledWith({
      ...request,
      discarded: true,
    })
    expect(screen.getByTestId("dividends-0-discarded")).toHaveTextContent(
      "1 not received",
    )

    fireEvent.click(screen.getByTestId("dividends-0-2025-04-10-restore"))

    expect(screen.getByTestId("dividends-0-2025-04-10")).toBeInTheDocument()
    expect(api.discardManualDividend).toHaveBeenLastCalledWith({
      ...request,
      discarded: false,
    })
  })

  it("keeps suggesting one when setting it aside fails", async () => {
    api.discardManualDividend.mockRejectedValue(new Error("offline"))
    renderDialog()
    fireEvent.click(await screen.findByTestId("dividends-0-2025-04-10-details"))
    fireEvent.click(screen.getByTestId("dividends-0-2025-04-10-not-received"))

    await waitFor(() =>
      expect(showToast).toHaveBeenCalledWith(copy.discardError, "error"),
    )
    expect(screen.getByTestId("dividends-0-2025-04-10")).toBeInTheDocument()
  })

  it("asks since when it was held and looks again once it is known", async () => {
    api.findManualDividends.mockResolvedValue(
      result({ suggestions: [], unknown_shares: 6 }),
    )
    const { onCompleteHistory, change } = renderDialog()

    expect(await screen.findByTestId("dividends-0-unknown")).toHaveTextContent(
      "There are 6 earlier dividends. Say when you bought your shares to include them.",
    )
    fireEvent.click(screen.getByTestId("dividends-0-complete-history"))
    expect(onCompleteHistory).toHaveBeenCalledWith(target())

    // completing it can give the holding a new id
    api.findManualDividends.mockResolvedValue(result())
    change(target({ entryId: "entry-2" }))

    await screen.findByTestId("dividends-0-2025-04-10")
    expect(api.findManualDividends).toHaveBeenLastCalledWith(
      "entity-1",
      ProductType.STOCK_ETF,
      "entry-2",
      "ES",
    )
    fireEvent.click(confirmButton())
    await waitFor(() =>
      expect(api.recordManualDividends).toHaveBeenCalledWith(
        expect.objectContaining({ entry_id: "entry-2" }),
      ),
    )
  })

  it.each([
    [
      result({ suggestions: [], already_recorded: 3 }),
      "There are no dividends left to record since Mar 1, 2025.",
    ],
    [
      result({
        status: "NOT_IDENTIFIED",
        suggestions: [],
        searched_since: null,
      }),
      copy.notIdentified,
    ],
  ])("says when there is nothing to record", async (found, message) => {
    api.findManualDividends.mockResolvedValue(found)
    renderDialog()

    expect(await screen.findByText(message)).toBeInTheDocument()
    expect(confirmButton()).toBeDisabled()
  })

  it.each([
    [
      "the provider",
      () => Promise.resolve(result({ status: "UNAVAILABLE", suggestions: [] })),
    ],
    ["the search", () => Promise.reject(new Error("offline"))],
  ])("lets %s be asked again when it fails", async (_, answer) => {
    api.findManualDividends.mockImplementationOnce(answer)
    renderDialog()

    expect(
      await screen.findByText(/could not be looked up/),
    ).toBeInTheDocument()
    fireEvent.click(screen.getByTestId("dividends-retry"))

    expect(
      await screen.findByTestId("dividends-0-2025-04-10"),
    ).toBeInTheDocument()
  })

  it("stays open with what could not be recorded", async () => {
    api.recordManualDividends
      .mockRejectedValueOnce({
        data: {
          code: "INVALID_TRADE",
          reason: "IN_FUTURE",
          date: "2025-04-01",
          limit: null,
        },
      })
      .mockRejectedValueOnce(new Error("offline"))
    const { onRecorded, onClose } = renderDialog()
    await screen.findByTestId("dividends-0")

    fireEvent.click(confirmButton())
    expect(await screen.findByTestId("dividends-0-error")).toHaveTextContent(
      en.management.manualPositions.holdings.errors.IN_FUTURE,
    )
    await waitFor(() => expect(confirmButton()).toBeEnabled())
    fireEvent.click(confirmButton())
    expect(await screen.findByText(copy.error)).toBeInTheDocument()

    expect(onRecorded).not.toHaveBeenCalled()
    expect(onClose).not.toHaveBeenCalled()
  })

  describe("with what is expected to be withheld", () => {
    const APRIL_RATE = "dividends-0-2025-04-10-rate"
    const estimated = (...withholding: WithholdingEstimate[]) =>
      result({ suggestions: [suggestion({ withholding })] })
    const recorded = () =>
      api.recordManualDividends.mock.calls.map(([request]) =>
        request.dividends.map(
          (dividend: { retentions: number | null }) => dividend.retentions,
        ),
      )

    it("fills it in and explains where it comes from", async () => {
      api.findManualDividends.mockResolvedValue(estimated(US_AND_ES))
      renderDialog()

      const rate = await screen.findByTestId(APRIL_RATE)
      expect(rate).toHaveTextContent(/^31.15% est.$/)
      expect(screen.getByTestId("dividends-rate")).toHaveValue("31.15")
      expect(screen.getByTestId("dividends-0-totals")).toHaveTextContent(
        // 3.75 and then 4.04 of what is left
        "€25.00 gross · €7.79 withheld · €17.21 net",
      )

      fireEvent.click(rate)
      const details = await screen.findByTestId(`${APRIL_RATE}-details`)
      const [origin, residence] = within(details).getAllByRole("listitem")
      expect(origin).toHaveTextContent(
        "United States€3.7515% of the dividend · SourceWithout a signed W-8BEN form it is 30%.",
      )
      expect(within(origin).getByRole("link")).toHaveAttribute(
        "href",
        "https://example.com/us",
      )
      expect(residence).toHaveTextContent(
        "Spain€4.0419% of what is leftGeneral rate, it may vary by entity.",
      )
      expect(details).toHaveTextContent("Checked on Dec 26, 2025")

      fireEvent.click(screen.getByTestId(`${APRIL_RATE}-details-change`))
      type(APRIL_RATE, "30")
      expect(screen.getByTestId(APRIL_RATE)).toHaveTextContent(/^30%$/)
      expect(screen.queryByTestId(`${APRIL_RATE}-details`)).toBeNull()
      fireEvent.click(confirmButton())

      await waitFor(() => expect(recorded()).toEqual([[7.5]]))
    })

    it("says what the entity does not withhold", async () => {
      api.findManualDividends.mockResolvedValue(
        estimated(estimate(0, tax("GB", 0), tax("ES", 0))),
      )
      renderDialog()

      fireEvent.click(await screen.findByTestId(APRIL_RATE))
      const details = await screen.findByTestId(`${APRIL_RATE}-details`)
      expect(details).toHaveTextContent(copy.notWithheld)
      expect(details).toHaveTextContent("My broker does not withhold this tax")
      fireEvent.click(confirmButton())

      // it is known to be nothing
      await waitFor(() => expect(recorded()).toEqual([[0]]))
    })

    it.each([
      ["another one", 30, false, /^30%$/],
      ["the same", 31.15, true, /^31.15% est.$/],
    ])(
      "goes after the last one recorded, which was %s",
      async (_, retention_rate, retention_as_estimated, text) => {
        api.findManualDividends.mockResolvedValue({
          ...estimated(US_AND_ES),
          retention_rate,
          retention_as_estimated,
        })
        renderDialog()

        expect(await screen.findByTestId(APRIL_RATE)).toHaveTextContent(text)
      },
    )

    it("no longer holds on a day with other rules", async () => {
      const until = { until: "2025-06-04" }
      api.findManualDividends.mockResolvedValue({
        ...estimated(estimate(15, US, tax("ES", 0, until))),
        retention_rate: 15,
        retention_as_estimated: true,
      })
      renderDialog()
      await screen.findByTestId(APRIL_RATE)
      fireEvent.click(screen.getByTestId("dividends-0-2025-04-10-details"))
      const pickDate = (value: string) =>
        fireEvent.change(screen.getByTestId("dividends-0-2025-04-10-date"), {
          target: { value },
        })

      pickDate("2025-06-04")
      expect(screen.getByTestId(APRIL_RATE)).toHaveTextContent(/^15% est.$/)

      pickDate("2025-06-05")
      expect(screen.getByTestId(APRIL_RATE)).toHaveTextContent(
        copy.withholdingUnknown,
      )
      fireEvent.click(confirmButton())
      await waitFor(() => expect(recorded()).toEqual([[null]]))
    })

    it("adds up what is withheld only when all of it is known", async () => {
      api.findManualDividends.mockResolvedValue(
        result({
          suggestions: [suggestion({ withholding: [US_AND_ES] }), OCTOBER],
        }),
      )
      renderDialog()

      const totals = await screen.findByTestId("dividends-0-totals")
      expect(totals).toHaveTextContent(/^€55.00 gross$/)

      typeRate("dividends-0-2025-10-09-rate", "10")
      expect(totals).toHaveTextContent(
        "€55.00 gross · €10.79 withheld · €44.21 net",
      )
    })

    it("comes back when the general one is emptied", async () => {
      api.findManualDividends.mockResolvedValue(estimated(US_AND_ES))
      renderDialog()
      await screen.findByTestId(APRIL_RATE)
      const rate = () => screen.getByTestId(APRIL_RATE)
      const general = screen.getByTestId("dividends-rate")

      type("dividends-rate", "10")
      expect(rate()).toHaveTextContent(/^10%$/)

      fireEvent.focus(general)
      fireEvent.change(general, { target: { value: "" } })
      expect(rate()).toHaveTextContent(/^31.15% est.$/)
      // not while another one may be about to be typed
      expect(general).toHaveValue("")
      fireEvent.blur(general)
      expect(general).toHaveValue("31.15")

      fireEvent.click(confirmButton())
      await waitFor(() => expect(recorded()).toEqual([[7.79]]))
    })

    it("asks what an entity does once for everything it holds", async () => {
      const british = [
        estimate(0, tax("GB", 0), tax("ES", 0)),
        estimate(19, tax("GB", 0), tax("ES", 19)),
      ]
      api.findManualDividends.mockImplementation(
        async (_entity: string, _type: string, entryId: string) =>
          entryId === "entry-uk"
            ? estimated(...british)
            : estimated(ONLY_US, US_AND_ES),
      )
      renderDialog([
        target(),
        target({ entryId: "entry-uk", name: "Oil", isin: "GB02" }),
        target({
          entityId: "entity-2",
          entityName: "Another",
          entryId: "entry-3",
        }),
      ])
      await waitFor(() => expect(confirmButton()).toBeEnabled())

      const question = screen.getByTestId("dividends-0-ways")
      expect(question).toHaveTextContent("How much does My broker withhold?")
      expect(
        within(question)
          .getAllByRole("button")
          .map(button => button.textContent),
      ).toEqual(["15% · United States", "31.15% · United States and Spain"])
      expect(screen.queryByTestId("dividends-1-ways")).toBeNull()
      expect(screen.getByTestId("dividends-2-ways")).toHaveTextContent(
        "How much does Another withhold?",
      )
      const rate = (index: number) =>
        screen.getByTestId(`dividends-${index}-rate`)
      expect(rate(0)).toHaveTextContent(copy.withholdingUnknown)

      fireEvent.click(screen.getByTestId("dividends-0-ways-1"))

      expect(screen.getByTestId("dividends-0-ways-1")).toHaveAttribute(
        "aria-pressed",
        "true",
      )
      expect(rate(0)).toHaveTextContent(/^31.15% est.$/)
      expect(rate(1)).toHaveTextContent(/^19% est.$/)
      expect(rate(2)).toHaveTextContent(copy.withholdingUnknown)

      fireEvent.click(screen.getByTestId("dividends-0-ways-0"))
      expect(rate(1)).toHaveTextContent(/^0% est.$/)
      fireEvent.click(confirmButton())
      await waitFor(() => expect(recorded()).toEqual([[3.75], [0], [null]]))
    })

    it("names the way in which nothing is withheld", async () => {
      api.findManualDividends.mockResolvedValue(
        estimated(
          estimate(0, tax("GB", 0), tax("ES", 0)),
          estimate(19, tax("GB", 0), tax("ES", 19)),
        ),
      )
      renderDialog()

      expect(await screen.findByTestId("dividends-0-ways-0")).toHaveTextContent(
        "0% · nothing withheld",
      )
      // typing one leaves nothing to ask
      type("dividends-rate", "10")
      expect(screen.queryByTestId("dividends-0-ways")).toBeNull()
    })

    it("needs the residence to be confirmed", async () => {
      general.taxResidenceCountry = null
      api.findManualDividends.mockResolvedValue(estimated(US_AND_ES))
      saveSettings.mockImplementation(async settings => {
        Object.assign(general, settings.general)
        return true
      })
      renderDialog()

      expect(
        await screen.findByTestId("dividends-residence"),
      ).toHaveTextContent("Detected tax residence: Spain.")
      expect(api.findManualDividends).toHaveBeenCalledExactlyOnceWith(
        "entity-1",
        "STOCK_ETF",
        "entry-1",
        "ES",
      )
      expect(screen.getByTestId(APRIL_RATE)).toHaveTextContent(
        copy.withholdingUnknown,
      )

      fireEvent.click(screen.getByTestId("dividends-residence-confirm"))

      await waitFor(() =>
        expect(screen.getByTestId(APRIL_RATE)).toHaveTextContent(
          /^31.15% est.$/,
        ),
      )
      expect(saveSettings).toHaveBeenCalledExactlyOnceWith(
        { general: { defaultCurrency: "EUR", taxResidenceCountry: "ES" } },
        { silent: true },
      )
      expect(screen.queryByTestId("dividends-residence")).toBeNull()
      expect(api.findManualDividends).toHaveBeenCalledOnce()
    })

    it.each([
      ["it is a guess", { code: "ES", isFallback: true }, [], undefined],
      ["it changes nothing", { code: "ES", isFallback: false }, [], "ES"],
    ])(
      "does not ask for the residence when %s",
      async (_, country, withholding, assumed) => {
        general.taxResidenceCountry = null
        detectCountry.mockResolvedValue(country)
        api.findManualDividends.mockResolvedValue(estimated(...withholding))
        renderDialog()

        await screen.findByTestId(APRIL_RATE)
        expect(screen.queryByTestId("dividends-residence")).toBeNull()
        expect(api.findManualDividends.mock.calls[0][3]).toBe(assumed)
      },
    )
  })

  describe("with splits its shares do not show", () => {
    const splits = (...suggestions: SplitSuggestion[]) => ({ suggestions })

    it("waits for the split before looking for its dividends", async () => {
      const applied = {
        entry_ids: { "entry-1": "entry-1b" },
        transactions: { created: ["tx"], updated: [], deleted: [] },
      }
      api.findManualSplits
        .mockResolvedValueOnce(
          splits(split(), split({ date: "2025-01-15", new: 1, old: 2 })),
        )
        .mockResolvedValue(splits())
      api.applyManualSplit.mockResolvedValue(applied)
      const { change, onSplitApplied } = renderDialog()

      const notice = await screen.findByTestId("dividends-0-split")
      expect(notice).toHaveTextContent("Split 10:1 · Jun 10, 2024")
      expect(screen.getByTestId("dividends-close")).toHaveTextContent("Cancel")
      expect(notice).toHaveTextContent(
        "100 → 1,000 shares€1,210.00 → €12,100.00",
      )
      // the next one depends on what is done with it
      expect(screen.queryByText(/Reverse split/)).toBeNull()
      expect(screen.queryByTestId("dividends-searching")).toBeNull()
      expect(api.findManualDividends).not.toHaveBeenCalled()
      expect(confirmButton()).toBeDisabled()

      fireEvent.click(screen.getByTestId("dividends-0-split-apply"))

      await waitFor(() =>
        expect(onSplitApplied).toHaveBeenCalledExactlyOnceWith(
          target(),
          applied,
        ),
      )
      expect(api.applyManualSplit).toHaveBeenCalledExactlyOnceWith({
        entity_id: "entity-1",
        product_type: "STOCK_ETF",
        entry_id: "entry-1",
        date: "2024-06-10",
        new: 10,
        old: 1,
      })

      change(target({ entryId: "entry-1b" }))
      expect(
        await screen.findByTestId("dividends-0-2025-04-10"),
      ).toBeInTheDocument()
      expect(api.findManualDividends).toHaveBeenCalledExactlyOnceWith(
        "entity-1",
        "STOCK_ETF",
        "entry-1b",
        "ES",
      )
      expect(screen.queryByTestId("dividends-0-split")).toBeNull()
      expect(screen.getByTestId("dividends-close")).toHaveTextContent("Close")
    })

    it("goes on when it is dismissed, which can be taken back", async () => {
      api.findManualSplits
        .mockResolvedValueOnce(splits(split()))
        .mockResolvedValueOnce(splits(split({ discarded: true })))
        .mockResolvedValue(splits(split()))
      renderDialog()

      fireEvent.click(await screen.findByTestId("dividends-0-split-discard"))

      const dismissed = await screen.findByTestId(
        "dividends-0-splits-discarded",
      )
      expect(dismissed).toHaveTextContent("1 split dismissed")
      expect(api.discardManualSplit).toHaveBeenLastCalledWith(
        expect.objectContaining({ date: "2024-06-10", discarded: true }),
      )
      expect(screen.getByTestId("dividends-0-2025-04-10")).toBeInTheDocument()

      fireEvent.click(
        screen.getByTestId("dividends-0-splits-2024-06-10-restore"),
      )
      expect(await screen.findByTestId("dividends-0-split")).toBeInTheDocument()
      expect(api.discardManualSplit).toHaveBeenLastCalledWith(
        expect.objectContaining({ discarded: false }),
      )
      expect(screen.queryByTestId("dividends-0-2025-04-10")).toBeNull()
    })

    it("stays as it was when the change fails", async () => {
      api.findManualSplits.mockResolvedValue(splits(split()))
      api.applyManualSplit.mockRejectedValue(new Error("offline"))
      api.discardManualSplit.mockRejectedValue(new Error("offline"))
      const { onSplitApplied } = renderDialog()

      fireEvent.click(await screen.findByTestId("dividends-0-split-apply"))
      expect(await screen.findByTestId("dividends-0-error")).toHaveTextContent(
        en.management.manualPositions.holdings.splits.error,
      )
      const discard = screen.getByTestId("dividends-0-split-discard")
      await waitFor(() => expect(discard).toBeEnabled())
      fireEvent.click(discard)
      await waitFor(() =>
        expect(showToast).toHaveBeenCalledWith(copy.discardError, "error"),
      )
      expect(screen.getByTestId("dividends-0-split")).toBeInTheDocument()
      expect(onSplitApplied).not.toHaveBeenCalled()
      expect(api.findManualDividends).not.toHaveBeenCalled()
    })

    it("can be tried again when they could not be looked up", async () => {
      api.findManualSplits
        .mockRejectedValueOnce(new Error("offline"))
        .mockResolvedValue(splits())
      renderDialog()

      expect(await screen.findByText(copy.unavailable)).toBeInTheDocument()
      expect(api.findManualDividends).not.toHaveBeenCalled()
      fireEvent.click(screen.getByTestId("dividends-retry"))
      expect(
        await screen.findByTestId("dividends-0-2025-04-10"),
      ).toBeInTheDocument()
    })

    it("records the dividends of the others and stays for it", async () => {
      api.findManualSplits.mockImplementation(
        async (_entity: string, _type: string, entryId: string) =>
          entryId === "entry-1" ? splits(split()) : splits(),
      )
      const oil = target({ entryId: "entry-oil", name: "Oil", isin: "ES02" })
      const { onRecorded, onClose } = renderDialog([target(), oil])
      await waitFor(() => expect(confirmButton()).toBeEnabled())
      expect(screen.getByTestId("dividends-0")).toHaveTextContent("Big Bank")

      fireEvent.click(confirmButton())

      await waitFor(() =>
        expect(onRecorded).toHaveBeenCalledExactlyOnceWith(
          [oil],
          expect.anything(),
        ),
      )
      expect(screen.getByTestId("dividends-0-split")).toBeInTheDocument()
      expect(onClose).not.toHaveBeenCalled()
    })

    it("funds have none to look for", async () => {
      renderDialog([target({ productType: ProductType.FUND })])

      expect(
        await screen.findByTestId("dividends-0-2025-04-10"),
      ).toBeInTheDocument()
      expect(api.findManualSplits).not.toHaveBeenCalled()
      expect(screen.getByText(copy.title)).toBeInTheDocument()
    })
  })

  describe("for several holdings", () => {
    const bank = target()
    const oil = target({ entryId: "entry-oil", name: "Oil", isin: "ES02" })
    const growth = target({
      entryId: "entry-g",
      name: "Growth Inc.",
      isin: "US03",
    })
    const nameless = target({ entryId: "entry-n", name: "Mystery", isin: null })
    let byEntry: Record<string, ManualDividends>

    beforeEach(() => {
      byEntry = {
        "entry-1": result({ retention_rate: 19 }),
        "entry-oil": result({ suggestions: [suggestion({ amount: 10 })] }),
        "entry-g": result({ suggestions: [] }),
        "entry-n": result({ status: "NOT_IDENTIFIED", suggestions: [] }),
      }
      api.findManualDividends.mockImplementation(
        async (_entity: string, _type: string, entryId: string) =>
          byEntry[entryId],
      )
    })

    it("gathers them and only names those with nothing to do", async () => {
      renderDialog([bank, oil, growth, nameless])

      await waitFor(() =>
        expect(screen.queryByTestId("dividends-searching")).toBeNull(),
      )
      expect(screen.getByTestId("dividends-0")).toHaveTextContent("Big Bank")
      expect(screen.getByTestId("dividends-1")).toHaveTextContent("Oil")
      const rest = screen.getByTestId("dividends-rest")
      expect(rest).toHaveTextContent(
        /Without dividends left to record: Growth Inc\.(?!\.)/,
      )
      expect(rest).toHaveTextContent(
        "Cannot be looked up, check their ISIN or ticker: Mystery.",
      )
      expect(confirmButton()).toHaveTextContent("Record 3 dividends")
    })

    it("shows the logo each one has in its page", async () => {
      byEntry["entry-g"] = byEntry["entry-1"]
      const etf = { equityType: "ETF", issuer: "Vanguard" }
      renderDialog([
        target({ equityType: "STOCK" }),
        target({ entryId: "entry-oil", isin: "ES02", ...etf }),
        target({
          entryId: "entry-g",
          isin: "ES03",
          productType: ProductType.FUND,
          issuer: "Amundi",
        }),
      ])
      await waitFor(() =>
        expect(screen.queryByTestId("dividends-searching")).toBeNull(),
      )

      expect(
        [0, 1, 2].map(index =>
          screen
            .getByTestId(`dividends-${index}`)
            .querySelector("img")
            ?.getAttribute("src"),
        ),
      ).toEqual([
        "https://static.finanze.me/icons/ticker/ES01.png",
        "icons/issuers/vanguard.png",
        "icons/issuers/amundi.png",
      ])
    })

    it("asks for an asset once however many times it is held", async () => {
      renderDialog([bank, target({ entryId: "entry-oil", name: "Same bank" })])

      await waitFor(() => expect(confirmButton()).toBeEnabled())
      expect(api.findManualDividends).toHaveBeenCalledOnce()
    })

    it("asks for a few at a time and says how far it is", async () => {
      const answers: (() => void)[] = []
      api.findManualDividends.mockImplementation(
        () =>
          new Promise(resolve => {
            answers.push(() => resolve(result()))
          }),
      )
      renderDialog(
        ["ES1", "ES2", "ES3", "ES4", "ES5"].map(isin =>
          target({ entryId: isin, isin }),
        ),
      )

      await waitFor(() =>
        expect(api.findManualDividends).toHaveBeenCalledTimes(3),
      )
      expect(api.findManualSplits).toHaveBeenCalledTimes(3)
      expect(screen.getByTestId("dividends-searching")).toHaveTextContent(
        "Looking for dividends and splits… 0 of 5",
      )
      answers[0]()
      await waitFor(() =>
        expect(screen.getByTestId("dividends-searching")).toHaveTextContent(
          "1 of 5",
        ),
      )
      await waitFor(() =>
        expect(api.findManualDividends).toHaveBeenCalledTimes(4),
      )
      // not until all of them are known
      expect(confirmButton()).toBeDisabled()
    })

    it("is asked again only once however many times it is retried", async () => {
      const names = ["ES1", "ES2", "ES3", "ES4", "ES5"]
      api.findManualDividends.mockRejectedValue(new Error("offline"))
      renderDialog(names.map(isin => target({ entryId: isin, isin })))
      const retry = await screen.findByTestId("dividends-retry")
      await waitFor(() =>
        expect(screen.queryByTestId("dividends-searching")).toBeNull(),
      )
      api.findManualDividends.mockClear()
      api.findManualDividends.mockResolvedValue(result())

      fireEvent.click(retry)

      // also gone for the ones waiting for their turn
      expect(screen.queryByTestId("dividends-retry")).toBeNull()
      await waitFor(() => expect(confirmButton()).toBeEnabled())
      expect(api.findManualDividends).toHaveBeenCalledTimes(names.length)
    })

    it("leaves alone the one opened while it was still recording", async () => {
      let finish = () => {}
      api.recordManualDividends.mockImplementation(
        () =>
          new Promise(resolve => {
            finish = () => resolve(saved("tx-1"))
          }),
      )
      const { onClose, onRecorded, open } = renderDialog([bank])
      await waitFor(() => expect(confirmButton()).toBeEnabled())
      fireEvent.click(confirmButton())

      open([oil])
      await waitFor(() => expect(confirmButton()).toBeEnabled())
      finish()

      await waitFor(() => expect(onRecorded).toHaveBeenCalledOnce())
      expect(onClose).not.toHaveBeenCalled()
    })

    it("starts from what each had withheld and applies what is typed to all", async () => {
      byEntry["entry-oil"] = result({ retention_rate: 15 })
      byEntry["entry-g"] = result({ suggestions: [suggestion({ amount: 40 })] })
      byEntry["entry-n"] = result({ retention_rate: 15 })
      renderDialog([bank, oil, growth, nameless])
      await waitFor(() => expect(confirmButton()).toBeEnabled())
      const rate = (index: number) =>
        screen.getByTestId(`dividends-${index}-rate`)

      expect(screen.getByTestId("dividends-rate")).toHaveValue("")
      expect(screen.getByTestId("dividends-rate")).toHaveAttribute(
        "placeholder",
        copy.withholdingVaries,
      )
      expect(rate(0)).toHaveTextContent(/^19%$/)
      // the others say nothing of the one nobody knows
      expect(rate(2)).toHaveTextContent(copy.withholdingUnknown)

      typeRate("dividends-1-rate", "26.375")
      type("dividends-rate", "10")

      expect(rate(0)).toHaveTextContent(/^10%$/)
      expect(rate(1)).toHaveTextContent(/^26.375%$/)
      expect(
        screen.getByTestId("dividends-1-2025-04-10-rate"),
      ).toHaveTextContent(/^26.375%$/)
      expect(screen.getByTestId("dividends-2-totals")).toHaveTextContent(
        "€40.00 gross · €4.00 withheld · €36.00 net",
      )
    })

    it("keeps only the failed ones when some are recorded", async () => {
      api.recordManualDividends
        .mockResolvedValueOnce(saved("tx-1", "tx-2"))
        .mockRejectedValueOnce(new Error("offline"))
      const { onRecorded, onClose } = renderDialog([bank, oil])
      await waitFor(() => expect(confirmButton()).toBeEnabled())

      fireEvent.click(confirmButton())

      expect(await screen.findByTestId("dividends-1-error")).toHaveTextContent(
        copy.error,
      )
      await waitFor(() =>
        expect(onRecorded).toHaveBeenCalledExactlyOnceWith([bank], {
          created: ["tx-1", "tx-2"],
          updated: [],
          deleted: [],
        }),
      )
      expect(onClose).not.toHaveBeenCalled()
      expect(confirmButton()).toHaveTextContent("Record 1 dividend")
    })
  })
})
