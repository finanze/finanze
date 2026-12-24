import type { Translations } from "@/i18n"
import { formatDate } from "@/lib/formatters"
import type { IncompleteFetch } from "@/types"

export const formatIncompleteFetchMessage = (
  t: Translations,
  locale: string,
  { entity, affected, last_complete }: IncompleteFetch,
): string =>
  t.errors.INCOMPLETE_DATA.replace("{entity}", entity)
    .replace("{affected}", affected.join(", ") || t.errors.INCOMPLETE_DATA_ALL)
    .replace(
      "{date}",
      last_complete
        ? formatDate(last_complete, locale)
        : t.errors.INCOMPLETE_DATA_NEVER,
    )
