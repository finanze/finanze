import { cleanup, render, screen } from "@testing-library/react"
import { afterEach, describe, expect, it, vi } from "vitest"

import { FitText } from "@/components/ui/FitText"

const sizes = ({ box, text }: { box: number; text: number }) => {
  vi.spyOn(HTMLElement.prototype, "clientWidth", "get").mockReturnValue(box)
  vi.spyOn(HTMLElement.prototype, "offsetWidth", "get").mockReturnValue(text)
}

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
})

describe("FitText", () => {
  it("gets smaller when it does not fit", () => {
    sizes({ box: 150, text: 200 })
    render(<FitText>127,8 mil €</FitText>)
    expect(screen.getByText("127,8 mil €")).toHaveStyle({ fontSize: "0.75em" })
  })

  it("keeps its size when it fits", () => {
    sizes({ box: 200, text: 150 })
    render(<FitText>9,8 mil €</FitText>)
    expect(screen.getByText("9,8 mil €")).toHaveStyle({ fontSize: "1em" })
  })
})
