import { BarChart3 } from "lucide-react"

import { cn } from "@/lib/utils"
import { getIssuerIconPath } from "@/utils/issuerIcons"

interface FundLogoProps {
  issuer?: string | null
  className?: string
  size?: "sm" | "md"
}

/** The logo of who manages a fund. */
export function FundLogo({ issuer, className, size = "md" }: FundLogoProps) {
  const icon = getIssuerIconPath(issuer)

  if (icon) {
    return (
      <img
        src={icon}
        alt={issuer ?? ""}
        className={cn(
          "shrink-0 self-center object-contain",
          size === "sm" ? "h-5 w-5 rounded-sm" : "h-9 w-9 rounded-md",
          className,
        )}
      />
    )
  }
  if (size === "sm") {
    return (
      <BarChart3
        className={cn("h-5 w-5 shrink-0 text-muted-foreground", className)}
      />
    )
  }
  return (
    <div
      className={cn(
        "flex h-9 w-9 shrink-0 items-center justify-center self-center rounded-md bg-muted",
        className,
      )}
    >
      <BarChart3 className="h-5 w-5 text-muted-foreground" />
    </div>
  )
}
