import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import {
  act,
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
import es from "@/i18n/locales/es.json"

const mocks = vi.hoisted(() => ({
  save: vi.fn(),
  detect: vi.fn(),
}))

const general = {
  defaultCurrency: "EUR",
  defaultCommodityWeightUnit: "GRAM",
  editMode: "QUICK",
}
let contextSettings: Record<string, any>

vi.mock("@/context/AppContext", () => ({
  useAppContext: () => ({
    settings: contextSettings,
    saveSettings: mocks.save,
    showToast: vi.fn(),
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
vi.mock("@/lib/deviceCountry", () => ({
  detectCountry: mocks.detect,
}))

const copy = en.settings.taxResidence

function renderTab(taxResidenceCountry?: string | null) {
  contextSettings = {
    general: { ...general, taxResidenceCountry },
    assets: { crypto: { stablecoins: ["USDT"], hideUnknownTokens: false } },
    data: {
      autoRefresh: { mode: "OFF", max_outdated: "DAY", entities: [] },
    },
  }
  return render(
    <MemoryRouter>
      <I18nProvider>
        <GeneralTab />
      </I18nProvider>
    </MemoryRouter>,
  )
}

const trigger = () => screen.getByTestId("country-select")
const confirm = () =>
  within(screen.getByTestId("tax-residence")).queryByRole("button", {
    name: en.common.confirm,
  })
const lastSavedGeneral = () => mocks.save.mock.lastCall?.[0]?.general

function openAndSearch(term: string) {
  fireEvent.click(trigger())
  const search = screen.getByRole("combobox")
  fireEvent.change(search, { target: { value: term } })
  return search
}

const optionNames = () =>
  within(screen.getByRole("listbox"))
    .queryAllByRole("option")
    .map(option => option.textContent)

beforeEach(() => {
  vi.clearAllMocks()
  localStorage.clear()
  mocks.save.mockResolvedValue(true)
  mocks.detect.mockResolvedValue({ code: "ES", isFallback: false })
})
afterEach(cleanup)

describe("Country of tax residence", () => {
  it("shows the detected country without saving it until the user confirms", async () => {
    renderTab(null)

    await waitFor(() => expect(trigger()).toHaveTextContent("Spain"))
    expect(trigger()).toHaveTextContent(copy.detected)
    expect(mocks.save).not.toHaveBeenCalled()

    fireEvent.click(confirm()!)

    expect(trigger()).toHaveTextContent("Spain")
    expect(trigger()).not.toHaveTextContent(copy.detected)
    expect(confirm()).not.toBeInTheDocument()
    await waitFor(() =>
      expect(lastSavedGeneral()).toEqual({
        ...general,
        taxResidenceCountry: "ES",
      }),
    )
  })

  it("does not claim to have detected the fallback country", async () => {
    mocks.detect.mockResolvedValue({ code: "ES", isFallback: true })
    renderTab(null)

    await waitFor(() => expect(trigger()).toHaveTextContent(copy.byDefault))
    expect(trigger()).toHaveTextContent("Spain")
    expect(trigger()).not.toHaveTextContent(copy.detected)
  })

  it("keeps the chosen country over the detected one", async () => {
    renderTab("MX")
    await act(async () => {})

    expect(trigger()).toHaveTextContent("Mexico")
    expect(trigger()).not.toHaveTextContent(copy.detected)
    expect(confirm()).not.toBeInTheDocument()
  })

  it("lists the European Union first", () => {
    renderTab("ES")
    fireEvent.click(trigger())
    const [eu, others] = within(screen.getByRole("listbox")).getAllByRole(
      "group",
    )

    expect(eu).toHaveAccessibleName(en.countryGroups.europeanUnion)
    expect(within(eu).getAllByRole("option")).toHaveLength(27)
    expect(others).toHaveAccessibleName(en.countryGroups.otherCountries)
    expect(within(others).getByText("Switzerland")).toBeInTheDocument()
  })

  it("finds countries ignoring accents and case, in the app language", async () => {
    localStorage.setItem("locale", "es-ES")
    renderTab(null)
    await waitFor(() =>
      expect(trigger()).toHaveTextContent(es.settings.taxResidence.detected),
    )

    openAndSearch("MEXICO")
    expect(optionNames()).toEqual(["México"])

    fireEvent.click(screen.getByTestId("country-option-MX"))

    await waitFor(() =>
      expect(lastSavedGeneral()?.taxResidenceCountry).toBe("MX"),
    )
    expect(trigger()).toHaveTextContent("México")
  })

  it("can be chosen with the keyboard", async () => {
    renderTab("ES")

    const search = openAndSearch("switz")
    fireEvent.keyDown(search, { key: "Enter" })

    await waitFor(() =>
      expect(lastSavedGeneral()?.taxResidenceCountry).toBe("CH"),
    )
  })

  it("moves through the matches with the arrow keys", () => {
    renderTab("ES")
    const search = openAndSearch("united")
    const active = () =>
      document.getElementById(search.getAttribute("aria-activedescendant")!)
    const names = optionNames()

    expect(active()).toHaveTextContent(names[0]!)
    fireEvent.keyDown(search, { key: "ArrowDown" })
    expect(active()).toHaveTextContent(names[1]!)
    fireEvent.keyDown(search, { key: "ArrowUp" })
    fireEvent.keyDown(search, { key: "ArrowUp" })
    expect(active()).toHaveTextContent(names.at(-1)!)
  })

  it("explains when no country matches", () => {
    renderTab("ES")
    const search = openAndSearch("atlantis")
    fireEvent.keyDown(search, { key: "Enter" })

    expect(optionNames()).toEqual([])
    expect(screen.getByText(en.common.noOptionsFound)).toBeInTheDocument()
    expect(trigger()).toHaveTextContent("Spain")
  })

  it("goes back to the detected country when cleared", async () => {
    renderTab("MX")

    fireEvent.click(screen.getByRole("button", { name: copy.clear }))

    await waitFor(() => expect(trigger()).toHaveTextContent(copy.detected))
    expect(trigger()).toHaveTextContent("Spain")
    await waitFor(() => expect(lastSavedGeneral()).toEqual(general))
  })
})
