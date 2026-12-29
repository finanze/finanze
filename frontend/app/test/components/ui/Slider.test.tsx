import { useState } from "react"
import { afterEach, describe, expect, it, vi } from "vitest"
import { cleanup, fireEvent, render, screen } from "@testing-library/react"
import { Slider, type SliderScale } from "@/components/ui/Slider"
import en from "@/i18n/locales/en.json"

const triggerHaptic = vi.hoisted(() => vi.fn())

vi.mock("@/lib/capacitor/haptics", () => ({
  prepareHaptic: vi.fn(),
  triggerHaptic,
}))
vi.mock("@/i18n", () => ({ useI18n: () => ({ t: en, locale: "en-US" }) }))

afterEach(() => {
  cleanup()
  triggerHaptic.mockReset()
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

function withPointerCapture(run: () => void) {
  const capture = {
    setPointerCapture: Element.prototype.setPointerCapture,
    hasPointerCapture: Element.prototype.hasPointerCapture,
    releasePointerCapture: Element.prototype.releasePointerCapture,
  }
  Element.prototype.setPointerCapture = vi.fn()
  Element.prototype.hasPointerCapture = () => true
  Element.prototype.releasePointerCapture = vi.fn()
  try {
    run()
  } finally {
    Object.assign(Element.prototype, capture)
  }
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
    withPointerCapture(() => {
      render(
        <form>
          <Harness initial={2} min={0} max={10} step={1} />
        </form>,
      )
      const root = thumb().closest(".touch-pan-y") as HTMLElement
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
    })
  })

  it.each([
    ["each step", 1, 70, ["grab", "tick", "limit", "grab"]],
    [
      "spaced points when steps are tiny",
      0.01,
      54,
      ["grab", "tick", "limit", "grab"],
    ],
  ])("ticks on %s while it is dragged", (_, step, nextTick, expected) => {
    withPointerCapture(() => {
      render(<Harness initial={5} min={0} max={10} step={step} />)
      const root = thumb().closest(".touch-pan-y") as HTMLElement
      root.getBoundingClientRect = () =>
        ({ left: 0, width: 100, top: 0, height: 24 }) as DOMRect

      fireEvent.pointerDown(root, { pointerId: 1, clientX: 50 })
      fireEvent.pointerMove(root, { pointerId: 1, clientX: 51 })
      fireEvent.pointerMove(root, { pointerId: 1, clientX: nextTick })
      fireEvent.pointerMove(root, { pointerId: 1, clientX: 100 })
      fireEvent.pointerUp(root, { pointerId: 1, clientX: 100 })
      fireEvent(root, new Event("lostpointercapture", { bubbles: true }))

      expect(triggerHaptic.mock.calls.map(([type]) => type)).toEqual(expected)
    })
  })

  describe("under a finger", () => {
    const touch = (clientX: number, clientY = 10) => ({
      pointerId: 1,
      pointerType: "touch",
      clientX,
      clientY,
    })
    const release = (root: HTMLElement) =>
      fireEvent(root, new Event("lostpointercapture", { bubbles: true }))

    function touchSlider(gesture: (root: HTMLElement) => void) {
      const onCommit = vi.fn()
      withPointerCapture(() => {
        render(
          <Harness initial={2} min={0} max={10} step={1} onCommit={onCommit} />,
        )
        const root = thumb().closest(".touch-pan-y") as HTMLElement
        root.getBoundingClientRect = () =>
          ({ left: 0, width: 100, top: 0, height: 24 }) as DOMRect
        gesture(root)
      })
      return onCommit
    }

    it.each([
      ["the browser takes it", []],
      ["there is nothing to scroll", [touch(82, 40)]],
    ])("keeps its value while the page scrolls and %s", (_, moves) => {
      const onCommit = touchSlider(root => {
        fireEvent.pointerDown(root, touch(80))
        moves.forEach(move => fireEvent.pointerMove(root, move))
        if (moves.length) fireEvent.pointerUp(root, moves.at(-1))
        else fireEvent.pointerCancel(root, touch(80))
        release(root)
      })

      expect(thumb()).toHaveAttribute("aria-valuenow", "2")
      expect(onCommit).not.toHaveBeenCalled()
      expect(triggerHaptic).not.toHaveBeenCalled()
    })

    it("follows it once it slides sideways", () => {
      const onCommit = touchSlider(root => {
        fireEvent.pointerDown(root, touch(20))
        fireEvent.pointerMove(root, touch(26))
        expect(thumb()).toHaveAttribute("aria-valuenow", "2")
        fireEvent.pointerMove(root, touch(50, 14))
        expect(thumb()).toHaveAttribute("aria-valuenow", "5")
        fireEvent.pointerMove(root, touch(70, 60))
        fireEvent.pointerUp(root, touch(70, 60))
        release(root)
      })

      expect(thumb()).toHaveAttribute("aria-valuenow", "7")
      expect(onCommit).toHaveBeenCalledExactlyOnceWith(7)
    })

    it("goes to where it taps", () => {
      const onCommit = touchSlider(root => {
        fireEvent.pointerDown(root, touch(80))
        expect(thumb()).toHaveAttribute("aria-valuenow", "2")
        fireEvent.pointerMove(root, touch(83, 12))
        fireEvent.pointerUp(root, touch(83, 12))
        release(root)
      })

      expect(thumb()).toHaveAttribute("aria-valuenow", "8")
      expect(onCommit).toHaveBeenCalledExactlyOnceWith(8)
    })
  })
})
