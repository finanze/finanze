// @vitest-environment node
import {
  chmodSync,
  existsSync,
  mkdirSync,
  mkdtempSync,
  readFileSync,
  rmSync,
  writeFileSync,
} from "node:fs"
import { tmpdir } from "node:os"
import { join } from "node:path"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"

const { app } = vi.hoisted(() => ({
  app: { getPath: vi.fn(), setAppLogsPath: vi.fn() },
}))

vi.mock("electron", () => ({ app }))

const LOG_FILE = "finanze-electron.log"
const originalConsole = { ...console }

let root: string
let defaultLogDir: string
let logging: typeof import("../../electron/main/logging")

const readLog = (dir: string) => readFileSync(join(dir, LOG_FILE), "utf-8")

const createUnusableDir = () => {
  const file = join(root, "a-file")
  writeFileSync(file, "")
  return join(file, "logs")
}

beforeEach(async () => {
  root = mkdtempSync(join(tmpdir(), "finanze-logs-"))
  defaultLogDir = join(root, "finanze", "logs")
  let logsPath = ""
  app.setAppLogsPath.mockReset().mockImplementation((path: string) => {
    logsPath = path
  })
  app.getPath
    .mockReset()
    .mockImplementation((name: string) => (name === "logs" ? logsPath : root))

  const silent = {
    log: vi.fn(),
    info: vi.fn(),
    warn: vi.fn(),
    error: vi.fn(),
    debug: vi.fn(),
  }
  Object.assign(console, silent)

  vi.resetModules()
  logging = await import("../../electron/main/logging")
})

afterEach(() => {
  Object.assign(console, originalConsole)
  rmSync(root, { recursive: true, force: true })
})

describe("initializeLogger", () => {
  it("writes in the default directory when none is chosen", () => {
    const logger = logging.initializeLogger({ logDir: undefined })

    console.info("hello")

    expect(logger.getLogDirectory()).toBe(defaultLogDir)
    expect(readLog(defaultLogDir)).toContain("hello")
  })

  it("writes only in the chosen directory when it can be used", () => {
    const chosen = join(root, "chosen", "logs")
    const logger = logging.initializeLogger({ logDir: chosen })

    console.info("hello")

    expect(logger.getLogDirectory()).toBe(chosen)
    expect(readLog(chosen)).toContain("hello")
    expect(readLog(chosen)).not.toContain("not available")
    expect(existsSync(defaultLogDir)).toBe(false)
  })

  it("falls back to the default directory when the chosen one cannot be used", () => {
    const unusable = createUnusableDir()

    const logger = logging.initializeLogger({ logDir: unusable })
    console.info("hello")

    expect(logger.getLogDirectory()).toBe(defaultLogDir)
    expect(readLog(defaultLogDir)).toContain(
      `Log directory not available: ${unusable}`,
    )
    expect(readLog(defaultLogDir)).toContain("hello")
  })

  it.skipIf(process.platform === "win32" || process.getuid?.() === 0)(
    "falls back when the chosen directory or its log file are read-only",
    () => {
      const readOnlyFile = join(root, "read-only-file")
      mkdirSync(readOnlyFile)
      writeFileSync(join(readOnlyFile, LOG_FILE), "old")
      chmodSync(join(readOnlyFile, LOG_FILE), 0o400)

      const logger = logging.initializeLogger({ logDir: readOnlyFile })

      expect(logger.getLogDirectory()).toBe(defaultLogDir)

      const readOnlyDir = join(root, "read-only-dir")
      mkdirSync(readOnlyDir, { mode: 0o500 })
      logging.updateLoggerConfig({ logDir: readOnlyDir })

      expect(logger.getLogDirectory()).toBe(defaultLogDir)
    },
  )

  it("keeps working without a file when no directory can be used", () => {
    const unusable = createUnusableDir()
    writeFileSync(join(root, "finanze"), "")
    const print = console.log

    const logger = logging.initializeLogger({ logDir: unusable })
    console.info("hello")

    expect(logger.getCurrentLogFile()).toBeNull()
    expect(print).toHaveBeenLastCalledWith(expect.stringContaining("hello"))
  })

  it("keeps working without a file when the default directory is unknown", () => {
    app.getPath.mockImplementation(() => {
      throw new Error("Failed to get path")
    })

    const logger = logging.initializeLogger({ logDir: createUnusableDir() })

    expect(logger.getCurrentLogFile()).toBeNull()
    expect(() => console.info("hello")).not.toThrow()
  })

  it("keeps the content of the existing log file", () => {
    mkdirSync(defaultLogDir, { recursive: true })
    writeFileSync(join(defaultLogDir, LOG_FILE), "previous session\n")

    logging.initializeLogger()

    expect(readLog(defaultLogDir)).toMatch(/^previous session\n/)
  })
})

describe("updateLoggerConfig", () => {
  it("moves to the new directory", () => {
    const logger = logging.initializeLogger()
    const chosen = join(root, "chosen")

    logging.updateLoggerConfig({ logDir: chosen })
    console.info("hello")

    expect(logger.getLogDirectory()).toBe(chosen)
    expect(readLog(chosen)).toContain("hello")
    expect(readLog(defaultLogDir)).not.toContain("hello")
  })

  it("stays in the current directory when the new one cannot be used", () => {
    const logger = logging.initializeLogger()
    const unusable = createUnusableDir()

    logging.updateLoggerConfig({ logDir: unusable, minLevel: "DEBUG" })
    console.debug("hello")

    expect(logger.getLogDirectory()).toBe(defaultLogDir)
    expect(readLog(defaultLogDir)).toContain(
      `Log directory not available: ${unusable}`,
    )
    expect(readLog(defaultLogDir)).toContain("hello")
  })

  it("does nothing before the logger starts", () => {
    expect(() =>
      logging.updateLoggerConfig({ logDir: createUnusableDir() }),
    ).not.toThrow()
  })
})

describe("writing logs", () => {
  it("rotates the file when it is full", () => {
    logging.initializeLogger({ maxFileSize: 200 })

    console.info("first".repeat(50))
    console.info("second")

    expect(readLog(defaultLogDir)).toContain("second")
    expect(readLog(defaultLogDir)).not.toContain("first")
    expect(
      readFileSync(join(defaultLogDir, "finanze-electron.1.log"), "utf-8"),
    ).toContain("first")
  })

  it("does not throw when the directory disappears", () => {
    logging.initializeLogger({ maxFileSize: 200 })
    rmSync(defaultLogDir, { recursive: true })

    expect(() => console.info("hello")).not.toThrow()
  })

  it.skipIf(process.platform === "win32" || process.getuid?.() === 0)(
    "does not throw when a full file cannot be rotated",
    () => {
      logging.initializeLogger({ maxFileSize: 200 })
      console.info("first".repeat(50))
      chmodSync(join(defaultLogDir, LOG_FILE), 0o400)
      chmodSync(defaultLogDir, 0o500)

      try {
        expect(() => console.info("second")).not.toThrow()
      } finally {
        chmodSync(defaultLogDir, 0o700)
      }
    },
  )
})
