import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react"
import { MemoryRouter } from "react-router-dom"
import { GeneralTab } from "@/components/settings/GeneralTab"
import { I18nProvider } from "@/i18n"
import en from "@/i18n/locales/en.json"

const mocks = vi.hoisted(() => ({ save: vi.fn(), toast: vi.fn() }))

let contextSettings: Record<string, any>

vi.mock("@/context/AppContext", () => ({
  useAppContext: () => ({
    settings: contextSettings,
    saveSettings: mocks.save,
    showToast: mocks.toast,
    entities: [],
  }),
}))
vi.mock("@/context/AuthContext", () => ({
  useAuth: () => ({
    user: null,
    logout: vi.fn(),
    startPasswordChange: vi.fn(),
  }),
}))
vi.mock("@/components/settings/PrivacyCard", () => ({
  PrivacyCard: () => null,
}))
vi.mock("@/hooks/useModalBackHandler", () => ({
  useModalBackHandler: () => {},
}))

const copy = en.settings.dataSettings.autoRefresh

function renderTab(mode: string) {
  contextSettings = {
    general: {
      defaultCurrency: "EUR",
      defaultCommodityWeightUnit: "GRAM",
      editMode: "QUICK",
    },
    assets: { crypto: { stablecoins: [], hideUnknownTokens: false } },
    data: {
      autoRefresh: {
        mode,
        max_outdated: "TWELVE_HOURS",
        entities: [{ id: "entity-1" }],
      },
    },
  }
  render(
    <MemoryRouter>
      <I18nProvider>
        <GeneralTab />
      </I18nProvider>
    </MemoryRouter>,
  )
}

const section = () =>
  screen.getByRole("button", { name: new RegExp(copy.description) })
const slider = () =>
  screen.queryByRole("slider", { name: copy.maxOutdatedLabel })

beforeEach(() => {
  vi.clearAllMocks()
  localStorage.clear()
  vi.stubGlobal("__CONNECTIONS__", true)
  mocks.save.mockResolvedValue(true)
})
afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

describe("Auto-refresh interval", () => {
  it("comes before the manual prices, both collapsed", () => {
    renderTab("NO_2FA")
    const prices = screen.getByRole("button", {
      name: new RegExp(en.settings.dataSettings.trackedQuotes.title),
    })

    expect(section()).toHaveAttribute("aria-expanded", "false")
    expect(prices).toHaveAttribute("aria-expanded", "false")
    expect(
      section().compareDocumentPosition(prices) &
        Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy()
    expect(screen.queryByRole("slider")).not.toBeInTheDocument()
  })

  it("saves the time chosen on the slider and keeps the rest", async () => {
    renderTab("NO_2FA")
    fireEvent.click(section())
    expect(slider()).toHaveAttribute("aria-valuetext", "12 h")

    fireEvent.click(
      screen.getByTestId("auto-refresh-max-outdated-option-TWO_DAYS"),
    )

    expect(slider()).toHaveAttribute("aria-valuetext", "2 days")
    await waitFor(() =>
      expect(mocks.save.mock.lastCall?.[0]?.data?.autoRefresh).toEqual({
        mode: "NO_2FA",
        max_outdated: "TWO_DAYS",
        entities: [{ id: "entity-1" }],
      }),
    )
  })

  it("only shows the slider when it is enabled", () => {
    renderTab("OFF")
    fireEvent.click(section())

    expect(screen.getByRole("switch")).toHaveAttribute("aria-checked", "false")
    expect(slider()).not.toBeInTheDocument()
  })
})
