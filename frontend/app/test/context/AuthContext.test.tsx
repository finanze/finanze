import { act, cleanup, render, waitFor } from "@testing-library/react"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { AuthProvider, useAuth } from "@/context/AuthContext"
import { getFeatureFlags, setFeatureFlags } from "@/context/featureFlagsStore"
import { AuthResultCode, FFStatus } from "@/types"

const api = vi.hoisted(() => ({
  checkStatus: vi.fn(),
  login: vi.fn(),
  logout: vi.fn(),
  signup: vi.fn(),
  changePassword: vi.fn(),
  changeUsername: vi.fn(),
}))
const mobile = vi.hoisted(() => ({
  connectBackgroundWorker: vi.fn(),
  disconnectBackgroundWorker: vi.fn(),
  waitForFeatureFlags: vi.fn(),
  waitForFreshFeatureFlags: vi.fn(),
}))
const region = vi.hoisted(() => ({ isDeviceInRestrictedRegion: vi.fn() }))

vi.mock("@/services/api", () => api)
vi.mock("@/lib/mobile", () => mobile)
vi.mock("@/lib/platform", () => ({ isNativeMobile: () => true }))
vi.mock("@/lib/regionRestriction", () => region)
vi.mock("@/hooks/useBackupStatus", () => ({ resetBackupStatusCache: vi.fn() }))

const SAVED = { CLOUD: FFStatus.ON }
const FRESH = { CLOUD: FFStatus.ON, RESTRICTED_COUNTRIES: FFStatus.ON }
const never = new Promise<void>(() => {})

let auth: ReturnType<typeof useAuth>

function Probe() {
  auth = useAuth()
  return null
}

function statusWith(features: Record<string, FFStatus>, status = "LOCKED") {
  return { status, lastLogged: "user", features }
}

async function start() {
  render(
    <AuthProvider>
      <Probe />
    </AuthProvider>,
  )
  await waitFor(() => expect(auth.isInitializing).toBe(false))
}

beforeEach(() => {
  vi.resetAllMocks()
  setFeatureFlags({})
  api.checkStatus.mockResolvedValue(statusWith(SAVED))
  api.login.mockResolvedValue({ code: AuthResultCode.SUCCESS })
  mobile.waitForFeatureFlags.mockResolvedValue(undefined)
  mobile.waitForFreshFeatureFlags.mockResolvedValue(undefined)
  region.isDeviceInRestrictedRegion.mockResolvedValue(false)
})

afterEach(cleanup)

describe("AuthContext feature flags on mobile", () => {
  it("logs in while the fresh flags are still loading", async () => {
    mobile.waitForFreshFeatureFlags.mockReturnValue(never)
    await start()
    expect(getFeatureFlags()).toEqual(SAVED)

    api.login.mockImplementation(async () => {
      api.checkStatus.mockResolvedValue(statusWith(SAVED, "UNLOCKED"))
      return { code: AuthResultCode.SUCCESS }
    })
    const result = await act(() => auth.login("user", "pass"))

    expect(result.code).toBe(AuthResultCode.SUCCESS)
    expect(auth.isAuthenticated).toBe(true)
    expect(region.isDeviceInRestrictedRegion).toHaveBeenCalledWith(SAVED)
  })

  it("applies the fresh flags when they arrive", async () => {
    let arrive = () => {}
    mobile.waitForFreshFeatureFlags.mockReturnValue(
      new Promise<void>(resolve => (arrive = resolve)),
    )
    await start()
    expect(getFeatureFlags()).toEqual(SAVED)

    api.checkStatus.mockResolvedValue(statusWith(FRESH))
    await act(async () => arrive())

    await waitFor(() => expect(getFeatureFlags()).toEqual(FRESH))
  })

  it("does not check the region until the flags are known", async () => {
    let known = () => {}
    api.checkStatus.mockResolvedValue(statusWith({}))
    mobile.waitForFreshFeatureFlags.mockReturnValue(never)
    mobile.waitForFeatureFlags.mockReturnValue(
      new Promise<void>(resolve => (known = resolve)),
    )
    region.isDeviceInRestrictedRegion.mockImplementation(
      async flags => flags.RESTRICTED_COUNTRIES === FFStatus.ON,
    )
    await start()

    let pending!: ReturnType<typeof auth.login>
    act(() => {
      pending = auth.login("user", "pass")
    })
    expect(region.isDeviceInRestrictedRegion).not.toHaveBeenCalled()

    api.checkStatus.mockResolvedValue(statusWith(FRESH))
    const result = await act(async () => {
      known()
      return pending
    })

    expect(result.code).toBe(AuthResultCode.REGION_RESTRICTED)
    expect(api.login).not.toHaveBeenCalled()
  })

  it("still logs in when the flags cannot be read", async () => {
    vi.spyOn(console, "error").mockImplementation(() => {})
    mobile.waitForFreshFeatureFlags.mockRejectedValue(new Error("offline"))
    mobile.waitForFeatureFlags.mockRejectedValue(new Error("offline"))
    await start()

    const result = await act(() => auth.login("user", "pass"))

    expect(result.code).toBe(AuthResultCode.SUCCESS)
  })
})

describe("AuthContext username change", () => {
  const unlocked = {
    ...statusWith(SAVED, "UNLOCKED"),
    user: { id: "id", username: "user", path: "/data" },
  }

  it("is not allowed when the server does not say so", async () => {
    api.checkStatus.mockResolvedValue(unlocked)
    await start()

    expect(auth.usernameChangeAllowed).toBe(false)
  })

  it("shows the new name everywhere once the server accepts it", async () => {
    api.checkStatus.mockResolvedValue({
      ...unlocked,
      usernameChangeAllowed: true,
    })
    await start()
    expect(auth.usernameChangeAllowed).toBe(true)

    await act(() => auth.changeUsername("renamed"))

    expect(api.changeUsername).toHaveBeenCalledWith({ username: "renamed" })
    expect(auth.user).toEqual({ ...unlocked.user, username: "renamed" })
    expect(auth.lastLoggedUser).toBe("renamed")
  })

  it("keeps the old name when the server rejects the new one", async () => {
    api.checkStatus.mockResolvedValue(unlocked)
    api.changeUsername.mockRejectedValue(new Error("taken"))
    await start()

    await act(() =>
      expect(auth.changeUsername("renamed")).rejects.toThrow("taken"),
    )

    expect(auth.user).toEqual(unlocked.user)
    expect(auth.lastLoggedUser).toBe("user")
  })
})
