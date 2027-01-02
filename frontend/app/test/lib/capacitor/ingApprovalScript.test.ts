import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { ING_APPROVAL_SCRIPT } from "@/lib/capacitor/loginHandlers/ingApprovalScript"

const APPROVAL_URL =
  "https://ing.ingdirect.es/genoma_login/rest/getScaStatus?secProcessId=1&isLogin=true"

const APPROVED = { scaStatus: 2, ticket: "ticket" }

type PatchedWindow = Window & { __finanzeIngApproval?: boolean }

const originalFetch = window.fetch
let network: ReturnType<typeof vi.fn<(input: Request) => Promise<Response>>>
let visibility: DocumentVisibilityState

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status })

const unanswered = () => new Promise<Response>(() => {})

function changeVisibility(state: DocumentVisibilityState) {
  visibility = state
  document.dispatchEvent(new Event("visibilitychange"))
}

describe("ING approval script", () => {
  beforeEach(() => {
    vi.useFakeTimers()
    visibility = "visible"
    vi.spyOn(document, "visibilityState", "get").mockImplementation(
      () => visibility,
    )
    network = vi.fn<(input: Request) => Promise<Response>>()
    window.fetch = network as unknown as typeof fetch
    delete (window as PatchedWindow).__finanzeIngApproval
    new Function(ING_APPROVAL_SCRIPT)()
  })

  afterEach(() => {
    window.fetch = originalFetch
    vi.useRealTimers()
    vi.restoreAllMocks()
  })

  it("leaves every other request untouched", async () => {
    network.mockResolvedValue(json({}))
    const init = { method: "POST", body: "{}" }

    await window.fetch("https://ing.ingdirect.es/genoma_api/rest/client", init)

    expect(network).toHaveBeenCalledExactlyOnceWith(
      "https://ing.ingdirect.es/genoma_api/rest/client",
      init,
    )
  })

  it("returns the answer of an uninterrupted request", async () => {
    network.mockResolvedValue(json({ scaStatus: 1 }))

    const response = await window.fetch(new Request(APPROVAL_URL))

    expect(await response.json()).toEqual({ scaStatus: 1 })
    expect(network).toHaveBeenCalledTimes(1)
  })

  it("asks again on return when the request was left unanswered", async () => {
    network.mockImplementationOnce(unanswered)
    network.mockResolvedValueOnce(json(APPROVED))

    const response = window.fetch(
      new Request(APPROVAL_URL, { headers: { accept: "application/json" } }),
    )
    changeVisibility("hidden")
    expect(network).toHaveBeenCalledTimes(1)
    changeVisibility("visible")

    expect(await (await response).json()).toEqual(APPROVED)
    const repeated = network.mock.calls[1][0]
    expect(repeated.url).toBe(APPROVAL_URL)
    expect(repeated.headers.get("accept")).toBe("application/json")
    expect(repeated.cache).toBe("no-store")
  })

  it("keeps the original answer when it arrives after returning", async () => {
    let answer: (response: Response) => void = () => {}
    network.mockImplementationOnce(
      () => new Promise(resolve => (answer = resolve)),
    )
    network.mockResolvedValue(json({ errorCode: "error.generic" }, 500))

    const response = window.fetch(APPROVAL_URL)
    changeVisibility("hidden")
    changeVisibility("visible")
    await vi.advanceTimersByTimeAsync(1500)
    answer(json(APPROVED))

    expect(await (await response).json()).toEqual(APPROVED)
  })

  it.each([
    ["a network error", () => Promise.reject(new TypeError("Load failed"))],
    [
      "a server error",
      () => Promise.resolve(json({ errorCode: "error.generic" }, 500)),
    ],
  ])("retries after %s", async (_, failure) => {
    network.mockImplementationOnce(failure)
    network.mockResolvedValueOnce(json(APPROVED))

    const response = window.fetch(APPROVAL_URL)
    await vi.advanceTimersByTimeAsync(1000)

    expect(await (await response).json()).toEqual(APPROVED)
  })

  it("gives up with an error the page can recover from", async () => {
    network.mockImplementation(() =>
      Promise.resolve(json({ errorCode: "error.generic" }, 500)),
    )

    const response = window.fetch(APPROVAL_URL)
    const failure = expect(response).rejects.toBeInstanceOf(TypeError)
    await vi.advanceTimersByTimeAsync(10_000)
    await failure

    expect(network).toHaveBeenCalledTimes(6)
    changeVisibility("visible")
    expect(network).toHaveBeenCalledTimes(6)
  })

  it("lets ING handle a blocked or expired login", async () => {
    network.mockResolvedValue(json({ errorCode: 403006 }, 403))

    const response = await window.fetch(APPROVAL_URL)

    expect(response.status).toBe(403)
    expect(network).toHaveBeenCalledTimes(1)
  })

  it("does not wrap the requests twice when injected again", async () => {
    const patched = window.fetch
    new Function(ING_APPROVAL_SCRIPT)()

    expect(window.fetch).toBe(patched)
  })
})
