import json
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import replace
from datetime import date, datetime
from typing import Optional
from uuid import UUID

from application.ports.gains_timeline_port import GainsTimelinePort
from domain.commodity import CommodityType, WeightUnit, to_troy_ounces
from domain.dezimal import Dezimal
from domain.fetch_record import DataSource
from domain.gains_timeline import (
    AssetSnapshot,
    AssetValuation,
    CommodityLot,
    GainsAssetFilter,
    GainsFlow,
    GainsSplit,
    GainsSettlement,
)
from domain.global_position import EquityType, ProductType
from domain.manual_deposit import DepositTerms, match_deposit
from domain.transactions import TxType
from infrastructure.repository.db.client import DBClient
from infrastructure.repository.gains_timeline.queries import GainsTimelineQueries


_AGGREGATED_MARKET_TYPES = {
    ProductType.STOCK_ETF,
    ProductType.FUND,
    ProductType.CRYPTO,
}
_LISTED_TYPES = {ProductType.STOCK_ETF, ProductType.FUND}
# every other column is NULL for them, and on mobile each one costs time per row
_LISTED_COLUMNS = (
    "product_type",
    "asset_key",
    "portfolio_name",
    "equity_type",
    "currency",
    "market_value",
    "quantity",
    "cost_basis",
)
_VALUATION_COLUMNS = (
    *_LISTED_COLUMNS,
    "quantity_unit",
    "commodity_type",
    "weight",
    "weight_unit",
    "interest_rate",
    "start_date",
    "maturity",
    "extended_maturity",
    "extended_interest_rate",
    "late_interest_rate",
    "wallet_id",
    "purchase_date",
    "piece_row_id",
    "piece_key",
    "cost_currency",
)
_FLOW_COLUMNS = (
    "entity_id",
    "ea_key",
    "source",
    "product_type",
    "type",
    "date",
    "asset_name",
    "amount",
    "price",
    "currency",
    "quantity",
    "split_ratio",
    "net_amount",
    "fees",
    "retentions",
    "asset_key",
    "portfolio_name",
    "equity_type",
    "closed_on",
    "told_order",
)


def _packed(columns: tuple[str, ...]) -> str:
    """The columns of a row as a single one: on mobile each of them crosses the
    native bridge on its own."""
    return f"json_array({', '.join(columns)}) AS packed"


def _unpacked(columns: tuple[str, ...], row) -> dict:
    return dict(zip(columns, json.loads(row["packed"])))


def _parse_date(value: Optional[str]) -> Optional[date]:
    if not value:
        return None
    if len(value) == len("YYYY-MM-DD"):
        # Windows cannot give the local time of a day before 1970
        return date.fromisoformat(value)
    return _parse_datetime(value).date()


def _parse_datetime(value: str) -> datetime:
    # keeps the offset of that day: tzlocal looks it up in every comparison, which
    # on mobile leaves WebAssembly each time
    return datetime.fromisoformat(value).astimezone()


def _holder(entity_id: str, entity_account_id: str, source: str) -> str:
    # the source is only how a row was recorded: hand-entered legs of an account
    # have to reconcile against the ones the entity itself reported
    if not entity_id:
        return source
    return f"{entity_id}|{entity_account_id}"


def _is_account_holder(holder: str) -> bool:
    return "|" in holder


def _virtual_holder(source: str, entity_id: Optional[str]) -> str:
    # hand-entered and sheet holdings are tracked apart from the entity's
    # reported ones, so a reported snapshot never reads as selling them
    if not entity_id:
        return source
    return f"{source}:{entity_id}"


class GainsTimelineSQLRepository(GainsTimelinePort):
    def __init__(self, client: DBClient):
        self._db_client = client

    async def get_asset_snapshots(
        self,
        assets: list[GainsAssetFilter],
        entity_ids: list[str],
        from_date: Optional[date] = None,
        disconnected_ids: Sequence[str] = (),
    ) -> list[AssetSnapshot]:
        if not entity_ids:
            return []
        real_snapshots = await self._load_real_snapshots(
            [
                entity_id
                for entity_id in entity_ids
                if entity_id not in disconnected_ids
            ],
            from_date,
        )
        import_rows = await self._load_batched_import_rows(entity_ids)
        position_ids = set(real_snapshots)
        position_ids.update(
            row["gp_id"] for row in import_rows if row["gp_id"] is not None
        )
        if not position_ids:
            return []

        valuations = await self._load_valuations(position_ids, assets)
        for position_id, snapshot in real_snapshots.items():
            snapshot.valuations = valuations.get(position_id, [])
        snapshots = list(real_snapshots.values()) + self._build_batched_snapshots(
            import_rows, valuations
        )
        for snapshot in snapshots:
            snapshot.valuations = self._merge_market_asset_valuations(
                snapshot.valuations
            )
        return snapshots

    async def get_flows(
        self,
        assets: list[GainsAssetFilter],
        entity_ids: list[str],
        disconnected_ids: Sequence[str] = (),
    ) -> list[GainsFlow]:
        product_types = self._product_types(assets)
        selected_crypto_wallet_ids = self._selected_crypto_wallet_ids(assets)
        if not product_types or not entity_ids:
            return []
        sql = GainsTimelineQueries.GET_FLOWS.value.format(
            product_types=", ".join("?" for _ in product_types),
            entity_ids=", ".join("?" for _ in entity_ids),
            disconnected_ids=", ".join("?" for _ in disconnected_ids),
        )
        params = [*product_types, *entity_ids, *disconnected_ids]
        async with self._db_client.read() as cursor:
            await cursor.execute(
                f"SELECT {_packed(_FLOW_COLUMNS)} FROM ({sql}) ORDER BY date ASC",
                tuple(params),
            )
            rows = [_unpacked(_FLOW_COLUMNS, row) for row in await cursor.fetchall()]
        deposit_terms = await self._load_virtual_flow_deposit_terms(rows)
        flows = [
            GainsFlow(
                holder=_holder(row["entity_id"], row["ea_key"], row["source"]),
                product_type=ProductType(row["product_type"]),
                asset_key=asset_key,
                moment=_parse_datetime(row["date"]),
                amount=Dezimal(row["amount"]),
                currency=row["currency"],
                portfolio_name=row["portfolio_name"] or None,
                equity_type=EquityType(row["equity_type"])
                if row["equity_type"]
                else None,
                quantity=Dezimal(row["quantity"])
                if row["quantity"] is not None
                else None,
                price=Dezimal(row["price"]) if row["price"] is not None else None,
                split_ratio=Dezimal(row["split_ratio"])
                if row["split_ratio"] is not None
                else None,
                net_amount=Dezimal(row["net_amount"])
                if row["net_amount"] is not None
                else None,
                fees=Dezimal(row["fees"]),
                retentions=Dezimal(row["retentions"]),
                transaction_type=TxType(row["type"]),
                name=row["asset_name"] or None,
                entity_id=row["entity_id"],
                source=DataSource(row["source"]),
                closed_on=_parse_date(row["closed_on"]),
                told_order=row["told_order"],
            )
            for row in rows
            if (asset_key := self._flow_asset_key(row, deposit_terms))
            and not (
                selected_crypto_wallet_ids is not None
                and row["product_type"] == ProductType.CRYPTO.value
            )
        ]
        return self._deduplicate_factoring_flows(flows)

    @staticmethod
    def _is_virtual_deposit_row(row) -> bool:
        return (
            row["product_type"] == ProductType.DEPOSIT.value
            and row["source"] != DataSource.REAL.value
        )

    async def _load_virtual_flow_deposit_terms(
        self, rows: list
    ) -> dict[tuple[str, str, str], list[DepositTerms]]:
        entity_ids = sorted(
            {row["entity_id"] for row in rows if self._is_virtual_deposit_row(row)}
        )
        if not entity_ids:
            return {}
        placeholders = ", ".join("?" for _ in entity_ids)
        sql = (
            GainsTimelineQueries.GET_DEPOSIT_TERMS_BASE.value
            + f" WHERE gp.entity_id IN ({placeholders})"
        )
        async with self._db_client.read() as cursor:
            await cursor.execute(sql, tuple(entity_ids))
            term_rows = await cursor.fetchall()
        terms: dict[tuple[str, str, str], list[DepositTerms]] = defaultdict(list)
        seen: set[tuple[str, str, str, str]] = set()
        for row in term_rows:
            identity = (
                row["entity_id"],
                row["ea_key"],
                row["source"],
                row["asset_key"],
            )
            if identity in seen or not row["creation"] or not row["maturity"]:
                continue
            seen.add(identity)
            terms[(row["entity_id"], row["ea_key"], row["currency"])].append(
                DepositTerms(
                    key=row["asset_key"],
                    source=row["source"],
                    creation=_parse_date(row["creation"]),
                    maturity=date.fromisoformat(row["maturity"][:10]),
                    amount=Dezimal(row["amount"]),
                    interest_rate=Dezimal(row["interest_rate"] or "0"),
                )
            )
        return terms

    @classmethod
    def _flow_asset_key(
        cls, row, deposit_terms: dict[tuple[str, str, str], list[DepositTerms]]
    ) -> Optional[str]:
        if not cls._is_virtual_deposit_row(row):
            return row["asset_key"]
        candidates = deposit_terms.get(
            (row["entity_id"], row["ea_key"], row["currency"]), []
        )
        matched = match_deposit(
            candidates,
            TxType(row["type"]),
            _parse_datetime(row["date"]).date(),
            Dezimal(row["amount"]),
            row["source"],
        )
        return matched.key if matched is not None else None

    async def get_split_ratios(
        self, assets: list[GainsAssetFilter]
    ) -> list[GainsSplit]:
        product_types = sorted(
            {
                asset.product_type.value
                for asset in assets
                if asset.product_type in {ProductType.STOCK_ETF, ProductType.FUND}
            }
        )
        if not product_types:
            return []
        product_placeholders = ", ".join("?" for _ in product_types)
        sql = (
            GainsTimelineQueries.GET_SPLIT_RATIOS_BASE.value
            + f" AND it.product_type IN ({product_placeholders})"
            + " ORDER BY it.date ASC"
        )
        async with self._db_client.read() as cursor:
            await cursor.execute(sql, tuple(product_types))
            rows = await cursor.fetchall()
        return [
            GainsSplit(
                product_type=ProductType(row["product_type"]),
                asset_key=row["asset_key"],
                day=_parse_datetime(row["date"]).date(),
                ratio=Dezimal(row["split_ratio"]),
            )
            for row in rows
            if row["asset_key"]
        ]

    async def get_settlements(
        self,
        assets: list[GainsAssetFilter],
        entity_ids: list[str],
        disconnected_ids: Sequence[str] = (),
    ) -> list[GainsSettlement]:
        product_types = sorted(
            {
                asset.product_type.value
                for asset in assets
                if asset.product_type
                in {
                    ProductType.FACTORING,
                    ProductType.REAL_ESTATE_CF,
                    ProductType.ALTERNATIVE,
                }
            }
        )
        if not product_types or not entity_ids:
            return []
        product_placeholders = ", ".join("?" for _ in product_types)
        entity_placeholders = ", ".join("?" for _ in entity_ids)
        disconnected_placeholders = ", ".join("?" for _ in disconnected_ids)
        sql = (
            GainsTimelineQueries.GET_SETTLEMENTS_BASE.value
            + f" AND h.product_type IN ({product_placeholders})"
            + f" AND h.entity_id IN ({entity_placeholders})"
            + f" AND (h.entity_id NOT IN ({disconnected_placeholders})"
            + " OR h.source <> 'REAL')"
            + " ORDER BY date ASC"
        )
        params = [*product_types, *entity_ids, *disconnected_ids]
        async with self._db_client.read() as cursor:
            await cursor.execute(sql, tuple(params))
            rows = await cursor.fetchall()
        return [
            GainsSettlement(
                holder=_holder(row["entity_id"], row["ea_key"], row["source"]),
                product_type=ProductType(row["product_type"]),
                asset_key=row["asset_key"],
                moment=_parse_datetime(row["date"]),
                net_proceeds=Dezimal(row["net_proceeds"]),
                currency=row["currency"],
                entity_id=row["entity_id"],
                source=DataSource(row["source"]),
            )
            for row in rows
            if row["asset_key"] and row["date"]
        ]

    async def get_data_version(self) -> str:
        async with self._db_client.read() as cursor:
            await cursor.execute(GainsTimelineQueries.GET_DATA_VERSION.value)
            row = await cursor.fetchone()
            return row["value"] if row else ""

    async def _load_real_snapshots(
        self, entity_ids: list[str], from_date: Optional[date] = None
    ) -> dict[str, AssetSnapshot]:
        if not entity_ids:
            return {}
        placeholders = ", ".join("?" for _ in entity_ids)
        sql = (
            GainsTimelineQueries.GET_REAL_SNAPSHOTS_BASE.value
            + f" AND gp.entity_id IN ({placeholders})"
        )
        params: list = list(entity_ids)
        if from_date is not None:
            boundary = f"{from_date.isoformat()}T00:00:00"
            sql += (
                " AND (gp.date >= ? OR gp.date = ("
                "SELECT MAX(g2.date) FROM global_positions g2 "
                "WHERE g2.source = 'REAL' AND g2.entity_id = gp.entity_id "
                "AND COALESCE(g2.entity_account_id, '') = COALESCE(gp.entity_account_id, '') "
                "AND g2.date < ?))"
            )
            params.extend([boundary, boundary])
        sql += " ORDER BY gp.date ASC"
        async with self._db_client.read() as cursor:
            await cursor.execute(sql, tuple(params))
            rows = await cursor.fetchall()
        return {
            row["id"]: AssetSnapshot(
                holder=_holder(row["entity_id"], row["ea_key"], row["source"]),
                moment=_parse_datetime(row["date"]),
                holder_deleted_at=_parse_date(row["deleted_at"]),
                entity_id=row["entity_id"],
                source=DataSource.REAL,
            )
            for row in rows
        }

    async def _load_batched_import_rows(self, entity_ids: list[str]) -> list:
        placeholders = ", ".join("?" for _ in entity_ids)
        sql = (
            GainsTimelineQueries.GET_BATCHED_IMPORTS_BASE.value
            + " AND (COALESCE(vdi.entity_id, gp.entity_id) IS NULL"
            + f" OR COALESCE(vdi.entity_id, gp.entity_id) IN ({placeholders}))"
        )
        async with self._db_client.read() as cursor:
            await cursor.execute(sql, tuple(entity_ids))
            return await cursor.fetchall()

    async def _load_valuations(
        self, position_ids: set[str], assets: list[GainsAssetFilter]
    ) -> dict[str, list[AssetValuation]]:
        product_types = self._product_types(assets)
        selected_crypto_wallet_ids = self._selected_crypto_wallet_ids(assets)
        position_placeholders = ", ".join("?" for _ in position_ids)
        product_placeholders = ", ".join("?" for _ in product_types)
        columns = (
            _LISTED_COLUMNS
            if all(asset.product_type in _LISTED_TYPES for asset in assets)
            else _VALUATION_COLUMNS
        )
        sql = (
            f"SELECT global_position_id, {_packed(columns)} FROM ("
            + GainsTimelineQueries.GET_ASSET_VALUATIONS_BASE.value
            + f") WHERE global_position_id IN ({position_placeholders})"
            + f" AND product_type IN ({product_placeholders})"
        )
        params = [*position_ids, *product_types]
        valuations: dict[str, list[AssetValuation]] = defaultdict(list)
        async with self._db_client.read() as cursor:
            await cursor.execute(sql, tuple(params))
            rows = await cursor.fetchall()
        for packed_row in rows:
            position_id = packed_row["global_position_id"]
            row = _unpacked(columns, packed_row)
            if row["market_value"] is None or not row["asset_key"]:
                continue
            product_type = ProductType(row["product_type"])
            if product_type in _LISTED_TYPES:
                valuations[position_id].append(
                    self._listed_valuation(product_type, row)
                )
                continue
            wallet_id = (
                UUID(row["wallet_id"])
                if product_type == ProductType.CRYPTO
                and selected_crypto_wallet_ids is not None
                and row["wallet_id"]
                else None
            )
            if (
                product_type == ProductType.CRYPTO
                and selected_crypto_wallet_ids is not None
                and wallet_id not in selected_crypto_wallet_ids
            ):
                continue
            valuations[position_id].append(
                AssetValuation(
                    product_type=product_type,
                    asset_key=row["asset_key"],
                    currency=row["currency"],
                    market_value=Dezimal(row["market_value"]),
                    portfolio_name=row["portfolio_name"] or None,
                    equity_type=EquityType(row["equity_type"])
                    if row["equity_type"]
                    else None,
                    quantity=self._quantity(row),
                    cost_basis=Dezimal(row["cost_basis"])
                    if row["cost_basis"] is not None
                    else None,
                    cost_currency=self._cost_currency(row),
                    interest_rate=Dezimal(row["interest_rate"])
                    if row["interest_rate"] is not None
                    else None,
                    start_date=_parse_date(row["start_date"]),
                    maturity=_parse_date(row["maturity"]),
                    extended_maturity=_parse_date(row["extended_maturity"]),
                    extended_interest_rate=Dezimal(row["extended_interest_rate"])
                    if row["extended_interest_rate"] is not None
                    else None,
                    late_interest_rate=Dezimal(row["late_interest_rate"])
                    if row["late_interest_rate"] is not None
                    else None,
                    commodity_type=CommodityType(row["commodity_type"])
                    if row["commodity_type"] is not None
                    else None,
                    weight=Dezimal(row["weight"])
                    if row["weight"] is not None
                    else None,
                    weight_unit=WeightUnit(row["weight_unit"])
                    if row["weight_unit"] is not None
                    else None,
                    wallet_id=wallet_id,
                    lots=self._commodity_lots(row),
                )
            )
        return {
            position_id: self._merge_market_asset_valuations(position_valuations)
            for position_id, position_valuations in valuations.items()
        }

    @staticmethod
    def _listed_valuation(product_type: ProductType, row) -> AssetValuation:
        return AssetValuation(
            product_type=product_type,
            asset_key=row["asset_key"],
            currency=row["currency"],
            market_value=Dezimal(row["market_value"]),
            portfolio_name=row["portfolio_name"] or None,
            equity_type=EquityType(row["equity_type"]) if row["equity_type"] else None,
            quantity=Dezimal(row["quantity"]) if row["quantity"] is not None else None,
            cost_basis=Dezimal(row["cost_basis"])
            if row["cost_basis"] is not None
            else None,
        )

    @staticmethod
    def _merge_market_asset_valuations(
        valuations: list[AssetValuation],
    ) -> list[AssetValuation]:
        merged: dict[
            tuple[
                ProductType,
                str,
                str,
                Optional[str],
                Optional[EquityType],
                Optional[UUID],
            ],
            AssetValuation,
        ] = {}
        remaining: list[AssetValuation] = []
        for valuation in valuations:
            if valuation.product_type not in _AGGREGATED_MARKET_TYPES:
                remaining.append(valuation)
                continue
            key = (
                valuation.product_type,
                valuation.asset_key,
                valuation.currency,
                valuation.portfolio_name,
                valuation.equity_type,
                valuation.wallet_id,
            )
            previous = merged.get(key)
            if previous is None:
                merged[key] = valuation
                continue
            cost, cost_currency, cost_parts = GainsTimelineSQLRepository._sum_costs(
                previous, valuation
            )
            merged[key] = replace(
                previous,
                market_value=previous.market_value + valuation.market_value,
                quantity=GainsTimelineSQLRepository._sum_optional(
                    previous.quantity, valuation.quantity
                ),
                cost_basis=cost,
                cost_currency=cost_currency,
                cost_parts=cost_parts,
            )
        return [*remaining, *merged.values()]

    @staticmethod
    def _commodity_lots(row) -> tuple[CommodityLot, ...]:
        if row["product_type"] != ProductType.COMMODITY.value:
            return ()
        return (
            CommodityLot(
                weight=to_troy_ounces(
                    Dezimal(row["weight"]), WeightUnit(row["weight_unit"])
                ),
                market_value=Dezimal(row["market_value"]),
                cost_basis=Dezimal(row["cost_basis"])
                if row["cost_basis"] is not None
                else None,
                purchase_date=_parse_date(row["purchase_date"]),
                row_id=row["piece_row_id"],
                piece_key=row["piece_key"],
            ),
        )

    @staticmethod
    def _cost_currency(row) -> Optional[str]:
        cost_currency = row["cost_currency"]
        if (
            row["cost_basis"] is None
            or not cost_currency
            or cost_currency.upper() == (row["currency"] or "").upper()
        ):
            return None
        return cost_currency.upper()

    @staticmethod
    def _sum_costs(
        previous: AssetValuation, current: AssetValuation
    ) -> tuple[Optional[Dezimal], Optional[str], tuple[tuple[str, Dezimal], ...]]:
        """Costs recorded in different currencies are kept apart, to be added up
        once the exchange rates are known."""
        parts: dict[str, Dezimal] = {}
        for valuation in (previous, current):
            known = valuation.cost_parts or (
                ()
                if valuation.cost_basis is None
                else (
                    (
                        valuation.cost_currency or valuation.currency,
                        valuation.cost_basis,
                    ),
                )
            )
            for currency, cost in known:
                parts[currency] = parts.get(currency, Dezimal(0)) + cost
        if len(parts) > 1:
            return None, None, tuple(parts.items())
        for currency, cost in parts.items():
            return cost, currency if currency != previous.currency else None, ()
        return None, None, ()

    @staticmethod
    def _sum_optional(
        previous: Optional[Dezimal], current: Optional[Dezimal]
    ) -> Optional[Dezimal]:
        if previous is None:
            return current
        if current is None:
            return previous
        return previous + current

    @staticmethod
    def _quantity(row) -> Optional[Dezimal]:
        if row["quantity"] is None:
            return None
        quantity = Dezimal(row["quantity"])
        if row["product_type"] != ProductType.COMMODITY.value:
            return quantity
        return to_troy_ounces(quantity, WeightUnit(row["quantity_unit"]))

    @staticmethod
    def _build_batched_snapshots(
        import_rows: list, valuations: dict[str, list[AssetValuation]]
    ) -> list[AssetSnapshot]:
        """Splits each import batch into one snapshot per entity.

        A batch restates every holding of its source, so an entity seen in an
        earlier batch but absent from a later one no longer holds anything.
        """
        imports: dict[str, dict] = {}
        for row in import_rows:
            entry = imports.get(row["import_id"])
            if entry is None:
                entry = {
                    "source": row["source"],
                    "moment": _parse_datetime(row["import_date"]),
                    "positions": defaultdict(list),
                }
                imports[row["import_id"]] = entry
            if row["gp_id"] is not None and row["entity_id"] is not None:
                entry["positions"][row["entity_id"]].append(row["gp_id"])

        known_entities: dict[str, set[str]] = defaultdict(set)
        # saving another entity repeats the last positions of the rest
        saved_on: dict[str, date] = {}
        snapshots: list[AssetSnapshot] = []
        for entry in sorted(imports.values(), key=lambda item: item["moment"]):
            source = entry["source"]
            positions: dict[str, list[str]] = entry["positions"]
            today = entry["moment"].date()
            for entity_id in sorted(known_entities[source] | set(positions)):
                values: list[AssetValuation] = []
                position_ids = positions.get(entity_id, [])
                for position_id in position_ids:
                    values.extend(valuations.get(position_id, []))
                    saved_on.setdefault(position_id, today)
                snapshots.append(
                    AssetSnapshot(
                        holder=_virtual_holder(source, entity_id),
                        moment=entry["moment"],
                        valuations=values,
                        entity_id=entity_id,
                        source=DataSource(source),
                        saved_on=max(
                            (saved_on[position_id] for position_id in position_ids),
                            default=today,
                        ),
                    )
                )
            known_entities[source].update(positions)
        return snapshots

    @staticmethod
    def _selected_crypto_wallet_ids(
        assets: list[GainsAssetFilter],
    ) -> Optional[set[UUID]]:
        crypto_filters = [
            asset for asset in assets if asset.product_type == ProductType.CRYPTO
        ]
        if not crypto_filters or any(not asset.wallet_ids for asset in crypto_filters):
            return None
        return {wallet_id for asset in crypto_filters for wallet_id in asset.wallet_ids}

    @staticmethod
    def _product_types(assets: list[GainsAssetFilter]) -> list[str]:
        return sorted({asset.product_type.value for asset in assets})

    @staticmethod
    def _deduplicate_factoring_flows(flows: list[GainsFlow]) -> list[GainsFlow]:
        unique_flows: list[GainsFlow] = []
        seen: set[tuple] = set()
        for flow in flows:
            if flow.product_type != ProductType.FACTORING or not _is_account_holder(
                flow.holder
            ):
                unique_flows.append(flow)
                continue
            fingerprint = (
                flow.holder,
                flow.asset_key,
                flow.moment,
                flow.transaction_type,
                flow.amount,
                flow.currency,
                flow.quantity,
                flow.net_amount,
                flow.fees,
                flow.retentions,
            )
            if fingerprint not in seen:
                seen.add(fingerprint)
                unique_flows.append(flow)
        return unique_flows
