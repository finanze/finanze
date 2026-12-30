import { act, cleanup, screen } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { afterEach, beforeEach, describe, expect, it } from "vitest"

import en from "@/i18n/locales/en.json"
import {
  getAutoRefreshEntityState,
  recordAutoRefreshFailure,
  resetAutoRefreshState,
} from "@/services/autoRefreshService"
import { FetchResultCode, type Entity } from "@/types"
import { buildEntity, resetBuilderCounters } from "./builders"
import {
  getContext,
  mockFetchFinancialEntity,
  renderContextOnly,
  renderDropdown,
  resetAllMocks,
  setEntities,
} from "./setup"

let entity: Entity

beforeEach(() => {
  cleanup()
  resetAllMocks()
  resetBuilderCounters()
  resetAutoRefreshState()
  localStorage.setItem("locale", "en-US")
  entity = buildEntity({ id: "freedom24" })
  setEntities([entity])
})

afterEach(() => {
  cleanup()
  resetAutoRefreshState()
})

describe("rejected credentials", () => {
  it.each([{ silent: true }, { silent: false }])(
    "are remembered after an update with %o",
    async options => {
      await act(async () => renderContextOnly())
      mockFetchFinancialEntity.mockResolvedValueOnce({
        code: "INVALID_CREDENTIALS",
      })
      await act(async () =>
        getContext().scrape(entity, entity.features, options),
      )
      expect(getAutoRefreshEntityState(entity.id)?.lastCode).toBe(
        FetchResultCode.INVALID_CREDENTIALS,
      )
    },
  )

  it("are forgotten after logging in again", async () => {
    recordAutoRefreshFailure(entity.id, {
      code: FetchResultCode.INVALID_CREDENTIALS,
    })
    await act(async () => renderContextOnly())
    await act(async () => getContext().selectEntity(entity))
    await act(async () => getContext().login({ user: "u", password: "p" }))
    expect(getAutoRefreshEntityState(entity.id)).toBeNull()
  })

  it.each([
    [FetchResultCode.INVALID_CREDENTIALS, en.entities.credentialsRejectedHint],
    [FetchResultCode.LOGIN_REQUIRED, en.entities.sessionExpiredHint],
  ])("explain %s in the update menu", async (code, hint) => {
    recordAutoRefreshFailure(entity.id, { code })
    await act(async () => renderDropdown())
    const user = userEvent.setup()
    await user.click(screen.getByRole("button", { name: en.common.update }))
    const icon = document.querySelector("svg.lucide-circle-alert")!
    await user.click(icon.closest("button")!)
    expect(await screen.findByText(hint)).toBeInTheDocument()
  })
})
