import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import {
  getAutoRefreshCandidates,
  recordAutoRefreshFailure,
  recordAutoRefreshSuccess,
  recordManualRefreshFailure,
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

  it("waits longer when the entity asks for it", () => {
    const entity = buildEntity()
    const candidates = () =>
      getAutoRefreshCandidates(
        [entity],
        AutoRefreshMaxOutdatedTime.THREE_HOURS,
        [],
      )
    recordAutoRefreshFailure(entity.id, {
      code: FetchResultCode.BLOCKED,
      details: { wait: 24 * 60 * 60 },
    })

    vi.advanceTimersByTime(23 * 60 * 60 * 1000)
    expect(candidates()).toHaveLength(0)

    vi.advanceTimersByTime(60 * 60 * 1000)
    expect(candidates()).toHaveLength(1)
  })
})

describe("auto-refresh after an entity rejects the credentials", () => {
  const entity = buildEntity()
  const candidates = () =>
    getAutoRefreshCandidates([entity], AutoRefreshMaxOutdatedTime.THREE_HOURS, [
      { id: entity.id },
    ])

  beforeEach(() => {
    vi.useFakeTimers()
    resetAutoRefreshState()
  })
  afterEach(() => {
    vi.useRealTimers()
    resetAutoRefreshState()
  })

  it.each([
    ["an automatic", recordAutoRefreshFailure],
    ["a manual", recordManualRefreshFailure],
  ])("stops after %s update until it works again", (_, record) => {
    expect(candidates()).toHaveLength(1)

    record(entity.id, { code: FetchResultCode.INVALID_CREDENTIALS })
    vi.advanceTimersByTime(7 * 24 * 60 * 60 * 1000)
    expect(candidates()).toHaveLength(0)

    recordAutoRefreshSuccess(entity.id)
    expect(candidates()).toHaveLength(1)
  })

  it("ignores other failures of a manual update", () => {
    recordManualRefreshFailure(entity.id, {
      code: FetchResultCode.UNEXPECTED_LOGIN_ERROR,
    })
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
