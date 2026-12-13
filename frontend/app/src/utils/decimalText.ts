const MINUS = /[\u2212\u2012\u2013\ufe63\uff0d]/g
const APOSTROPHE = /['\u2019\u02bc\u2032]/g
const SPACE_BETWEEN_DIGITS = /(\d)\s+(?=\d)/g
const SPACE = /\s+/g
const AFFIX = "(?:\\p{Lu}{3}|\\p{L}{0,2}\\p{Sc}|kr|Kč|zł|Ft|lei|Fr)?"
const SHAPE = new RegExp(
  `^([+-]?)${AFFIX}([+-]?)([\\d.,']+)([+-]?)${AFFIX}([+-]?)$`,
  "u",
)

const count = (text: string, char: string) => text.split(char).length - 1

const decimalSeparatorOf = (body: string) => {
  const dots = count(body, ".")
  const commas = count(body, ",")
  if (dots && commas) {
    return body.lastIndexOf(".") > body.lastIndexOf(",") ? "." : ","
  }
  if (dots === 1) return "."
  if (commas === 1) return ","
  return null
}

const readBody = (body: string) => {
  if (!/\d/.test(body)) return null

  const separator = decimalSeparatorOf(body)
  const at = separator ? body.lastIndexOf(separator) : body.length
  const integer = body.slice(0, at)
  const fraction = separator ? body.slice(at + 1) : null
  if (fraction != null && !/^\d*$/.test(fraction)) return null

  const groupSeparators = new Set(integer.match(/[.,']/g))
  if (groupSeparators.size > 1) return null
  const groups = integer.split(/[.,']/)
  if (
    groups.length > 1 &&
    (!/^\d{1,3}$/.test(groups[0]) ||
      groups.slice(1).some(group => !/^\d{3}$/.test(group)))
  ) {
    return null
  }

  return groups.join("") + (fraction != null ? `.${fraction}` : "")
}

/**
 * Reads a number pasted or dropped as formatted text ("1.234,56 €",
 * "-$1,234.56", "1 234,56", "1'234.56") and returns it as the plain text the
 * input works with ("1234.56"), or null when it cannot be read as a number.
 *
 * - With both "." and ",", the last one is the decimal separator.
 * - A separator that repeats is a thousands separator; a lone one is decimal.
 * - Thousands separators (also spaces and apostrophes) must group by three.
 * - Spaces, currency symbols and codes around the number are ignored.
 * - A leading or trailing minus is kept only when negatives are allowed.
 */
export const normalizeDecimalText = (
  text: string,
  allowNegative = false,
): string | null => {
  const compact = text
    .trim()
    .replace(MINUS, "-")
    .replace(APOSTROPHE, "'")
    .replace(SPACE_BETWEEN_DIGITS, "$1'")
    .replace(SPACE, "")

  const match = SHAPE.exec(compact)
  if (!match) return null

  const signs = [match[1], match[2], match[4], match[5]].filter(Boolean)
  if (signs.length > 1) return null
  const negative = signs[0] === "-"
  if (negative && !allowNegative) return null

  const number = readBody(match[3])
  if (number == null) return null
  return negative ? `-${number}` : number
}
