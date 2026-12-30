import {
  Banknote,
  Bitcoin,
  Building2,
  CircleHelp,
  Cpu,
  Factory,
  FileText,
  Fuel,
  Gem,
  HeartPulse,
  Landmark,
  Pickaxe,
  PlugZap,
  RadioTower,
  Shapes,
  ShoppingBag,
  ShoppingBasket,
  type LucideIcon,
} from "lucide-react"

import { cn } from "@/lib/utils"
import {
  REGIONS,
  UNKNOWN_EXPOSURE,
  type ExposureCode,
  type ExposureDimension,
  type OTHER_ASSETS,
  type SECTORS,
} from "@/types/instrumentExposure"
import { exposureColor, regionShareColor } from "@/utils/instrumentExposure"

const SECTOR_ICONS: Record<
  | (typeof SECTORS)[number]
  | (typeof OTHER_ASSETS)[number]
  | typeof UNKNOWN_EXPOSURE,
  LucideIcon
> = {
  TECHNOLOGY: Cpu,
  FINANCIAL_SERVICES: Landmark,
  INDUSTRIALS: Factory,
  CONSUMER_CYCLICAL: ShoppingBag,
  HEALTHCARE: HeartPulse,
  COMMUNICATION_SERVICES: RadioTower,
  CONSUMER_DEFENSIVE: ShoppingBasket,
  ENERGY: Fuel,
  BASIC_MATERIALS: Pickaxe,
  UTILITIES: PlugZap,
  REAL_ESTATE: Building2,
  FIXED_INCOME: FileText,
  CASH: Banknote,
  COMMODITY: Gem,
  CRYPTO: Bitcoin,
  OTHER: Shapes,
  UNKNOWN: CircleHelp,
}

const isRegion = (code: ExposureCode) =>
  (REGIONS as readonly ExposureCode[]).includes(code)

/** What ties a name to its slice: the icon of a sector, or a dot for a region
 * with its color on the map. */
export function ExposureMark({
  code,
  dimension,
  percentage,
  className = "h-4 w-4",
}: {
  code: ExposureCode
  dimension: ExposureDimension
  percentage: number
  /** The size of the icon. */
  className?: string
}) {
  if (dimension === "REGION") {
    return (
      <span
        aria-hidden="true"
        className={cn(
          "h-2.5 w-2.5 shrink-0 rounded-full",
          isRegion(code) && cn("bg-current", regionShareColor(percentage)),
        )}
        style={
          isRegion(code) ? undefined : { backgroundColor: exposureColor(code) }
        }
      />
    )
  }
  const Icon = SECTOR_ICONS[code as keyof typeof SECTOR_ICONS]
  const isUnknown = code === UNKNOWN_EXPOSURE
  return (
    <Icon
      aria-hidden="true"
      className={cn(
        "shrink-0",
        isUnknown && "text-muted-foreground",
        className,
      )}
      style={isUnknown ? undefined : { color: exposureColor(code) }}
    />
  )
}
