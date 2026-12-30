import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"

import { exposures, holding, known, resetExposures } from "./setup"
import { ExposureEditor } from "@/components/exposure/ExposureEditor"
import en from "@/i18n/locales/en.json"
import type { ExposureHolding } from "@/types/instrumentExposure"

const copy = en.exposure.editor
const onClose = vi.fn()

const open = (held: ExposureHolding) =>
  render(<ExposureEditor holding={held} onClose={onClose} />)

const saveButton = () => screen.getByTestId("exposure-save")
const save = () => fireEvent.click(saveButton())
const weight = (name: string) => screen.getByRole("textbox", { name })
const pick = (label: string, value: string) =>
  fireEvent.change(screen.getByLabelText(label), { target: { value } })

beforeEach(() => {
  resetExposures()
  onClose.mockReset()
})
afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
})

describe("ExposureEditor of a company", () => {
  const company = holding({ kind: "STOCK", name: "Apple", key: "US03" })

  it("puts it in one region and one sector", async () => {
    open(company)
    expect(saveButton()).toBeDisabled()

    pick(en.exposure.region, "UNITED_STATES")
    pick(en.exposure.sector, "TECHNOLOGY")
    save()

    await waitFor(() => expect(onClose).toHaveBeenCalled())
    expect(exposures.saveExposures).toHaveBeenCalledWith([
      { key: "US03", dimension: "REGION", weights: { UNITED_STATES: 100 } },
      { key: "US03", dimension: "SECTOR", weights: { TECHNOLOGY: 100 } },
    ])
  })

  it("tells the countries of the region it is put in", () => {
    open(company)
    pick(en.exposure.region, "EMERGING_ASIA")

    const countries = screen.getByTestId("region-countries")
    expect(countries).toHaveTextContent(/^China, India, Indonesia/)
    expect(countries).not.toHaveTextContent("Vietnam")
    fireEvent.click(screen.getByRole("button", { name: "Show +12" }))
    expect(countries).toHaveTextContent(/Vietnam$/)

    pick(en.exposure.region, "JAPAN")
    expect(screen.queryByTestId("region-countries")).toBeNull()
  })

  it("goes back to what was found", async () => {
    open({
      ...company,
      region: known("REGION", { JAPAN: 100 }, "MANUAL"),
    })
    expect(screen.getByText(en.exposure.sources.manual)).toBeInTheDocument()

    pick(en.exposure.region, "")
    save()

    await waitFor(() =>
      expect(exposures.saveExposures).toHaveBeenCalledWith([
        { key: "US03", dimension: "REGION", weights: null },
      ]),
    )
  })
})

describe("ExposureEditor of a fund", () => {
  const fund = holding({
    region: known("REGION", { UNITED_STATES: 70.004, JAPAN: 29.996 }),
  })

  it("says where the data comes from", () => {
    open(fund)

    expect(screen.getByText(/From Finect/)).toBeInTheDocument()
    expect(weight("United States")).toHaveValue("70")
  })

  it("saves the percentages of what was changed only", async () => {
    open(fund)

    fireEvent.change(weight("Japan"), { target: { value: "20" } })
    expect(screen.getByText(/no data for 10/)).toBeInTheDocument()
    pick(copy.add.REGION, "EUROZONE")
    expect(weight("Eurozone")).toHaveValue("10")
    save()

    await waitFor(() =>
      expect(exposures.saveExposures).toHaveBeenCalledWith([
        {
          key: fund.key,
          dimension: "REGION",
          weights: { UNITED_STATES: 70, JAPAN: 20, EUROZONE: 10 },
        },
      ]),
    )
  })

  it("cannot be more than the whole", () => {
    open(fund)

    fireEvent.change(weight("Japan"), { target: { value: "31" } })

    expect(screen.getByRole("alert")).toHaveTextContent("101")
    expect(saveButton()).toBeDisabled()
  })

  it("goes back to the automatic data without its percentages", async () => {
    open(holding({ sector: known("SECTOR", { ENERGY: 100 }, "MANUAL") }))
    fireEvent.click(screen.getByRole("tab", { name: en.exposure.sector }))

    fireEvent.click(screen.getByRole("button", { name: copy.backToAutomatic }))
    expect(screen.getByText(copy.automaticHint)).toBeInTheDocument()
    save()

    await waitFor(() =>
      expect(exposures.saveExposures).toHaveBeenCalledWith([
        { key: fund.key, dimension: "SECTOR", weights: null },
      ]),
    )
  })

  it("saves nothing when it ends as it was, without data", async () => {
    open(holding())

    pick(copy.add.REGION, "JAPAN")
    fireEvent.click(
      screen.getByRole("button", {
        name: copy.remove.replace("{name}", "Japan"),
      }),
    )
    save()

    await waitFor(() => expect(onClose).toHaveBeenCalled())
    expect(exposures.saveExposures).not.toHaveBeenCalled()
  })

  it("stays open when it could not be saved", async () => {
    vi.spyOn(console, "error").mockImplementation(() => {})
    exposures.saveExposures.mockRejectedValue(new Error("offline"))
    open(fund)

    fireEvent.change(weight("Japan"), { target: { value: "20" } })
    save()

    expect(await screen.findByText(copy.saveError)).toBeInTheDocument()
    expect(onClose).not.toHaveBeenCalled()
    expect(weight("Japan")).toHaveValue("20")
    expect(saveButton()).toBeEnabled()
  })
})

describe("updating the data of an investment", () => {
  const update = en.exposure.update
  const fund = holding({ region: known("REGION", { JAPAN: 100 }) })
  const updateButton = () => screen.getByRole("button", { name: update.one })

  it.each([
    [fund, {}, update.nothingNew],
    [fund, { updated: 1 }, update.updated],
    [fund, { unanswered: 1 }, update.unanswered],
    [
      fund,
      { updated: 1, unanswered: 1 },
      `${update.updated}. ${update.unanswered}`,
    ],
    [
      holding({ sector: known("SECTOR", { ENERGY: 100 }, "MANUAL") }),
      { updated: 1 },
      `${update.updated}. ${update.kept}`,
    ],
  ])("tells what it found", async (held, found, text) => {
    exposures.updateOne.mockResolvedValue({
      registered: 0,
      updated: 0,
      unanswered: 0,
      ...found,
    })
    open(held)

    fireEvent.click(updateButton())

    await waitFor(() =>
      expect(screen.getByRole("status")).toHaveTextContent(text),
    )
    expect(exposures.updateOne).toHaveBeenCalledExactlyOnceWith(held.key)
    expect(updateButton()).toBeEnabled()
  })

  it("shows the new data, but not over what is being changed", () => {
    const { rerender } = open(fund)
    fireEvent.click(screen.getByRole("tab", { name: en.exposure.sector }))
    pick(copy.add.SECTOR, "ENERGY")

    rerender(
      <ExposureEditor
        holding={{
          ...fund,
          region: known("REGION", { CANADA: 100 }),
          sector: known("SECTOR", { UTILITIES: 100 }),
        }}
        onClose={onClose}
      />,
    )

    expect(weight("Energy")).toHaveValue("100")
    expect(screen.queryByRole("textbox", { name: "Utilities" })).toBeNull()
    fireEvent.click(screen.getByRole("tab", { name: en.exposure.region }))
    expect(weight("Canada")).toHaveValue("100")
    expect(screen.queryByRole("textbox", { name: "Japan" })).toBeNull()
  })

  it("can be tried again when it failed", async () => {
    exposures.updateOne.mockRejectedValue(new Error("offline"))
    open(fund)

    fireEvent.click(updateButton())

    expect(await screen.findByText(update.error)).toBeInTheDocument()
    expect(updateButton()).toBeEnabled()
  })

  it("waits while others are being updated", () => {
    exposures.canUpdate = false
    open(fund)
    expect(updateButton()).toBeDisabled()
  })

  it("is not offered without an ISIN, and says why", () => {
    open(holding({ code: null }))
    expect(screen.queryByRole("button", { name: update.one })).toBeNull()
    expect(screen.getByRole("status")).toHaveTextContent(update.noCode)
  })
})
