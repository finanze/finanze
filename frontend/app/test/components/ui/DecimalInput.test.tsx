import { useEffect, useState } from "react"
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react"
import { afterEach, describe, expect, it, vi } from "vitest"

import { DecimalInput } from "@/components/ui/DecimalInput"

afterEach(() => {
  cleanup()
  vi.useRealTimers()
})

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

  it("shows a value set from outside while it has focus", async () => {
    render(<Plain external={1300} />)
    fireEvent.focus(field())
    typeIn("12")
    // a click is an event of its own, after the keystroke's
    await act(() => new Promise(resolve => setTimeout(resolve, 0)))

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

  it("shows what stands in for an emptied one once it loses focus", () => {
    function WithDefault() {
      const [typed, setTyped] = useState<number>()
      return (
        <DecimalInput
          aria-label="amount"
          value={typed ?? 19}
          onValueChange={value => setTyped(value ?? undefined)}
        />
      )
    }
    render(<WithDefault />)
    fireEvent.focus(field())
    typeIn("")
    expect(field().value).toBe("")

    fireEvent.blur(field())

    expect(field().value).toBe("19")
  })
})

describe("DecimalInput with callers that rework the value", () => {
  function shownWhileTyping(texts: string[], after?: () => void) {
    return texts.map(text => {
      typeIn(text)
      after?.()
      return field().value
    })
  }

  it("keeps the text when the parent stores the value a tick later", async () => {
    vi.useFakeTimers()
    function Later() {
      const [value, setValue] = useState<number | null>(null)
      return (
        <DecimalInput
          aria-label="amount"
          value={value}
          onValueChange={next => setTimeout(() => setValue(next), 0)}
        />
      )
    }
    render(<Later />)
    fireEvent.focus(field())

    // the last steps delete the decimals: the stored number changes while the
    // text keeps its dot
    const steps = ["1", "1.", "1.0", "1.05", "1.0", "1.", "1.7"]
    const shown: string[] = []
    for (const text of steps) {
      typeIn(text)
      await act(async () => {
        vi.runAllTimers()
      })
      shown.push(field().value)
    }

    expect(shown).toEqual(steps)
  })

  it("keeps the text when the parent rounds it in an effect", () => {
    function Rounds() {
      const [value, setValue] = useState<number | null>(null)
      useEffect(() => {
        if (value != null && Math.round(value * 100) / 100 !== value) {
          setValue(Math.round(value * 100) / 100)
        }
      }, [value])
      return (
        <DecimalInput
          aria-label="amount"
          value={value}
          onValueChange={setValue}
        />
      )
    }
    render(<Rounds />)
    fireEvent.focus(field())

    const texts = ["1", "1.", "1.0", "1.00", "1.005", "1.0051"]
    expect(shownWhileTyping(texts)).toEqual(texts)
  })

  it("keeps the text when two linked values recompute each other", () => {
    function Linked() {
      const [total, setTotal] = useState<number | null>(null)
      const [price, setPrice] = useState<number | null>(null)
      useEffect(() => {
        if (price != null) setTotal(price * 3)
      }, [price])
      useEffect(() => {
        if (total != null) setPrice(total / 3)
      }, [total])
      return (
        <DecimalInput
          aria-label="amount"
          value={price}
          onValueChange={setPrice}
        />
      )
    }
    render(<Linked />)
    fireEvent.focus(field())

    const texts = ["0", "0.", "0.1", "0.10", "0.107"]
    expect(shownWhileTyping(texts)).toEqual(texts)
  })

  it("shows a value set from outside after a comma typed over the dot", async () => {
    function Preset() {
      const [value, setValue] = useState<number | null>(1.5)
      return (
        <>
          <DecimalInput
            aria-label="amount"
            value={value}
            onValueChange={setValue}
          />
          <button type="button" onClick={() => setValue(1300)}>
            set
          </button>
        </>
      )
    }
    render(<Preset />)
    fireEvent.focus(field())
    // the text stays 1.5: nothing renders
    typeIn("1,5")
    await act(() => new Promise(resolve => setTimeout(resolve, 0)))

    act(() => screen.getByText("set").click())

    expect(field().value).toBe("1300")
  })

  it("keeps a percentage being typed across unrelated renders", () => {
    function Rate() {
      const [rate, setRate] = useState<number | undefined>(0.07)
      const [, rerender] = useState(0)
      return (
        <>
          <DecimalInput
            aria-label="amount"
            value={rate ? rate * 100 : ""}
            onValueChange={next =>
              setRate(next == null ? undefined : next / 100)
            }
          />
          <button type="button" onClick={() => rerender(count => count + 1)}>
            render
          </button>
        </>
      )
    }
    render(<Rate />)
    fireEvent.focus(field())

    const texts = ["7.", "7.1", "7.10", "0.0", "0.07", "0."]
    const shown = shownWhileTyping(texts, () =>
      act(() => screen.getByText("render").click()),
    )
    expect(shown).toEqual(texts)
  })
})
