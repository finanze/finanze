import { cleanup, fireEvent, render, screen } from "@testing-library/react"
import { afterEach, describe, expect, it, vi } from "vitest"

import {
  DonutOrbitBubbles,
  type OrbitBubbleItem,
} from "@/components/DonutOrbitBubbles"
import { getStockIconUrls } from "@/utils/stockIcons"

vi.mock("@/components/ui/Sensitive", () => ({
  Sensitive: ({ children }: { children: React.ReactNode }) => <>{children}</>,
}))

const bubble = (
  name: string,
  icons: Partial<OrbitBubbleItem> = {},
): OrbitBubbleItem => ({
  name,
  value: 100,
  color: "#123456",
  percentage: 50,
  ...icons,
})

const chart = (data: OrbitBubbleItem[]) => (
  <DonutOrbitBubbles
    data={data}
    outerRadius={100}
    chartWidth={300}
    chartHeight={300}
    hoveredIndex={null}
    onHoverIndex={() => {}}
  />
)

const sources = () =>
  [...document.querySelectorAll("img")].map(img => img.getAttribute("src"))

const failImage = () => fireEvent.error(document.querySelector("img")!)

afterEach(cleanup)

describe("DonutOrbitBubbles icons", () => {
  it("tries the second icon and then shows the initials", () => {
    render(
      chart([
        bubble("Nippon Telegraph", {
          iconUrl: "isin.png",
          fallbackIconUrl: "ticker.png",
        }),
      ]),
    )
    expect(sources()).toEqual(["isin.png"])
    failImage()
    expect(sources()).toEqual(["ticker.png"])
    failImage()
    expect(sources()).toEqual([])
    expect(screen.getByText("NT")).toBeTruthy()
  })

  it("shows the initials when there is no icon or no second one", () => {
    render(chart([bubble("Apple"), bubble("Sony", { iconUrl: "sony.png" })]))
    expect(screen.getByText("AP")).toBeTruthy()
    failImage()
    expect(screen.getByText("SO")).toBeTruthy()
    expect(sources()).toEqual([])
  })

  it("does not pass a failure to another item when the data changes", () => {
    const broken = bubble("Broken", { iconUrl: "broken.png" })
    const good = bubble("Good", { iconUrl: "good.png" })
    const { rerender } = render(chart([broken]))
    failImage()
    rerender(chart([good, broken]))
    expect(sources()).toEqual(["good.png"])
    expect(screen.getByText("BR")).toBeTruthy()
  })
})

describe("getStockIconUrls", () => {
  it("gives the ISIN first and the ticker without its exchange", () => {
    expect(getStockIconUrls("JP3735400008", "9432.T")).toEqual([
      "https://static.finanze.me/icons/ticker/JP3735400008.png",
      "https://static.finanze.me/icons/ticker/9432.png",
    ])
    expect(getStockIconUrls(null, " ANT ")).toEqual([
      "https://static.finanze.me/icons/ticker/ANT.png",
    ])
    expect(getStockIconUrls("", undefined)).toEqual([])
  })
})
