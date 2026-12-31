import { act, cleanup } from "@testing-library/react"
import { afterEach, beforeEach, describe, expect, it } from "vitest"

import en from "@/i18n/locales/en.json"
import { FetchStage, LoginConfirmationType } from "@/types"
import { buildEntity, resetBuilderCounters } from "./builders"
import {
  getContext,
  mockFetchFinancialEntity,
  mockShowToast,
  renderContextOnly,
  resetAllMocks,
  setEntities,
} from "./setup"

const approvalRequest = (processId: string, oldTxsFetchedUntil?: string) => ({
  code: "CODE_REQUESTED",
  confirmationType: LoginConfirmationType.IN_APP,
  details: {
    processId,
    stage: FetchStage.TWO_FACTOR_OLD_TXS,
    oldTxsFetchedUntil,
  },
})

beforeEach(() => {
  cleanup()
  resetAllMocks()
  resetBuilderCounters()
})

afterEach(cleanup)

describe("older transactions delivered in parts", () => {
  it("asks for each approval saying what is already saved", async () => {
    const entity = buildEntity({ id: "bank", name: "MyInvestor" })
    setEntities([entity])
    const answers: ((response: unknown) => void)[] = []
    mockFetchFinancialEntity.mockImplementation(
      () => new Promise(resolve => answers.push(resolve)),
    )
    await act(async () => renderContextOnly())

    act(() => {
      void getContext().scrape(entity, entity.features, {
        twoFactorOldTxs: true,
      })
    })
    await act(async () => answers[0](approvalRequest("first")))
    expect(getContext().inAppConfirmation).toBe(true)
    expect(getContext().inAppConfirmationMessage).toBe(
      en.login.inAppOldTxsConfirmationMessage,
    )

    await act(async () => answers[1](approvalRequest("second", "2024-07-04")))
    expect(getContext().inAppConfirmation).toBe(true)
    expect(getContext().inAppConfirmationMessage).toContain(
      "up to Jul 4, 2024 are already saved",
    )
    expect(mockFetchFinancialEntity).toHaveBeenLastCalledWith(
      expect.objectContaining({
        processId: "second",
        stage: FetchStage.TWO_FACTOR_OLD_TXS,
      }),
    )

    await act(async () => answers[2]({ code: "COMPLETED", details: {} }))
    expect(getContext().inAppConfirmation).toBe(false)
    expect(getContext().inAppConfirmationMessage).toBe(
      en.login.inAppConfirmationMessage,
    )
    expect(mockShowToast).toHaveBeenCalledTimes(1)
  })
})
