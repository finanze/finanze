import { act, cleanup, renderHook } from "@testing-library/react"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"

const calculateRental = vi.hoisted(() => vi.fn())
vi.mock("@/services/api", () => ({ calculateRental }))

import { useRentalAnalysis } from "@/hooks/useRentalAnalysis"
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
