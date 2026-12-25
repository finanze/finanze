// @vitest-environment node
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import {
  findAndKillProcesses,
  killProcessTree,
} from "../../electron/main/windows-process"

type Callback = (error: Error | null, stdout: string) => void

const { execFileMock } = vi.hoisted(() => ({ execFileMock: vi.fn() }))

vi.mock("node:child_process", () => ({ execFile: execFileMock }))

const TASKLIST = [
  '"System Idle Process","0","Services","0","8 K"',
  '"finanze-server-1.0.0-win-x64.exe","4120","Console","1","182.340 K"',
  '"finanze-llama-server.exe","5230","Console","1","1.020.000 K"',
  '"Finanze.exe","3000","Console","1","95.000 K"',
  "",
].join("\r\n")

const answer = (results: Record<string, string | Error>) =>
  execFileMock.mockImplementation(
    (command: string, _args: string[], _options: object, done: Callback) => {
      const result = results[command]
      if (result instanceof Error) done(result, "")
      else done(null, result)
    },
  )

const killedPids = () =>
  execFileMock.mock.calls
    .filter(([command]) => command === "taskkill")
    .map(([, args]) => args.at(-1))

describe("Windows processes", () => {
  beforeEach(() => {
    execFileMock.mockReset()
    vi.spyOn(console, "info").mockImplementation(() => {})
    vi.spyOn(console, "error").mockImplementation(() => {})
  })

  afterEach(() => {
    vi.restoreAllMocks()
  })

  it("ends only the backend processes, not the app itself", async () => {
    answer({ tasklist: TASKLIST, taskkill: "" })

    await findAndKillProcesses()

    expect(killedPids()).toEqual(["4120", "5230"])
  })

  it("does nothing when there are none", async () => {
    answer({ tasklist: '"explorer.exe","10","Console","1","1 K"\r\n' })

    await findAndKillProcesses()

    expect(killedPids()).toEqual([])
  })

  it("does not fail when a tool is missing or a process is already gone", async () => {
    answer({ tasklist: new Error("ENOENT"), taskkill: new Error("not found") })

    await expect(findAndKillProcesses()).resolves.toBeUndefined()
    await expect(killProcessTree(4120)).resolves.toBeUndefined()
  })
})
