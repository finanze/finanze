import { cleanup, fireEvent, render, screen } from "@testing-library/react"
import { afterEach, beforeEach, describe, expect, it } from "vitest"

import {
  exposures,
  holding,
  known,
  resetExposures,
  WithSuggestions,
} from "./setup"
import { InstrumentExposureSettings } from "@/components/exposure/InstrumentExposureSettings"
import en from "@/i18n/locales/en.json"

const copy = en.exposure.settings

const open = () =>
  render(<InstrumentExposureSettings expanded onToggle={() => {}} />, {
    wrapper: WithSuggestions,
  })

const names = () =>
  screen
    .getAllByRole("listitem")
    .map(item => item.querySelector(".font-medium")?.textContent)

beforeEach(() => {
  resetExposures()
  exposures.holdings = [
    holding({
      region: known("REGION", { UNITED_STATES: 72.6, JAPAN: 27.4 }),
      sector: known("SECTOR", { TECHNOLOGY: 100 }),
    }),
    holding({
      key: "ES01",
      code: "ES01",
      ticker: "TEF",
      kind: "STOCK",
      name: "Telefónica",
      sector: known("SECTOR", { COMMUNICATION_SERVICES: 100 }),
    }),
  ]
})
afterEach(cleanup)

describe("InstrumentExposureSettings", () => {
  it("sums up what is known of each one", () => {
    open()

    expect(screen.getByText("United States 73% +1")).toBeInTheDocument()
    expect(screen.getByText("Technology")).toBeInTheDocument()
    expect(screen.getByText(copy.missing.REGION)).toBeInTheDocument()
  })

  it.each(["telefonica", "tef", "es01"])("finds one by %s", text => {
    open()

    fireEvent.change(screen.getByRole("searchbox"), {
      target: { value: text },
    })

    expect(names()).toEqual(["Telefónica"])
  })

  it("says when nothing matches", () => {
    open()
    fireEvent.change(screen.getByRole("searchbox"), {
      target: { value: "nothing" },
    })
    expect(screen.getByText(copy.noMatches)).toBeInTheDocument()
  })

  it("lists the ones without data, and opens them at what is missing", () => {
    open()

    fireEvent.click(
      screen.getByRole("button", { name: `${copy.onlyMissing} (1)` }),
    )
    expect(names()).toEqual(["Telefónica"])
    fireEvent.click(screen.getByRole("button", { name: /Telefónica/ }))

    expect(screen.getByTestId("exposure-editor")).toHaveTextContent(
      "Telefónica",
    )
  })

  it("does not offer the filter when all of them have data", () => {
    exposures.holdings = exposures.holdings!.slice(0, 1)
    open()
    expect(
      screen.queryByRole("button", { name: new RegExp(copy.onlyMissing) }),
    ).toBeNull()
  })

  it("can be tried again when they could not be loaded", () => {
    exposures.holdings = null
    exposures.failed = true
    open()

    expect(screen.getByRole("alert")).toHaveTextContent(en.exposure.loadError)
    fireEvent.click(screen.getByRole("button", { name: en.common.retry }))

    expect(exposures.refresh).toHaveBeenCalledOnce()
  })

  it("updates all of them when asked", () => {
    open()
    fireEvent.click(
      screen.getByRole("button", { name: en.exposure.update.all }),
    )
    expect(exposures.updateAll).toHaveBeenCalledOnce()
  })

  it("cannot be asked twice", () => {
    exposures.isUpdatingAll = true
    exposures.canUpdate = false
    open()
    expect(
      screen.getByRole("button", { name: en.exposure.update.updating }),
    ).toBeDisabled()
  })

  it("says when there are none", () => {
    exposures.holdings = []
    open()
    expect(screen.getByText(copy.empty)).toBeInTheDocument()
  })
})
