import type { ReactNode } from "react"
import { MemoryRouter } from "react-router-dom"
import { vi } from "vitest"

import en from "@/i18n/locales/en.json"
import { ExposureSuggestionsProvider } from "@/context/ExposureSuggestionsContext"
import type { AIProviderDetails, AIProviderEntry } from "@/types/ai"
import type {
  AIExposureOrigin,
  ExposureHolding,
  ExposureSuggestion,
  ExposureWeights,
  InstrumentExposure,
} from "@/types/instrumentExposure"

export const exposures = {
  holdings: null as ExposureHolding[] | null,
  failed: false,
  load: vi.fn(),
  refresh: vi.fn(),
  canUpdate: true,
  isUpdatingAll: false,
  updateAll: vi.fn(),
  updateOne: vi.fn(),
  saveExposures: vi.fn(),
}

export const ai = {
  /** The models of the settings. */
  entries: [] as AIProviderEntry[],
  showToast: vi.fn(),
  getAIProviders: vi.fn(),
  getAIModels: vi.fn(),
  validateAIModel: vi.fn(),
  suggest: vi.fn(),
}

vi.mock("@/context/AppContext", () => ({
  useAppContext: () => ({
    settings: { ai: { providers: ai.entries } },
    externalIntegrations: [],
    fetchExternalIntegrations: async () => {},
    showToast: ai.showToast,
    hideToast: () => {},
  }),
}))
vi.mock("@/services/api", () => ({
  getAIProviders: (...args: unknown[]) => ai.getAIProviders(...args),
  getAIModels: (...args: unknown[]) => ai.getAIModels(...args),
  validateAIModel: (...args: unknown[]) => ai.validateAIModel(...args),
  suggestInstrumentExposure: (...args: unknown[]) => ai.suggest(...args),
}))
vi.mock("@/lib/mobile", () => ({ waitForLazyInit: async () => {} }))
vi.mock("@/context/InstrumentExposureContext", () => ({
  useInstrumentExposure: () => ({
    ...exposures,
    byKey: new Map(exposures.holdings?.map(held => [held.key, held])),
  }),
}))
vi.mock("@/i18n", () => ({
  useI18n: () => ({ t: en, locale: "en-US" }),
}))
vi.mock("@/context/ThemeContext", () => ({
  useTheme: () => ({ resolvedTheme: "light" }),
}))
vi.mock("@/hooks/useModalBackLock", () => ({ useModalBackLock: () => {} }))
vi.mock("@/hooks/useModalBackHandler", () => ({
  useModalBackHandler: () => {},
}))
vi.mock("@/context/DataDisplayModeContext", () => ({
  useDataDisplayMode: () => ({ mode: "NONE", setMode: vi.fn() }),
}))
vi.mock("@/hooks/useEntityImages", () => ({ useEntityImages: () => ({}) }))

export const known = (
  dimension: "REGION" | "SECTOR",
  weights: ExposureWeights,
  source: InstrumentExposure["source"] = "FINECT",
): InstrumentExposure => ({
  dimension,
  weights,
  source,
  updated_at: "2026-12-29T10:00:00Z",
  manual: source === "MANUAL",
  ai: null,
})

export const holding = (
  overrides: Partial<ExposureHolding> = {},
): ExposureHolding => ({
  key: "IE00B4L5Y983",
  kind: "ETF",
  name: "World ETF",
  value: 100,
  code: "IE00B4L5Y983",
  ticker: "IWDA",
  issuer: null,
  has_sheet: false,
  region: null,
  sector: null,
  ...overrides,
})

export const WITH_WEB: AIProviderEntry = { provider: "OPENAI", model: "luna" }
export const WITHOUT_WEB: AIProviderEntry = {
  provider: "OPENAI",
  model: "basic",
}

export const provider = (
  overrides: Partial<AIProviderDetails> = {},
): AIProviderDetails => ({
  id: "OPENAI",
  connected: true,
  recommended_models: [
    { id: "luna", name: "Luna", probabilistic: true, web_search: true },
    { id: "basic", name: "Basic", probabilistic: true, web_search: false },
  ],
  custom_models: false,
  upstream_providers: false,
  attachments: true,
  ...overrides,
})

export const proposed = (
  dimension: "REGION" | "SECTOR",
  weights: ExposureWeights,
  basis: AIExposureOrigin["basis"] = "PUBLISHED",
): InstrumentExposure => ({
  ...known(dimension, weights, "AI"),
  ai: {
    basis,
    provider: "OPENAI",
    model: "luna",
    as_of: basis === "ESTIMATE" ? null : "2026-11",
    links: ["https://www.manager.com/fund"],
  },
})

export const suggestion = (
  overrides: Partial<ExposureSuggestion> = {},
): ExposureSuggestion => ({
  key: "IE00B4L5Y983",
  provider: "OPENAI",
  model: "luna",
  web_searched: true,
  document_read: false,
  region: null,
  sector: null,
  ...overrides,
})

/** As the API client rejects when a model fails. */
export const aiFailure = (reason: string, code = "AI_MODEL_FAILED") =>
  Object.assign(new Error(code), { code, data: { code, reason } })

export const WithSuggestions = ({ children }: { children: ReactNode }) => (
  <MemoryRouter>
    <ExposureSuggestionsProvider>{children}</ExposureSuggestionsProvider>
  </MemoryRouter>
)

export function resetExposures() {
  ai.entries = [WITH_WEB]
  ai.showToast.mockReset()
  ai.getAIProviders.mockReset().mockResolvedValue({ providers: [provider()] })
  ai.getAIModels.mockReset().mockResolvedValue({ models: [] })
  ai.validateAIModel.mockReset()
  ai.suggest.mockReset()
  exposures.holdings = null
  exposures.failed = false
  exposures.load.mockReset()
  exposures.refresh.mockReset().mockResolvedValue(undefined)
  exposures.canUpdate = true
  exposures.isUpdatingAll = false
  exposures.updateAll.mockReset().mockResolvedValue(undefined)
  exposures.updateOne.mockReset()
  exposures.saveExposures.mockReset().mockResolvedValue(undefined)
}
