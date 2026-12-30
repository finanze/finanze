import { FundLogo } from "@/components/ui/FundLogo"
import { StockLogo } from "@/components/ui/StockLogo"
import type { ExposureHolding } from "@/types/instrumentExposure"

export function HoldingLogo({
  holding,
  size,
}: {
  holding: ExposureHolding
  size?: "sm" | "md"
}) {
  if (holding.kind !== "STOCK" && holding.kind !== "ETF") {
    return <FundLogo issuer={holding.issuer} size={size} />
  }
  return (
    <StockLogo
      size={size}
      position={{
        name: holding.name,
        symbol: holding.ticker ?? "",
        isin: holding.code ?? undefined,
        issuer: holding.issuer,
        equityType: holding.kind,
      }}
    />
  )
}
