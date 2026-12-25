import json
from datetime import date
from uuid import uuid4

from application.ports.instrument_price_history_port import (
    InstrumentPriceHistoryPort,
    KnownPrices,
)
from domain.dezimal import Dezimal
from domain.instrument_history import InstrumentPricePoint, InstrumentSplit
from infrastructure.repository.db.client import DBClient, DBCursor

_ROWS_PER_INSERT = 100
_KEYS_PER_QUERY = 500


class InstrumentPriceHistorySQLRepository(InstrumentPriceHistoryPort):
    def __init__(self, client: DBClient):
        self._db_client = client

    async def get_known(self, instrument_keys: list[str]) -> dict[str, KnownPrices]:
        known = {key: KnownPrices() for key in instrument_keys}
        for start in range(0, len(instrument_keys), _KEYS_PER_QUERY):
            await self._read_known(
                known, instrument_keys[start : start + _KEYS_PER_QUERY]
            )
        return known

    async def _read_known(
        self, known: dict[str, KnownPrices], instrument_keys: list[str]
    ) -> None:
        keys = f"instrument_key IN ({', '.join('?' for _ in instrument_keys)})"

        async def rows_of(sql: str) -> list:
            async with self._db_client.read() as cursor:
                await cursor.execute(sql, tuple(instrument_keys))
                return await cursor.fetchall()

        for row in await rows_of(
            "SELECT instrument_key, currency, source, "
            "json_group_array(json_array(date, price)) AS points "
            f"FROM instrument_price_history WHERE {keys} "
            "GROUP BY instrument_key, currency, source"
        ):
            known[row["instrument_key"]].points.extend(
                InstrumentPricePoint(
                    date=date.fromisoformat(day),
                    price=Dezimal(price),
                    currency=row["currency"],
                    source=row["source"],
                )
                for day, price in json.loads(row["points"])
            )
        for key in instrument_keys:
            known[key].points.sort(key=lambda point: point.date)
        for row in await rows_of(
            f"SELECT instrument_key, symbol, source FROM instrument_symbol_map WHERE {keys}"
        ):
            known[row["instrument_key"]].symbol = (row["symbol"], row["source"])
        for row in await rows_of(
            "SELECT instrument_key, json_group_array(gap_date) AS days "
            f"FROM instrument_price_gap WHERE {keys} GROUP BY instrument_key"
        ):
            known[row["instrument_key"]].empty_days = {
                date.fromisoformat(day) for day in json.loads(row["days"])
            }
        for row in await rows_of(
            f"SELECT instrument_key FROM instrument_no_result WHERE {keys}"
        ):
            known[row["instrument_key"]].no_result = True
        for row in await rows_of(
            "SELECT instrument_key, date, ratio FROM instrument_split_cache "
            f"WHERE {keys} ORDER BY date ASC"
        ):
            known[row["instrument_key"]].splits.append(
                InstrumentSplit(
                    date=date.fromisoformat(row["date"]), ratio=Dezimal(row["ratio"])
                )
            )
        for row in await rows_of(
            "SELECT instrument_key, checked_from, checked_to "
            "FROM instrument_split_checked "
            f"WHERE {keys} AND checked_at >= datetime('now', '-7 days')"
        ):
            known[row["instrument_key"]].splits_checked = tuple(
                date.fromisoformat(day) if day else None
                for day in (row["checked_from"], row["checked_to"])
            )

    async def get_history(
        self, instrument_key: str, from_date: date, to_date: date
    ) -> list[InstrumentPricePoint]:
        sql = (
            "SELECT date, price, currency, source FROM instrument_price_history "
            "WHERE instrument_key = ? AND date >= ? AND date <= ? ORDER BY date ASC"
        )
        async with self._db_client.read() as cursor:
            await cursor.execute(
                sql, (instrument_key, from_date.isoformat(), to_date.isoformat())
            )
            rows = await cursor.fetchall()
        return [
            InstrumentPricePoint(
                date=date.fromisoformat(row["date"]),
                price=Dezimal(row["price"]),
                currency=row["currency"],
                source=row["source"],
            )
            for row in rows
        ]

    async def upsert(
        self,
        instrument_key: str,
        points: list[InstrumentPricePoint],
        source: str,
    ) -> None:
        if not points:
            return
        async with self._db_client.tx(skip_last_update=True) as cursor:
            await self._insert_rows(
                cursor,
                "INSERT INTO instrument_price_history "
                "(id, instrument_key, date, price, currency, source, created_at)",
                "(?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)",
                "ON CONFLICT (instrument_key, date) DO UPDATE SET "
                "price = excluded.price, currency = excluded.currency, "
                "source = excluded.source",
                [
                    (
                        str(uuid4()),
                        instrument_key,
                        point.date.isoformat(),
                        str(point.price),
                        point.currency,
                        source,
                    )
                    for point in points
                ],
            )

    @staticmethod
    async def _insert_rows(
        cursor: DBCursor, insert: str, row: str, on_conflict: str, rows: list[tuple]
    ) -> None:
        # every statement crosses the native bridge on mobile
        for start in range(0, len(rows), _ROWS_PER_INSERT):
            batch = rows[start : start + _ROWS_PER_INSERT]
            await cursor.execute(
                f"{insert} VALUES {', '.join([row] * len(batch))} {on_conflict}",
                tuple(value for values in batch for value in values),
            )

    async def get_covered_range(self, instrument_key: str) -> tuple[date, date] | None:
        sql = (
            "SELECT MIN(date) AS first_day, MAX(date) AS last_day "
            "FROM instrument_price_history WHERE instrument_key = ?"
        )
        async with self._db_client.read() as cursor:
            await cursor.execute(sql, (instrument_key,))
            row = await cursor.fetchone()
        if not row or row["first_day"] is None:
            return None
        return date.fromisoformat(row["first_day"]), date.fromisoformat(row["last_day"])

    async def get_resolved_symbol(self, instrument_key: str) -> tuple[str, str] | None:
        sql = (
            "SELECT symbol, source FROM instrument_symbol_map WHERE instrument_key = ?"
        )
        async with self._db_client.read() as cursor:
            await cursor.execute(sql, (instrument_key,))
            row = await cursor.fetchone()
        return (row["symbol"], row["source"]) if row else None

    async def save_resolved_symbol(
        self, instrument_key: str, symbol: str, source: str
    ) -> None:
        sql = (
            "INSERT INTO instrument_symbol_map "
            "(id, instrument_key, symbol, source, resolved_at) "
            "VALUES (?, ?, ?, ?, CURRENT_TIMESTAMP) "
            "ON CONFLICT (instrument_key) DO UPDATE SET "
            "symbol = excluded.symbol, source = excluded.source, "
            "resolved_at = CURRENT_TIMESTAMP"
        )
        async with self._db_client.tx(skip_last_update=True) as cursor:
            await cursor.execute(sql, (str(uuid4()), instrument_key, symbol, source))

    async def get_splits(self, instrument_key: str) -> list:
        from domain.instrument_history import InstrumentSplit

        sql = (
            "SELECT date, ratio FROM instrument_split_cache "
            "WHERE instrument_key = ? ORDER BY date ASC"
        )
        async with self._db_client.read() as cursor:
            await cursor.execute(sql, (instrument_key,))
            rows = await cursor.fetchall()
        return [
            InstrumentSplit(
                date=date.fromisoformat(row["date"]), ratio=Dezimal(row["ratio"])
            )
            for row in rows
        ]

    async def save_splits(self, instrument_key: str, splits: list) -> None:
        sql = (
            "INSERT INTO instrument_split_cache "
            "(id, instrument_key, date, ratio) VALUES (?, ?, ?, ?) "
            "ON CONFLICT (instrument_key, date) DO UPDATE SET ratio = excluded.ratio"
        )
        async with self._db_client.tx(skip_last_update=True) as cursor:
            for split in splits:
                await cursor.execute(
                    sql,
                    (
                        str(uuid4()),
                        instrument_key,
                        split.date.isoformat(),
                        str(split.ratio),
                    ),
                )

    async def forget_prices_before_split(
        self, instrument_key: str, split_day: date
    ) -> None:
        before_split = (instrument_key, split_day.isoformat())
        # all or none, as only what is missing at either end is asked for again
        sql = (
            "DELETE FROM instrument_price_history "
            "WHERE instrument_key = ? AND date < ? AND ("
            "SELECT MIN(created_at) FROM instrument_price_history "
            "WHERE instrument_key = ? AND date < ?"
            ") < date(?, '+1 day')"
        )
        async with self._db_client.tx(skip_last_update=True) as cursor:
            await cursor.execute(
                sql, (*before_split, *before_split, split_day.isoformat())
            )

    async def is_splits_checked(
        self,
        instrument_key: str,
        from_date: date | None = None,
        to_date: date | None = None,
    ) -> bool:
        sql = (
            "SELECT 1 FROM instrument_split_checked WHERE instrument_key = ? "
            "AND checked_at >= datetime('now', '-7 days')"
        )
        params = [instrument_key]
        if from_date is not None:
            sql += " AND checked_from <= ?"
            params.append(from_date.isoformat())
        if to_date is not None:
            sql += " AND checked_to >= ?"
            params.append(to_date.isoformat())
        async with self._db_client.read() as cursor:
            await cursor.execute(sql, tuple(params))
            return await cursor.fetchone() is not None

    async def mark_splits_checked(
        self,
        instrument_key: str,
        from_date: date | None = None,
        to_date: date | None = None,
    ) -> None:
        # past splits do not change, so a contiguous earlier check stays valid
        contiguous = (
            "excluded.checked_from IS NOT NULL AND excluded.checked_to IS NOT NULL "
            "AND instrument_split_checked.checked_from IS NOT NULL "
            "AND instrument_split_checked.checked_to IS NOT NULL "
            "AND excluded.checked_from "
            "<= date(instrument_split_checked.checked_to, '+1 day') "
            "AND instrument_split_checked.checked_from "
            "<= date(excluded.checked_to, '+1 day')"
        )
        sql = (
            "INSERT INTO instrument_split_checked "
            "(id, instrument_key, checked_at, checked_from, checked_to) "
            "VALUES (?, ?, CURRENT_TIMESTAMP, ?, ?) "
            "ON CONFLICT (instrument_key) DO UPDATE SET "
            "checked_at = CURRENT_TIMESTAMP, "
            f"checked_from = CASE WHEN {contiguous} "
            "THEN MIN(instrument_split_checked.checked_from, excluded.checked_from) "
            "ELSE excluded.checked_from END, "
            f"checked_to = CASE WHEN {contiguous} "
            "THEN MAX(instrument_split_checked.checked_to, excluded.checked_to) "
            "ELSE excluded.checked_to END"
        )
        async with self._db_client.tx(skip_last_update=True) as cursor:
            await cursor.execute(
                sql,
                (
                    str(uuid4()),
                    instrument_key,
                    from_date.isoformat() if from_date is not None else None,
                    to_date.isoformat() if to_date is not None else None,
                ),
            )

    async def get_empty_gap_days(
        self, instrument_key: str, from_date: date, to_date: date
    ) -> set[date]:
        sql = (
            "SELECT gap_date FROM instrument_price_gap "
            "WHERE instrument_key = ? AND gap_date >= ? AND gap_date <= ?"
        )
        async with self._db_client.read() as cursor:
            await cursor.execute(
                sql, (instrument_key, from_date.isoformat(), to_date.isoformat())
            )
            rows = await cursor.fetchall()
        return {date.fromisoformat(row["gap_date"]) for row in rows}

    async def mark_empty_gap_days(self, instrument_key: str, days: list[date]) -> None:
        if not days:
            return
        async with self._db_client.tx(skip_last_update=True) as cursor:
            await self._insert_rows(
                cursor,
                "INSERT INTO instrument_price_gap (id, instrument_key, gap_date)",
                "(?, ?, ?)",
                "ON CONFLICT (instrument_key, gap_date) DO NOTHING",
                [(str(uuid4()), instrument_key, day.isoformat()) for day in days],
            )

    async def is_no_result(self, instrument_key: str) -> bool:
        sql = "SELECT 1 FROM instrument_no_result WHERE instrument_key = ?"
        async with self._db_client.read() as cursor:
            await cursor.execute(sql, (instrument_key,))
            return await cursor.fetchone() is not None

    async def mark_no_result(self, instrument_key: str) -> None:
        sql = (
            "INSERT INTO instrument_no_result (id, instrument_key, marked_at) "
            "VALUES (?, ?, CURRENT_TIMESTAMP) "
            "ON CONFLICT (instrument_key) DO NOTHING"
        )
        async with self._db_client.tx(skip_last_update=True) as cursor:
            await cursor.execute(sql, (str(uuid4()), instrument_key))
