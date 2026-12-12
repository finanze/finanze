import { useState } from "react"
import { afterEach, describe, expect, it, vi } from "vitest"
import { cleanup, fireEvent, render, screen } from "@testing-library/react"
import { Slider, type SliderScale } from "@/components/ui/Slider"
import en from "@/i18n/locales/en.json"

vi.mock("@/i18n", () => ({ useI18n: () => ({ t: en, locale: "en-US" }) }))

afterEach(() => {
  cleanup()
})

function Harness({
  initial,
  min,
  max,
  step,
  unit,
  scale,
  onCommit,
}: {
  initial: number | null
  min: number
  max: number
  step?: number
  unit?: string
  scale?: SliderScale
  onCommit?: (value: number) => void
}) {
  const [value, setValue] = useState<number | null>(initial)
  return (
    <Slider
      value={value}
      onValueChange={setValue}
      onValueCommit={onCommit}
      min={min}
      max={max}
      step={step}
      unit={unit}
      scale={scale}
      showLimits
      aria-label="slider"
    />
  )
}

const thumb = () => screen.getByRole("slider")

describe("Slider", () => {
  it("steps linearly with decimals and unit", () => {
    render(<Harness initial={3.5} min={0} max={10} step={0.25} unit="%" />)
    expect(thumb()).toHaveAttribute("aria-valuetext", "3.50 %")

    fireEvent.keyDown(thumb(), { key: "ArrowRight" })
    expect(thumb()).toHaveAttribute("aria-valuenow", "3.75")
    expect(thumb()).toHaveAttribute("aria-valuetext", "3.75 %")

    fireEvent.keyDown(thumb(), { key: "End" })
    expect(thumb()).toHaveAttribute("aria-valuenow", "10")
    fireEvent.keyDown(thumb(), { key: "Home" })
    expect(thumb()).toHaveAttribute("aria-valuenow", "0")
    expect(screen.getAllByText("10.00 %")).not.toHaveLength(0)
  })

  it("shows a placeholder when there is no value", () => {
    render(<Harness initial={null} min={1} max={40} unit="years" />)
    expect(thumb()).toHaveAttribute("aria-valuetext", "— years")
  })

  it("maps values exponentially and always advances at least one step", () => {
    const onCommit = vi.fn()
    const { container } = render(
      <Harness
        initial={119203}
        min={0}
        max={1000000}
        step={1000}
        scale="exponential"
        onCommit={onCommit}
      />,
    )
    const range = container.querySelector(
      "[data-orientation=horizontal] > span > span",
    ) as HTMLElement
    expect(parseFloat(range.style.right)).toBeCloseTo(50, 0)

    fireEvent.keyDown(thumb(), { key: "Home" })
    expect(thumb()).toHaveAttribute("aria-valuenow", "0")

    fireEvent.keyDown(thumb(), { key: "ArrowRight" })
    expect(thumb()).toHaveAttribute("aria-valuenow", "1000")
    expect(onCommit).toHaveBeenLastCalledWith(1000)

    fireEvent.keyDown(thumb(), { key: "End" })
    expect(thumb()).toHaveAttribute("aria-valuenow", "1000000")
    fireEvent.keyDown(thumb(), { key: "ArrowLeft" })
    const nearTop = Number(thumb().getAttribute("aria-valuenow"))
    expect(1000000 - nearTop).toBeGreaterThan(10000)
  })

  it("follows the pointer between steps and glides to the value on release", () => {
    const capture = {
      setPointerCapture: Element.prototype.setPointerCapture,
      hasPointerCapture: Element.prototype.hasPointerCapture,
      releasePointerCapture: Element.prototype.releasePointerCapture,
    }
    Element.prototype.setPointerCapture = vi.fn()
    Element.prototype.hasPointerCapture = () => true
    Element.prototype.releasePointerCapture = vi.fn()
    try {
      render(
        <form>
          <Harness initial={2} min={0} max={10} step={1} />
        </form>,
      )
      const root = thumb().closest(".touch-none") as HTMLElement
      root.getBoundingClientRect = () =>
        ({ left: 0, width: 100, top: 0, height: 24 }) as DOMRect
      const handle = root.children[1] as HTMLElement
      expect(handle).toContainElement(thumb())
      expect(root.className).toContain("transition-[left]")

      fireEvent.pointerDown(root, { pointerId: 1, clientX: 30 })
      fireEvent.pointerMove(root, { pointerId: 1, clientX: 51.3 })
      expect(handle.style.left).toContain("51.3%")
      expect(thumb()).toHaveAttribute("aria-valuenow", "5")
      expect(root.className).not.toContain("transition-[left]")

      fireEvent.pointerUp(root, { pointerId: 1, clientX: 51.3 })
      fireEvent(root, new Event("lostpointercapture", { bubbles: true }))
      expect(handle.style.left).toContain("50%")
      expect(root.className).toContain("transition-[left]")
    } finally {
      Object.assign(Element.prototype, capture)
    }
  })
})
