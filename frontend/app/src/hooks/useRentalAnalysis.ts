import {
  useCalculationFigures,
  type CalculationFigures,
} from "@/hooks/useCalculationFigures"
import { calculateRental } from "@/services/api"
import type { RentalAnalysis, RentalCalculationRequest } from "@/types/rental"

export type RentalFigures = CalculationFigures<RentalAnalysis>

/** Figures of the rentals that are still being typed, by id. */
export const useRentalAnalyses = (
  requests: Record<string, RentalCalculationRequest | null>,
  sessionKey: string | null = null,
): Record<string, RentalFigures> =>
  useCalculationFigures(requests, calculateRental, sessionKey)

/** Figures of a single rental, `initial` until the first ones arrive. */
export function useRentalAnalysis(
  request: RentalCalculationRequest | null,
  initial?: RentalAnalysis | null,
): {
  analysis: RentalAnalysis | null
  isUpdating: boolean
} {
  const figures = useRentalAnalyses({ rental: request }).rental
  return {
    analysis:
      (figures?.analysis === undefined ? initial : figures.analysis) ?? null,
    isUpdating: figures?.isUpdating ?? false,
  }
}
