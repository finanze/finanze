import { useEffect, useState } from "react"
import { AnimatePresence, motion } from "framer-motion"
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react"
import { afterEach, describe, expect, it, vi } from "vitest"
import { ConfirmationDialog } from "@/components/ui/ConfirmationDialog"
import {
  Popover,
  PopoverContent,
  PopoverTrigger,
} from "@/components/ui/Popover"
import {
  ModalRegistryProvider,
  useModalRegistry,
} from "@/context/ModalRegistryContext"
import { useModalBackHandler } from "@/hooks/useModalBackHandler"
import { useModalBackLock } from "@/hooks/useModalBackLock"

vi.mock("@/i18n", () => ({
  useI18n: () => ({ t: { common: { loading: "Loading" } } }),
}))

let dismissTop: () => boolean = () => false

function Back() {
  const registry = useModalRegistry()
  useEffect(() => {
    dismissTop = registry.dismissTop
  }, [registry])
  return null
}

function goBack() {
  let handled = false
  act(() => {
    handled = dismissTop()
  })
  return handled
}

function renderWithBack(ui: React.ReactNode) {
  return render(
    <ModalRegistryProvider>
      <Back />
      {ui}
    </ModalRegistryProvider>,
  )
}

afterEach(cleanup)

describe("useModalBackHandler", () => {
  function Form({ saving = false }: { saving?: boolean }) {
    const [open, setOpen] = useState(true)
    const [value, setValue] = useState("")
    const [confirming, setConfirming] = useState(false)
    useModalBackHandler(open, () =>
      value ? setConfirming(true) : setOpen(false),
    )
    useModalBackLock(saving)

    return (
      <>
        {open && (
          <input
            aria-label="amount"
            value={value}
            onChange={event => setValue(event.target.value)}
          />
        )}
        <ConfirmationDialog
          isOpen={confirming}
          title="Discard changes"
          message=""
          confirmText="Discard"
          cancelText="Keep"
          onConfirm={() => {
            setConfirming(false)
            setOpen(false)
          }}
          onCancel={() => setConfirming(false)}
        />
        <button onClick={() => setValue(current => `${current}1`)}>
          Rerender
        </button>
      </>
    )
  }

  it("closes the modal and then lets the page handle the gesture", () => {
    renderWithBack(<Form />)

    expect(goBack()).toBe(true)
    expect(screen.queryByLabelText("amount")).toBeNull()
    expect(goBack()).toBe(false)
  })

  it("asks before discarding, and closes only the question on the next gesture", () => {
    renderWithBack(<Form />)
    fireEvent.change(screen.getByLabelText("amount"), {
      target: { value: "12" },
    })

    goBack()
    expect(screen.getByLabelText("amount")).toBeInTheDocument()
    const discard = screen.getByRole("button", { name: "Discard" })

    // the page below renders again while the question is open
    fireEvent.click(screen.getByRole("button", { name: "Rerender" }))
    goBack()
    expect(screen.getByLabelText("amount")).toHaveValue("121")

    goBack()
    fireEvent.click(discard)
    expect(screen.queryByLabelText("amount")).toBeNull()
    expect(goBack()).toBe(false)
  })

  it("stays open while it is busy", () => {
    renderWithBack(<Form saving />)

    expect(goBack()).toBe(true)
    expect(screen.getByLabelText("amount")).toBeInTheDocument()
  })

  it("stops handling the gesture once the layer starts to leave", () => {
    const onClose = vi.fn()
    function Layer() {
      useModalBackHandler(true, onClose)
      return <motion.div exit={{ opacity: 0 }}>Layer</motion.div>
    }
    function Host() {
      const [open, setOpen] = useState(true)
      return (
        <>
          <AnimatePresence>{open && <Layer />}</AnimatePresence>
          <button onClick={() => setOpen(false)}>Leave</button>
        </>
      )
    }
    renderWithBack(<Host />)

    fireEvent.click(screen.getByRole("button", { name: "Leave" }))
    expect(screen.getByText("Layer")).toBeInTheDocument()
    expect(goBack()).toBe(false)
    expect(onClose).not.toHaveBeenCalled()
  })

  it("closes a popover before the modal it opened from", async () => {
    function Host() {
      useModalBackHandler(true, vi.fn())
      return (
        <Popover>
          <PopoverTrigger>Help</PopoverTrigger>
          <PopoverContent>Details</PopoverContent>
        </Popover>
      )
    }
    renderWithBack(<Host />)
    fireEvent.click(screen.getByRole("button", { name: "Help" }))
    expect(await screen.findByText("Details")).toBeInTheDocument()

    goBack()
    expect(screen.getByRole("button", { name: "Help" })).toHaveAttribute(
      "aria-expanded",
      "false",
    )
  })
})
