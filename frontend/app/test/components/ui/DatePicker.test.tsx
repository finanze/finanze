import { useEffect } from "react"
import { afterEach, describe, expect, it, vi } from "vitest"
import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react"

import { DatePicker } from "@/components/ui/DatePicker"
import {
  ModalRegistryProvider,
  useModalRegistry,
} from "@/context/ModalRegistryContext"
import en from "@/i18n/locales/en.json"

vi.mock("@/i18n", () => ({
  useI18n: () => ({ t: en, locale: "en-US" }),
}))

let dismissTop: () => boolean = () => false

function OuterLayer({ onDismiss }: { onDismiss: () => void }) {
  const registry = useModalRegistry()
  dismissTop = registry.dismissTop
  useEffect(() => registry.register("outer", onDismiss), [registry, onDismiss])
  return null
}

describe("DatePicker", () => {
  it("closes before the layer it opened from on Android back", async () => {
    const outerDismiss = vi.fn()
    render(
      <ModalRegistryProvider>
        <OuterLayer onDismiss={outerDismiss} />
        <DatePicker placeholder="Deadline" />
      </ModalRegistryProvider>,
    )

    fireEvent.click(screen.getByRole("button", { name: /Deadline/ }))
    expect(await screen.findByRole("dialog")).toBeInTheDocument()

    act(() => {
      dismissTop()
    })
    expect(screen.queryByRole("dialog")).toBeNull()
    expect(outerDismiss).not.toHaveBeenCalled()

    act(() => {
      dismissTop()
    })
    expect(outerDismiss).toHaveBeenCalledTimes(1)
  })
})

describe("DatePicker limits", () => {
  afterEach(cleanup)

  it("opens on demand and never offers a day after the latest one", async () => {
    const onChange = vi.fn()
    render(
      <ModalRegistryProvider>
        <DatePicker
          value=""
          onChange={onChange}
          maxDate="2026-03-10"
          fromYear={1990}
          defaultOpen
        />
      </ModalRegistryProvider>,
    )

    // already open, on the month of the latest day rather than today's
    expect(await screen.findByRole("dialog")).toBeInTheDocument()
    expect(
      screen.getByRole("button", { name: /March 11th, 2026/ }),
    ).toBeDisabled()
    fireEvent.click(screen.getByRole("button", { name: /March 9th, 2026/ }))
    expect(onChange).toHaveBeenCalledWith("2026-03-09")
  })

  it("offers years from the first one up to the latest day", async () => {
    render(
      <ModalRegistryProvider>
        <DatePicker value="2020-05-04" maxDate="2026-03-10" fromYear={1990} />
      </ModalRegistryProvider>,
    )

    fireEvent.click(screen.getByRole("button", { name: /May 4th, 2020/ }))
    fireEvent.click(await screen.findByText("May 2020"))

    expect(screen.getByRole("button", { name: "1990" })).toBeInTheDocument()
    expect(screen.getByRole("button", { name: "2026" })).toBeInTheDocument()
    expect(screen.queryByRole("button", { name: "2027" })).toBeNull()
  })

  it("reaches a far month through its year, then its month", async () => {
    const onChange = vi.fn()
    render(
      <ModalRegistryProvider>
        <DatePicker
          value=""
          onChange={onChange}
          maxDate="2026-03-10"
          fromYear={1990}
          defaultOpen
        />
      </ModalRegistryProvider>,
    )

    fireEvent.click(await screen.findByText("March 2026"))
    fireEvent.click(screen.getByRole("button", { name: "2023" }))

    const months = screen.getByTestId("date-picker-months")
    expect(months).toHaveTextContent("Select Month · 2023")
    fireEvent.click(screen.getByRole("button", { name: "March 2023" }))
    expect(screen.getByText("March 2023")).toBeInTheDocument()
    fireEvent.click(screen.getByRole("button", { name: /March 14th, 2023/ }))
    expect(onChange).toHaveBeenCalledWith("2023-03-14")
  })

  it("never offers a month after the latest day", async () => {
    render(
      <ModalRegistryProvider>
        <DatePicker value="" maxDate="2026-03-10" fromYear={1990} defaultOpen />
      </ModalRegistryProvider>,
    )

    fireEvent.click(await screen.findByText("March 2026"))
    fireEvent.click(screen.getByRole("button", { name: "2026" }))

    expect(screen.getByRole("button", { name: "March 2026" })).toBeEnabled()
    expect(screen.getByRole("button", { name: "April 2026" })).toBeDisabled()
    expect(screen.getByRole("button", { name: "December 2026" })).toBeDisabled()

    // the year can still be changed from the month step
    fireEvent.click(screen.getByText("Select Month · 2026"))
    expect(screen.getByRole("button", { name: "1990" })).toBeInTheDocument()
  })

  it("names the months, marks the shown one and moves focus with each step", async () => {
    render(
      <ModalRegistryProvider>
        <DatePicker value="2026-02-20" maxDate="2026-03-10" defaultOpen />
      </ModalRegistryProvider>,
    )

    const caption = await screen.findByRole("button", { name: "February 2026" })
    fireEvent.click(caption)
    expect(document.activeElement).toBe(
      screen.getByRole("button", { name: "2026" }),
    )
    fireEvent.click(screen.getByRole("button", { name: "2026" }))

    const shown = screen.getByRole("button", { name: "February 2026" })
    expect(shown).toHaveAttribute("aria-pressed", "true")
    expect(document.activeElement).toBe(shown)
    expect(
      screen.getByRole("button", { name: "January 2026" }),
    ).toHaveAttribute("aria-pressed", "false")
  })

  it("reopens on the days whatever step it was closed on", async () => {
    render(
      <ModalRegistryProvider>
        <DatePicker value="2026-02-20" maxDate="2026-03-10" />
      </ModalRegistryProvider>,
    )
    const trigger = screen.getByRole("button", { name: /February 20th, 2026/ })
    fireEvent.click(trigger)
    fireEvent.click(
      await screen.findByRole("button", { name: "February 2026" }),
    )
    fireEvent.click(screen.getByRole("button", { name: "2024" }))
    expect(screen.getByTestId("date-picker-months")).toBeInTheDocument()

    fireEvent.keyDown(document.activeElement ?? document.body, {
      key: "Escape",
    })
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull())
    fireEvent.click(trigger)

    await screen.findByRole("dialog")
    expect(screen.queryByTestId("date-picker-months")).toBeNull()
  })

  it("clears the date with a real button", () => {
    const onChange = vi.fn()
    render(
      <ModalRegistryProvider>
        <DatePicker value="2026-02-20" onChange={onChange} />
      </ModalRegistryProvider>,
    )

    fireEvent.click(screen.getByRole("button", { name: "Clear" }))

    expect(onChange).toHaveBeenCalledWith("")
  })

  it("swipes forward to the latest month from a day in the month before", async () => {
    render(
      <ModalRegistryProvider>
        <DatePicker value="2026-02-20" maxDate="2026-03-10" defaultOpen />
      </ModalRegistryProvider>,
    )
    const day = await screen.findByRole("button", {
      name: /February 10th, 2026/,
    })

    fireEvent.touchStart(day, { touches: [{ clientX: 300, clientY: 100 }] })
    fireEvent.touchMove(day, { touches: [{ clientX: 100, clientY: 100 }] })
    await act(async () => {
      fireEvent.touchEnd(day, {
        changedTouches: [{ clientX: 100, clientY: 100 }],
      })
      await new Promise(resolve => setTimeout(resolve, 700))
    })

    expect(
      screen.getByRole("button", { name: "March 2026" }),
    ).toBeInTheDocument()
  })
})
