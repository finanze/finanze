import type { ReactNode } from "react"
import {
  act,
  cleanup,
  fireEvent,
  render,
  renderHook,
  screen,
} from "@testing-library/react"
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom"
import { afterEach, describe, expect, it, vi } from "vitest"

import en from "@/i18n/locales/en.json"
import {
  transactionsLink,
  useTransactionChangesToast,
} from "@/components/manual/useTransactionChangesToast"

const showToast = vi.hoisted(() => vi.fn())

vi.mock("@/i18n", () => ({ useI18n: () => ({ t: en, locale: "en-US" }) }))
vi.mock("@/context/AppContext", () => ({
  useAppContext: () => ({ showToast }),
}))

function Location() {
  const location = useLocation()
  return (
    <span data-testid="location">{location.pathname + location.search}</span>
  )
}

const wrapper = ({ children }: { children: ReactNode }) => (
  <MemoryRouter initialEntries={["/investments/deposits"]}>
    <Routes>
      <Route
        path="*"
        element={
          <>
            {children}
            <Location />
          </>
        }
      />
    </Routes>
  </MemoryRouter>
)

describe("useTransactionChangesToast", () => {
  afterEach(() => {
    cleanup()
    vi.clearAllMocks()
  })

  it("links to the transactions it created or updated", () => {
    const { result } = renderHook(() => useTransactionChangesToast(), {
      wrapper,
    })

    act(() =>
      result.current("Saved.", {
        created: ["a", "b"],
        updated: ["c"],
        deleted: [],
      }),
    )

    const [message, type, options] = showToast.mock.calls[0]
    expect(type).toBe("success")
    expect(options.duration).toBeGreaterThan(3000)
    render(message, { wrapper })
    expect(
      screen.getByText(
        /Saved · 2 transactions recorded · 1 transaction updated/,
      ),
    ).toBeInTheDocument()
    fireEvent.click(screen.getByTestId("toast-view-transactions"))
    expect(screen.getAllByTestId("location")[0]).toHaveTextContent(
      "/transactions?id=a&id=b&id=c",
    )
  })

  it("keeps the plain message when no transaction changed", () => {
    const { result } = renderHook(() => useTransactionChangesToast(), {
      wrapper,
    })

    act(() =>
      result.current("Saved", { created: [], updated: [], deleted: [] }),
    )

    expect(showToast).toHaveBeenCalledWith("Saved", "success")
  })

  it("reports deletions without a link", () => {
    const { result } = renderHook(() => useTransactionChangesToast(), {
      wrapper,
    })

    act(() =>
      result.current("Saved", { created: [], updated: [], deleted: ["a"] }),
    )

    render(showToast.mock.calls[0][0], { wrapper })
    expect(screen.getByText(/1 transaction deleted/)).toBeInTheDocument()
    expect(screen.queryByTestId("toast-view-transactions")).toBeNull()
  })

  it("builds a link that filters the transactions page by id", () => {
    expect(transactionsLink(["x", "y"])).toBe("/transactions?id=x&id=y")
  })

  it("does not name each one when they are too many for an address", () => {
    const ids = Array.from({ length: 101 }, (_, index) => `tx-${index}`)

    expect(transactionsLink(ids.slice(1))).toContain("id=tx-100")
    expect(transactionsLink(ids)).toBe("/transactions")
  })
})
