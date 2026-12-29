import { cleanup, fireEvent, render, screen } from "@testing-library/react"
import { afterEach, describe, expect, it, vi } from "vitest"

import {
  PercentPresets,
  WITHHOLDING_PRESETS,
} from "@/components/manual/PercentPresets"

const i18n = vi.hoisted(() => ({ locale: "en-US" }))
vi.mock("@/i18n", () => ({ useI18n: () => i18n }))

describe("PercentPresets", () => {
  afterEach(() => {
    cleanup()
    i18n.locale = "en-US"
  })

  it("offers the usual withholding rates in ascending order", () => {
    expect(WITHHOLDING_PRESETS).toEqual([19, 26, 28, 31.4, 33])
    render(<PercentPresets selected={null} onSelect={() => {}} />)

    expect(screen.getAllByRole("button").map(b => b.textContent)).toEqual([
      "19%",
      "26%",
      "28%",
      "31.4%",
      "33%",
    ])
  })

  it("marks only the selected rate as pressed", () => {
    render(
      <PercentPresets selected={28} onSelect={() => {}} testIdPrefix="tax" />,
    )

    for (const preset of WITHHOLDING_PRESETS) {
      expect(screen.getByTestId(`tax-${preset}`)).toHaveAttribute(
        "aria-pressed",
        String(preset === 28),
      )
    }
  })

  it("reports the rate pressed without submitting a form", () => {
    const onSelect = vi.fn()
    const onSubmit = vi.fn((event: Event) => event.preventDefault())
    render(
      <form onSubmit={e => onSubmit(e.nativeEvent)}>
        <PercentPresets selected={null} onSelect={onSelect} />
      </form>,
    )

    fireEvent.click(screen.getByRole("button", { name: "31.4%" }))

    expect(onSelect).toHaveBeenCalledWith(31.4)
    expect(onSubmit).not.toHaveBeenCalled()
  })

  it("writes the decimals as the language does", () => {
    i18n.locale = "es-ES"
    render(<PercentPresets selected={null} onSelect={() => {}} />)

    expect(screen.getAllByRole("button")[3].textContent).toMatch(/^31,4\s?%$/)
  })

  it("takes custom presets", () => {
    render(
      <PercentPresets presets={[5, 10]} selected={10} onSelect={() => {}} />,
    )

    expect(screen.getAllByRole("button")).toHaveLength(2)
    expect(screen.getByRole("button", { name: "10%" })).toHaveAttribute(
      "aria-pressed",
      "true",
    )
  })
})
