import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"

const api = vi.hoisted(() => ({
  getSavedCalculations: vi.fn(),
  createSavedCalculation: vi.fn(),
  updateSavedCalculation: vi.fn(),
  deleteSavedCalculation: vi.fn(),
}))
const app = vi.hoisted(() => ({
  currency: "EUR",
  showToast: vi.fn(),
}))
vi.mock("@/services/api", () => api)
vi.mock("@/context/AppContext", () => ({
  useAppContext: () => ({
    settings: { general: { defaultCurrency: app.currency } },
    showToast: app.showToast,
  }),
}))

import { useEffect, useState } from "react"

import { SavedCalculationsBar } from "@/components/calculations/SavedCalculationsBar"
import {
  CalculationsProvider,
  useCalculations,
  useSessionState,
} from "@/context/CalculationsContext"
import { ModalRegistryProvider } from "@/context/ModalRegistryContext"
import { useSavedCalculation } from "@/hooks/useSavedCalculation"
import { I18nProvider } from "@/i18n"
import {
  SavedCalculationType,
  type SavedCalculation,
  type SavedCalculationRequest,
} from "@/types/savedCalculation"

const { RENTAL, SAVINGS } = SavedCalculationType

const saved = (
  name: string,
  { day = 1, currency = "EUR", type = RENTAL } = {},
): SavedCalculation => ({
  id: name.toLowerCase(),
  type,
  name,
  data: { price: `${name} price`, currency },
  created_at: "2026-12-01T10:00:00Z",
  updated_at: `2026-12-0${day}T10:00:00Z`,
})

const onAdd = vi.fn()

interface Typed {
  price: string
  tax?: string
}

/** A calculator with a single field. */
function Calculator() {
  const { refresh } = useCalculations()
  const [data, setData] = useSessionState<Typed>("data", { price: "" })
  const controls = useSavedCalculation<Typed>({
    type: RENTAL,
    data,
    settled: { ...data, tax: "ES" },
    blank: () => ({ price: "" }),
    restore: ({ price }) => ({ price }),
    fingerprintOf: ({ price }) => price,
    onLoad: setData,
  })
  useEffect(() => {
    void refresh()
  }, [refresh])
  return (
    <>
      <SavedCalculationsBar
        controls={controls}
        canSave={data.price !== ""}
        suggestedName="Suggested"
        describe={({ data }) => (data as { price: string }).price}
        onAdd={onAdd}
        canAdd
      />
      <input
        aria-label="price"
        value={data.price}
        onChange={event => setData({ price: event.target.value })}
      />
      <output>{controls.currency}</output>
    </>
  )
}

/** The calculator, and another section to go to. */
function Sections() {
  const [isShown, setIsShown] = useState(true)
  return (
    <>
      <button onClick={() => setIsShown(!isShown)}>Other section</button>
      {isShown && <Calculator />}
    </>
  )
}

const button = (name: string) => screen.getByRole("button", { name })
const press = (name: string) => fireEvent.click(button(name))
const typePrice = (value: string) =>
  fireEvent.change(screen.getByLabelText("price"), { target: { value } })
const price = () => screen.getByLabelText("price")
/** The one in the list, whose name is followed by its description. */
const row = (name: string) =>
  screen.getByRole("button", { name: new RegExp(`^${name}${name} price`) })

const show = async () => {
  render(
    <I18nProvider>
      <ModalRegistryProvider>
        <CalculationsProvider>
          <Sections />
        </CalculationsProvider>
      </ModalRegistryProvider>
    </I18nProvider>,
  )
  await waitFor(() => expect(api.getSavedCalculations).toHaveBeenCalled())
}
const showSaved = async () => {
  await show()
  fireEvent.click(await screen.findByText("Saved calculations"))
}
const open = async (name: string) => {
  await showSaved()
  fireEvent.click(row(name))
  expect(price()).toHaveValue(`${name} price`)
}

beforeEach(() => {
  vi.resetAllMocks()
  vi.spyOn(console, "error").mockImplementation(() => {})
  app.currency = "EUR"
  api.getSavedCalculations.mockResolvedValue([
    saved("Flat", { day: 1 }),
    saved("House", { day: 2, currency: "USD" }),
    saved("Retirement", { type: SAVINGS }),
  ])
  const store = (request: SavedCalculationRequest, id = "new") => ({
    ...request,
    id,
    created_at: "2026-12-01T10:00:00Z",
    updated_at: "2026-12-09T10:00:00Z",
  })
  api.createSavedCalculation.mockImplementation(
    async (request: SavedCalculationRequest) => store(request),
  )
  api.updateSavedCalculation.mockImplementation(
    async (id: string, request: SavedCalculationRequest) => store(request, id),
  )
  api.deleteSavedCalculation.mockResolvedValue(undefined)
})
afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
})

describe("saving", () => {
  it("only explains what it is for while there is nothing saved", async () => {
    api.getSavedCalculations.mockResolvedValue([])
    await show()

    expect(
      screen.getByText("Save it to come back to it another day."),
    ).toBeInTheDocument()
    expect(screen.queryByText("Saved calculations")).toBeNull()
    expect(button("Save")).toBeDisabled()
  })

  it("asks for a name the first time and then goes over the same one", async () => {
    await show()
    typePrice("100")

    press("Save")
    const name = screen.getByLabelText("Save calculation")
    expect(name).toHaveValue("Suggested")
    fireEvent.change(name, { target: { value: "  Studio " } })
    fireEvent.keyDown(name, { key: "Enter" })

    expect(await screen.findByText("Studio")).toBeInTheDocument()
    expect(screen.queryByLabelText("Save calculation")).toBeNull()
    expect(api.createSavedCalculation).toHaveBeenCalledWith({
      type: RENTAL,
      name: "Studio",
      data: { price: "100", tax: "ES", currency: "EUR" },
    })
    expect(button("Save")).toBeDisabled()
    expect(screen.queryByText("Unsaved changes")).toBeNull()

    typePrice("200")
    expect(screen.getByText("Unsaved changes")).toBeInTheDocument()
    press("Save")

    await waitFor(() => expect(button("Save")).toBeDisabled())
    expect(api.updateSavedCalculation).toHaveBeenCalledWith("new", {
      type: RENTAL,
      name: "Studio",
      data: { price: "200", tax: "ES", currency: "EUR" },
    })
    expect(api.createSavedCalculation).toHaveBeenCalledTimes(1)
  })

  it("does not accept an empty name", async () => {
    await show()
    typePrice("100")
    press("Save")
    const name = screen.getByLabelText("Save calculation")

    fireEvent.change(name, { target: { value: "  " } })
    fireEvent.keyDown(name, { key: "Enter" })

    expect(api.createSavedCalculation).not.toHaveBeenCalled()
  })

  it("leaves the one that was open alone when saving as a new one", async () => {
    await open("Flat")
    expect(screen.queryByRole("button", { name: "Save as new" })).toBeNull()
    typePrice("100")

    press("Save as new")
    const name = screen.getByLabelText("Save calculation")
    expect(name).toHaveValue("Flat")
    fireEvent.change(name, { target: { value: "Cheaper flat" } })
    fireEvent.keyDown(name, { key: "Enter" })

    fireEvent.click(await screen.findByText("Cheaper flat"))
    expect(row("Flat")).toBeInTheDocument()
    expect(api.updateSavedCalculation).not.toHaveBeenCalled()
  })

  it("tells when it fails and lets the user try again", async () => {
    api.createSavedCalculation.mockRejectedValueOnce(new Error("offline"))
    await show()
    typePrice("100")
    press("Save")

    fireEvent.keyDown(screen.getByLabelText("Save calculation"), {
      key: "Enter",
    })

    await waitFor(() =>
      expect(app.showToast).toHaveBeenCalledWith(
        "The calculation could not be saved.",
        "error",
      ),
    )
    expect(screen.getByLabelText("Save calculation")).toHaveValue("Suggested")
    expect(price()).toHaveValue("100")
  })
})

describe("going to another section and coming back", () => {
  const leave = () => {
    press("Other section")
    expect(screen.queryByLabelText("price")).toBeNull()
  }

  it("keeps the changes over a saved one, still without saving them", async () => {
    await open("House")
    typePrice("100")

    leave()
    press("Other section")

    expect(price()).toHaveValue("100")
    expect(screen.getByText("House")).toBeInTheDocument()
    expect(screen.getByText("Unsaved changes")).toBeInTheDocument()
    expect(screen.getByRole("status")).toHaveTextContent("USD")
    expect(api.updateSavedCalculation).not.toHaveBeenCalled()

    // and they are saved in it, not as another one
    press("Save")
    await waitFor(() => expect(button("Save")).toBeDisabled())
    expect(api.updateSavedCalculation).toHaveBeenCalledWith(
      "house",
      expect.objectContaining({ name: "House" }),
    )
    expect(api.createSavedCalculation).not.toHaveBeenCalled()
  })

  it("can still go back to how it was saved", async () => {
    await open("Flat")
    typePrice("100")
    leave()
    press("Other section")

    fireEvent.click(screen.getByText("Flat"))
    fireEvent.click(row("Flat"))
    fireEvent.click(screen.getAllByRole("button", { name: "Discard" }).at(-1)!)

    expect(price()).toHaveValue("Flat price")
    expect(screen.queryByText("Unsaved changes")).toBeNull()
  })

  it("knows that it was saved although the answer came later", async () => {
    let answer = () => {}
    const store = api.updateSavedCalculation.getMockImplementation()!
    api.updateSavedCalculation.mockImplementation(async (id, request) => {
      await new Promise<void>(resolve => (answer = resolve))
      return store(id, request)
    })
    await open("Flat")
    typePrice("100")
    press("Save")

    leave()
    await act(async () => answer())
    press("Other section")

    expect(price()).toHaveValue("100")
    expect(screen.getByText("Flat")).toBeInTheDocument()
    expect(screen.queryByText("Unsaved changes")).toBeNull()
    expect(button("Save")).toBeDisabled()
  })
})

describe("the saved ones", () => {
  it("is not mixed up with the one opened while another is saved", async () => {
    let answer = () => {}
    const store = api.updateSavedCalculation.getMockImplementation()!
    api.updateSavedCalculation.mockImplementation(async (id, request) => {
      await new Promise<void>(resolve => (answer = resolve))
      return store(id, request)
    })
    await open("Flat")
    typePrice("100")
    press("Save")

    fireEvent.click(screen.getByText("Flat"))
    fireEvent.click(row("House"))
    fireEvent.click(screen.getAllByRole("button", { name: "Discard" }).at(-1)!)
    await act(async () => answer())

    expect(price()).toHaveValue("House price")
    expect(screen.getByText("House")).toBeInTheDocument()
    expect(button("Save")).toBeDisabled()
  })

  it("lists the ones of its calculator, the last one first", async () => {
    await showSaved()

    expect(
      screen
        .getAllByRole("button", { name: /^Actions for/ })
        .map(action => action.getAttribute("aria-label")),
    ).toEqual(["Actions for House", "Actions for Flat"])
  })

  it("opens one in the currency it was saved with", async () => {
    await open("House")

    expect(screen.getByRole("status")).toHaveTextContent("USD")
    expect(button("Save")).toBeDisabled()

    typePrice("1")
    press("Save")
    await waitFor(() =>
      expect(api.updateSavedCalculation).toHaveBeenCalledWith(
        "house",
        expect.objectContaining({
          data: { price: "1", tax: "ES", currency: "USD" },
        }),
      ),
    )
  })

  it("asks before losing what is not saved", async () => {
    await show()
    typePrice("100")
    fireEvent.click(await screen.findByText("Saved calculations"))
    fireEvent.click(row("Flat"))

    expect(screen.getByText("Discard the changes?")).toBeInTheDocument()
    press("Cancel")
    expect(price()).toHaveValue("100")

    fireEvent.click(screen.getByText("Saved calculations"))
    fireEvent.click(row("Flat"))
    fireEvent.click(screen.getAllByRole("button", { name: "Discard" }).at(-1)!)
    expect(price()).toHaveValue("Flat price")
  })

  it("starts a new one in the currency of the settings", async () => {
    await open("House")
    fireEvent.click(screen.getByText("House"))
    press("New calculation")

    expect(price()).toHaveValue("")
    expect(screen.getByRole("status")).toHaveTextContent("EUR")
    expect(screen.getByText("Saved calculations")).toBeInTheDocument()
  })

  it("renames one without touching what is on the screen", async () => {
    await showSaved()
    press("Actions for Flat")
    press("Rename")
    const name = screen.getByLabelText("Rename")
    expect(name).toHaveValue("Flat")
    fireEvent.change(name, { target: { value: "Loft" } })
    fireEvent.keyDown(name, { key: "Enter" })

    await waitFor(() => expect(screen.queryByLabelText("Rename")).toBeNull())
    expect(api.updateSavedCalculation).toHaveBeenCalledWith("flat", {
      type: RENTAL,
      name: "Loft",
      data: { price: "Flat price", currency: "EUR" },
    })
    expect(price()).toHaveValue("")
  })

  it("keeps on the screen the one that is deleted, as not saved", async () => {
    await open("Flat")
    fireEvent.click(screen.getByText("Flat"))
    press("Actions for Flat")
    press("Delete")
    expect(screen.getByText("Delete “Flat”?")).toBeInTheDocument()
    press("Delete")

    expect(await screen.findByText("Saved calculations")).toBeInTheDocument()
    expect(api.deleteSavedCalculation).toHaveBeenCalledWith("flat")
    expect(price()).toHaveValue("Flat price")
    expect(button("Save")).toBeEnabled()
  })

  it("brings one to the comparison without opening it", async () => {
    await showSaved()
    press("Actions for House")
    press("Add to the comparison")

    expect(onAdd).toHaveBeenCalledWith(
      saved("House", { day: 2, currency: "USD" }),
    )
    expect(price()).toHaveValue("")
  })

  it("can be asked for again when they do not arrive", async () => {
    api.getSavedCalculations.mockRejectedValueOnce(new Error("offline"))
    await showSaved()
    expect(
      screen.getByText("The saved calculations could not be loaded."),
    ).toBeInTheDocument()

    press("Retry")

    await waitFor(() => expect(row("Flat")).toBeInTheDocument())
  })
})
