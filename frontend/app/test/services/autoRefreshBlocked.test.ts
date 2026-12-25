import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import {
  getAutoRefreshCandidates,
  recordAutoRefreshFailure,
  requiresUserAction,
  resetAutoRefreshState,
} from "@/services/autoRefreshService"
import { AutoRefreshMaxOutdatedTime, FetchResultCode } from "@/types"
import { buildEntity } from "../hooks/autoRefresh/builders"

describe("auto-refresh after an entity blocks access", () => {
  beforeEach(() => {
    vi.useFakeTimers()
    resetAutoRefreshState()
  })
  afterEach(() => {
    vi.useRealTimers()
    resetAutoRefreshState()
  })

  it("waits the configured time before trying again", () => {
    const entity = buildEntity()
    const candidates = () =>
      getAutoRefreshCandidates(
        [entity],
        AutoRefreshMaxOutdatedTime.THREE_HOURS,
        [],
      )
    expect(candidates()).toHaveLength(1)

    recordAutoRefreshFailure(entity.id, { code: FetchResultCode.BLOCKED })
    expect(candidates()).toHaveLength(0)

    vi.advanceTimersByTime(3 * 60 * 60 * 1000)
    expect(candidates()).toHaveLength(1)
  })
})

describe("auto-refresh of a bank that shares no accounts", () => {
  it("waits for the user", () => {
    expect(
      requiresUserAction({
        lastAttempt: "2026-01-01T00:00:00Z",
        retryCount: 0,
        lastCode: FetchResultCode.NO_SHARED_ACCOUNTS,
      }),
    ).toBe(true)
  })
})
