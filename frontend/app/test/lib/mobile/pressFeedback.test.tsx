import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { cleanup, fireEvent, render, screen } from "@testing-library/react"
import { startPressFeedback } from "@/lib/mobile/pressFeedback"

const animate = vi.fn()
const reducedMotion = { matches: false }
let stop: () => void

const press = (element: Element, pointerType = "touch") =>
  fireEvent.pointerDown(element, { pointerId: 1, isPrimary: true, pointerType })

beforeEach(() => {
  vi.useFakeTimers()
  animate.mockReset().mockImplementation(() => ({ cancel: vi.fn() }))
  HTMLElement.prototype.animate = animate
  reducedMotion.matches = false
  vi.stubGlobal("matchMedia", () => reducedMotion)
  vi.spyOn(HTMLElement.prototype, "getBoundingClientRect").mockReturnValue({
    width: 200,
    height: 40,
  } as DOMRect)
  stop = startPressFeedback()
})

afterEach(() => {
  stop()
  cleanup()
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
  vi.useRealTimers()
  delete (HTMLElement.prototype as Partial<HTMLElement>).animate
})

describe("press feedback", () => {
  it("dims and shrinks a held button until it is released", () => {
    render(
      <button>
        <span>Save</span>
      </button>,
    )

    press(screen.getByText("Save"))
    expect(animate).not.toHaveBeenCalled()
    vi.runAllTimers()
    expect(animate).toHaveBeenCalledTimes(1)
    expect(animate.mock.contexts[0]).toBe(screen.getByRole("button"))
    expect(animate.mock.calls[0][0][1]).toMatchObject({ scale: "0.975" })

    fireEvent.pointerUp(screen.getByText("Save"), { pointerId: 1 })
    expect(animate.mock.results[0].value.cancel).toHaveBeenCalled()
    expect(animate).toHaveBeenCalledTimes(2)
  })

  it("still shows a tap shorter than the delay", () => {
    render(<button>Save</button>)

    press(screen.getByRole("button"))
    fireEvent.pointerUp(screen.getByRole("button"), { pointerId: 1 })
    vi.runAllTimers()

    expect(animate).toHaveBeenCalledTimes(1)
  })

  it("shows nothing when the touch turns into a scroll", () => {
    render(<button>Save</button>)

    press(screen.getByRole("button"))
    fireEvent.pointerCancel(screen.getByRole("button"), { pointerId: 1 })
    vi.runAllTimers()

    expect(animate).not.toHaveBeenCalled()
  })

  it("keeps the size of what opens a popover", () => {
    render(<button aria-haspopup="dialog">Pick</button>)

    press(screen.getByRole("button"))
    vi.runAllTimers()

    expect(animate.mock.calls[0][0][1]).not.toHaveProperty("scale")
  })

  it("only dims with reduced motion", () => {
    reducedMotion.matches = true
    render(<button>Save</button>)

    press(screen.getByRole("button"))
    vi.runAllTimers()

    expect(animate.mock.calls[0][0][1]).not.toHaveProperty("scale")
  })

  it("ignores switches, disabled buttons, plain content and the mouse", () => {
    render(
      <>
        <button role="switch" aria-checked={false} />
        <button disabled>Disabled</button>
        <p>Text</p>
        <button>Save</button>
      </>,
    )

    press(screen.getByRole("switch"))
    press(screen.getByText("Disabled"))
    press(screen.getByText("Text"))
    press(screen.getByText("Save"), "mouse")
    vi.runAllTimers()

    expect(animate).not.toHaveBeenCalled()
  })
})
