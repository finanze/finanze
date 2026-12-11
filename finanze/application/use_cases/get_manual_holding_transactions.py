from application.ports.transaction_port import TransactionPort
from application.ports.virtual_import_registry import VirtualImportRegistry
from application.ports.position_port import PositionPort
from application.use_cases.manual_holdings_common import (
    entry_asset_key,
    tx_asset_key,
)
from domain.entity import Feature
from domain.fetch_record import DataSource
from domain.global_position import ProductType
from domain.manual_holdings import (
    HOLDING_PRODUCT_TYPES,
    ManualHoldingTransactionsSummary,
)
from domain.transactions import FundTx, StockTx
from domain.use_cases.get_manual_holding_transactions import (
    GetManualHoldingTransactions,
)
from domain.virtual_data import VirtualDataSource


class GetManualHoldingTransactionsImpl(GetManualHoldingTransactions):
    """The hand-entered transactions behind each hand-kept stock or fund."""

    def __init__(
        self,
        transaction_port: TransactionPort,
        virtual_import_registry: VirtualImportRegistry,
        position_port: PositionPort,
    ):
        self._transaction_port = transaction_port
        self._virtual_import_registry = virtual_import_registry
        self._position_port = position_port

    async def execute(
        self, product_type: ProductType
    ) -> list[ManualHoldingTransactionsSummary]:
        if product_type not in HOLDING_PRODUCT_TYPES:
            raise ValueError(f"Not a holding: {product_type.value}")
        imports = await self._virtual_import_registry.get_last_import_records(
            source=VirtualDataSource.MANUAL
        )
        summaries: list[ManualHoldingTransactionsSummary] = []
        for record in imports:
            if record.feature != Feature.POSITION or record.global_position_id is None:
                continue
            position = await self._position_port.get_by_id(record.global_position_id)
            container = position.products.get(product_type) if position else None
            entries = getattr(container, "entries", None) or []
            if not entries:
                continue
            stored = await self._transaction_port.get_by_entity_and_source(
                position.entity.id, DataSource.MANUAL
            )
            by_key: dict[str, list] = {}
            for tx in stored.investment or []:
                if (
                    isinstance(tx, (StockTx, FundTx))
                    and tx.product_type == product_type
                ):
                    by_key.setdefault(tx_asset_key(tx), []).append(tx)
            for entry in entries:
                transactions = sorted(
                    by_key.get(entry_asset_key(product_type, entry), []),
                    key=lambda tx: tx.date,
                    reverse=True,
                )
                summaries.append(
                    ManualHoldingTransactionsSummary(
                        entity_id=position.entity.id,
                        entry_id=entry.id,
                        product_type=product_type,
                        transaction_ids=[tx.id for tx in transactions],
                    )
                )
        return summaries
