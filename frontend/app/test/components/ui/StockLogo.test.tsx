import { useLayoutEffect } from "react"
import { cleanup, fireEvent, render } from "@testing-library/react"
import { afterEach, describe, expect, it, vi } from "vitest"

import { StockLogo } from "@/components/ui/StockLogo"

const stock = {
  name: "Big Bank",
  symbol: "BIG.MC",
  isin: "ES01",
  equityType: "STOCK",
}

const renderLogo = (position: Parameters<typeof StockLogo>[0]["position"]) => {
  const { container } = render(<StockLogo position={position} />)
  return () => container.querySelector("img")
}

describe("StockLogo", () => {
  afterEach(() => {
    cleanup()
    vi.restoreAllMocks()
  })

  it("tries the ISIN, then the ticker, and settles for an icon", () => {
    const image = renderLogo(stock)

    expect(image()).toHaveAttribute(
      "src",
      "https://static.finanze.me/icons/ticker/ES01.png",
    )
    fireEvent.error(image()!)
    expect(image()).toHaveAttribute(
      "src",
      "https://static.finanze.me/icons/ticker/BIG.png",
    )
    fireEvent.error(image()!)
    expect(image()).toBeNull()
    expect(document.querySelector("svg")).toBeInTheDocument()
  })

  it("shows one that was already loaded elsewhere", () => {
    vi.spyOn(HTMLImageElement.prototype, "naturalWidth", "get").mockReturnValue(
      64,
    )
    vi.spyOn(
      HTMLImageElement.prototype,
      "naturalHeight",
      "get",
    ).mockReturnValue(64)
    // it is ready as soon as it is in the page
    function Cached() {
      useLayoutEffect(() => {
        document.querySelector("img")?.dispatchEvent(new Event("load"))
      }, [])
      return <StockLogo position={stock} />
    }
    const { container } = render(<Cached />)

    expect(container.querySelector("img")).toHaveAttribute("alt", "ES01")
    expect(container.querySelector("svg")).toBeNull()
  })

  it("has the one of who issues an ETF, when it is known", () => {
    const etf = { ...stock, equityType: "ETF" }

    expect(renderLogo({ ...etf, issuer: "Vanguard" })()).toHaveAttribute(
      "src",
      "icons/issuers/vanguard.png",
    )
    expect(renderLogo({ ...etf, issuer: "Somebody" })()).toBeNull()
  })
})
