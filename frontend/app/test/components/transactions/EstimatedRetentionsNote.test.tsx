import { cleanup, render, screen } from "@testing-library/react"
import { afterEach, describe, expect, it, vi } from "vitest"

import en from "@/i18n/locales/en.json"
import { EstimatedRetentionsNote } from "@/components/transactions/EstimatedRetentionsNote"
import type { AccountTx } from "@/types/transactions"

vi.mock("@/i18n", () => ({ useI18n: () => ({ t: en }) }))

const interest = (extra: Partial<AccountTx>) =>
  ({ entity: { name: "B100" }, retentions: 1.9, ...extra }) as AccountTx

describe("EstimatedRetentionsNote", () => {
  afterEach(cleanup)

  it("tells that the entity does not state the withholding", () => {
    render(
      <EstimatedRetentionsNote tx={interest({ retentions_estimated: true })} />,
    )

    expect(screen.getByText(/because B100 does not state it/)).toBeVisible()
  })

  it.each([
    {},
    { retentions_estimated: false },
    { retentions_estimated: true, retentions: 0 },
  ])("shows nothing for %o", extra => {
    const { container } = render(
      <EstimatedRetentionsNote tx={interest(extra)} />,
    )

    expect(container).toBeEmptyDOMElement()
  })
})
