import { act, cleanup } from "@testing-library/react"
import { afterEach, beforeEach, describe, expect, it } from "vitest"

import { type Entity } from "@/types"
import { buildEntity, resetBuilderCounters } from "./builders"
import {
  getContext,
  mockFetchFinancialEntity,
  renderContextOnly,
  resetAllMocks,
  setEntities,
} from "./setup"

const codeRequested = {
  code: "CODE_REQUESTED",
  details: { processId: "first-process" },
}

let entity: Entity
let other: Entity

const scrape = (target: Entity, code?: string) =>
  act(async () => getContext().scrape(target, target.features, { code }))

const lastRequest = () => mockFetchFinancialEntity.mock.lastCall?.[0]

beforeEach(async () => {
  cleanup()
  resetAllMocks()
  resetBuilderCounters()
  entity = buildEntity({ id: "wecity", pin: { positions: 6 } })
  other = buildEntity({ id: "other" })
  setEntities([entity, other])

  await act(async () => renderContextOnly())
  mockFetchFinancialEntity.mockResolvedValueOnce(codeRequested)
  await scrape(entity)
  expect(getContext().pinRequired).toBe(true)
})

afterEach(cleanup)

describe("retry after a failed code", () => {
  it.each([
    [
      "the login fails",
      () =>
        mockFetchFinancialEntity.mockResolvedValueOnce({
          code: "UNEXPECTED_LOGIN_ERROR",
        }),
    ],
    [
      "the request fails",
      () => mockFetchFinancialEntity.mockRejectedValueOnce(new Error("500")),
    ],
  ])("starts a new login when %s", async (_, fail) => {
    fail()
    await scrape(entity, "123456")
    expect(lastRequest()).toMatchObject({
      processId: "first-process",
      code: "123456",
    })
    expect(getContext().pinRequired).toBe(false)

    await scrape(entity)
    expect(lastRequest()).toMatchObject({ entity: "wecity" })
    expect(lastRequest().processId).toBeUndefined()
  })

  it("does not send the process of a failed login to another entity", async () => {
    mockFetchFinancialEntity.mockResolvedValueOnce({
      code: "UNEXPECTED_LOGIN_ERROR",
    })
    await scrape(entity, "123456")

    await scrape(other)
    expect(lastRequest()).toMatchObject({ entity: "other" })
    expect(lastRequest().processId).toBeUndefined()
  })

  it("keeps the login open when the code is invalid", async () => {
    mockFetchFinancialEntity.mockResolvedValueOnce({ code: "INVALID_CODE" })
    await scrape(entity, "123456")
    expect(getContext().pinRequired).toBe(true)

    await scrape(entity, "654321")
    expect(lastRequest()).toMatchObject({
      processId: "first-process",
      code: "654321",
    })
  })
})
