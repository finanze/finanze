import { useState } from "react"
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react"
import { afterEach, describe, expect, it } from "vitest"

import { DecimalInput } from "@/components/ui/DecimalInput"

afterEach(cleanup)

const field = () => screen.getByLabelText("amount") as HTMLInputElement
const stored = () => screen.getByTestId("stored").textContent

function typeIn(text: string) {
  fireEvent.change(field(), { target: { value: text } })
}

// like most forms: an empty field stores zero and zero shows empty
function OrEmpty({ initial }: { initial: number }) {
  const [amount, setAmount] = useState(initial)
  return (
    <>
      <DecimalInput
        aria-label="amount"
        value={amount || ""}
        onValueChange={value => setAmount(value ?? 0)}
      />
      <span data-testid="stored">{String(amount)}</span>
    </>
  )
}

// a fraction shown as a percentage
function Percent({ initial }: { initial: number }) {
  const [rate, setRate] = useState<number | undefined>(initial)
  return (
    <>
      <DecimalInput
        aria-label="amount"
        value={rate ? rate * 100 : ""}
        onValueChange={value =>
          setRate(value == null ? undefined : value / 100)
        }
      />
      <span data-testid="stored">{String(rate)}</span>
    </>
  )
}

function Plain({ external }: { external?: number }) {
  const [value, setValue] = useState<number | null>(null)
  return (
    <>
      <DecimalInput
        aria-label="amount"
        allowNegative
        value={value}
        onValueChange={setValue}
      />
      <button type="button" onClick={() => setValue(external ?? null)}>
        set
      </button>
      <span data-testid="stored">{String(value)}</span>
    </>
  )
}

describe("DecimalInput", () => {
  it("keeps a trailing dot when backspacing a decimal", () => {
    render(<OrEmpty initial={0.25} />)
    fireEvent.focus(field())

    typeIn("0.2")
    typeIn("0.")
    expect(field().value).toBe("0.")
    typeIn("0.5")

    expect(field().value).toBe("0.5")
    expect(stored()).toBe("0.5")
  })

  it("keeps a typed zero over a selected value", () => {
    render(<OrEmpty initial={5} />)
    fireEvent.focus(field())

    typeIn("0")
    expect(field().value).toBe("0")
    typeIn("0.")
    typeIn("0.2")
    typeIn("0.25")

    expect(field().value).toBe("0.25")
    expect(stored()).toBe("0.25")
  })

  it("keeps what is typed when the parent transforms it", () => {
    render(<Percent initial={0.285} />)
    fireEvent.focus(field())

    typeIn("28.")
    expect(field().value).toBe("28.")
    typeIn("28.7")

    expect(field().value).toBe("28.7")
    expect(Number(stored())).toBeCloseTo(0.287, 10)
  })

  it("echoes every ordinary keystroke as typed", () => {
    render(<Plain />)
    fireEvent.focus(field())
    const sequence = [
      "1",
      "1.",
      "1.0",
      "1.05",
      "1.0",
      "1.",
      "1",
      "",
      "-",
      "-.",
      "-.5",
      ".",
    ]

    const shown = sequence.map(text => {
      typeIn(text)
      return field().value
    })

    expect(shown).toEqual(sequence)
  })

  it("reads a decimal comma as a dot", () => {
    render(<Plain />)
    fireEvent.focus(field())

    typeIn("1,5")

    expect(field().value).toBe("1.5")
    expect(stored()).toBe("1.5")
  })

  it("shows a value set from outside while it has focus", () => {
    render(<Plain external={1300} />)
    fireEvent.focus(field())
    typeIn("12")

    act(() => screen.getByText("set").click())

    expect(field().value).toBe("1300")
  })

  it("tidies the text when it loses focus", () => {
    render(<Plain />)
    fireEvent.focus(field())
    typeIn("1.50")

    fireEvent.blur(field())

    expect(field().value).toBe("1.5")
  })
})
