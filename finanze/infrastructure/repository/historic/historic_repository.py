from collections.abc import Sequence
from datetime import datetime
from typing import List, Optional
from uuid import UUID

from dateutil.tz import tzlocal

from application.ports.historic_port import HistoricPort
from domain.dezimal import Dezimal
from domain.entity import Entity
from domain.fetch_record import DataSource
from domain.global_position import (
    AlternativeStructure,
    ProductType,
    UnreadProduct,
)
from domain.historic import (
    AlternativeEntry,
    BaseHistoricEntry,
    FactoringEntry,
    Historic,
    HistoricQueryRequest,
    HistoricSortBy,
    RealEstateCFEntry,
)
from domain.transactions import BaseInvestmentTx
from infrastructure.repository.alternatives.info_mapper import (
    dump_alternative_info,
    load_alternative_info,
)
from infrastructure.repository.common.unread_products import except_unread
from infrastructure.repository.db.client import DBClient
from infrastructure.repository.historic.queries import HistoricQueries
from infrastructure.repository.transaction.transaction_repository import (
    _map_investment_row,
)


def _map_historic_row(row) -> BaseHistoricEntry:
    entity = Entity(
        id=UUID(row["entity_id"]),
        name=row["entity_name"],
        natural_id=row["entity_natural_id"],
        type=row["entity_type"],
        origin=row["entity_origin"],
        icon_url=row["icon_url"],
    )

    common = {
        "id": UUID(row["id"]),
        "name": row["name"],
        "invested": Dezimal(row["invested"]),
        "repaid": Dezimal(row["repaid"]) if row["repaid"] else None,
        "returned": Dezimal(row["returned"]) if row["returned"] else None,
        "currency": row["currency"],
        "last_invest_date": datetime.fromisoformat(row["last_invest_date"]),
        "last_tx_date": datetime.fromisoformat(row["last_tx_date"]),
        "effective_maturity": datetime.fromisoformat(row["effective_maturity"])
        if row["effective_maturity"]
        else None,
        "net_return": Dezimal(row["net_return"]) if row["net_return"] else None,
        "fees": Dezimal(row["fees"]) if row["fees"] else None,
        "retentions": Dezimal(row["retentions"]) if row["retentions"] else None,
        "interests": Dezimal(row["interests"]) if row["interests"] else None,
        "state": row["state"],
        "entity": entity,
        "product_type": ProductType(row["product_type"]),
        "related_txs": [],
        "entity_account_id": UUID(row["entity_account_id"])
        if row["entity_account_id"]
        else None,
        "source": DataSource(row["source"]) if row["source"] else DataSource.REAL,
        "manual_key": row["manual_key"],
    }

    if common["product_type"] == ProductType.FACTORING:
        return FactoringEntry(
            **common,
            interest_rate=Dezimal(row["interest_rate"]),
            gross_interest_rate=Dezimal(row["gross_interest_rate"]),
            maturity=datetime.fromisoformat(row["maturity"]).date(),
            type=row["type"],
        )
    elif common["product_type"] == ProductType.REAL_ESTATE_CF:
        return RealEstateCFEntry(
            **common,
            interest_rate=Dezimal(row["interest_rate"]),
            maturity=datetime.fromisoformat(row["maturity"]).date(),
            extended_maturity=row["extended_maturity"]
            if row["extended_maturity"]
            else None,
            type=row["type"],
            business_type=row["business_type"],
        )
    elif common["product_type"] == ProductType.ALTERNATIVE:
        return AlternativeEntry(
            **common,
            structure=AlternativeStructure(row["business_type"]),
            category=row["type"],
            interest_rate=Dezimal(row["interest_rate"])
            if row["interest_rate"]
            else None,
            maturity=datetime.fromisoformat(row["maturity"]).date()
            if row["maturity"]
            else None,
            info=load_alternative_info(row["info"]),
        )
    else:
        raise ValueError(f"Unsupported historic product type: {common['product_type']}")


def _map_transaction_row(
    row, fallback_entity: Optional[Entity] = None
) -> BaseInvestmentTx:
    return _map_investment_row(row, fallback_entity)


class HistoricSQLRepository(HistoricPort):
    def __init__(self, client: DBClient):
        self._db_client = client

    async def save(self, entries: list[BaseHistoricEntry]):
        async with self._db_client.tx() as cursor:
            for entry in entries:
                base_data = {
                    "id": str(entry.id),
                    "name": entry.name,
                    "invested": str(entry.invested),
                    "repaid": str(entry.repaid) if entry.repaid else None,
                    "returned": str(entry.returned) if entry.returned else None,
                    "currency": entry.currency,
                    "last_invest_date": entry.last_invest_date.isoformat(),
                    "last_tx_date": entry.last_tx_date.isoformat(),
                    "effective_maturity": entry.effective_maturity.isoformat()
                    if entry.effective_maturity
                    else None,
                    "net_return": str(entry.net_return) if entry.net_return else None,
                    "fees": str(entry.fees) if entry.fees else None,
                    "retentions": str(entry.retentions) if entry.retentions else None,
                    "interests": str(entry.interests) if entry.interests else None,
                    "state": entry.state,
                    "entity_id": str(entry.entity.id),
                    "product_type": entry.product_type.value,
                    "created_at": datetime.now(tzlocal()).isoformat(),
                    "interest_rate": None,
                    "gross_interest_rate": None,
                    "maturity": None,
                    "extended_maturity": None,
                    "type": None,
                    "business_type": None,
                    "entity_account_id": str(entry.entity_account_id)
                    if entry.entity_account_id
                    else None,
                    "source": entry.source.value,
                    "manual_key": entry.manual_key,
                    "info": None,
                }

                if isinstance(entry, FactoringEntry):
                    base_data.update(
                        {
                            "interest_rate": str(entry.interest_rate),
                            "gross_interest_rate": str(entry.gross_interest_rate),
                            "maturity": entry.maturity.isoformat(),
                            "type": entry.type,
                        }
                    )
                elif isinstance(entry, RealEstateCFEntry):
                    base_data.update(
                        {
                            "interest_rate": str(entry.interest_rate),
                            "maturity": entry.maturity.isoformat(),
                            "extended_maturity": entry.extended_maturity,
                            "type": entry.type,
                            "business_type": entry.business_type,
                        }
                    )
                elif isinstance(entry, AlternativeEntry):
                    base_data.update(
                        {
                            "interest_rate": str(entry.interest_rate)
                            if entry.interest_rate is not None
                            else None,
                            "maturity": entry.maturity.isoformat()
                            if entry.maturity
                            else None,
                            "type": entry.category,
                            "business_type": entry.structure.value,
                            "info": dump_alternative_info(entry.info),
                        }
                    )

                await cursor.execute(
                    HistoricQueries.INSERT_HISTORIC_ENTRY,
                    base_data,
                )

                for tx in entry.related_txs:
                    await cursor.execute(
                        HistoricQueries.INSERT_HISTORIC_TX,
                        (str(tx.id), str(entry.id)),
                    )

    async def _build_historic_entries(
        self, entries, fetch_related_txs: bool, cursor
    ) -> list[BaseHistoricEntry]:
        if not entries:
            return []

        tx_mapping: dict[str, list[BaseInvestmentTx]] = {}

        if fetch_related_txs:
            entry_ids = [str(entry["id"]) for entry in entries]
            placeholders = ",".join(["?"] * len(entry_ids))
            await cursor.execute(
                HistoricQueries.SELECT_RELATED_TXS_BASE.value.format(
                    placeholders=placeholders
                ),
                entry_ids,
            )

            for row in await cursor.fetchall():
                entry_id = row["historic_entry_id"]
                tx = _map_transaction_row(
                    row,
                )
                if entry_id not in tx_mapping:
                    tx_mapping[entry_id] = []
                tx_mapping[entry_id].append(tx)

        historic_entries: list[BaseHistoricEntry] = []

        for entry_row in entries:
            entry_id = str(entry_row["id"])
            historic_entry = _map_historic_row(entry_row)
            historic_entry.related_txs = (
                tx_mapping.get(entry_id, []) if fetch_related_txs else []
            )
            historic_entries.append(historic_entry)

        return historic_entries

    async def delete_by_entity_account_id(
        self, entity_account_id: UUID, unread: Sequence[UnreadProduct] = ()
    ):
        condition, params = except_unread(unread)
        async with self._db_client.tx() as cursor:
            await cursor.execute(
                HistoricQueries.DELETE_BY_ENTITY_ACCOUNT + condition,
                (str(entity_account_id), *params),
            )

    async def get_by_id(
        self, entry_id: UUID, fetch_related_txs: bool = False
    ) -> Optional[BaseHistoricEntry]:
        async with self._db_client.read() as cursor:
            await cursor.execute(HistoricQueries.GET_BY_ID.value, (str(entry_id),))
            entries = await cursor.fetchall()
            if not entries:
                return None
            built = await self._build_historic_entries(
                entries, fetch_related_txs, cursor
            )
            return built[0]

    async def get_by_manual_key(
        self, manual_key: str, fetch_related_txs: bool = False
    ) -> Optional[BaseHistoricEntry]:
        async with self._db_client.read() as cursor:
            await cursor.execute(HistoricQueries.GET_BY_MANUAL_KEY.value, (manual_key,))
            entries = await cursor.fetchall()
            if not entries:
                return None
            built = await self._build_historic_entries(
                entries, fetch_related_txs, cursor
            )
            return built[0]

    async def delete_by_id(self, entry_id: UUID):
        async with self._db_client.tx() as cursor:
            await cursor.execute(HistoricQueries.DELETE_BY_ID.value, (str(entry_id),))

    async def get_manual_by_entity(
        self, entity_id: UUID, fetch_related_txs: bool = False
    ) -> List[BaseHistoricEntry]:
        async with self._db_client.read() as cursor:
            await cursor.execute(
                HistoricQueries.GET_MANUAL_BY_ENTITY.value, (str(entity_id),)
            )
            entries = await cursor.fetchall()
            if not entries:
                return []
            return await self._build_historic_entries(
                entries, fetch_related_txs, cursor
            )

    async def upsert(self, entry: BaseHistoricEntry):
        if entry.manual_key:
            async with self._db_client.tx() as cursor:
                await cursor.execute(
                    HistoricQueries.DELETE_BY_MANUAL_KEY.value, (entry.manual_key,)
                )
        await self.save([entry])

    async def link_txs(self, entry_id: UUID, tx_ids: list[UUID]):
        if not tx_ids:
            return
        async with self._db_client.tx() as cursor:
            for tx_id in tx_ids:
                await cursor.execute(
                    HistoricQueries.INSERT_HISTORIC_TX,
                    (str(tx_id), str(entry_id)),
                )

    async def get_by_filters(
        self, query: HistoricQueryRequest, fetch_related_txs: bool = False
    ) -> Historic:
        async with self._db_client.read() as cursor:
            base_sql = HistoricQueries.GET_BY_FILTERS_BASE.value
            conditions = []
            params: List[str] = []

            if query.entities:
                placeholders = ",".join(["?"] * len(query.entities))
                conditions.append(f"h.entity_id IN ({placeholders})")
                params.extend([str(e) for e in query.entities])
            if query.excluded_entities:
                placeholders = ",".join(["?"] * len(query.excluded_entities))
                conditions.append(
                    f"(h.entity_id NOT IN ({placeholders}) OR h.source <> 'REAL')"
                )
                params.extend([str(e) for e in query.excluded_entities])
            if query.product_types:
                placeholders = ",".join(["?"] * len(query.product_types))
                conditions.append(f"h.product_type IN ({placeholders})")
                params.extend(
                    [
                        pt.value if hasattr(pt, "value") else str(pt)
                        for pt in query.product_types
                    ]
                )

            final_sql = base_sql
            if conditions:
                final_sql += "\nAND " + " AND ".join(conditions)

            sort_column_map = {
                HistoricSortBy.MATURITY: "h.effective_maturity",
                HistoricSortBy.LAST_INVEST_DATE: "h.last_invest_date",
                HistoricSortBy.INVESTED: "CAST(h.invested AS REAL)",
            }
            sort_col = sort_column_map.get(query.sort_by, "h.maturity")
            sort_dir = query.sort_order.value.upper()
            final_sql += f"\nORDER BY {sort_col} {sort_dir}"

            offset = (query.page - 1) * query.limit
            final_sql += " LIMIT ? OFFSET ?"
            params.extend([str(query.limit), str(offset)])

            await cursor.execute(final_sql, params)
            entries = await cursor.fetchall()
            if not entries:
                return Historic(entries=[])

            historic_entries = await self._build_historic_entries(
                entries, fetch_related_txs, cursor
            )

            return Historic(entries=historic_entries)
