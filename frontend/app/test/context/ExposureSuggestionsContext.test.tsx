import { act, cleanup, renderHook, waitFor } from "@testing-library/react"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"

import {
  ai,
  aiFailure,
  holding,
  resetExposures,
  suggestion,
  WITH_WEB,
  WithSuggestions,
} from "../components/exposure/setup"
import {
  useExposureSuggestions,
  type SuggestionOptions,
} from "@/context/ExposureSuggestionsContext"

const OPTIONS: SuggestionOptions = {
  model: null,
  webSearch: true,
  entitySheet: true,
}
const KEYS = ["A", "B", "C", "D", "E"]
const asked = (keys: string[]) =>
  keys.map(key => ({ holding: holding({ key }), dimensions: [] }))
const settle = () => act(async () => {})

let answers: Record<string, { ok: () => void; fail: (why: string) => void }>

const use = () =>
  renderHook(() => useExposureSuggestions(), { wrapper: WithSuggestions })
const askFor = async (
  result: ReturnType<typeof use>["result"],
  keys: string[],
  options = OPTIONS,
) => {
  act(() => result.current.ask(asked(keys), options))
  await settle()
}
const statuses = (result: ReturnType<typeof use>["result"]) =>
  result.current.items.map(({ status }) => status)

beforeEach(() => {
  resetExposures()
  answers = {}
  ai.suggest.mockImplementation(
    ({ key }) =>
      new Promise((resolve, reject) => {
        answers[key] = {
          ok: () => resolve(suggestion({ key })),
          fail: why => reject(aiFailure(why)),
        }
      }),
  )
  vi.spyOn(console, "error").mockImplementation(() => {})
})
afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
})

describe("ExposureSuggestionsContext", () => {
  it("asks for three at once and tells when all are answered", async () => {
    const { result } = use()
    await askFor(result, KEYS)
    expect(Object.keys(answers)).toEqual(["A", "B", "C"])

    answers.B.ok()
    await settle()
    expect(Object.keys(answers)).toEqual(["A", "B", "C", "D"])
    expect(result.current.isRunning).toBe(true)

    // a failure of one does not stop the others
    answers.A.fail("INVALID_RESPONSE")
    await settle()
    for (const key of ["C", "D", "E"]) answers[key].ok()
    await waitFor(() => expect(result.current.isRunning).toBe(false))

    expect(statuses(result)).toEqual(["failed", "done", "done", "done", "done"])
    expect(ai.showToast).toHaveBeenCalledTimes(1)
  })

  it.each([
    ["chosen", { ...OPTIONS, model: { provider: "LOCAL_MODELS", model: "x" } }],
    ["first of the settings", OPTIONS],
  ])(
    "asks one by one a model of the computer, the %s",
    async (_, options: SuggestionOptions) => {
      if (!options.model) {
        ai.entries = [{ provider: "OPENAI_COMPATIBLE", model: "x" }, WITH_WEB]
      }
      const { result } = use()
      await askFor(result, KEYS, options)

      expect(Object.keys(answers)).toEqual(["A"])
      answers.A.ok()
      await settle()
      expect(Object.keys(answers)).toEqual(["A", "B"])
    },
  )

  it("does not go on when the next ones would fail for the same", async () => {
    const { result } = use()
    await askFor(result, KEYS)

    answers.A.fail("INSUFFICIENT_FUNDS")
    await settle()
    expect(statuses(result)).toEqual([
      "failed",
      "asking",
      "asking",
      "failed",
      "failed",
    ])
    expect(result.current.items[4].error?.reason).toBe("INSUFFICIENT_FUNDS")
    expect(Object.keys(answers)).toEqual(["A", "B", "C"])
  })

  it("keeps what was answered when it is stopped", async () => {
    const { result } = use()
    await askFor(result, KEYS)
    answers.A.ok()
    await settle()

    act(() => result.current.stop())
    // an answer that comes later is dropped
    answers.B.ok()
    await settle()

    expect(statuses(result)).toEqual(["done"])
    expect(Object.keys(answers)).not.toContain("E")
  })

  it("forgets the previous answer of what is asked for again", async () => {
    const { result } = use()
    await askFor(result, ["A"])
    answers.A.ok()
    await settle()

    await askFor(result, ["A"])

    expect(statuses(result)).toEqual(["asking"])
  })

  it("tells nothing while the answers are being looked at", async () => {
    const { result } = use()
    act(() => result.current.openFill())
    await askFor(result, ["A"])
    answers.A.ok()
    await settle()

    expect(statuses(result)).toEqual(["done"])
    expect(ai.showToast).not.toHaveBeenCalled()
  })
})
