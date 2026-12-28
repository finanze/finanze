import { useState } from "react"
import { afterEach, describe, expect, it, vi } from "vitest"
import { cleanup, fireEvent, render, screen } from "@testing-library/react"
import { StepSlider, type StepSliderOption } from "@/components/ui/StepSlider"

const triggerHaptic = vi.hoisted(() => vi.fn())

vi.mock("@/lib/capacitor/haptics", () => ({
  prepareHaptic: vi.fn(),
  triggerHaptic,
}))

type Interval = "SHORT" | "MEDIUM" | "LONG"

const options: StepSliderOption<Interval>[] = [
  { value: "SHORT", label: "5 min", warning: true },
  { value: "MEDIUM", label: "1 h" },
  { value: "LONG", label: "1 day" },
]

afterEach(() => {
  cleanup()
  triggerHaptic.mockReset()
})

function Harness({ onChange }: { onChange: (value: Interval) => void }) {
  const [value, setValue] = useState<Interval>("MEDIUM")
  return (
    <StepSlider
      options={options}
      value={value}
      onValueChange={next => {
        setValue(next)
        onChange(next)
      }}
      aria-label="interval"
      data-testid="interval"
    />
  )
}

const thumb = () => screen.getByRole("slider", { name: "interval" })

describe("StepSlider", () => {
  it("moves between steps with the keyboard and announces the label", () => {
    const onChange = vi.fn()
    render(<Harness onChange={onChange} />)
    expect(thumb()).toHaveAttribute("aria-valuetext", "1 h")

    fireEvent.keyDown(thumb(), { key: "ArrowRight" })
    expect(onChange).toHaveBeenLastCalledWith("LONG")
    expect(thumb()).toHaveAttribute("aria-valuetext", "1 day")

    fireEvent.keyDown(thumb(), { key: "Home" })
    expect(onChange).toHaveBeenLastCalledWith("SHORT")
    expect(thumb()).toHaveAttribute("aria-valuetext", "5 min")

    fireEvent.keyDown(thumb(), { key: "End" })
    expect(onChange).toHaveBeenLastCalledWith("LONG")
  })

  it("selects a step from its label and ignores the current one", () => {
    const onChange = vi.fn()
    render(<Harness onChange={onChange} />)

    fireEvent.click(screen.getByTestId("interval-MEDIUM"))
    expect(onChange).not.toHaveBeenCalled()

    fireEvent.click(screen.getByTestId("interval-SHORT"))
    expect(onChange).toHaveBeenCalledExactlyOnceWith("SHORT")
    expect(thumb()).toHaveAttribute("aria-valuetext", "5 min")
    expect(screen.getByTestId("interval-SHORT")).toHaveClass("font-semibold")
    expect(screen.getByTestId("interval-MEDIUM")).not.toHaveClass(
      "font-semibold",
    )
  })

  it("gives feedback on each step and when a label changes it", () => {
    render(<Harness onChange={vi.fn()} />)

    fireEvent.click(screen.getByTestId("interval-MEDIUM"))
    expect(triggerHaptic).not.toHaveBeenCalled()

    fireEvent.click(screen.getByTestId("interval-SHORT"))
    expect(triggerHaptic).toHaveBeenCalledExactlyOnceWith("selection")

    fireEvent.keyDown(thumb(), { key: "ArrowRight" })
    expect(triggerHaptic).toHaveBeenCalledTimes(2)
  })

  it("does not change while disabled", () => {
    const onChange = vi.fn()
    render(
      <StepSlider
        options={options}
        value="MEDIUM"
        onValueChange={onChange}
        disabled
        aria-label="interval"
        data-testid="interval"
      />,
    )

    fireEvent.click(screen.getByTestId("interval-SHORT"))
    fireEvent.keyDown(thumb(), { key: "ArrowLeft" })
    thumb().setPointerCapture = vi.fn()
    fireEvent.pointerDown(thumb())

    expect(onChange).not.toHaveBeenCalled()
    expect(triggerHaptic).not.toHaveBeenCalled()
  })

  it("only changes under a finger when it taps or slides sideways", () => {
    const onChange = vi.fn()
    render(<Harness onChange={onChange} />)
    const root = thumb().closest(".touch-pan-y") as HTMLElement
    root.getBoundingClientRect = () =>
      ({ left: 0, width: 100, top: 0, height: 24 }) as DOMRect
    root.setPointerCapture = vi.fn()
    root.releasePointerCapture = vi.fn()
    root.hasPointerCapture = () => true
    const touch = (clientX: number) => ({
      pointerId: 1,
      pointerType: "touch",
      clientX,
      clientY: 10,
    })
    const release = () =>
      fireEvent(root, new Event("lostpointercapture", { bubbles: true }))

    fireEvent.pointerDown(root, touch(100))
    fireEvent.pointerCancel(root, touch(100))
    release()
    expect(thumb()).toHaveAttribute("aria-valuetext", "1 h")

    fireEvent.pointerDown(root, touch(50))
    fireEvent.pointerMove(root, touch(100))
    expect(thumb()).toHaveAttribute("aria-valuetext", "1 day")
    fireEvent.pointerCancel(root, touch(100))
    release()
    expect(thumb()).toHaveAttribute("aria-valuetext", "1 h")
    expect(onChange).not.toHaveBeenCalled()

    fireEvent.pointerDown(root, touch(100))
    fireEvent.pointerUp(root, touch(100))
    release()
    expect(onChange).toHaveBeenCalledExactlyOnceWith("LONG")
  })
})
