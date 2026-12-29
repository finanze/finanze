import { act, cleanup, renderHook, waitFor } from "@testing-library/react"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"

import type { ExposureHolding } from "@/types/instrumentExposure"
import type { EntitiesPosition } from "@/types/position"

const api = vi.hoisted(() => ({
  getPortfolioExposure: vi.fn(),
  setInstrumentExposure: vi.fn(),
  updateInstrumentProfiles: vi.fn(),
}))
vi.mock("@/services/api", () => api)

const reportError = vi.hoisted(() => vi.fn())
vi.mock("@/lib/telemetry", () => ({ reportError }))
vi.mock("@/lib/mobile", () => ({ waitForLazyInit: async () => {} }))

const state = vi.hoisted(() => ({
  financial: {
    positionsData: null as EntitiesPosition | null,
    backgroundUpdatesReady: true,
  },
  currency: "EUR",
}))
vi.mock("@/context/FinancialDataContext", () => ({
  useFinancialData: () => state.financial,
}))
vi.mock("@/context/AppContext", () => ({
  useAppContext: () => ({
    settings: { general: { defaultCurrency: state.currency } },
  }),
}))

import {
  InstrumentExposureProvider,
  useInstrumentExposure,
} from "@/context/InstrumentExposureContext"

const holding = (key: string) => ({ key, name: key }) as ExposureHolding
const answer = (...keys: string[]) => ({ holdings: keys.map(holding) })

const holds = (...isins: string[]) => {
  state.financial = {
    ...state.financial,
    positionsData: {
      positions: {
        broker: [
          {
            products: {
              FUND: { entries: isins.map(isin => ({ isin, name: isin })) },
            },
          },
        ],
      },
    } as unknown as EntitiesPosition,
  }
}

const use = (enabled = true) =>
  renderHook(({ on }) => useInstrumentExposure(on), {
    wrapper: InstrumentExposureProvider,
    initialProps: { on: enabled },
  })

const settle = () => act(async () => {})

beforeEach(() => {
  vi.resetAllMocks()
  vi.spyOn(console, "error").mockImplementation(() => {})
  state.currency = "EUR"
  state.financial = { positionsData: null, backgroundUpdatesReady: true }
  holds("A")
  api.getPortfolioExposure.mockResolvedValue(answer("A"))
  api.updateInstrumentProfiles.mockResolvedValue({ registered: 0, updated: 0 })
  api.setInstrumentExposure.mockResolvedValue(undefined)
})
afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
})

describe("what is known of the holdings", () => {
  it("is asked for only when something shows it", async () => {
    const { result, rerender } = use(false)
    await settle()
    expect(api.getPortfolioExposure).not.toHaveBeenCalled()
    expect(result.current.holdings).toBeNull()

    rerender({ on: true })

    await waitFor(() => expect(result.current.byKey.has("A")).toBe(true))
    expect(api.getPortfolioExposure).toHaveBeenCalledExactlyOnceWith("EUR")
  })

  it("is asked for again when the positions or the currency change", async () => {
    const { rerender } = use()
    await settle()

    holds("A", "B")
    rerender({ on: true })
    await settle()
    expect(api.getPortfolioExposure).toHaveBeenCalledTimes(2)

    state.currency = "USD"
    rerender({ on: true })
    await settle()
    expect(api.getPortfolioExposure).toHaveBeenLastCalledWith("USD")
  })

  it("can be tried again after failing", async () => {
    api.getPortfolioExposure.mockRejectedValueOnce(new Error("offline"))
    const { result } = use()
    await waitFor(() => expect(result.current.failed).toBe(true))

    await act(() => result.current.refresh())

    expect(result.current.failed).toBe(false)
    expect(result.current.holdings).toHaveLength(1)
  })

  it("ignores an answer that arrives after a newer one", async () => {
    let answerLate: (value: unknown) => void = () => {}
    api.getPortfolioExposure.mockReturnValueOnce(
      new Promise(resolve => (answerLate = resolve)),
    )
    const { result } = use()
    api.getPortfolioExposure.mockResolvedValueOnce(answer("NEW"))
    await act(() => result.current.refresh())

    await act(async () => answerLate(answer("OLD")))

    expect([...result.current.byKey.keys()]).toEqual(["NEW"])
  })
})

describe("looking up the profiles", () => {
  it("waits until a backup can no longer be imported", async () => {
    state.financial.backgroundUpdatesReady = false
    const { rerender } = use(false)
    await settle()
    expect(api.updateInstrumentProfiles).not.toHaveBeenCalled()

    state.financial = { ...state.financial, backgroundUpdatesReady: true }
    rerender({ on: false })
    await settle()

    expect(api.updateInstrumentProfiles).toHaveBeenCalledOnce()
  })

  it("is done again only when something new is held", async () => {
    const { rerender } = use(false)
    await settle()

    holds("A")
    rerender({ on: false })
    await settle()
    expect(api.updateInstrumentProfiles).toHaveBeenCalledOnce()

    holds("A", "B")
    rerender({ on: false })
    await settle()
    expect(api.updateInstrumentProfiles).toHaveBeenCalledTimes(2)
  })

  it("shows what it found", async () => {
    api.updateInstrumentProfiles.mockResolvedValue({
      registered: 1,
      updated: 1,
    })
    use()

    await waitFor(() =>
      expect(api.getPortfolioExposure).toHaveBeenCalledTimes(2),
    )
  })

  it("does not get in the way when it fails", async () => {
    const error = new Error("offline")
    api.updateInstrumentProfiles.mockRejectedValue(error)
    const { result } = use()

    await waitFor(() =>
      expect(reportError).toHaveBeenCalledWith(error, {
        phase: "update_instrument_profiles",
      }),
    )
    expect(result.current.failed).toBe(false)
    expect(result.current.holdings).toHaveLength(1)
  })
})

describe("saving what the user says", () => {
  const region = {
    key: "A",
    dimension: "REGION",
    weights: { JAPAN: 100 },
  } as const
  const sector = { key: "A", dimension: "SECTOR", weights: null } as const

  it("saves each one and reads them back", async () => {
    const { result } = use()
    await settle()

    await act(() => result.current.saveExposures([region, sector]))

    expect(api.setInstrumentExposure.mock.calls).toEqual([[region], [sector]])
    expect(api.getPortfolioExposure).toHaveBeenCalledTimes(2)
  })

  it("says when it could not, and still reads what was saved", async () => {
    const { result } = use()
    await settle()
    api.setInstrumentExposure
      .mockResolvedValueOnce(undefined)
      .mockRejectedValueOnce(new Error("offline"))

    await act(async () => {
      await expect(
        result.current.saveExposures([region, sector]),
      ).rejects.toThrow("offline")
    })

    expect(api.getPortfolioExposure).toHaveBeenCalledTimes(2)
  })
})
