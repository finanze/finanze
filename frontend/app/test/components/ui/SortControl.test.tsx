import { cleanup, fireEvent, render, screen } from "@testing-library/react"
import { Banknote } from "lucide-react"
import { afterEach, describe, expect, it, vi } from "vitest"

import { SortControl } from "@/components/ui/SortControl"
import en from "@/i18n/locales/en.json"

vi.mock("@/i18n", () => ({ useI18n: () => ({ t: en }) }))

const renderControl = (order: "asc" | "desc") => {
  const handlers = { onChange: vi.fn(), onOrderChange: vi.fn() }
  render(
    <SortControl
      options={[
        { value: "amount", label: "Amount" },
        { value: "gain", label: "Gain", icon: Banknote },
      ]}
      value="amount"
      order={order}
      {...handlers}
    />,
  )
  return handlers
}

describe("SortControl", () => {
  afterEach(cleanup)

  it("changes what it is sorted by", () => {
    const { onChange } = renderControl("desc")
    expect(screen.getByRole("button", { name: "Amount" })).toHaveAttribute(
      "aria-pressed",
      "true",
    )

    fireEvent.click(screen.getByRole("button", { name: "Gain" }))

    expect(onChange).toHaveBeenCalledExactlyOnceWith("gain")
  })

  it("turns the order around", () => {
    const first = renderControl("desc")
    fireEvent.click(screen.getByRole("button", { name: "Ascending" }))
    expect(first.onOrderChange).toHaveBeenCalledExactlyOnceWith("asc")
    cleanup()

    const second = renderControl("asc")
    fireEvent.click(screen.getByRole("button", { name: "Descending" }))
    expect(second.onOrderChange).toHaveBeenCalledExactlyOnceWith("desc")
  })
})
