import { useState } from "react"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react"
import { Switch } from "@/components/ui/Switch"
import { Checkbox } from "@/components/ui/Checkbox"
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/Tabs"
import { startHapticDetector } from "@/lib/mobile/hapticDetector"

const haptics = vi.hoisted(() => ({
  prepareHaptic: vi.fn(),
  triggerHaptic: vi.fn(),
}))

vi.mock("@/lib/capacitor/haptics", () => haptics)

let stop: () => void

beforeEach(() => {
  vi.useFakeTimers()
  haptics.prepareHaptic.mockReset()
  haptics.triggerHaptic.mockReset()
  stop = startHapticDetector()
})

afterEach(() => {
  stop()
  cleanup()
  vi.useRealTimers()
})

function tap(element: Element) {
  fireEvent.pointerDown(element)
  fireEvent.mouseDown(element, { button: 0 })
  fireEvent.pointerUp(element)
  fireEvent.mouseUp(element)
  fireEvent.click(element)
  act(() => {
    vi.runAllTimers()
  })
}

const fired = () => {
  const types = haptics.triggerHaptic.mock.calls.map(([type]) => type)
  haptics.triggerHaptic.mockClear()
  return types
}

function Toggle() {
  const [on, setOn] = useState(false)
  return (
    <button aria-pressed={on} onClick={() => setOn(!on)}>
      <span>Toggle</span>
    </button>
  )
}

function Group() {
  const [value, setValue] = useState("6h")
  return ["6h", "12h"].map(option => (
    <button
      key={option}
      aria-pressed={value === option}
      onClick={() => setValue(option)}
    >
      {option}
    </button>
  ))
}

describe("haptic detector", () => {
  it("tells apart turning a switch on and off", () => {
    render(<Switch />)
    const control = screen.getByRole("switch")

    tap(control)
    expect(haptics.prepareHaptic).toHaveBeenCalledWith("toggleOn")
    expect(fired()).toEqual(["toggleOn"])

    tap(control)
    expect(fired()).toEqual(["toggleOff"])
  })

  it("follows native checkboxes", () => {
    const change = vi.fn()
    render(
      <Checkbox checked={false} onCheckedChange={change} aria-label="Pick" />,
    )

    tap(screen.getByRole("checkbox"))

    expect(change).toHaveBeenCalledWith(true)
    expect(fired()).toEqual(["toggleOn"])
  })

  it("ticks when another option of a group is chosen, not on the same one", () => {
    render(<Group />)

    tap(screen.getByRole("button", { name: "12h" }))
    expect(fired()).toEqual(["selection"])

    tap(screen.getByRole("button", { name: "12h" }))
    expect(fired()).toEqual([])
  })

  it("ticks both ways on an option that can be cleared", () => {
    render(<Toggle />)

    tap(screen.getByText("Toggle"))
    expect(fired()).toEqual(["selection"])

    tap(screen.getByText("Toggle"))
    expect(fired()).toEqual(["selection"])
  })

  it("ticks on tabs that change before the click", () => {
    render(
      <Tabs defaultValue="a">
        <TabsList>
          <TabsTrigger value="a">A</TabsTrigger>
          <TabsTrigger value="b">B</TabsTrigger>
        </TabsList>
      </Tabs>,
    )

    tap(screen.getByRole("tab", { name: "B" }))
    expect(screen.getByRole("tab", { name: "B" })).toHaveAttribute(
      "aria-selected",
      "true",
    )
    expect(fired()).toEqual(["selection"])

    tap(screen.getByRole("tab", { name: "B" }))
    expect(fired()).toEqual([])
  })

  it("ignores plain buttons, disabled controls and opted-out ones", () => {
    render(
      <>
        <button>Save</button>
        <button aria-expanded={false}>Expand</button>
        <button aria-pressed={false} aria-disabled="true">
          Unavailable
        </button>
        <button aria-pressed={false} data-haptic="none">
          Locked
        </button>
      </>,
    )

    screen.getAllByRole("button").forEach(tap)

    expect(fired()).toEqual([])
    expect(haptics.prepareHaptic).not.toHaveBeenCalled()
  })

  it("gives the feedback a control asks for", () => {
    render(<button data-haptic="selection">Sort order</button>)

    tap(screen.getByRole("button"))

    expect(fired()).toEqual(["selection"])
  })
})
