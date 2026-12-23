import { FundLogo } from "@/components/ui/FundLogo"
import { StockLogo } from "@/components/ui/StockLogo"
import { ProductType } from "@/types/position"
import type { HoldingTarget } from "./TradeHoldingDialog"

interface HoldingLogoProps {
  target: HoldingTarget
  className?: string
  size?: "sm" | "md"
}

/** The logo a stock, ETF or fund has in its page. */
export function HoldingLogo({ target, ...props }: HoldingLogoProps) {
  if (target.productType === ProductType.FUND) {
    return <FundLogo issuer={target.issuer} {...props} />
  }
  return (
    <StockLogo
      position={{
        name: target.name,
        symbol: target.ticker ?? "",
        isin: target.isin ?? undefined,
        issuer: target.issuer,
        equityType: target.equityType,
      }}
      {...props}
    />
  )
}
