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

const mocks = vi.hoisted(() => ({
  save: vi.fn(),
  toast: vi.fn(),
}))

const autoRefresh = {
  mode: "NO_2FA",
  max_outdated: "DAY",
  entities: [{ id: "entity-1" }],
}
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

const copy = en.settings.dataSettings.trackedQuotes

function renderTab(interval?: string) {
  contextSettings = {
    general: {
      defaultCurrency: "EUR",
      defaultCommodityWeightUnit: "GRAM",
      editMode: "QUICK",
    },
    assets: { crypto: { stablecoins: ["USDT"], hideUnknownTokens: false } },
    data: {
      autoRefresh,
      ...(interval ? { trackedQuotes: { interval } } : {}),
    },
  }
  render(
    <MemoryRouter>
      <I18nProvider>
        <GeneralTab />
      </I18nProvider>
    </MemoryRouter>,
  )
  fireEvent.click(section())
}

const section = () =>
  screen.getByRole("button", { name: new RegExp(copy.title) })
const slider = () => screen.getByRole("slider", { name: copy.intervalLabel })
const option = (value: string) =>
  screen.getByTestId(`tracked-quotes-interval-option-${value}`)
const warning = () => screen.queryByTestId("tracked-quotes-interval-warning")
const lastSavedData = () => mocks.save.mock.lastCall?.[0]?.data

beforeEach(() => {
  vi.clearAllMocks()
  localStorage.clear()
  mocks.save.mockResolvedValue(true)
})
afterEach(() => {
  cleanup()
})

describe("Manual asset prices interval", () => {
  it("shows the stored interval without a warning, defaulting to 8 h", () => {
    renderTab()

    expect(section()).toHaveAttribute("aria-expanded", "true")
    expect(screen.getByText(copy.intervalDescription)).toBeInTheDocument()
    expect(slider()).toHaveAttribute("aria-valuetext", "8 h")
    expect(warning()).not.toBeInTheDocument()
  })

  it("warns about rate limits on short intervals and saves the choice", async () => {
    renderTab("EIGHT_HOURS")

    fireEvent.click(option("FIVE_MINUTES"))

    expect(slider()).toHaveAttribute("aria-valuetext", "5 min")
    expect(warning()).toHaveTextContent(copy.warning)
    await waitFor(() =>
      expect(lastSavedData()).toEqual({
        autoRefresh,
        trackedQuotes: { interval: "FIVE_MINUTES" },
      }),
    )

    fireEvent.keyDown(slider(), { key: "ArrowRight" })

    expect(slider()).toHaveAttribute("aria-valuetext", "30 min")
    expect(warning()).toHaveTextContent(copy.warning)
    await waitFor(() =>
      expect(lastSavedData()?.trackedQuotes).toEqual({
        interval: "THIRTY_MINUTES",
      }),
    )
  })

  it("drops the warning once a longer interval is chosen", async () => {
    renderTab("THIRTY_MINUTES")
    expect(warning()).toHaveTextContent(copy.warning)

    fireEvent.click(option("DAY"))

    expect(slider()).toHaveAttribute("aria-valuetext", "1 day")
    expect(warning()).not.toBeInTheDocument()
    await waitFor(() =>
      expect(lastSavedData()?.trackedQuotes).toEqual({ interval: "DAY" }),
    )
  })
})
