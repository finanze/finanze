import { useEffect, useMemo, useState } from "react"
import { Check, Copy, ExternalLink, Landmark, Unlink } from "lucide-react"
import { AdaptiveLogo } from "@/components/ui/AdaptiveLogo"
import { Button } from "@/components/ui/Button"
import { LoadingSpinner } from "@/components/ui/LoadingSpinner"
import { useEntityImages } from "@/hooks/useEntityImages"
import { useI18n } from "@/i18n"
import { copyToClipboard } from "@/lib/clipboard"
import { openExternalAuthPage } from "@/lib/externalAuth"
import { cn } from "@/lib/utils"
import type { Entity } from "@/types"

export const ENABLE_BANKING_PANEL_URL =
  "https://enablebanking.com/cp/applications"
export const ENABLE_BANKING_REDIRECT_URL =
  "https://finanze.me/eb/v1/entity/callback/"
const COPIED_FEEDBACK_MS = 1500

export type EnableBankingProblem = "sharedAccounts" | "redirectUrl"

const LOGO_CLASS =
  "flex h-12 w-12 items-center justify-center overflow-hidden rounded-xl border border-border"

function RedirectUrlCopy() {
  const { t } = useI18n()
  const [copied, setCopied] = useState(false)

  useEffect(() => {
    if (!copied) return
    const timer = setTimeout(() => setCopied(false), COPIED_FEEDBACK_MS)
    return () => clearTimeout(timer)
  }, [copied])

  const Icon = copied ? Check : Copy
  return (
    <button
      type="button"
      title={copied ? t.common.copied : t.common.copy}
      onClick={async () =>
        setCopied(await copyToClipboard(ENABLE_BANKING_REDIRECT_URL))
      }
      className="mt-2 flex w-full items-center gap-2 rounded-md border border-border bg-muted/40 px-3 py-2 text-left transition-colors hover:bg-muted"
    >
      <span className="min-w-0 flex-1 select-text break-all font-mono text-xs">
        {ENABLE_BANKING_REDIRECT_URL}
      </span>
      <Icon
        aria-hidden
        className={cn(
          "h-4 w-4 shrink-0 text-muted-foreground",
          copied && "text-green-600 dark:text-green-400",
        )}
      />
    </button>
  )
}

interface EnableBankingGuideProps {
  problem: EnableBankingProblem
  bank?: Entity
  retrying: boolean
  onRetry: () => void
}

export function EnableBankingGuide({
  problem,
  bank,
  retrying,
  onRetry,
}: EnableBankingGuideProps) {
  const { t } = useI18n()
  const copy = t.entities[problem]
  const [panelOpened, setPanelOpened] = useState(false)
  const banks = useMemo(() => (bank ? [bank] : []), [bank])
  const bankLogo = useEntityImages(banks)[bank?.id ?? ""]
  const withBank = (text: string) =>
    text.replace("{bank}", bank?.name ?? t.entities.sharedAccounts.unknownBank)

  const steps = [
    {
      title: withBank(copy.addTitle),
      text: copy.addText,
      extra: problem === "redirectUrl" && <RedirectUrlCopy />,
    },
    { title: copy.returnTitle, text: copy.returnText },
  ]

  const openPanel = () => {
    setPanelOpened(true)
    void openExternalAuthPage(ENABLE_BANKING_PANEL_URL)
  }

  return (
    <div className="max-h-[calc(100dvh-2rem)] overflow-y-auto px-6 pb-6 pt-8">
      <div className="flex items-center justify-center gap-2" aria-hidden>
        <div className={LOGO_CLASS}>
          {bankLogo ? (
            <AdaptiveLogo
              src={bankLogo}
              alt=""
              className="flex h-9 w-9 items-center justify-center overflow-hidden rounded-md"
              imgClassName="h-9 w-9 object-contain"
              lightBgClassName="bg-white p-0.5"
            />
          ) : (
            <Landmark className="h-6 w-6 text-muted-foreground" />
          )}
        </div>
        <span className="w-5 border-t-2 border-dashed border-amber-500/50" />
        <span className="flex h-7 w-7 items-center justify-center rounded-full bg-amber-500/15 text-amber-600 dark:text-amber-400">
          <Unlink className="h-3.5 w-3.5" />
        </span>
        <span className="w-5 border-t-2 border-dashed border-amber-500/50" />
        {/* White artwork: it needs the dark tile in both themes */}
        <div className={cn(LOGO_CLASS, "bg-neutral-900")}>
          <img
            src="icons/external-integrations/ENABLE_BANKING.png"
            alt=""
            className="h-7 w-7 object-contain"
          />
        </div>
      </div>

      <h3 className="mt-5 text-center text-lg font-semibold">{copy.title}</h3>
      <p className="mt-1.5 text-center text-sm text-muted-foreground [text-wrap:balance]">
        {copy.description}
      </p>

      <ol className="mt-6">
        {steps.map((step, index) => (
          <li
            key={step.title}
            className="relative flex gap-3 pb-5 last:pb-0 [&:not(:last-child)]:before:absolute [&:not(:last-child)]:before:bottom-1 [&:not(:last-child)]:before:left-3 [&:not(:last-child)]:before:top-7 [&:not(:last-child)]:before:w-px [&:not(:last-child)]:before:bg-border"
          >
            <span
              aria-hidden
              className="flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-muted text-xs font-semibold tabular-nums"
            >
              {index + 1}
            </span>
            <div className="min-w-0 flex-1 pt-0.5">
              <p className="text-sm font-medium">{step.title}</p>
              <p className="mt-0.5 text-sm text-muted-foreground">
                {step.text}
              </p>
              {step.extra}
            </div>
          </li>
        ))}
      </ol>

      <div className="mt-6 flex flex-col gap-2">
        <Button
          variant={panelOpened ? "outline" : "default"}
          disabled={retrying}
          onClick={openPanel}
        >
          {copy.openPanel}
          <ExternalLink className="ml-2 h-4 w-4 shrink-0" />
        </Button>
        <Button
          variant={panelOpened ? "default" : "outline"}
          disabled={retrying}
          onClick={onRetry}
        >
          {retrying && (
            <LoadingSpinner
              size="sm"
              color={panelOpened ? "invert" : "default"}
              className="mr-2"
            />
          )}
          {copy.retry}
        </Button>
      </div>
    </div>
  )
}
