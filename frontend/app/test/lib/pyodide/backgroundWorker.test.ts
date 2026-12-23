import { beforeEach, describe, expect, it, vi } from "vitest"

const pyodideMocks = vi.hoisted(() => ({
  initPyodide: vi.fn(),
  loadAppModules: vi.fn(),
  loadDeferredModules: vi.fn(),
  loadLazyModules: vi.fn(),
  callPythonFunction: vi.fn(),
  registerBridgeWithPyodide: vi.fn(),
  installDeferredRequirements: vi.fn(),
  installLazyRequirements: vi.fn(),
  initBackgroundWorker: vi.fn(),
  callBackgroundPythonFunction: vi.fn(),
}))

const telemetryMocks = vi.hoisted(() => ({
  reportError: vi.fn(),
}))

const bridgeMocks = vi.hoisted(() => ({
  blockSharedConnectionAttach: vi.fn(),
  unblockSharedConnectionAttach: vi.fn(),
}))

const consoleMocks = vi.hoisted(() => ({
  debug: vi.fn(),
  info: vi.fn(),
  warn: vi.fn(),
  error: vi.fn(),
}))

vi.mock("@/lib/pyodide", () => pyodideMocks)

vi.mock("@/lib/telemetry", () => telemetryMocks)

vi.mock("@/lib/pyodide/bridges/sqliteBridge", () => bridgeMocks)

vi.mock("@/lib/capacitor/appConsole", () => ({ appConsole: consoleMocks }))

type Init = typeof import("@/lib/pyodide/init")
let init: Init
let rejectPendingConnect: ((error: Error) => void) | null

function pythonCalls(fn: string) {
  return pyodideMocks.callBackgroundPythonFunction.mock.calls.filter(
    call => call[1] === fn,
  )
}

async function flush() {
  for (let i = 0; i < 3; i++) {
    await new Promise(resolve => setTimeout(resolve, 0))
  }
}

beforeEach(async () => {
  vi.clearAllMocks()
  rejectPendingConnect = null
  pyodideMocks.initPyodide.mockResolvedValue(undefined)
  pyodideMocks.loadAppModules.mockResolvedValue(undefined)
  pyodideMocks.loadDeferredModules.mockResolvedValue(undefined)
  pyodideMocks.loadLazyModules.mockResolvedValue(undefined)
  pyodideMocks.callPythonFunction.mockResolvedValue(undefined)
  pyodideMocks.installDeferredRequirements.mockResolvedValue(undefined)
  pyodideMocks.installLazyRequirements.mockResolvedValue(undefined)
  pyodideMocks.initBackgroundWorker.mockResolvedValue(undefined)
  pyodideMocks.callBackgroundPythonFunction.mockImplementation(
    async (_module: string, fn: string) => {
      if (fn !== "connect") return undefined
      return new Promise((_, reject) => {
        rejectPendingConnect = reject
      })
    },
  )
  bridgeMocks.blockSharedConnectionAttach.mockImplementation(() =>
    rejectPendingConnect?.(new Error("attach cancelled")),
  )
  vi.resetModules()
  init = await import("@/lib/pyodide/init")
})

describe("background worker connect/disconnect", () => {
  it("cancels a pending connect on disconnect without hanging or failing", async () => {
    const connecting = init.connectBackgroundWorker("user")
    await flush()
    expect(pythonCalls("connect")).toHaveLength(1)

    await init.disconnectBackgroundWorker()

    await expect(connecting).resolves.toBeUndefined()
    expect(bridgeMocks.blockSharedConnectionAttach).toHaveBeenCalledWith("bg")
    expect(bridgeMocks.unblockSharedConnectionAttach).toHaveBeenCalledWith("bg")
    expect(pythonCalls("disconnect")).toHaveLength(1)
    expect(consoleMocks.error).not.toHaveBeenCalled()
    expect(init.isBackgroundReady()).toBe(false)
  })

  it("unblocks attach before the next connect after a disconnect", async () => {
    init.connectBackgroundWorker("user")
    await flush()
    await init.disconnectBackgroundWorker()

    pyodideMocks.callBackgroundPythonFunction.mockResolvedValue(undefined)
    await expect(init.connectBackgroundWorker("user")).resolves.toBeUndefined()

    const unblockOrder =
      bridgeMocks.unblockSharedConnectionAttach.mock.invocationCallOrder[0]
    const lastConnectOrder =
      pyodideMocks.callBackgroundPythonFunction.mock.invocationCallOrder.at(-1)!
    expect(unblockOrder).toBeLessThan(lastConnectOrder)
    expect(init.isBackgroundReady()).toBe(true)
  })

  it("still rejects and allows a retry on a genuine connect failure", async () => {
    pyodideMocks.callBackgroundPythonFunction.mockImplementation(
      async (_module: string, fn: string) => {
        if (fn === "connect") throw new Error("Cannot open the DB")
        return undefined
      },
    )

    await expect(init.connectBackgroundWorker("user")).rejects.toThrow(
      "Cannot open the DB",
    )
    expect(consoleMocks.error).toHaveBeenCalled()

    await expect(init.connectBackgroundWorker("user")).rejects.toThrow(
      "Cannot open the DB",
    )
    expect(pythonCalls("connect")).toHaveLength(2)
    expect(bridgeMocks.blockSharedConnectionAttach).not.toHaveBeenCalled()
  })

  it("does not block attach when nothing is connecting", async () => {
    await init.disconnectBackgroundWorker()

    expect(bridgeMocks.blockSharedConnectionAttach).not.toHaveBeenCalled()
    expect(pythonCalls("disconnect")).toHaveLength(0)
  })
})

describe("deferred init recovery", () => {
  it("reports background deferred init failures without caching the rejected promise", async () => {
    let failDeferred = true
    pyodideMocks.callPythonFunction.mockImplementation(
      async (_module: string, fn: string) => {
        if (fn === "initialize_deferred" && failDeferred) {
          throw new Error("PythonError: transient timeout")
        }
        return undefined
      },
    )

    await init.ensureInitialized("GET", "/api/v1/status")
    init.triggerDeferredInit()
    await flush()

    expect(telemetryMocks.reportError).toHaveBeenCalledWith(
      expect.objectContaining({ message: "PythonError: transient timeout" }),
      { phase: "deferred_init" },
    )

    failDeferred = false
    await expect(
      init.ensureInitialized("POST", "/api/v1/login"),
    ).resolves.toBeUndefined()
  })
})

describe("startup order", () => {
  it("loads the background runtime once the deferred routes are ready", async () => {
    let finishDeferred = () => {}
    pyodideMocks.callPythonFunction.mockImplementation(
      (_module: string, fn: string) =>
        fn === "initialize_deferred"
          ? new Promise<void>(resolve => (finishDeferred = resolve))
          : Promise.resolve(undefined),
    )

    await init.ensureInitialized("GET", "/api/v1/status")
    init.triggerDeferredInit()
    await flush()
    expect(pyodideMocks.initBackgroundWorker).not.toHaveBeenCalled()

    finishDeferred()
    await flush()
    expect(pyodideMocks.initBackgroundWorker).toHaveBeenCalledTimes(1)
  })

  it("does not make the login wait for the background runtime", async () => {
    pyodideMocks.initBackgroundWorker.mockReturnValue(new Promise(() => {}))

    await expect(
      init.ensureInitialized("POST", "/api/v1/login"),
    ).resolves.toBeUndefined()
  })

  it("asks Python for the flags only after the deferred init", async () => {
    await init.waitForFeatureFlags()
    await init.waitForFreshFeatureFlags()

    const calls = pyodideMocks.callPythonFunction.mock.calls.map(
      call => call[1],
    )
    expect(calls.filter(fn => fn === "initialize_deferred")).toHaveLength(1)
    expect(calls.slice(calls.indexOf("initialize_deferred"))).toEqual([
      "initialize_deferred",
      "wait_feature_flags",
      "wait_fresh_feature_flags",
    ])
  })
})
