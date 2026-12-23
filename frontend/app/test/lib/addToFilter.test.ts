import { beforeEach, expect, it, vi } from "vitest"
import { addToFilter } from "@/lib/addToFilter"

const haptics = vi.hoisted(() => ({ triggerHaptic: vi.fn() }))
vi.mock("@/lib/capacitor/haptics", () => haptics)

let selected: string[]
const setSelected = vi.fn(update => {
  selected = typeof update === "function" ? update(selected) : update
})

beforeEach(() => {
  vi.clearAllMocks()
  selected = ["bank"]
})

it("adds the value with haptic feedback", () => {
  addToFilter(selected, setSelected, "broker")
  expect(selected).toEqual(["bank", "broker"])
  expect(haptics.triggerHaptic).toHaveBeenCalledExactlyOnceWith("selection")
})

it("does nothing when it already filters by the value or there is none", () => {
  addToFilter(selected, setSelected, "bank")
  addToFilter(selected, setSelected, "")
  addToFilter(selected, setSelected, undefined)
  expect(selected).toEqual(["bank"])
  expect(haptics.triggerHaptic).not.toHaveBeenCalled()
})
