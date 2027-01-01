export enum SavedCalculationType {
  SAVINGS = "SAVINGS",
  RENTAL = "RENTAL",
  LOAN = "LOAN",
}

export interface SavedCalculationRequest {
  type: SavedCalculationType
  name: string
  /** What was typed, which only its calculator understands. */
  data: object
}

/** What a calculator keeps, with the currency of its amounts. */
export type SavedData<D> = D & { currency: string }

export interface SavedCalculation extends SavedCalculationRequest {
  id: string
  created_at: string
  updated_at: string
}
