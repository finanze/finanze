import type { Translations } from "@/i18n"
import { formatNumber } from "@/lib/formatters"
import type { AlternativeCategory } from "@/types/position"
import { isKnownCategory } from "@/utils/alternatives"
import { formatSnakeCaseToHuman } from "@/utils/financialDataUtils"

export const formatMultiple = (multiple: number, locale: string): string =>
  `×${formatNumber(multiple, locale, {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  })}`

export const categoryLabel = (category: string, t: Translations): string =>
  isKnownCategory(category)
    ? t.enums.alternativeCategory[category as AlternativeCategory]
    : category

export const stateLabel = (state: string, t: Translations): string =>
  (t.alternatives.states as Record<string, string>)[state] ??
  formatSnakeCaseToHuman(state)
