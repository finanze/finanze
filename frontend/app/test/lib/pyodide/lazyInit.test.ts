import { beforeEach, expect, it, vi } from "vitest"

const pyodideMocks = vi.hoisted(() => ({
  initPyodide: vi.fn(),
  loadAppModules: vi.fn(),
  loadDeferredModules: vi.fn(),
  loadLazyModules: vi.fn(),
  callPythonFunction: vi.fn(),
  registerBridgeWithPyodide: vi.fn(),
  installDeferredRequirements: vi.fn(),
  installLazyRequirements: vi.fn(),
  initBackgroundWorker: vi.fn(async () => {}),
  callBackgroundPythonFunction: vi.fn(),
}))

const clearPublicUploads = vi.hoisted(() => vi.fn())

vi.mock("@/lib/pyodide", () => pyodideMocks)

vi.mock("@/lib/pyodide/bridges/sqliteBridge", () => ({}))

vi.mock("@/lib/pyodide/bridges/filesystemBridge", () => ({
  clearPublicUploads,
}))

vi.mock("@/lib/capacitor/appConsole", () => ({
  appConsole: { info: vi.fn(), error: vi.fn() },
}))

beforeEach(() => {
  vi.resetModules()
  clearPublicUploads.mockReset()
})

it("clears the public folder once the app has loaded, without waiting", async () => {
  clearPublicUploads.mockReturnValue(new Promise(() => {}))
  const init = await import("@/lib/pyodide/init")

  await init.ensureCoreInitialized()
  await init.waitForFeatureFlags()
  expect(clearPublicUploads).not.toHaveBeenCalled()

  await init.ensureInitialized("POST", "/real-estate")
  await init.waitForLazyInit()
  await init.ensureInitialized("POST", "/real-estate")
  expect(clearPublicUploads).toHaveBeenCalledTimes(1)
})
