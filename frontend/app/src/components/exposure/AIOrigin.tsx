import { Fragment } from "react"

import { useI18n } from "@/i18n"
import { formatDate } from "@/lib/formatters"
import { cn } from "@/lib/utils"
import type {
  AIExposureOrigin,
  ExposureBasis,
} from "@/types/instrumentExposure"

const BASIS_CLASSES: Record<ExposureBasis, string> = {
  PUBLISHED:
    "border-emerald-500/30 bg-emerald-500/10 text-emerald-700 dark:text-emerald-300",
  INDEX: "border-sky-500/30 bg-sky-500/10 text-sky-700 dark:text-sky-300",
  ESTIMATE:
    "border-amber-500/30 bg-amber-500/10 text-amber-700 dark:text-amber-300",
}

const host = (link: string) => {
  try {
    return new URL(link).hostname.replace(/^www\./, "")
  } catch {
    return link
  }
}

/** How far the figures of an AI can be trusted, and where to check them. */
export function AIOrigin({
  origin,
  className,
}: {
  origin: AIExposureOrigin
  className?: string
}) {
  const { t, locale } = useI18n()
  const copy = t.exposure.ai
  const links = [
    ...new Map(origin.links.map(link => [host(link), link])),
  ] as const

  return (
    <div
      className={cn(
        "flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-muted-foreground",
        className,
      )}
      data-testid="exposure-ai-origin"
    >
      <span
        className={cn(
          "inline-flex shrink-0 rounded-full border px-2 py-0.5 text-[11px] font-medium leading-none",
          BASIS_CLASSES[origin.basis],
        )}
        title={copy.basisHints[origin.basis]}
      >
        {copy.basis[origin.basis]}
      </span>
      {origin.as_of && (
        <span>
          {formatDate(`${origin.as_of}-01`, locale, {
            month: "long",
            year: "numeric",
          })}
        </span>
      )}
      {links.length > 0 && (
        <span className="min-w-0 break-words">
          {links.map(([name, link], index) => (
            <Fragment key={link}>
              {index > 0 && ", "}
              <a
                href={link}
                target="_blank"
                rel="noreferrer noopener"
                className="text-primary hover:underline"
                onClick={event => event.stopPropagation()}
              >
                {name}
              </a>
            </Fragment>
          ))}
        </span>
      )}
    </div>
  )
}
