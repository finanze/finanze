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
const trackedQuotes = { interval: "ONE_HOUR" }
let contextSettings: Record<string, any>
let contextEntities: unknown[]
const xpubWalletEntity = {
  id: "bitcoin",
  features: [],
  connected: [{ id: "wallet", hd_wallet: { xpub: "xpub-test" } }],
}

vi.mock("@/context/AppContext", () => ({
  useAppContext: () => ({
    settings: contextSettings,
    saveSettings: mocks.save,
    showToast: mocks.toast,
    entities: contextEntities,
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

const copy = en.settings.assets.crypto.walletDiscovery

function renderTab(
  interval?: string,
  entities: unknown[] = [xpubWalletEntity],
) {
  contextEntities = entities
  contextSettings = {
    general: {
      defaultCurrency: "EUR",
      defaultCommodityWeightUnit: "GRAM",
      editMode: "QUICK",
    },
    assets: { crypto: { stablecoins: ["USDT"], hideUnknownTokens: false } },
    data: {
      autoRefresh,
      trackedQuotes,
      ...(interval ? { walletDiscovery: { interval } } : {}),
    },
  }
  render(
    <MemoryRouter>
      <I18nProvider>
        <GeneralTab />
      </I18nProvider>
    </MemoryRouter>,
  )
  fireEvent.click(
    screen.getByRole("button", {
      name: new RegExp(en.settings.assets.crypto.description),
    }),
  )
}

const slider = () => screen.getByRole("slider", { name: copy.title })
const option = (value: string) =>
  screen.getByTestId(`wallet-discovery-interval-option-${value}`)
const warning = () => screen.queryByTestId("wallet-discovery-interval-warning")
const lastSavedData = () => mocks.save.mock.lastCall?.[0]?.data

beforeEach(() => {
  vi.clearAllMocks()
  localStorage.clear()
  mocks.save.mockResolvedValue(true)
})
afterEach(() => {
  cleanup()
})

describe("New wallet addresses interval", () => {
  it("is only offered to people with an xpub wallet", () => {
    renderTab(undefined, [
      {
        id: "bitcoin",
        features: [],
        connected: [{ id: "w", hd_wallet: null }],
      },
      { id: "bank", features: [] },
    ])

    expect(
      screen.getByText(en.settings.assets.crypto.stablecoinsLabel),
    ).toBeInTheDocument()
    expect(screen.queryByText(copy.title)).not.toBeInTheDocument()
  })

  it("searches every 12 hours by default", () => {
    renderTab()

    expect(screen.getByText(copy.description)).toBeInTheDocument()
    expect(slider()).toHaveAttribute("aria-valuetext", "12 h")
    expect(warning()).not.toBeInTheDocument()
  })

  it("saves the choice and warns when searching on every update", async () => {
    renderTab("DAY")
    expect(slider()).toHaveAttribute("aria-valuetext", "1 day")

    fireEvent.click(option("EVERY_UPDATE"))

    expect(slider()).toHaveAttribute("aria-valuetext", "Always")
    expect(warning()).toHaveTextContent(copy.warning)
    await waitFor(() =>
      expect(lastSavedData()).toEqual({
        autoRefresh,
        trackedQuotes,
        walletDiscovery: { interval: "EVERY_UPDATE" },
      }),
    )

    fireEvent.click(option("SIX_HOURS"))

    expect(warning()).not.toBeInTheDocument()
    await waitFor(() =>
      expect(lastSavedData()?.walletDiscovery).toEqual({
        interval: "SIX_HOURS",
      }),
    )
  })
})
