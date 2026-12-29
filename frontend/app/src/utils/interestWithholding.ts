/**
 * What each country withholds from the interests of its residents, in percent.
 * Checked on 2026-12-28.
 */
const INTEREST_WITHHOLDING = new Map([
  ["DE", 26.375],
  ["ES", 19],
  ["FR", 31.4],
  ["IT", 26],
  ["PT", 28],
])

export const usualInterestWithholding = (
  country: string | null,
): number | null => INTEREST_WITHHOLDING.get(country ?? "") ?? null
