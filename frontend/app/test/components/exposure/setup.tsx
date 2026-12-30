import { vi } from "vitest"

import en from "@/i18n/locales/en.json"
import type {
  ExposureHolding,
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
  region: null,
  sector: null,
  ...overrides,
})

export function resetExposures() {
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
