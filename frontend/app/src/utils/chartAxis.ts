import { formatNumber } from "@/lib/formatters"

export const AXIS_TEXT = { fontSize: 11, fill: "hsl(var(--muted-foreground))" }
/** Between the labels of an axis and what is drawn. */
export const AXIS_GAP = 6

// each device has its own font, and a cut label would be read as another amount
const characterWidth = (character: string) =>
  /[.,\s-]/.test(character) ? 5 : /[M%]/.test(character) ? 10 : 7.3

/** What the labels of an axis take, and nothing else. */
export const axisWidth = (labels: string[]) =>
  Math.ceil(
    Math.max(
      ...labels.map(label =>
        [...label].reduce((width, each) => width + characterWidth(each), 0),
      ),
    ),
  ) + AXIS_GAP

/** An amount in thousands or millions, as short as an axis needs it. */
export function formatShortAmount(value: number, locale: string) {
  const size = Math.abs(value)
  const [unit, times] =
    size >= 1e6 ? ["M", 1e6] : size >= 1e3 ? ["K", 1e3] : ["", 1]
  return `${formatNumber(value / times, locale, { maximumFractionDigits: 2 })}${unit}`
}
