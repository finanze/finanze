// @vitest-environment node
import { EventEmitter } from "node:events"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { BackendController } from "../../electron/main/backend-controller"
import { OS } from "../../electron/types"

const { spawnMock, killProcessTree, findAndKillProcesses } = vi.hoisted(() => ({
  spawnMock: vi.fn(),
  killProcessTree: vi.fn(async () => {}),
  findAndKillProcesses: vi.fn(async () => {}),
}))

vi.mock("node:child_process", () => ({ spawn: spawnMock }))
vi.mock("../../electron/main/logging", () => ({ rawLog: vi.fn() }))
vi.mock("../../electron/main/windows-process", () => ({
  killProcessTree,
  findAndKillProcesses,
}))
vi.mock("node:fs", () => ({
  existsSync: () => false,
  readdirSync: () => ["finanze-server-test"],
}))

class FakeChild extends EventEmitter {
  pid = 1234
  stdout = new EventEmitter()
  stderr = new EventEmitter()
  kill = vi.fn(() => true)
}

async function startBackend({ os = OS.MAC, isDev = true } = {}) {
  const child = new FakeChild()
  spawnMock.mockReturnValue(child)
  const controller = new BackendController({
    appConfig: {
      isDev,
      os,
      arch: "arm64",
      ports: { backend: 7592 },
      urls: { backend: "http://localhost:7592", vite: "" },
    },
    devEntryPoint: "finanze",
    defaultArgs: { port: 7592, logLevel: "INFO" },
  })
  await controller.start()
  child.emit("spawn")
  return { controller, child }
}

describe("BackendController.stop", () => {
  beforeEach(() => {
    vi.useFakeTimers()
    vi.spyOn(console, "info").mockImplementation(() => {})
    vi.spyOn(console, "warn").mockImplementation(() => {})
  })

  afterEach(() => {
    vi.useRealTimers()
    vi.restoreAllMocks()
  })

  it("does not force kill a backend that exits after SIGTERM", async () => {
    const { controller, child } = await startBackend()

    const stopping = controller.stop()
    expect(child.kill).toHaveBeenCalledWith()
    child.emit("close", 0)

    expect((await stopping).state).toBe("stopped")
    await vi.advanceTimersByTimeAsync(30_000)
    expect(child.kill).toHaveBeenCalledTimes(1)
  })

  it("force kills a backend that does not exit in time", async () => {
    const { controller, child } = await startBackend()

    const stopping = controller.stop()
    await vi.advanceTimersByTimeAsync(29_999)
    expect(child.kill).toHaveBeenCalledTimes(1)

    await vi.advanceTimersByTimeAsync(1)
    expect(child.kill).toHaveBeenLastCalledWith("SIGKILL")

    child.emit("close", null)
    expect((await stopping).state).toBe("stopped")
  })
})

describe("BackendController.stop on Windows", () => {
  beforeEach(() => {
    vi.stubGlobal(
      "process",
      Object.assign(Object.create(process), { resourcesPath: "C:\\app" }),
    )
    vi.spyOn(console, "info").mockImplementation(() => {})
    killProcessTree.mockReset().mockResolvedValue(undefined)
    findAndKillProcesses.mockReset().mockResolvedValue(undefined)
  })

  afterEach(() => {
    vi.unstubAllGlobals()
    vi.restoreAllMocks()
  })

  it("ends the backend with its children and what was left behind", async () => {
    const { controller, child } = await startBackend({
      os: OS.WINDOWS,
      isDev: false,
    })
    killProcessTree.mockImplementation(async () => {
      child.emit("close", 1)
    })

    expect((await controller.stop()).state).toBe("stopped")
    expect(killProcessTree).toHaveBeenCalledExactlyOnceWith(1234)
    expect(findAndKillProcesses).toHaveBeenCalledOnce()
    expect(child.kill).not.toHaveBeenCalled()
  })

  it("can start again when the system tools did not end it", async () => {
    const { controller, child } = await startBackend({
      os: OS.WINDOWS,
      isDev: false,
    })
    child.kill.mockImplementation(() => {
      queueMicrotask(() => child.emit("close", null))
      return true
    })

    expect((await controller.stop()).state).toBe("stopped")
    expect(child.kill).toHaveBeenCalledOnce()

    spawnMock.mockReturnValue(new FakeChild())
    await expect(controller.start()).resolves.toMatchObject({
      state: "starting",
    })
  })
})
