import {
  act,
  cleanup,
  fireEvent,
  render,
  renderHook,
  screen,
  waitFor,
} from "@testing-library/react"
import { useState } from "react"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"

const api = vi.hoisted(() => ({
  getSavedCalculations: vi.fn(),
  createSavedCalculation: vi.fn(),
  updateSavedCalculation: vi.fn(),
  deleteSavedCalculation: vi.fn(),
}))
vi.mock("@/services/api", () => api)

import {
  CalculationsProvider,
  useCalculations,
  useSessionState,
} from "@/context/CalculationsContext"
import {
  SavedCalculationType,
  type SavedCalculation,
} from "@/types/savedCalculation"

const saved = (id: string, name = id): SavedCalculation => ({
  id,
  type: SavedCalculationType.RENTAL,
  name,
  data: {},
  created_at: "2026-12-29T10:00:00Z",
  updated_at: "2026-12-29T10:00:00Z",
})

const use = () =>
  renderHook(() => useCalculations(), { wrapper: CalculationsProvider }).result

beforeEach(() => {
  vi.resetAllMocks()
  vi.spyOn(console, "error").mockImplementation(() => {})
  api.getSavedCalculations.mockResolvedValue([saved("flat")])
})
afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
})

describe("CalculationsProvider", () => {
  it("asks for the saved ones only when they are needed", async () => {
    const calculations = use()
    expect(api.getSavedCalculations).not.toHaveBeenCalled()

    await act(() => calculations.current.refresh())

    expect(calculations.current.status).toBe("ready")
    expect(calculations.current.saved).toEqual([saved("flat")])
  })

  it("can be tried again after failing", async () => {
    api.getSavedCalculations.mockRejectedValueOnce(new Error("offline"))
    const calculations = use()

    await act(() => calculations.current.refresh())
    expect(calculations.current.status).toBe("failed")

    await act(() => calculations.current.refresh())
    expect(calculations.current.status).toBe("ready")
  })

  it("keeps the ones it had when asking again fails", async () => {
    const calculations = use()
    await act(() => calculations.current.refresh())
    api.getSavedCalculations.mockRejectedValueOnce(new Error("offline"))

    await act(() => calculations.current.refresh())

    expect(calculations.current.status).toBe("ready")
    expect(calculations.current.saved).toHaveLength(1)
  })

  it("creates, replaces and deletes them", async () => {
    const request = {
      type: SavedCalculationType.RENTAL,
      name: "House",
      data: {},
    }
    api.createSavedCalculation.mockResolvedValue(saved("house", "House"))
    api.updateSavedCalculation.mockResolvedValue(saved("house", "Cottage"))
    api.deleteSavedCalculation.mockResolvedValue(undefined)
    const calculations = use()
    const names = () => calculations.current.saved.map(({ name }) => name)
    await act(() => calculations.current.refresh())

    await act(() => calculations.current.save(request))
    expect(names()).toEqual(["flat", "House"])

    await act(() => calculations.current.save(request, "house"))
    expect(api.updateSavedCalculation).toHaveBeenCalledWith("house", request)
    expect(names()).toEqual(["flat", "Cottage"])

    await act(() => calculations.current.remove("flat"))
    expect(names()).toEqual(["Cottage"])
  })

  it("keeps the list as it was when deleting fails", async () => {
    api.deleteSavedCalculation.mockRejectedValue(new Error("offline"))
    const calculations = use()
    await act(() => calculations.current.refresh())

    await act(async () => {
      await expect(calculations.current.remove("flat")).rejects.toThrow()
    })

    expect(calculations.current.saved).toHaveLength(1)
  })

  it("does not lose what is saved while the list is on its way", async () => {
    let answer: (list: SavedCalculation[]) => void = () => {}
    api.getSavedCalculations.mockReturnValue(
      new Promise(resolve => (answer = resolve)),
    )
    api.createSavedCalculation.mockResolvedValue(saved("house"))
    const calculations = use()

    await act(async () => {
      const refreshing = calculations.current.refresh()
      await calculations.current.save(saved("house"))
      answer([])
      await refreshing
    })

    expect(calculations.current.saved.map(({ id }) => id)).toEqual(["house"])
  })
})

describe("useSessionState", () => {
  function Field({ sessionKey }: { sessionKey: string | null }) {
    const [text, setText] = useSessionState(sessionKey, "empty")
    return (
      <input
        aria-label="field"
        value={text}
        onChange={event => setText(event.target.value)}
      />
    )
  }
  function Page({ sessionKey }: { sessionKey: string | null }) {
    const [isShown, setIsShown] = useState(true)
    return (
      <>
        <button onClick={() => setIsShown(!isShown)}>toggle</button>
        {isShown && <Field sessionKey={sessionKey} />}
      </>
    )
  }
  const leaveAndComeBack = () => {
    fireEvent.click(screen.getByText("toggle"))
    expect(screen.queryByLabelText("field")).toBeNull()
    fireEvent.click(screen.getByText("toggle"))
  }

  it("is still there after leaving and coming back", () => {
    render(<Page sessionKey="text" />, { wrapper: CalculationsProvider })
    fireEvent.change(screen.getByLabelText("field"), {
      target: { value: "typed" },
    })

    leaveAndComeBack()

    expect(screen.getByLabelText("field")).toHaveValue("typed")
  })

  it.each([
    ["without a key", null, CalculationsProvider],
    ["without anyone keeping it", "text", undefined],
  ])("starts over %s", (_, sessionKey, wrapper) => {
    render(<Page sessionKey={sessionKey} />, { wrapper })
    fireEvent.change(screen.getByLabelText("field"), {
      target: { value: "typed" },
    })

    leaveAndComeBack()

    expect(screen.getByLabelText("field")).toHaveValue("empty")
  })

  it("starts like any other when the key is another one", () => {
    const page = (sessionKey: string) => (
      <CalculationsProvider>
        <Page sessionKey={sessionKey} />
      </CalculationsProvider>
    )
    const { rerender } = render(page("text"))
    fireEvent.change(screen.getByLabelText("field"), {
      target: { value: "typed" },
    })

    rerender(page("other"))
    expect(screen.getByLabelText("field")).toHaveValue("empty")
    rerender(page("text"))
    expect(screen.getByLabelText("field")).toHaveValue("typed")
  })

  it("goes away with the session and is written nowhere", async () => {
    const store = vi.spyOn(Storage.prototype, "setItem")
    const { unmount } = render(<Page sessionKey="text" />, {
      wrapper: CalculationsProvider,
    })
    fireEvent.change(screen.getByLabelText("field"), {
      target: { value: "typed" },
    })
    unmount()

    render(<Page sessionKey="text" />, { wrapper: CalculationsProvider })

    await waitFor(() =>
      expect(screen.getByLabelText("field")).toHaveValue("empty"),
    )
    expect(store).not.toHaveBeenCalled()
  })
})
