import { act, cleanup, renderHook } from "@testing-library/react"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"

const calculateRental = vi.hoisted(() => vi.fn())
vi.mock("@/services/api", () => ({ calculateRental }))

import { useRentalAnalyses, useRentalAnalysis } from "@/hooks/useRentalAnalysis"
import type { RentalAnalysis, RentalCalculationRequest } from "@/types/rental"

const request = (purchase_price: number) =>
  ({ purchase_price }) as RentalCalculationRequest
const analysis = (total_cost: number) => ({ total_cost }) as RentalAnalysis
const wait = (ms: number) =>
  act(async () => {
    await vi.advanceTimersByTimeAsync(ms)
  })

const renderAnalysis = (initial?: RentalAnalysis) =>
  renderHook(
    ({ price }: { price: number | null }) =>
      useRentalAnalysis(price === null ? null : request(price), initial),
    { initialProps: { price: 1 as number | null } },
  )

describe("useRentalAnalysis", () => {
  beforeEach(() => {
    vi.useFakeTimers()
    calculateRental.mockReset()
    calculateRental.mockImplementation(async (r: RentalCalculationRequest) =>
      analysis(r.purchase_price),
    )
  })

  afterEach(() => {
    cleanup()
    vi.useRealTimers()
    vi.restoreAllMocks()
  })

  it("asks once per typing pause", async () => {
    const { result, rerender } = renderAnalysis()
    await wait(100)
    rerender({ price: 12 })
    await wait(100)
    rerender({ price: 123 })
    await wait(300)

    expect(calculateRental).toHaveBeenCalledTimes(1)
    expect(result.current).toEqual({
      analysis: analysis(123),
      isUpdating: false,
    })
  })

  it("does not ask again when nothing changed", async () => {
    const { rerender } = renderAnalysis()
    await wait(300)
    rerender({ price: 1 })
    await wait(300)

    expect(calculateRental).toHaveBeenCalledTimes(1)
  })

  it("starts with the saved figures and keeps the last ones meanwhile", async () => {
    const { result, rerender } = renderAnalysis(analysis(99))
    expect(result.current).toEqual({ analysis: analysis(99), isUpdating: true })

    await wait(300)
    rerender({ price: 2 })
    expect(result.current).toEqual({ analysis: analysis(1), isUpdating: true })
  })

  it("ignores an answer that arrives after a newer one", async () => {
    const answers: Record<number, (value: RentalAnalysis) => void> = {}
    calculateRental.mockImplementation(
      (r: RentalCalculationRequest) =>
        new Promise(resolve => {
          answers[r.purchase_price] = resolve
        }),
    )
    const { result, rerender } = renderAnalysis()
    await wait(300)
    rerender({ price: 2 })
    await wait(300)
    await act(async () => answers[2](analysis(2)))
    await act(async () => answers[1](analysis(1)))

    expect(result.current).toEqual({ analysis: analysis(2), isUpdating: false })
  })

  it("shows no figures when the calculation fails", async () => {
    vi.spyOn(console, "error").mockImplementation(() => {})
    calculateRental.mockRejectedValue(new Error("boom"))
    const { result } = renderAnalysis(analysis(99))
    await wait(300)

    expect(result.current).toEqual({ analysis: null, isUpdating: false })
  })

  it("asks nothing while the form is closed", async () => {
    const { result, rerender } = renderAnalysis()
    await wait(300)
    rerender({ price: null })
    await wait(300)

    expect(calculateRental).toHaveBeenCalledTimes(1)
    expect(result.current).toEqual({ analysis: null, isUpdating: false })
  })
})

describe("useRentalAnalyses", () => {
  beforeEach(() => {
    vi.useFakeTimers()
    calculateRental.mockReset()
    calculateRental.mockImplementation(async (r: RentalCalculationRequest) =>
      analysis(r.purchase_price),
    )
  })

  afterEach(() => {
    cleanup()
    vi.useRealTimers()
    vi.restoreAllMocks()
  })

  const renderAnalyses = (initial: Record<string, number | null>) =>
    renderHook(
      ({ prices }: { prices: Record<string, number | null> }) =>
        useRentalAnalyses(
          Object.fromEntries(
            Object.entries(prices).map(([id, price]) => [
              id,
              price === null ? null : request(price),
            ]),
          ),
        ),
      { initialProps: { prices: initial } },
    )

  it("asks again only for the one that changed", async () => {
    const { result, rerender } = renderAnalyses({ a: 1, b: 2 })
    await wait(300)
    expect(calculateRental).toHaveBeenCalledTimes(2)

    rerender({ prices: { a: 1, b: 3 } })
    expect(result.current).toEqual({
      a: { analysis: analysis(1), isUpdating: false },
      b: { analysis: analysis(2), isUpdating: true },
    })
    await wait(300)
    expect(calculateRental).toHaveBeenCalledTimes(3)
    expect(result.current.b).toEqual({
      analysis: analysis(3),
      isUpdating: false,
    })
  })

  it("does not lose the one on its way when another changes", async () => {
    const { result, rerender } = renderAnalyses({ a: 1, b: 2 })
    await wait(100)
    rerender({ prices: { a: 1, b: 3 } })
    await wait(300)

    expect(result.current.a.analysis).toEqual(analysis(1))
    expect(result.current.b.analysis).toEqual(analysis(3))
  })

  it("keeps the others when one fails or has nothing to ask", async () => {
    vi.spyOn(console, "error").mockImplementation(() => {})
    calculateRental.mockImplementation(async (r: RentalCalculationRequest) => {
      if (r.purchase_price === 2) throw new Error("boom")
      return analysis(r.purchase_price)
    })
    const { result, rerender } = renderAnalyses({ a: 1, b: 2, c: null })
    await wait(300)
    expect(result.current).toEqual({
      a: { analysis: analysis(1), isUpdating: false },
      b: { analysis: null, isUpdating: false },
    })

    rerender({ prices: { a: 1 } })
    await wait(300)
    expect(result.current).toEqual({
      a: { analysis: analysis(1), isUpdating: false },
    })
    expect(calculateRental).toHaveBeenCalledTimes(2)
  })
})
