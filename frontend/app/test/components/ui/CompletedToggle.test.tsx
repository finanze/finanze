import { cleanup, fireEvent, render, screen } from "@testing-library/react"
import { afterEach, describe, expect, it, vi } from "vitest"

import { CompletedToggle } from "@/components/ui/CompletedToggle"
import en from "@/i18n/locales/en.json"

vi.mock("@/i18n", () => ({ useI18n: () => ({ t: en }) }))

describe("CompletedToggle", () => {
  afterEach(cleanup)

  it("says what it does, whatever fits in it", () => {
    const onToggle = vi.fn()
    const { rerender } = render(
      <CompletedToggle visible={false} onToggle={onToggle} />,
    )
    fireEvent.click(screen.getByRole("button", { name: "See completed" }))
    expect(onToggle).toHaveBeenCalledOnce()

    rerender(<CompletedToggle visible onToggle={onToggle} />)
    expect(
      screen.getByRole("button", { name: "Hide completed" }),
    ).toHaveTextContent("Completed")
  })
})
