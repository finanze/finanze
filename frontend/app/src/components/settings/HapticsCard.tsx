import { useId, useState } from "react"
import { Vibrate } from "lucide-react"
import {
  Card,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/Card"
import { Switch } from "@/components/ui/Switch"
import { useI18n } from "@/i18n"
import {
  areHapticsEnabled,
  setHapticsEnabled,
  triggerHaptic,
} from "@/lib/capacitor/haptics"

export function HapticsCard() {
  const { t } = useI18n()
  const titleId = useId()
  const [enabled, setEnabled] = useState(areHapticsEnabled)

  const handleChange = (next: boolean) => {
    setHapticsEnabled(next)
    setEnabled(next)
    // They were still off when the switch was pressed
    if (next) triggerHaptic("toggleOn")
  }

  return (
    <Card className="-mx-6 md:mx-0 rounded-none md:rounded-lg border-x-0 md:border-x">
      <CardHeader className="flex-row items-center justify-between gap-4 space-y-0">
        <div className="min-w-0 space-y-1.5">
          <div className="flex items-center gap-2">
            <Vibrate className="h-5 w-5 shrink-0 text-primary" />
            <CardTitle id={titleId}>{t.settings.hapticsTitle}</CardTitle>
          </div>
          <CardDescription>{t.settings.hapticsDescription}</CardDescription>
        </div>
        <Switch
          aria-labelledby={titleId}
          checked={enabled}
          onCheckedChange={handleChange}
        />
      </CardHeader>
    </Card>
  )
}
