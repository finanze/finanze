const TICKS = 5
const EPSILON = 1e-9

export interface Shade {
  isNegative: boolean
  /** From 0, the plainest, to 1. */
  strength: number
}

/**
 * How much a value stands out among the rest. With losses the strongest is the
 * furthest from zero on both sides, and without them the best one.
 */
export function shadeOf(
  value: number,
  values: number[],
  lowFirst = false,
): Shade {
  const min = Math.min(...values)
  const max = Math.max(...values)
  if (min < 0) {
    return {
      isNegative: value < 0,
      strength: Math.abs(value) / Math.max(-min, max),
    }
  }
  const position = max > min ? (value - min) / (max - min) : 0.5
  return { isNegative: false, strength: lowFirst ? 1 - position : position }
}

/** Round values to mark on an axis: the ones in the range, or around it. */
export function axisTicks(min: number, max: number, isAround = false) {
  if (!(max > min)) return [min]
  const rough = (max - min) / TICKS
  const power = 10 ** Math.floor(Math.log10(rough))
  const step = [1, 2, 2.5, 5, 10].find(times => times * power >= rough)! * power
  const [first, last] = isAround
    ? [Math.floor(min / step + EPSILON), Math.ceil(max / step - EPSILON)]
    : [Math.ceil(min / step - EPSILON), Math.floor(max / step + EPSILON)]
  return Array.from(
    { length: last - first + 1 },
    (_, index) => (first + index) * step,
  )
}

export function groupBy<T, K>(items: T[], keyOf: (item: T) => K): [K, T[]][] {
  const groups = new Map<K, T[]>()
  items.forEach(item => {
    const key = keyOf(item)
    groups.set(key, [...(groups.get(key) ?? []), item])
  })
  return [...groups]
}
