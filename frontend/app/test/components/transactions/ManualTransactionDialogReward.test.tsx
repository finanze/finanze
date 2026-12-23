import type { ReactNode } from "react"
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react"
import { afterEach, describe, expect, it, vi } from "vitest"

import en from "@/i18n/locales/en.json"
import { ManualTransactionDialog } from "@/components/transactions/ManualTransactionDialog"
import { DataSource, EntityOrigin, EntityType } from "@/types"
import { ProductType } from "@/types/position"
import { TxType } from "@/types/transactions"

const financial = vi.hoisted(() => ({ positionsData: null as any }))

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
  useFinancialData: () => financial,
}))
vi.mock("@/components/labels/LabelSelector", () => ({
  LabelSelector: () => null,
}))
vi.mock("@/components/ui/Sensitive", () => ({
  Sensitive: ({ children }: { children: ReactNode }) => <>{children}</>,
}))

const entity = {
  id: "wallet-1",
  name: "Ledger",
  type: EntityType.CRYPTO_WALLET,
  origin: EntityOrigin.MANUAL,
  features: [],
} as any

const reward = {
  id: "tx-1",
  ref: "ref-1",
  name: "Solana",
  amount: 0,
  currency: "EUR",
  type: TxType.REWARD,
  date: "2026-12-01T00:00:00",
  entity,
  source: DataSource.MANUAL,
  product_type: ProductType.CRYPTO,
  symbol: "SOL",
  currency_amount: 0.5,
  price: 120,
  fees: 0,
} as any

const renderReward = () => {
  financial.positionsData = {
    positions: {
      "wallet-1": [
        {
          entity,
          source: DataSource.MANUAL,
          products: {
            [ProductType.CRYPTO]: {
              entries: [
                {
                  id: "holder",
                  assets: [
                    { id: "coin-1", name: "Solana", symbol: "SOL", amount: 10 },
                  ],
                },
              ],
            },
          },
        },
      ],
    },
  }
  const onSubmit = vi.fn()
  render(
    <ManualTransactionDialog
      isOpen
      mode="edit"
      transaction={reward}
      entities={[entity]}
      currencyOptions={["EUR"]}
      defaultCurrency="EUR"
      onClose={vi.fn()}
      onSubmit={onSubmit}
      isSubmitting={false}
    />,
  )
  return onSubmit
}

const input = (id: string) =>
  document.getElementById(`transaction-${id}`) as HTMLInputElement

describe("a reward in the transaction form", () => {
  afterEach(cleanup)

  it("asks for no money, and its value can be left out", async () => {
    const onSubmit = renderReward()

    expect(input("amount")).toBeNull()
    expect(input("fees")).toBeNull()
    // it cost nothing, whatever its value
    expect(screen.queryByTestId("manual-tx-cost-follows")).toBeNull()

    fireEvent.change(input("price"), { target: { value: "" } })
    fireEvent.submit(document.querySelector("form")!)

    await waitFor(() => expect(onSubmit).toHaveBeenCalled())
    expect(onSubmit.mock.lastCall?.[0].payload).toMatchObject({
      type: TxType.REWARD,
      entity_id: "wallet-1",
      amount: 0,
      currency_amount: 0.5,
    })
  })

  it("takes the position along when the amount changes", async () => {
    const onSubmit = renderReward()

    fireEvent.change(input("currency_amount"), { target: { value: "0.75" } })

    expect(screen.getByTestId("manual-tx-holding")).toHaveTextContent(
      "Also change Solana by +0.25 SOL",
    )
    fireEvent.submit(document.querySelector("form")!)

    await waitFor(() => expect(onSubmit).toHaveBeenCalled())
    expect(onSubmit.mock.lastCall?.[0].payload).toMatchObject({
      currency_amount: 0.75,
      adjust_position: true,
    })
  })
})
