const DAY_MS = 24 * 60 * 60 * 1000

const pad = (value: number) => String(value).padStart(2, "0")

export function localDay(date: Date = new Date()): string {
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`
}

/** The local calendar day of a stored date, which may carry a time and offset. */
export function toLocalDay(value: string | null | undefined): string {
  if (!value) return ""
  if (/^\d{4}-\d{2}-\d{2}$/.test(value)) return value
  const hasOffset = /([+-]\d{2}:?\d{2}|Z)$/.test(value)
  if (!hasOffset) return value.slice(0, 10)
  const parsed = new Date(value)
  return Number.isNaN(parsed.getTime()) ? value.slice(0, 10) : localDay(parsed)
}

export function daysBetween(from: string, to: string): number {
  const [fy, fm, fd] = from.split("-").map(Number)
  const [ty, tm, td] = to.split("-").map(Number)
  if ([fy, fm, fd, ty, tm, td].some(part => !Number.isFinite(part))) return 0
  return Math.round(
    (Date.UTC(ty, tm - 1, td) - Date.UTC(fy, fm - 1, fd)) / DAY_MS,
  )
}

export function isMatured(maturity: string | null | undefined): boolean {
  const day = toLocalDay(maturity)
  return Boolean(day) && day <= localDay()
}

/** Interest a deposit earns from its creation until the given day, capped at
 * maturity, following its contract. */
export function contractualInterest(
  amount: number,
  interestRate: number,
  creation: string,
  maturity: string,
  until: string,
): number {
  const end = until < maturity ? until : maturity
  const days = Math.max(daysBetween(creation, end), 0)
  return Math.round(amount * interestRate * (days / 365) * 100) / 100
}

export function defaultPayoutDay(maturity: string): string {
  const today = localDay()
  return maturity && maturity <= today ? maturity : today
}
