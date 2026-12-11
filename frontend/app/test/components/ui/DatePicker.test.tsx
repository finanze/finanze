import { useEffect } from "react"
import { describe, expect, it, vi } from "vitest"
import { act, fireEvent, render, screen } from "@testing-library/react"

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
