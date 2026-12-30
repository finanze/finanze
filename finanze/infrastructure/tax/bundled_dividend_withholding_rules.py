from dataclasses import replace
from datetime import date
from typing import Optional
from uuid import UUID

from application.ports.dividend_withholding_rules_port import (
    DividendWithholdingRulesPort,
)
from domain.dezimal import Dezimal
from domain.dividend_withholding import (
    DividendWithholdingRules,
    PayerKind,
    WithholdingEvidence,
    WithholdingNote,
    WithholdingRule,
)
from infrastructure.client.depositary_receipt.depositary_receipt_dataset_client import (
    DepositaryReceiptDatasetClient,
)
from infrastructure.tax.dividend_withholding_data import RULES


def _day(value: Optional[str]) -> Optional[date]:
    return date.fromisoformat(value) if value else None


def _read_rules(items: list[dict]) -> list[WithholdingRule]:
    return [
        WithholdingRule(
            country=country,
            rate=Dezimal(rate) if rate is not None else None,
            evidence=WithholdingEvidence(item.get("evidence", "USUAL")),
            source=item.get("source"),
            note=WithholdingNote(item["note"]) if "note" in item else None,
            since=_day(item.get("since")),
            until=_day(item.get("until")),
            kind=PayerKind(item["kind"]) if "kind" in item else None,
            entity_id=UUID(item["entity"]) if "entity" in item else None,
            isin=item.get("isin"),
        )
        for item in items
        for country, rate in item["rates"].items()
    ]


def read_dividend_withholding_rules(data: dict) -> DividendWithholdingRules:
    return DividendWithholdingRules(
        checked_on=date.fromisoformat(data["checked_on"]),
        origin=_read_rules(data["origin"]),
        origin_at_entity=_read_rules(data["origin_at_entity"]),
        issuers=_read_rules(data["issuers"]),
        residence=_read_rules(data["residence"]),
    )


class BundledDividendWithholdingRules(DividendWithholdingRulesPort):
    """The rules that come with the app, along with the depositary receipts
    published apart: without them these are only told by their name."""

    def __init__(self, depositary_receipts: DepositaryReceiptDatasetClient):
        self._depositary_receipts = depositary_receipts
        self._rules: Optional[DividendWithholdingRules] = None

    async def get(self) -> DividendWithholdingRules:
        if self._rules is None:
            self._rules = read_dividend_withholding_rules(RULES)
        return replace(
            self._rules,
            depositary_receipts=await self._depositary_receipts.get_shares(),
        )
