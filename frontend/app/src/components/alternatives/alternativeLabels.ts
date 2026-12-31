import type { Translations } from "@/i18n"
import { formatNumber } from "@/lib/formatters"
import { formatSnakeCaseToHuman } from "@/utils/financialDataUtils"

export const formatMultiple = (multiple: number, locale: string): string =>
  `×${formatNumber(multiple, locale, {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  })}`

export const stateLabel = (state: string, t: Translations): string =>
  (t.alternatives.states as Record<string, string>)[state] ??
  formatSnakeCaseToHuman(state)
