import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react"
import { AdvancedSettingsForm } from "@/components/ui/AdvancedSettingsForm"
import en from "@/i18n/locales/en.json"
import type { FinanzeConfig } from "@/types"

const { checkStatus, getConfig, hasConfig, saveConfig, refreshApiBaseUrl } =
  vi.hoisted(() => ({
    checkStatus: vi.fn(),
    getConfig: vi.fn(),
    hasConfig: vi.fn(),
    saveConfig: vi.fn(),
    refreshApiBaseUrl: vi.fn(),
  }))

vi.mock("@/i18n", () => ({
  useI18n: () => ({ t: en, locale: "en-US" }),
}))
vi.mock("@/services/api", () => ({ checkStatus, refreshApiBaseUrl }))
vi.mock("@/services/configStorage", () => ({
  getConfig,
  saveConfig,
  resetConfig: vi.fn(),
  hasConfig,
}))
vi.mock("@/components/ui/ConfirmationDialog", () => ({
  ConfirmationDialog: () => null,
}))

const copy = en.advancedSettings
const dataDirectory = "/home/user/.local/share/Finanze"
const logDirectory = `${dataDirectory}/logs`

const setIpc = (ipc: Partial<NonNullable<Window["ipcAPI"]>> | undefined) => {
  Object.defineProperty(window, "ipcAPI", {
    value: ipc,
    configurable: true,
    writable: true,
  })
}

const renderForm = () => render(<AdvancedSettingsForm />)

const remoteUrl = "http://nas:7592"
const dockerOptions = {
  dataDir: "/.storage",
  logDir: "/.storage/logs",
  logLevel: "DEBUG",
  logFileLevel: "ERROR",
  thirdPartyLogLevel: "CRITICAL",
  port: 9000,
}

const useServer = (options: object, stored: FinanzeConfig = {}) => {
  checkStatus.mockResolvedValue({ server: { options } })
  getConfig.mockReturnValue(stored)
}

const findUrlInput = () =>
  screen.findByPlaceholderText(copy.serverUrlPlaceholder)

const setUrl = async (url: string) =>
  fireEvent.change(await findUrlInput(), { target: { value: url } })

const select = (label: string, value: string) =>
  fireEvent.change(screen.getByLabelText(label), { target: { value } })

const saveButton = () => screen.getByRole("button", { name: en.common.save })

const save = async (): Promise<FinanzeConfig> => {
  fireEvent.click(saveButton())
  await waitFor(() => expect(saveConfig).toHaveBeenCalledTimes(1))
  return saveConfig.mock.calls[0][0]
}

beforeEach(() => {
  vi.clearAllMocks()
  getConfig.mockReturnValue({})
  hasConfig.mockReturnValue(false)
  checkStatus.mockResolvedValue({
    server: {
      options: { dataDir: dataDirectory, logDir: logDirectory },
    },
  })
  setIpc(undefined)
})

afterEach(() => {
  cleanup()
  setIpc(undefined)
})

describe("AdvancedSettingsForm", () => {
  it("opens the local data and log directories from their adjacent buttons", async () => {
    const showItemInFolder = vi.fn().mockResolvedValue(undefined)
    setIpc({ showItemInFolder })
    renderForm()

    fireEvent.click(
      await screen.findByRole("button", {
        name: `${copy.openFolder}: ${copy.dataDir}`,
      }),
    )
    fireEvent.click(
      screen.getByRole("button", {
        name: `${copy.openFolder}: ${copy.logDir}`,
      }),
    )

    expect(showItemInFolder).toHaveBeenNthCalledWith(1, dataDirectory)
    expect(showItemInFolder).toHaveBeenNthCalledWith(2, logDirectory)
  })

  it("hides directory open buttons when using a remote backend", async () => {
    getConfig.mockReturnValue({ serverUrl: "https://finanze.example" })
    setIpc({ showItemInFolder: vi.fn() })
    renderForm()

    expect(await screen.findByText(copy.remoteServerNotice)).toBeInTheDocument()
    expect(
      screen.queryByRole("button", {
        name: `${copy.openFolder}: ${copy.dataDir}`,
      }),
    ).not.toBeInTheDocument()
    expect(
      screen.queryByRole("button", {
        name: `${copy.openFolder}: ${copy.logDir}`,
      }),
    ).not.toBeInTheDocument()
  })

  it("hides directory open buttons when the desktop bridge is unavailable", async () => {
    renderForm()

    await screen.findByText(dataDirectory)
    expect(
      screen.queryByRole("button", {
        name: `${copy.openFolder}: ${copy.dataDir}`,
      }),
    ).not.toBeInTheDocument()
    expect(
      screen.queryByRole("button", {
        name: `${copy.openFolder}: ${copy.logDir}`,
      }),
    ).not.toBeInTheDocument()
  })

  it("does not save the directories and options of a remote server", async () => {
    useServer(dockerOptions, { serverUrl: remoteUrl })
    renderForm()

    await setUrl("http://nas2:7592")

    expect(await save()).toEqual({ serverUrl: "http://nas2:7592" })
  })

  it("does not save the options of a server that answers in the local port", async () => {
    useServer(dockerOptions)
    renderForm()

    await setUrl("http://localhost:7592")

    expect(await save()).toEqual({ serverUrl: "http://localhost:7592" })
  })

  it("does not use the directories of the remote server when going back to the local one", async () => {
    useServer(dockerOptions, { serverUrl: remoteUrl })
    renderForm()
    await screen.findByText(dockerOptions.dataDir)

    await setUrl("")

    expect(screen.queryByText(dockerOptions.dataDir)).not.toBeInTheDocument()
    expect(screen.getAllByText(copy.dataDirPlaceholder)).toHaveLength(2)
    expect(await save()).toEqual({})
  })

  it("shows the log settings of this app and not those of the remote server", async () => {
    useServer(dockerOptions, { serverUrl: remoteUrl })
    renderForm()

    expect(await screen.findByText(dockerOptions.dataDir)).toBeInTheDocument()
    expect(screen.queryByText(dockerOptions.logDir)).not.toBeInTheDocument()
    expect(screen.getByLabelText(copy.logLevel)).toHaveValue("INFO")
    expect(screen.getByLabelText(copy.logFileLevel)).toHaveDisplayValue(
      copy.inheritLogLevel,
    )
  })

  it("keeps what was chosen for this app while using a remote server", async () => {
    const stored: FinanzeConfig = {
      serverUrl: remoteUrl,
      backend: { dataDir: "/mine", logDir: "/mine/logs", logLevel: "ERROR" },
    }
    useServer(dockerOptions, stored)
    const selectDirectory = vi.fn().mockResolvedValue("/other/logs")
    setIpc({
      selectDirectory,
      stopBackend: vi.fn().mockResolvedValue({ success: true }),
    })
    renderForm()

    fireEvent.click(await screen.findByText("/mine/logs"))
    await screen.findByText("/other/logs")

    expect(selectDirectory).toHaveBeenCalledWith("/mine/logs")
    expect(await save()).toEqual({
      ...stored,
      backend: { ...stored.backend, logDir: "/other/logs" },
    })
  })

  it("saves only the directory chosen for the local server", async () => {
    const restartBackend = vi.fn().mockResolvedValue({ success: true })
    setIpc({
      selectDirectory: vi.fn().mockResolvedValue("/chosen"),
      restartBackend,
    })
    renderForm()

    fireEvent.click(await screen.findByText(dataDirectory))
    await screen.findByText("/chosen")

    expect(await save()).toEqual({ backend: { dataDir: "/chosen" } })
    await waitFor(() => expect(restartBackend).toHaveBeenCalledTimes(1))
  })

  it("keeps the directories already saved when changing something else", async () => {
    const backend = { dataDir: "/mine", logDir: "/mine/logs" }
    useServer({ ...backend, logLevel: "INFO" }, { backend })
    renderForm()
    await screen.findByText("/mine")

    select(copy.logLevel, "DEBUG")

    expect(await save()).toEqual({ backend: { ...backend, logLevel: "DEBUG" } })
  })

  it("saves every log level as chosen", async () => {
    useServer({ logLevel: "DEBUG", thirdPartyLogLevel: "ERROR" })
    renderForm()
    await findUrlInput()
    fireEvent.click(screen.getByRole("button", { name: copy.otherSection }))

    select(copy.logLevel, "INFO")
    select(copy.thirdPartyLogLevel, "WARNING")

    expect(await save()).toEqual({
      backend: { logLevel: "INFO", thirdPartyLogLevel: "WARNING" },
    })
  })

  it("can go back to the same level in the file as in the console", async () => {
    useServer(
      { logLevel: "INFO", logFileLevel: "DEBUG" },
      { backend: { logFileLevel: "DEBUG" } },
    )
    renderForm()
    await findUrlInput()
    expect(screen.getByLabelText(copy.logFileLevel)).toHaveValue("DEBUG")

    fireEvent.change(screen.getByLabelText(copy.logFileLevel), {
      target: { value: "__inherit__" },
    })

    expect(screen.getByLabelText(copy.logFileLevel)).toHaveDisplayValue(
      copy.inheritLogLevel,
    )
    expect(await save()).toEqual({})
  })

  it("only allows saving when something changes", async () => {
    useServer({ ...dockerOptions, logFileLevel: null })
    renderForm()
    await findUrlInput()
    expect(saveButton()).toBeDisabled()

    select(copy.logLevel, "ERROR")
    expect(saveButton()).toBeEnabled()

    select(copy.logLevel, dockerOptions.logLevel)
    expect(saveButton()).toBeDisabled()

    await setUrl(remoteUrl)
    expect(saveButton()).toBeEnabled()

    await setUrl("")
    expect(saveButton()).toBeDisabled()
  })

  it("loads what is saved when the server does not answer", async () => {
    checkStatus.mockRejectedValue(new Error("offline"))
    vi.spyOn(console, "error").mockImplementation(() => {})
    getConfig.mockReturnValue({ backend: { dataDir: "/mine" } })
    renderForm()

    expect(await screen.findByText("/mine")).toBeInTheDocument()
    expect(screen.getByText(copy.logDirPlaceholder)).toBeInTheDocument()
    expect(saveButton()).toBeDisabled()
  })
})
