import { cleanup, fireEvent, render, screen } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { useState } from "react"
import { afterEach, describe, expect, it, vi } from "vitest"

import { DecimalInput } from "@/components/ui/DecimalInput"

afterEach(cleanup)

function NumericField({
  initial = null,
  allowNegative,
  onValue,
}: {
  initial?: number | null
  allowNegative?: boolean
  onValue: (value: number | null) => void
}) {
  const [value, setValue] = useState<number | null>(initial)
  return (
    <DecimalInput
      aria-label="amount"
      value={value}
      allowNegative={allowNegative}
      onValueChange={v => {
        setValue(v)
        onValue(v)
      }}
    />
  )
}

function StringField({
  initial = "",
  allowNegative,
  onText,
}: {
  initial?: string
  allowNegative?: boolean
  onText: (value: string) => void
}) {
  const [value, setValue] = useState(initial)
  return (
    <DecimalInput
      aria-label="amount"
      value={value}
      allowNegative={allowNegative}
      onStringChange={v => {
        setValue(v)
        onText(v)
      }}
    />
  )
}

const field = () => screen.getByLabelText<HTMLInputElement>("amount")

const renderNumeric = (
  props: { initial?: number | null; allowNegative?: boolean } = {},
) => {
  const onValue = vi.fn()
  render(<NumericField {...props} onValue={onValue} />)
  return onValue
}

const renderString = (
  props: { initial?: string; allowNegative?: boolean } = {},
) => {
  const onText = vi.fn()
  render(<StringField {...props} onText={onText} />)
  return onText
}

const paste = async (text: string) => {
  const user = userEvent.setup()
  await user.click(field())
  await user.paste(text)
}

describe("DecimalInput paste", () => {
  it.each([
    ["1.234,56", 1234.56, "1234.56"],
    ["1,234.56", 1234.56, "1234.56"],
    [" 12.5 ", 12.5, "12.5"],
    ["12,50 €", 12.5, "12.50"],
    ["€1,234.56", 1234.56, "1234.56"],
    ["1 234,56", 1234.56, "1234.56"],
    ["1\u00a0234,56", 1234.56, "1234.56"],
    ["1\u202f234,56", 1234.56, "1234.56"],
    ["1'234.56", 1234.56, "1234.56"],
    ["1.234.567", 1234567, "1234567"],
  ])("reads %j as a number", async (text, value, shown) => {
    const onValue = renderNumeric()
    await paste(text)
    expect(onValue).toHaveBeenLastCalledWith(value)
    expect(field().value).toBe(shown)
  })

  it.each([
    ["1,234", 1.234, "1.234"],
    ["1.234", 1.234, "1.234"],
    ["12,5", 12.5, "12.5"],
  ])("keeps today's meaning for %j", async (text, value, shown) => {
    const onValue = renderNumeric()
    await paste(text)
    expect(onValue).toHaveBeenLastCalledWith(value)
    expect(field().value).toBe(shown)
  })

  it("replaces the selected text", async () => {
    const onValue = renderNumeric({ initial: 5 })
    const user = userEvent.setup()
    await user.click(field())
    await user.tripleClick(field())
    await user.paste("1.234,56 €")
    expect(onValue).toHaveBeenLastCalledWith(1234.56)
    expect(field().value).toBe("1234.56")
  })

  it("ignores what cannot be read as a number", async () => {
    const onValue = renderNumeric({ initial: 7 })
    await paste("abc")
    await paste("1,23,456.78")
    expect(onValue).not.toHaveBeenCalled()
    expect(field().value).toBe("7")
  })

  it("ignores negatives unless allowed", async () => {
    const onValue = renderNumeric()
    await paste("-1.234,56 €")
    expect(onValue).not.toHaveBeenCalled()
    expect(field().value).toBe("")
  })

  it.each([
    ["-1.234,56 €", -1234.56, "-1234.56"],
    ["1.234,56-", -1234.56, "-1234.56"],
    ["\u22121\u00a0234,56", -1234.56, "-1234.56"],
  ])("reads negative %j when allowed", async (text, value, shown) => {
    const onValue = renderNumeric({ allowNegative: true })
    await paste(text)
    expect(onValue).toHaveBeenLastCalledWith(value)
    expect(field().value).toBe(shown)
  })

  it("passes the normalized text in string mode", async () => {
    const onText = renderString()
    await paste("1.234,50 €")
    expect(onText).toHaveBeenLastCalledWith("1234.50")
    expect(field().value).toBe("1234.50")
  })

  it("keeps negatives in string mode only when allowed", async () => {
    const rejected = renderString()
    await paste("-12,5")
    expect(rejected).not.toHaveBeenCalled()
    cleanup()

    const accepted = renderString({ allowNegative: true })
    await paste("-1,234.5")
    expect(accepted).toHaveBeenLastCalledWith("-1234.5")
  })

  it("reads a dropped text", () => {
    const onValue = renderNumeric()
    const input = field()
    fireEvent.focus(input)
    Object.getOwnPropertyDescriptor(
      HTMLInputElement.prototype,
      "value",
    )!.set!.call(input, "1.234,56")
    fireEvent(
      input,
      new InputEvent("input", { bubbles: true, inputType: "insertFromDrop" }),
    )
    expect(onValue).toHaveBeenLastCalledWith(1234.56)
  })
})

describe("DecimalInput typing", () => {
  const type = async (text: string) => {
    const user = userEvent.setup()
    await user.click(field())
    await user.keyboard(text)
  }

  it("turns a typed comma into a dot", async () => {
    const onValue = renderNumeric()
    await type("12,5")
    expect(field().value).toBe("12.5")
    expect(onValue).toHaveBeenLastCalledWith(12.5)
  })

  it("allows a trailing or leading separator while typing", async () => {
    const onValue = renderNumeric()
    await type("1.")
    expect(field().value).toBe("1.")
    expect(onValue).toHaveBeenLastCalledWith(1)
    await userEvent.clear(field())
    await type(".5")
    expect(field().value).toBe(".5")
    expect(onValue).toHaveBeenLastCalledWith(0.5)
  })

  it("ignores keystrokes the rules reject, one by one", async () => {
    renderNumeric()
    await type("1.234.567")
    expect(field().value).toBe("1.234567")
    await userEvent.clear(field())
    await type("1,2,3")
    expect(field().value).toBe("1.23")
    await userEvent.clear(field())
    await type("12 €a")
    expect(field().value).toBe("12")
  })

  it("ignores a typed minus unless negatives are allowed", async () => {
    renderNumeric()
    await type("-5")
    expect(field().value).toBe("5")
    cleanup()

    const onValue = renderNumeric({ allowNegative: true })
    await type("-5,5")
    expect(field().value).toBe("-5.5")
    expect(onValue).toHaveBeenLastCalledWith(-5.5)
  })

  it("reports null while only a minus is typed", async () => {
    const onValue = renderNumeric({ allowNegative: true })
    await type("-")
    expect(field().value).toBe("-")
    expect(onValue).toHaveBeenLastCalledWith(null)
  })

  it("passes the typed text in string mode", async () => {
    const onText = renderString()
    await type("0,10")
    expect(field().value).toBe("0.10")
    expect(onText).toHaveBeenLastCalledWith("0.10")
  })

  it("normalizes the text on blur in numeric mode", async () => {
    renderNumeric()
    await type("1.50")
    expect(field().value).toBe("1.50")
    await userEvent.tab()
    expect(field().value).toBe("1.5")
  })

  it("keeps the text on blur in string mode", async () => {
    renderString()
    await type("1.50")
    await userEvent.tab()
    expect(field().value).toBe("1.50")
  })
})

describe("DecimalInput display", () => {
  it.each([
    [1234.56, "1234.56"],
    [0.1 + 0.2, "0.3"],
    [0.0000001, "0.0000001"],
    [-0.00000012345, "-0.00000012345"],
    [1e21, "1000000000000000000000"],
  ])("shows %s as %j", (value, shown) => {
    render(
      <DecimalInput
        aria-label="amount"
        value={value}
        onValueChange={vi.fn()}
      />,
    )
    expect(field().value).toBe(shown)
  })

  it("lets a very small number be edited", async () => {
    const onValue = renderNumeric({ initial: 0.0000001 })
    const user = userEvent.setup()
    await user.click(field())
    expect(field().value).toBe("0.0000001")
    await user.keyboard("5")
    expect(onValue).toHaveBeenLastCalledWith(0.00000015)
  })
})
