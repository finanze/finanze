from dataclasses import dataclass
from datetime import date, datetime, time
from typing import Callable, Optional, Union
from uuid import UUID, uuid4

from dateutil.tz import tzlocal

from application.ports.networth_timeline_port import NetworthTimelinePort
from application.ports.position_port import PositionPort
from application.ports.transaction_port import TransactionPort
from application.ports.virtual_import_registry import VirtualImportRegistry
from application.use_cases.manual_transaction_common import (
    ManualTransactionVirtualImportHelper,
)
from domain.dezimal import Dezimal
from domain.entity import Entity
from domain.fetch_record import DataSource
from domain.global_position import (
    Deposit,
    GlobalPosition,
    ManualTransactionChanges,
    ProductType,
)
from domain.manual_deposit import (
    DEPOSIT_TX_REF_PREFIX,
    DepositTerms,
    match_deposit,
)
from domain.transactions import DepositTx, Transactions, TxType, compute_net_amount


def deposit_tx_ref() -> str:
    return f"{DEPOSIT_TX_REF_PREFIX}{uuid4().hex}"


def local_day(moment: datetime) -> date:
    if moment.tzinfo is None:
        return moment.date()
    return moment.astimezone(tzlocal()).date()


def local_midnight(day: date) -> datetime:
    return datetime.combine(day, time.min, tzinfo=tzlocal())


def manual_deposits(position: Optional[GlobalPosition]) -> list[Deposit]:
    if position is None:
        return []
    container = position.products.get(ProductType.DEPOSIT)
    return list(getattr(container, "entries", None) or [])


def _terms(deposit: Deposit) -> DepositTerms:
    return DepositTerms(
        key=str(id(deposit)),
        source=DataSource.MANUAL.value,
        creation=local_day(deposit.creation),
        maturity=deposit.maturity,
        amount=deposit.amount,
        interest_rate=deposit.interest_rate,
    )


def _key_fields(deposit: Deposit) -> tuple:
    return (
        local_day(deposit.creation),
        deposit.maturity,
        deposit.amount,
        deposit.currency,
    )


@dataclass
class _DepositEdit:
    previous: Optional[Deposit]
    current: Deposit


class ManualDepositLedger:
    """Keeps the transactions of hand-entered deposits in step with them.

    Deposits have no record of their own besides the manual snapshots, whose
    entry ids change on every save, so the investment recorded for a deposit is
    the hand-entered deposit leg of its entity, currency, creation day and
    amount. Saves pair each entry with the one it replaces through the id the
    client sent back.
    """

    def __init__(
        self,
        transaction_port: TransactionPort,
        virtual_import_registry: VirtualImportRegistry,
        position_port: Optional[PositionPort] = None,
        networth_timeline_port: Optional[NetworthTimelinePort] = None,
    ):
        self._transaction_port = transaction_port
        self._tx_helper = ManualTransactionVirtualImportHelper(virtual_import_registry)
        self._position_port = position_port
        self._networth_timeline_port = networth_timeline_port

    async def deposit_transactions(self, entity_id: UUID) -> list[DepositTx]:
        stored = await self._transaction_port.get_by_entity_and_source(
            entity_id, DataSource.MANUAL
        )
        return [
            tx
            for tx in stored.investment or []
            if isinstance(tx, DepositTx) and tx.product_type == ProductType.DEPOSIT
        ]

    @staticmethod
    def investment_of(
        deposit: Deposit,
        transactions: list[DepositTx],
        claimed: Optional[set[UUID]] = None,
    ) -> Optional[DepositTx]:
        claimed = claimed or set()
        day = local_day(deposit.creation)
        candidates = [
            tx
            for tx in transactions
            if tx.type == TxType.INVESTMENT
            and tx.id not in claimed
            and tx.currency == deposit.currency
            and tx.amount == deposit.amount
            and local_day(tx.date) == day
        ]
        if not candidates:
            return None
        return min(
            candidates,
            key=lambda tx: (
                not tx.ref.startswith(DEPOSIT_TX_REF_PREFIX),
                tx.name != deposit.name,
            ),
        )

    @classmethod
    def linked_transactions(
        cls,
        deposit: Deposit,
        deposits: list[Deposit],
        transactions: list[DepositTx],
    ) -> list[DepositTx]:
        """The deposit legs the gains timeline reconciles with this deposit."""
        terms = {id(item): _terms(item) for item in deposits}
        linked: list[DepositTx] = []
        claimed: set[UUID] = set()
        for item in sorted(deposits, key=lambda d: d is not deposit):
            investment = cls.investment_of(item, transactions, claimed)
            if investment is not None:
                claimed.add(investment.id)
                if item is deposit:
                    linked.append(investment)
        for tx in transactions:
            if tx.type not in (TxType.REPAYMENT, TxType.INTEREST):
                continue
            same_currency = [
                terms[id(item)] for item in deposits if item.currency == tx.currency
            ]
            matched = match_deposit(
                same_currency,
                tx.type,
                local_day(tx.date),
                tx.amount,
                DataSource.MANUAL.value,
            )
            if matched is not None and matched.key == str(id(deposit)):
                linked.append(tx)
        return sorted(linked, key=lambda tx: tx.date)

    @staticmethod
    def pair_edits(
        previous_position: Optional[GlobalPosition], position: GlobalPosition
    ) -> tuple[list[_DepositEdit], list[Deposit]]:
        """Pairs each saved deposit with the stored one it replaces, before the
        snapshot gets new entry ids. Returns the edits and the removed ones."""
        previous = manual_deposits(previous_position)
        remaining = {id(deposit): deposit for deposit in previous}
        by_id = {deposit.id: deposit for deposit in previous if deposit.id}
        edits: list[_DepositEdit] = []
        unpaired: list[Deposit] = []
        for deposit in manual_deposits(position):
            match = by_id.get(deposit.id) if deposit.id else None
            if match is not None and id(match) in remaining:
                del remaining[id(match)]
                edits.append(_DepositEdit(match, deposit))
            else:
                unpaired.append(deposit)
        for deposit in unpaired:
            # a client that has not seen the last save sends a stale id
            match = next(
                (
                    item
                    for item in remaining.values()
                    if _key_fields(item) == _key_fields(deposit)
                ),
                None,
            )
            if match is not None:
                del remaining[id(match)]
            edits.append(_DepositEdit(match, deposit))
        return edits, list(remaining.values())

    async def sync(
        self,
        entity: Entity,
        edits: list[_DepositEdit],
        removed: list[Deposit],
        create_investment_txs: Union[bool, Callable[[Deposit], bool]],
        discard_transactions_of: set[UUID],
        added_by_mistake: Optional[set[UUID]] = None,
    ) -> ManualTransactionChanges:
        changes = ManualTransactionChanges.empty()
        if not edits and not removed:
            return changes
        transactions = await self.deposit_transactions(entity.id)
        claimed: set[UUID] = set()
        previous_deposits = [edit.previous for edit in edits if edit.previous] + list(
            removed
        )

        for deposit in removed:
            if deposit.id not in discard_transactions_of:
                continue
            for tx in self.linked_transactions(
                deposit, previous_deposits, transactions
            ):
                if tx.id in claimed:
                    continue
                claimed.add(tx.id)
                await self._transaction_port.delete_by_id(tx.id)
                changes.deleted.append(tx.id)

        for edit in edits:
            if edit.previous is None:
                continue
            investment = self.investment_of(edit.previous, transactions, claimed)
            if investment is None:
                continue
            claimed.add(investment.id)
            if self._investment_follows(investment, edit.current):
                continue
            await self._transaction_port.delete_by_id(investment.id)
            updated = self._investment_tx(
                entity,
                edit.current,
                tx_id=investment.id,
                ref=investment.ref,
                moment=self._moved_moment(investment.date, edit.current),
            )
            await self._transaction_port.save(Transactions(investment=[updated]))
            changes.updated.append(updated.id)

        creates = (
            create_investment_txs
            if callable(create_investment_txs)
            else lambda _: bool(create_investment_txs)
        )
        created = [
            self._investment_tx(entity, edit.current)
            for edit in edits
            if edit.previous is None
            and creates(edit.current)
            and self.investment_of(edit.current, transactions, claimed) is None
        ]
        if created:
            await self._transaction_port.save(Transactions(investment=created))
            changes.created.extend(tx.id for tx in created)

        await self._correct_history(entity, edits, removed, added_by_mistake or set())
        if changes.created or changes.updated or changes.deleted:
            await self.refresh_imports(entity.id)
        return changes

    async def refresh_imports(self, entity_id: UUID):
        stored = await self._transaction_port.get_by_entity_and_source(
            entity_id, DataSource.MANUAL
        )
        await self._tx_helper.refresh(
            entity_id,
            has_transactions=bool((stored.account or []) + (stored.investment or [])),
        )

    async def _correct_history(
        self,
        entity: Entity,
        edits: list[_DepositEdit],
        removed: list[Deposit],
        added_by_mistake: set[UUID],
    ):
        if self._position_port is None:
            return
        previous_keys = [
            _key_fields(edit.previous) for edit in edits if edit.previous is not None
        ] + [_key_fields(deposit) for deposit in removed]
        corrected = False
        for deposit in removed:
            # twins cannot be told apart in the earlier snapshots
            if deposit.id not in added_by_mistake or (
                previous_keys.count(_key_fields(deposit)) > 1
            ):
                continue
            await self._position_port.delete_manual_deposit_history(entity.id, deposit)
            corrected = True
        for edit in edits:
            if edit.previous is None:
                continue
            key = _key_fields(edit.previous)
            if key == _key_fields(edit.current) or previous_keys.count(key) > 1:
                continue
            await self._position_port.correct_manual_deposit_history(
                entity.id, edit.previous, edit.current
            )
            corrected = True
        if corrected and self._networth_timeline_port is not None:
            await self._networth_timeline_port.invalidate()

    @staticmethod
    def _investment_follows(tx: DepositTx, deposit: Deposit) -> bool:
        return (
            tx.amount == deposit.amount
            and tx.currency == deposit.currency
            and tx.name == deposit.name
            and local_day(tx.date) == local_day(deposit.creation)
        )

    @staticmethod
    def _moved_moment(moment: datetime, deposit: Deposit) -> datetime:
        day = local_day(deposit.creation)
        if local_day(moment) == day:
            return moment
        return local_midnight(day)

    @classmethod
    def _investment_tx(
        cls,
        entity: Entity,
        deposit: Deposit,
        tx_id: Optional[UUID] = None,
        ref: Optional[str] = None,
        moment: Optional[datetime] = None,
    ) -> DepositTx:
        return cls.deposit_tx(
            entity,
            deposit,
            TxType.INVESTMENT,
            deposit.amount,
            moment or local_midnight(local_day(deposit.creation)),
            tx_id=tx_id,
            ref=ref,
        )

    @staticmethod
    def deposit_tx(
        entity: Entity,
        deposit: Deposit,
        tx_type: TxType,
        amount: Dezimal,
        moment: datetime,
        retentions: Dezimal = Dezimal(0),
        tx_id: Optional[UUID] = None,
        ref: Optional[str] = None,
    ) -> DepositTx:
        tx = DepositTx(
            id=tx_id or uuid4(),
            ref=ref or deposit_tx_ref(),
            name=deposit.name,
            amount=amount,
            currency=deposit.currency,
            type=tx_type,
            date=moment,
            entity=entity,
            source=DataSource.MANUAL,
            product_type=ProductType.DEPOSIT,
            fees=Dezimal(0),
            retentions=retentions,
        )
        tx.net_amount = compute_net_amount(tx)
        return tx
