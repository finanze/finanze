import { act, cleanup, renderHook } from "@testing-library/react"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"

import {
  BENCHMARK_PREFERENCE_KEY,
  setBenchmarkPreference,
  useBenchmarkPreference,
} from "@/hooks/useBenchmarkPreference"

describe("useBenchmarkPreference", () => {
  beforeEach(() => {
    localStorage.clear()
  })

  afterEach(() => {
    cleanup()
    vi.restoreAllMocks()
    // leaves the module state clean for the next test
    setBenchmarkPreference(null)
    localStorage.clear()
  })

  it("persists the selection", () => {
    const { result } = renderHook(() => useBenchmarkPreference())

    act(() => result.current[1]("GOLD"))

    expect(result.current[0]).toBe("GOLD")
    expect(localStorage.getItem(BENCHMARK_PREFERENCE_KEY)).toBe("GOLD")
  })

  it("keeps the selection in memory when storage rejects writes", () => {
    localStorage.setItem(BENCHMARK_PREFERENCE_KEY, "SP500")
    const setItem = vi
      .spyOn(Storage.prototype, "setItem")
      .mockImplementation(() => {
        throw new DOMException("quota", "QuotaExceededError")
      })
    const { result } = renderHook(() => useBenchmarkPreference())
    expect(result.current[0]).toBe("SP500")

    act(() => result.current[1]("MSCI_WORLD"))

    expect(result.current[0]).toBe("MSCI_WORLD")

    setItem.mockRestore()
    act(() => result.current[1]("GOLD"))

    expect(result.current[0]).toBe("GOLD")
    expect(localStorage.getItem(BENCHMARK_PREFERENCE_KEY)).toBe("GOLD")
  })
})
