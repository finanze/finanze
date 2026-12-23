import { act, cleanup, render, screen, waitFor } from "@testing-library/react"
import { MemoryRouter, Route, Routes } from "react-router-dom"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { BackButtonHandler } from "@/components/layout/BackButtonHandler"
import { ModalRegistryProvider } from "@/context/ModalRegistryContext"
import { useModalBackHandler } from "@/hooks/useModalBackHandler"

const { app, listeners } = vi.hoisted(() => {
  const listeners: (() => void)[] = []
  return {
    listeners,
    app: {
      addListener: vi.fn(async (_event: string, listener: () => void) => {
        listeners.push(listener)
        return { remove: vi.fn() }
      }),
      minimizeApp: vi.fn(),
    },
  }
})

vi.mock("@capacitor/app", () => ({ App: app }))
vi.mock("@/lib/platform", () => ({ isAndroid: () => true }))

const onClose = vi.fn()

function Modal() {
  useModalBackHandler(true, onClose)
  return null
}

async function renderAt(entries: string[], withModal = false) {
  render(
    <MemoryRouter initialEntries={entries} initialIndex={entries.length - 1}>
      <ModalRegistryProvider>
        <BackButtonHandler />
        {withModal && <Modal />}
        <Routes>
          <Route path="/login" element={<p>login</p>} />
          <Route path="/investments" element={<p>investments</p>} />
          <Route path="/investments/funds" element={<p>funds</p>} />
        </Routes>
      </ModalRegistryProvider>
    </MemoryRouter>,
  )
  await waitFor(() => expect(listeners).toHaveLength(1))
  act(() => listeners[0]())
}

describe("Android back gesture", () => {
  beforeEach(() => {
    listeners.length = 0
    vi.clearAllMocks()
  })
  afterEach(cleanup)

  it("closes the open modal and stays on the page", async () => {
    await renderAt(["/investments", "/investments/funds"], true)

    expect(onClose).toHaveBeenCalledTimes(1)
    expect(screen.getByText("funds")).toBeInTheDocument()
    expect(app.minimizeApp).not.toHaveBeenCalled()
  })

  it("goes to the previous page when nothing is open", async () => {
    await renderAt(["/investments", "/investments/funds"])

    expect(screen.getByText("investments")).toBeInTheDocument()
  })

  it.each([
    { withModal: true, closes: 1, minimizes: 0 },
    { withModal: false, closes: 0, minimizes: 1 },
  ])(
    "also works before logging in (open modal: $withModal)",
    async ({ withModal, closes, minimizes }) => {
      await renderAt(["/login"], withModal)

      expect(onClose).toHaveBeenCalledTimes(closes)
      expect(app.minimizeApp).toHaveBeenCalledTimes(minimizes)
    },
  )
})
