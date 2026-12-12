import { act, cleanup, render, screen } from "@testing-library/react"
import { afterEach, describe, expect, it, vi } from "vitest"

import { ManualDialog } from "@/components/manual/ManualDialog"

vi.mock("@/hooks/useModalBackHandler", () => ({
  useModalBackHandler: () => {},
}))

class FakeViewport extends EventTarget {
  height = 640
  offsetTop = 0
}

describe("ManualDialog", () => {
  afterEach(() => {
    cleanup()
    Reflect.deleteProperty(window, "visualViewport")
  })

  it("renders over the whole window, outside the page that opens it", () => {
    render(
      <div data-testid="page" style={{ transform: "translateY(10px)" }}>
        <ManualDialog open onClose={() => {}}>
          <p>content</p>
        </ManualDialog>
      </div>,
    )

    const backdrop = screen.getByTestId("manual-dialog-backdrop")
    expect(backdrop.parentElement).toBe(document.body)
    expect(screen.getByTestId("page")).not.toContainElement(backdrop)
    expect(backdrop).toHaveClass("fixed", "inset-0")
  })

  it("fits the part of the screen left visible by the keyboard", () => {
    const viewport = new FakeViewport()
    Object.defineProperty(window, "visualViewport", {
      configurable: true,
      value: viewport,
    })
    render(
      <ManualDialog open onClose={() => {}}>
        <p>content</p>
      </ManualDialog>,
    )

    const backdrop = screen.getByTestId("manual-dialog-backdrop")
    expect(backdrop.style.height).toBe("640px")

    act(() => {
      viewport.height = 360
      viewport.offsetTop = 40
      viewport.dispatchEvent(new Event("resize"))
    })

    expect(backdrop.style.height).toBe("360px")
    expect(backdrop.style.top).toBe("40px")
  })

  it("renders nothing while closed", () => {
    render(
      <ManualDialog open={false} onClose={() => {}}>
        <p>content</p>
      </ManualDialog>,
    )

    expect(screen.queryByTestId("manual-dialog-backdrop")).toBeNull()
  })
})
