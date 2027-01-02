import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"

import {
  ai,
  aiFailure,
  exposures,
  holding,
  known,
  proposed,
  resetExposures,
  suggestion,
  WithSuggestions,
} from "./setup"
import { AIFillButton } from "@/components/exposure/AIFillButton"
import en from "@/i18n/locales/en.json"

const copy = en.exposure.ai

const complete = holding({
  key: "FULL",
  name: "Full fund",
  region: known("REGION", { JAPAN: 100 }),
  sector: known("SECTOR", { ENERGY: 100 }),
})
const empty = holding({ key: "EMPTY", name: "Empty fund" })
const half = holding({
  key: "HALF",
  name: "Half fund",
  region: known("REGION", { JAPAN: 100 }),
})

const open = (keys?: string[]) => {
  render(<AIFillButton request={keys && { keys }} />, {
    wrapper: WithSuggestions,
  })
  fireEvent.click(screen.getByTestId("exposure-ai-open"))
}
const dialog = () => within(screen.getByTestId("exposure-ai-dialog"))
const click = (name: string) =>
  fireEvent.click(dialog().getByRole("button", { name }))
const ask = async (count: number) => {
  const name = copy.askFor.replace("{count}", String(count))
  await waitFor(() =>
    expect(dialog().getByRole("button", { name })).toBeEnabled(),
  )
  click(name)
}
const askedKeys = () => ai.suggest.mock.calls.map(([{ key }]) => key)

beforeEach(() => {
  resetExposures()
  exposures.holdings = [complete, empty, half]
  vi.spyOn(console, "error").mockImplementation(() => {})
})
afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
})

describe("AIFillDialog", () => {
  it("asks for the incomplete ones, and for the others if they are chosen", async () => {
    ai.suggest.mockReturnValue(new Promise(() => {}))
    open()
    expect(dialog().queryByText("Full fund")).toBeNull()

    click(`${copy.all} (3)`)
    fireEvent.click(dialog().getByText("Full fund"))
    fireEvent.click(dialog().getByText("Empty fund"))
    await ask(2)

    expect(await dialog().findByText("0 of 2 ready")).toBeInTheDocument()
    expect(askedKeys()).toEqual(["FULL", "HALF"])
  })

  it("starts with the ones it was opened for", async () => {
    ai.suggest.mockReturnValue(new Promise(() => {}))
    open(["EMPTY"])
    await ask(1)

    await waitFor(() => expect(askedKeys()).toEqual(["EMPTY"]))
  })

  it("saves what is marked, which the estimates are not at first", async () => {
    const region = proposed("REGION", { JAPAN: 100 })
    const estimate = proposed("SECTOR", { ENERGY: 100 }, "ESTIMATE")
    const halfSector = proposed("SECTOR", { TECHNOLOGY: 100 }, "ESTIMATE")
    ai.suggest.mockImplementation(async ({ key }) =>
      key === "EMPTY"
        ? suggestion({ key, region, sector: estimate })
        : // what was not asked for is not proposed
          suggestion({ key, region, sector: halfSector }),
    )
    open()
    await ask(2)

    await dialog().findByText(`${copy.published} (1)`)
    expect(dialog().getByText(`${copy.estimated} (2)`)).toBeInTheDocument()
    const boxes = dialog().getAllByRole<HTMLInputElement>("checkbox")
    expect(boxes.map(({ checked }) => checked)).toEqual([true, false, false])
    fireEvent.click(boxes[2])
    click(copy.saveChosen.replace("{count}", "2"))

    await waitFor(() =>
      expect(exposures.saveExposures).toHaveBeenCalledWith([
        {
          key: "EMPTY",
          dimension: "REGION",
          weights: region.weights,
          ai: region.ai,
        },
        {
          key: "HALF",
          dimension: "SECTOR",
          weights: halfSector.weights,
          ai: halfSector.ai,
        },
      ]),
    )
    await waitFor(() =>
      expect(screen.getByTestId("exposure-ai-open")).toHaveTextContent(
        copy.fill,
      ),
    )
  })

  it("marks all the estimates at once", async () => {
    ai.suggest.mockImplementation(async ({ key }) =>
      suggestion({
        key,
        sector: proposed("SECTOR", { ENERGY: 100 }, "ESTIMATE"),
      }),
    )
    open()
    await ask(2)
    await dialog().findByText(`${copy.estimated} (2)`)
    expect(dialog().getByTestId("exposure-ai-save")).toBeDisabled()

    click(copy.markAll)

    expect(dialog().getByTestId("exposure-ai-save")).toHaveTextContent(
      copy.saveChosen.replace("{count}", "2"),
    )
    // what it did not find is told too
    expect(dialog().getByText(`${copy.noResult} (1)`)).toBeInTheDocument()
  })

  it("keeps the proposals when they could not be saved", async () => {
    exposures.saveExposures.mockRejectedValue(new Error("no"))
    ai.suggest.mockImplementation(async ({ key }) =>
      suggestion({ key, sector: proposed("SECTOR", { ENERGY: 100 }) }),
    )
    open(["HALF"])
    await ask(1)
    fireEvent.click(await dialog().findByTestId("exposure-ai-save"))

    expect(await dialog().findByRole("alert")).toHaveTextContent(
      en.exposure.editor.saveError,
    )
    expect(dialog().getByText(`${copy.published} (1)`)).toBeInTheDocument()
  })

  it("retries the ones that failed only", async () => {
    ai.suggest.mockImplementation(async ({ key }) => {
      if (key === "EMPTY" && askedKeys().length < 3) {
        throw aiFailure("INVALID_RESPONSE")
      }
      return suggestion({ key, sector: proposed("SECTOR", { ENERGY: 100 }) })
    })
    open()
    await ask(2)
    await dialog().findByText(copy.errors.INVALID_RESPONSE)

    click(en.common.retry)

    await dialog().findByText(`${copy.published} (2)`)
    expect(askedKeys()).toEqual(["EMPTY", "HALF", "EMPTY"])
  })

  it("goes back to choose another model when none was answered", async () => {
    ai.suggest.mockRejectedValue(aiFailure("MODEL_NOT_FOUND"))
    open(["HALF"])
    await ask(1)
    await dialog().findByText(copy.errors.MODEL_NOT_FOUND)
    expect(dialog().getByText(copy.allFailed)).toBeInTheDocument()

    click(en.common.back)

    await ask(1)
    await waitFor(() => expect(askedKeys()).toEqual(["HALF", "HALF"]))
  })

  it("tells when the model that answered could not search the web", async () => {
    ai.suggest.mockImplementation(async ({ key }) =>
      suggestion({
        key,
        web_searched: false,
        sector: proposed("SECTOR", { ENERGY: 100 }, "ESTIMATE"),
      }),
    )
    open(["HALF"])
    await ask(1)

    expect(await dialog().findByText(copy.withoutWeb)).toBeInTheDocument()
  })
})
