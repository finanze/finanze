import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react"
import { MemoryRouter } from "react-router-dom"
import { GeneralTab } from "@/components/settings/GeneralTab"
import { I18nProvider } from "@/i18n"
import en from "@/i18n/locales/en.json"

const mocks = vi.hoisted(() => ({
  allowed: true,
  changeUsername: vi.fn(),
  showToast: vi.fn(),
}))

const settings = {
  general: {
    defaultCurrency: "EUR",
    defaultCommodityWeightUnit: "GRAM",
    editMode: "QUICK",
  },
  assets: { crypto: { stablecoins: ["USDT"], hideUnknownTokens: false } },
  data: {
    autoRefresh: { mode: "OFF", max_outdated: "DAY", entities: [] },
  },
}

vi.mock("@/context/AppContext", () => ({
  useAppContext: () => ({
    settings,
    saveSettings: vi.fn(),
    showToast: mocks.showToast,
    entities: [],
  }),
}))
vi.mock("@/context/AuthContext", () => ({
  useAuth: () => ({
    user: { id: "id", username: "alice", path: "/data" },
    usernameChangeAllowed: mocks.allowed,
    logout: vi.fn(),
    startPasswordChange: vi.fn(),
    changeUsername: mocks.changeUsername,
  }),
}))
vi.mock("@/components/settings/PrivacyCard", () => ({
  PrivacyCard: () => null,
}))
vi.mock("@/hooks/useModalBackHandler", () => ({
  useModalBackHandler: () => {},
}))
vi.mock("@/hooks/useModalBackLock", () => ({ useModalBackLock: () => {} }))
vi.mock("@/lib/deviceCountry", () => ({
  detectCountry: vi.fn().mockResolvedValue({ code: "ES", isFallback: false }),
}))

const copy = en.login

function renderTab() {
  return render(
    <MemoryRouter>
      <I18nProvider>
        <GeneralTab />
      </I18nProvider>
    </MemoryRouter>,
  )
}

function openDialog() {
  renderTab()
  fireEvent.click(screen.getByRole("button", { name: copy.changeUsername }))
  return within(screen.getByRole("dialog", { name: copy.changeUsername }))
}

const typeName = (dialog: ReturnType<typeof openDialog>, name: string) =>
  fireEvent.change(dialog.getByLabelText(copy.usernameLabel), {
    target: { value: name },
  })

const save = (dialog: ReturnType<typeof openDialog>) =>
  dialog.getByRole("button", { name: en.common.save })

beforeEach(() => {
  vi.clearAllMocks()
  mocks.allowed = true
  mocks.changeUsername.mockResolvedValue(undefined)
})
afterEach(cleanup)

describe("Change username", () => {
  it("is hidden unless the server allows it", () => {
    mocks.allowed = false
    renderTab()

    screen.getByRole("button", { name: copy.changePassword })
    expect(
      screen.queryByRole("button", { name: copy.changeUsername }),
    ).toBeNull()
  })

  it("starts with the current name and saves the new one", async () => {
    const dialog = openDialog()
    expect(dialog.getByLabelText(copy.usernameLabel)).toHaveValue("alice")
    expect(save(dialog)).toBeDisabled()

    typeName(dialog, "bob")
    fireEvent.click(save(dialog))

    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull())
    expect(mocks.changeUsername).toHaveBeenCalledExactlyOnceWith("bob")
    expect(mocks.showToast).toHaveBeenCalledWith(
      copy.changeUsernameSuccess,
      "success",
    )
  })

  it("explains an invalid name without calling the server", () => {
    const dialog = openDialog()

    typeName(dialog, "two words")
    fireEvent.click(save(dialog))

    expect(dialog.getByRole("alert")).toHaveTextContent(copy.invalidUsername)
    expect(mocks.changeUsername).not.toHaveBeenCalled()

    typeName(dialog, "bob")
    expect(dialog.queryByRole("alert")).toBeNull()
  })

  it.each([
    [409, copy.usernameTaken],
    [500, copy.changeUsernameError],
  ])("keeps the dialog open after a %i error", async (status, message) => {
    vi.spyOn(console, "error").mockImplementation(() => {})
    mocks.changeUsername.mockRejectedValue(
      Object.assign(new Error("failed"), { status }),
    )
    const dialog = openDialog()

    typeName(dialog, "bob")
    fireEvent.click(save(dialog))

    expect(await dialog.findByRole("alert")).toHaveTextContent(message)
    expect(save(dialog)).toBeEnabled()
    expect(mocks.showToast).not.toHaveBeenCalled()
  })
})
