import { cleanup, fireEvent, render, screen } from "@testing-library/react"
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom"
import { afterEach, describe, expect, it, vi } from "vitest"

import en from "@/i18n/locales/en.json"
import { HoldingRowActions } from "@/components/manual/holdings/HoldingRowActions"

vi.mock("@/i18n", () => ({ useI18n: () => ({ t: en, locale: "en-US" }) }))

function Location() {
  const location = useLocation()
  return (
    <p data-testid="location">{`${location.pathname}${location.search}`}</p>
  )
}

const renderActions = (
  transactionIds: string[] | undefined,
  blocked = false,
  canCompleteHistory?: boolean,
  onFindDividends?: () => void,
) => {
  const handlers = {
    onBuy: vi.fn(),
    onSell: vi.fn(),
    onCompleteHistory: vi.fn(),
    onFindDividends,
  }
  render(
    <MemoryRouter initialEntries={["/investments/stocks-etfs"]}>
      <Routes>
        <Route
          path="*"
          element={
            <>
              <HoldingRowActions
                transactionIds={transactionIds}
                transactionsLink="/transactions?entity=e1&holding=STOCK_ETF%3AIE00X&holding_name=World"
                blocked={blocked}
                canCompleteHistory={canCompleteHistory}
                {...handlers}
              />
              <Location />
            </>
          }
        />
      </Routes>
    </MemoryRouter>,
  )
  return handlers
}

describe("HoldingRowActions", () => {
  afterEach(() => {
    cleanup()
    vi.clearAllMocks()
  })

  it("links every transaction of the holding through its own filter", () => {
    renderActions(Array.from({ length: 150 }, (_, index) => `tx-${index}`))

    const link = screen.getByTestId("holding-transactions")
    expect(link).toHaveAccessibleName("150 transactions")
    expect(link).toHaveTextContent(/^150$/)
    fireEvent.click(link)

    expect(screen.getByTestId("location")).toHaveTextContent(
      "/transactions?entity=e1&holding=STOCK_ETF%3AIE00X&holding_name=World",
    )
  })

  it("says when there is nothing to open", () => {
    renderActions([])

    expect(screen.getByTestId("holding-transactions")).toBeDisabled()
    expect(screen.getByTestId("holding-transactions")).toHaveAccessibleName(
      "No transactions",
    )
  })

  it("asks for pending edits to be saved before trading", () => {
    const { onBuy } = renderActions(["tx-1"], true)

    expect(screen.getByTestId("holding-buy")).toBeDisabled()
    expect(screen.getByTestId("holding-buy")).toHaveAttribute(
      "title",
      en.management.manualPositions.holdings.trade.saveFirst,
    )
    fireEvent.click(screen.getByTestId("holding-buy"))
    expect(onBuy).not.toHaveBeenCalled()
  })

  it("offers to complete the history only while something is unexplained", () => {
    const { onCompleteHistory } = renderActions(["tx-1"], false, true)
    fireEvent.click(screen.getByTestId("holding-history"))
    expect(onCompleteHistory).toHaveBeenCalled()
    cleanup()

    renderActions(["tx-1"], false, false)
    expect(screen.queryByTestId("holding-history")).not.toBeInTheDocument()
    expect(screen.getByTestId("holding-buy")).toBeInTheDocument()
  })

  it("finds dividends only for what can pay them", () => {
    const onFindDividends = vi.fn()
    renderActions(["tx-1"], false, true, onFindDividends)
    expect(screen.getByTestId("holding-dividends")).toHaveTextContent(
      "Find dividends",
    )
    fireEvent.click(screen.getByTestId("holding-dividends"))
    expect(onFindDividends).toHaveBeenCalledOnce()
    cleanup()

    renderActions(["tx-1"], true, true, onFindDividends)
    expect(screen.getByTestId("holding-dividends")).toBeDisabled()
    cleanup()

    renderActions(["tx-1"])
    expect(screen.queryByTestId("holding-dividends")).toBeNull()
  })

  it("keeps the edit and delete buttons in the same row", () => {
    render(
      <MemoryRouter>
        <HoldingRowActions
          transactionIds={[]}
          transactionsLink="/transactions"
          blocked={false}
          onBuy={vi.fn()}
          onSell={vi.fn()}
          onCompleteHistory={vi.fn()}
          trailing={<button type="button">Edit</button>}
        />
      </MemoryRouter>,
    )

    expect(screen.getByTestId("holding-row-actions")).toContainElement(
      screen.getByRole("button", { name: "Edit" }),
    )
  })
})
