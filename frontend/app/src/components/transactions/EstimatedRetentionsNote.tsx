import { useI18n } from "@/i18n"
import type {
  AccountTx,
  AlternativeTx,
  RealEstateCFTx,
} from "@/types/transactions"

export function EstimatedRetentionsNote({
  tx,
}: {
  tx: AccountTx | RealEstateCFTx | AlternativeTx
}) {
  const { t } = useI18n()

  if (!tx.retentions_estimated || !tx.retentions) return null

  return (
    <p className="text-xs text-muted-foreground">
      {t.transactions.estimatedRetentions.replace("{entity}", tx.entity.name)}
    </p>
  )
}
