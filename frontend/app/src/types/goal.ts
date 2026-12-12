import type { ProductType } from "./position"

export enum GoalMetric {
  VALUE = "VALUE",
  CONTRIBUTED = "CONTRIBUTED",
}

export interface Goal {
  id: string
  product_type: ProductType
  asset_key: string | null
  asset_name: string | null
  metric: GoalMetric
  target_amount: number
  currency: string
  start_date: string | null
  target_date: string | null
  created_at: string | null
  contributed: number | null
}

export interface GoalRequest {
  product_type: ProductType
  asset_key?: string | null
  asset_name?: string | null
  metric: GoalMetric
  target_amount: number
  currency: string
  start_date?: string | null
  target_date?: string | null
}
