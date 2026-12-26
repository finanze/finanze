import type { ReactNode } from "react"
import { cleanup, fireEvent, render, waitFor } from "@testing-library/react"
import { afterEach, describe, expect, it, vi } from "vitest"

import en from "@/i18n/locales/en.json"
import { ManualTransactionDialog } from "@/components/transactions/ManualTransactionDialog"
import { DataSource, EntityOrigin, EntityType } from "@/types"
import { ProductType } from "@/types/position"
import { TxType } from "@/types/transactions"

vi.mock("@/i18n", () => ({ useI18n: () => ({ t: en, locale: "en-US" }) }))
vi.mock("@/hooks/useModalBackHandler", () => ({
  useModalBackHandler: vi.fn(),
}))
vi.mock("@/context/AppContext", () => ({
  useAppContext: () => ({
    settings: { general: { defaultCurrency: "EUR" } },
    externalIntegrations: [],
    fetchExternalIntegrations: vi.fn(),
    entities: [],
  }),
}))
vi.mock("@/context/FinancialDataContext", () => ({
  useFinancialData: () => ({ positionsData: { positions: {} } }),
}))
vi.mock("@/components/labels/LabelSelector", () => ({
  LabelSelector: () => null,
}))
vi.mock("@/components/ui/Sensitive", () => ({
  Sensitive: ({ children }: { children: ReactNode }) => <>{children}</>,
}))

const entity = {
  id: "broker-1",
  name: "My broker",
  type: EntityType.FINANCIAL_INSTITUTION,
  origin: EntityOrigin.MANUAL,
  features: [],
} as any

const saved = async (
  product_type: ProductType,
  retentions: number | null,
  typed?: string,
) => {
  const onSubmit = vi.fn()
  render(
    <ManualTransactionDialog
      isOpen
      mode="edit"
      transaction={
        {
          id: "tx-1",
          ref: "manual-dividend-1",
          name: "Big Bank",
          amount: 25,
          currency: "EUR",
          type: TxType.DIVIDEND,
          date: "2025-04-24T00:00:00",
          entity,
          source: DataSource.MANUAL,
          product_type,
          isin: "ES0113900J37",
          shares: 100,
          price: 0.25,
          fees: 0,
          retentions,
        } as any
      }
      entities={[entity]}
      currencyOptions={["EUR"]}
      defaultCurrency="EUR"
      onClose={vi.fn()}
      onSubmit={onSubmit}
      isSubmitting={false}
    />,
  )
  if (typed !== undefined) {
    fireEvent.change(document.getElementById("transaction-retentions")!, {
      target: { value: typed },
    })
  }
  fireEvent.submit(document.querySelector("form")!)
  await waitFor(() => expect(onSubmit).toHaveBeenCalled())
  return onSubmit.mock.lastCall?.[0].payload.retentions
}

describe.each([ProductType.STOCK_ETF, ProductType.FUND])(
  "what was withheld from a %s dividend in the transaction form",
  product => {
    afterEach(cleanup)

    it.each([null, 0, 4.75])("stays as it was: %s", async retentions => {
      expect(await saved(product, retentions)).toBe(retentions)
    })

    it("is not known once emptied", async () => {
      expect(await saved(product, 4.75, "")).toBeNull()
    })

    it("can be said to be nothing", async () => {
      expect(await saved(product, null, "0")).toBe(0)
    })
  },
)
