import { beforeEach, describe, expect, it, vi } from "vitest"

const platform = vi.hoisted(() => ({ current: "android" }))
const requestAccess = vi.hoisted(() => vi.fn())

vi.mock("@capacitor/core", () => ({
  Capacitor: { getPlatform: () => platform.current },
  registerPlugin: () => ({ requestAccess }),
}))

import {
  ensureLocalNetworkAccess,
  isLocalNetworkUrl,
} from "@/lib/capacitor/localNetwork"

describe("isLocalNetworkUrl", () => {
  it.each([
    "http://192.168.1.20:11434/v1",
    "http://10.0.2.2:11434",
    "http://172.16.0.4",
    "http://172.31.255.1",
    "http://169.254.10.1",
    "http://100.64.0.1",
    "http://[fd12:3456::1]:8080",
    "http://[fe80::1]",
    "http://nas:11434",
    "http://ollama.local",
    "https://ai.home.arpa",
    "http://AI.LAN",
  ])("recognises %s", url => {
    expect(isLocalNetworkUrl(url)).toBe(true)
  })

  it.each([
    "https://api.openai.com/v1",
    "http://127.0.0.1:11434",
    "http://localhost:11434",
    "http://[::1]:11434",
    "http://172.32.0.1",
    "http://100.128.0.1",
    "http://[2001:db8::1]",
    "https://fd.example.com",
    "https://10.example.com",
    "https://local.example.com",
    "not a url",
  ])("leaves out %s", url => {
    expect(isLocalNetworkUrl(url)).toBe(false)
  })
})

describe("ensureLocalNetworkAccess", () => {
  beforeEach(() => {
    platform.current = "android"
    requestAccess.mockReset()
    requestAccess.mockResolvedValue(undefined)
  })

  it("asks before a request to the local network", async () => {
    await ensureLocalNetworkAccess("http://192.168.1.20:11434/v1/models")

    expect(requestAccess).toHaveBeenCalledOnce()
  })

  it("does not ask for the rest of requests", async () => {
    await ensureLocalNetworkAccess("https://static.finanze.me/features.json")
    await ensureLocalNetworkAccess(undefined)

    expect(requestAccess).not.toHaveBeenCalled()
  })

  it("does not ask on iOS, which does it by itself", async () => {
    platform.current = "ios"

    await ensureLocalNetworkAccess("http://192.168.1.20:11434")

    expect(requestAccess).not.toHaveBeenCalled()
  })

  it("lets the request go on when asking fails", async () => {
    requestAccess.mockRejectedValue(new Error("no plugin"))
    vi.spyOn(console, "error").mockImplementation(() => {})

    await expect(
      ensureLocalNetworkAccess("http://192.168.1.20:11434"),
    ).resolves.toBeUndefined()
  })
})
