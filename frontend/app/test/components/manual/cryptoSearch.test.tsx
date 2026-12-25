import { useState } from "react"
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"

import en from "@/i18n/locales/en.json"
import {
  manualPositionConfigs,
  type CryptoFormState,
} from "@/components/manual/manualPositionConfigs"

const api = vi.hoisted(() => ({
  getCryptoAssets: vi.fn(),
  preloadCryptoAssets: vi.fn(),
}))

vi.mock("@/services/api", () => api)
vi.mock("@/i18n", () => ({ useI18n: () => ({ t: en, locale: "en-US" }) }))
vi.mock("@/context/AppContext", () => ({ useAppContext: () => ({}) }))
vi.mock("@/hooks/useModalBackHandler", () => ({
  useModalBackHandler: () => {},
}))

const config = manualPositionConfigs.crypto
const helpers = en.management.manualPositions.crypto.helpers

const translate = (path: string) =>
  path
    .split(".")
    .reduce<any>((node, key) => node?.[key], en) as unknown as string

const renderForm = (overrides: Partial<CryptoFormState> = {}) => {
  function Harness() {
    const [form, setForm] = useState({
      ...config.createEmptyForm({ defaultCurrency: "EUR" } as any),
      ...overrides,
    } as CryptoFormState)
    return config.renderFormFields({
      form,
      updateField: (field: string, value: string) =>
        setForm(previous => ({ ...previous, [field]: value })),
      errors: {},
      clearError: () => {},
      t: translate,
      entityOptions: [],
      currencyOptions: ["EUR"],
      defaultCurrency: "EUR",
      locale: "en-US",
      mode: "create",
      canEditEntity: true,
      exchangeRates: {},
    } as any) as any
  }
  render(<Harness />)
}

const search = (symbol: string) => {
  const input = document.getElementById("symbol") as HTMLInputElement
  fireEvent.change(input, { target: { value: symbol } })
  fireEvent.keyDown(input, { key: "Enter" })
}
const wait = (ms: number) =>
  act(async () => {
    await vi.advanceTimersByTimeAsync(ms)
  })

const bitcoin = {
  name: "Bitcoin",
  symbol: "BTC",
  platforms: [],
  provider: "COINGECKO",
  provider_id: "bitcoin",
}
const found = { provider: "COINGECKO", assets: [bitcoin], page: 1, total: 1 }

beforeEach(() => {
  vi.useFakeTimers()
  vi.spyOn(console, "error").mockImplementation(() => {})
})
afterEach(() => {
  cleanup()
  vi.useRealTimers()
  vi.restoreAllMocks()
  vi.clearAllMocks()
})

describe("searching a crypto to add", () => {
  it("loads the list as soon as the form opens", () => {
    renderForm()

    expect(api.preloadCryptoAssets).toHaveBeenCalledOnce()
  })

  it("does not load it when the crypto is already chosen", () => {
    renderForm({ _selected_asset: bitcoin } as any)

    expect(api.preloadCryptoAssets).not.toHaveBeenCalled()
  })

  it("explains the wait only while a search takes long", async () => {
    const { promise, resolve: finish } = Promise.withResolvers()
    api.getCryptoAssets.mockReturnValue(promise)
    renderForm()
    search("btc")

    await wait(1900)
    expect(screen.queryByText(helpers.slowSearch)).toBeNull()
    await wait(200)
    expect(screen.getByText(helpers.slowSearch)).toBeTruthy()

    finish(found)
    await wait(0)
    expect(screen.queryByText(helpers.slowSearch)).toBeNull()
    expect(screen.getByText("Bitcoin")).toBeTruthy()
  })

  it("says nothing about waiting in a quick search", async () => {
    api.getCryptoAssets.mockResolvedValue(found)
    renderForm()
    search("btc")

    await wait(5000)
    expect(screen.getByText("Bitcoin")).toBeTruthy()
    expect(screen.queryByText(helpers.slowSearch)).toBeNull()
  })

  it("tells a missing list from a crypto that does not exist", async () => {
    api.getCryptoAssets.mockRejectedValueOnce({
      code: "CRYPTO_ASSETS_UNAVAILABLE",
    })
    renderForm()
    search("btc")
    await wait(0)

    expect(screen.getByText(helpers.listUnavailable)).toBeTruthy()
    expect(screen.queryByText(en.common.noOptionsFound)).toBeNull()

    api.getCryptoAssets.mockResolvedValueOnce({
      ...found,
      assets: [],
      total: 0,
    })
    search("nope")
    await wait(0)

    expect(screen.getByText(en.common.noOptionsFound)).toBeTruthy()
    expect(screen.queryByText(helpers.listUnavailable)).toBeNull()
  })
})
