import os
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from infrastructure.client.dataset.static_dataset_loader import StaticDatasetLoader
from infrastructure.client.dataset.static_dataset_store import StaticDatasetStore

DATASET_VERSION = 1
DATASET_KEY = "list"
# it is published once a week
MAX_AGE = timedelta(days=8)


@dataclass(frozen=True)
class DepositaryReceiptDataset:
    updated_at: datetime
    # the ISIN of the share behind each one, None when it is not known
    shares: dict[str, Optional[str]]


def parse_depositary_receipt_dataset(
    _key: str, raw: Any
) -> Optional[DepositaryReceiptDataset]:
    if not isinstance(raw, dict) or raw.get("v") != DATASET_VERSION:
        return None
    isins = raw.get("isins")
    if not isinstance(isins, list) or not isins:
        return None
    updated_at = datetime.fromisoformat(raw["updated_at"])
    if updated_at.tzinfo is None:
        updated_at = updated_at.replace(tzinfo=timezone.utc)
    underlyings = raw.get("underlyings") or {}
    return DepositaryReceiptDataset(
        updated_at, {str(isin): underlyings.get(isin) for isin in isins}
    )


def is_depositary_receipt_dataset_fresh(dataset: DepositaryReceiptDataset) -> bool:
    return datetime.now(timezone.utc) - dataset.updated_at <= MAX_AGE


class DepositaryReceiptDatasetClient:
    BASE_URL = (
        os.getenv("DEPOSITARY_RECEIPT_DATASET_URL")
        or "https://static.finanze.me/depositary-receipts/v1"
    )

    def __init__(self, store: Optional[StaticDatasetStore] = None):
        self._loader = StaticDatasetLoader(
            name="depositary receipt",
            base_url=self.BASE_URL,
            parse=parse_depositary_receipt_dataset,
            is_fresh=is_depositary_receipt_dataset_fresh,
            store=store,
        )

    async def get_shares(self) -> dict[str, Optional[str]]:
        """The ISIN of the share behind each receipt, None when it is not known.
        Empty when the list has never been downloaded."""
        dataset = await self._loader.load(DATASET_KEY)
        return dataset.shares if dataset else {}
