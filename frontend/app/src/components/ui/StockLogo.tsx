import { useEffect, useRef, useState } from "react"
import { ChartCandlestick } from "lucide-react"

import { cn } from "@/lib/utils"
import { EquityType } from "@/types/position"
import type { StockFundPosition } from "@/utils/financialDataUtils"
import { isMostlyBlackLogo, isMostlyWhiteLogo } from "@/utils/iconAnalysis"
import { getIssuerIconPath } from "@/utils/issuerIcons"

/** The logo of a company, or of who issues an ETF. */
export function StockLogo({
  position,
  className: externalClassName,
  size = "md",
}: {
  position: Pick<
    StockFundPosition,
    "name" | "symbol" | "isin" | "issuer" | "equityType"
  >
  className?: string
  size?: "sm" | "md"
}) {
  const sizeClasses = size === "sm" ? "h-5 w-5" : "h-9 w-9"
  const iconSize = size === "sm" ? "h-3 w-3" : "h-5 w-5"
  const tickerToken = position.symbol?.split(".")[0]?.trim()
  const issuerIcon = getIssuerIconPath(position.issuer)
  const sources =
    position.equityType === EquityType.ETF
      ? issuerIcon
        ? [issuerIcon]
        : []
      : [
          position.isin?.trim()
            ? `https://static.finanze.me/icons/ticker/${encodeURIComponent(position.isin.trim())}.png`
            : null,
          tickerToken
            ? `https://static.finanze.me/icons/ticker/${encodeURIComponent(tickerToken)}.png`
            : null,
        ].filter((value): value is string => Boolean(value))
  const [sourceIndex, setSourceIndex] = useState(0)
  const [shouldInvert, setShouldInvert] = useState(false)
  const [isDarkMode, setIsDarkMode] = useState(() =>
    document.documentElement.classList.contains("dark"),
  )
  const [loaded, setLoaded] = useState(false)
  const imageRef = useRef<HTMLImageElement | null>(null)

  useEffect(() => {
    const root = document.documentElement
    const updateMode = () => {
      setIsDarkMode(root.classList.contains("dark"))
    }

    updateMode()

    const observer = new MutationObserver(updateMode)
    observer.observe(root, {
      attributes: true,
      attributeFilter: ["class"],
    })

    return () => {
      observer.disconnect()
    }
  }, [])

  // not in an effect: an image that is already cached loads before it runs
  const sourcesKey = sources.join("|")
  const [shownKey, setShownKey] = useState(sourcesKey)
  if (shownKey !== sourcesKey) {
    setShownKey(sourcesKey)
    setSourceIndex(0)
    setShouldInvert(false)
    setLoaded(false)
  }

  const isStock = position.equityType === EquityType.STOCK
  const currentSrc = sources[sourceIndex]
  const fallback = (
    <div
      className={cn(
        sizeClasses,
        "bg-muted flex items-center justify-center shrink-0 self-center",
        "rounded-md",
        externalClassName,
      )}
    >
      <ChartCandlestick className={cn(iconSize, "text-muted-foreground")} />
    </div>
  )

  useEffect(() => {
    if (!isStock) {
      setShouldInvert(false)
      return
    }

    const image = imageRef.current
    if (!image || !image.complete || image.naturalWidth === 0) {
      setShouldInvert(false)
      return
    }

    try {
      setShouldInvert(
        isDarkMode ? isMostlyBlackLogo(image) : isMostlyWhiteLogo(image),
      )
    } catch {
      setShouldInvert(false)
    }
  }, [isDarkMode, isStock, currentSrc])

  if (!currentSrc) {
    return fallback
  }

  if (!loaded) {
    return (
      <>
        {fallback}
        <img
          src={currentSrc}
          alt=""
          crossOrigin={isStock ? "anonymous" : undefined}
          className="absolute h-0 w-0 opacity-0 pointer-events-none"
          onLoad={event => {
            const img = event.currentTarget
            if (img.naturalWidth <= 1 || img.naturalHeight <= 1) {
              setSourceIndex(prev => prev + 1)
              return
            }
            setLoaded(true)
            imageRef.current = img
            if (isStock) {
              try {
                setShouldInvert(
                  isDarkMode ? isMostlyBlackLogo(img) : isMostlyWhiteLogo(img),
                )
              } catch {
                setShouldInvert(false)
              }
            }
          }}
          onError={() => {
            setSourceIndex(prev => prev + 1)
          }}
        />
      </>
    )
  }

  return (
    <img
      ref={imageRef}
      src={currentSrc}
      alt={
        position.equityType === EquityType.ETF
          ? position.issuer || position.name
          : position.isin || tickerToken || position.name
      }
      crossOrigin={isStock ? "anonymous" : undefined}
      className={cn(
        sizeClasses,
        "object-contain shrink-0 self-center",
        isStock ? cn("rounded-sm", shouldInvert && "invert") : "rounded-md",
        externalClassName,
      )}
      onError={() => {
        setShouldInvert(false)
        setLoaded(false)
        setSourceIndex(prev => prev + 1)
      }}
    />
  )
}
