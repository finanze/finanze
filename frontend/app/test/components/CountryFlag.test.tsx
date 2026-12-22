import { cleanup, render, waitFor } from "@testing-library/react"
import { afterEach, describe, expect, it } from "vitest"
import * as Flags from "country-flag-icons/react/3x2"

import { CountryFlag } from "@/components/CountryFlag"
import {
  ALL_COUNTRIES,
  AVAILABLE_COUNTRIES,
  EU_COUNTRIES,
  TIMEZONE_COUNTRIES,
} from "@/constants/countries"

afterEach(cleanup)

async function renderFlag(code: string) {
  const { container } = render(<CountryFlag code={code} />)
  await waitFor(() => expect(container.querySelector("svg")).not.toBeNull())
  expect(container.textContent).toBe("")
  return container.querySelector("svg")!
}

describe("CountryFlag", () => {
  it.each(["ES", "GB", "MX"])("renders the %s flag as an SVG", async code => {
    expect(await renderFlag(code)).not.toHaveClass("lucide-globe")
  })

  it.each(["ZZ", "XX"])("renders a globe for the %s code", async code => {
    expect(await renderFlag(code)).toHaveClass("lucide-globe")
  })
})

describe("EU_COUNTRIES", () => {
  it("lists the 27 members, all of them detectable by time zone", () => {
    expect(new Set(EU_COUNTRIES).size).toBe(27)
    expect(
      EU_COUNTRIES.filter(
        code =>
          !ALL_COUNTRIES.includes(code) ||
          !Object.values(TIMEZONE_COUNTRIES).includes(code),
      ),
    ).toEqual([])
  })
})

describe("ALL_COUNTRIES", () => {
  it("has a flag and a translated name for every country", () => {
    const names = new Intl.DisplayNames(["es-ES"], {
      type: "region",
      fallback: "none",
    })

    expect(ALL_COUNTRIES.filter(code => !(code in Flags))).toEqual([])
    expect(ALL_COUNTRIES.filter(code => !names.of(code))).toEqual([])
  })

  it("has no duplicates and includes every bank country", () => {
    expect(new Set(ALL_COUNTRIES).size).toBe(ALL_COUNTRIES.length)
    expect(
      AVAILABLE_COUNTRIES.filter(
        code => code !== "XX" && !ALL_COUNTRIES.includes(code),
      ),
    ).toEqual([])
  })
})
