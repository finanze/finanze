"""What a user can do with an investment over time, in any order: whatever the
order, nothing entered by hand disappears and the charts add up."""

import random
from datetime import date, datetime, timedelta
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from dateutil.tz import tzlocal

from application.use_cases.get_networth_timeline import GetNetworthTimelineImpl
from domain.dezimal import Dezimal
from domain.entity_account import EntityAccount
from domain.fetch_record import DataSource
from domain.global_position import (
    AlternativeInvestments,
    AlternativeState,
    AlternativeStructure,
    GlobalPosition,
    ProductType,
)
from domain.historic import (
    HistoricQueryRequest,
    HistoricState,
    UnsettleManualInvestmentRequest,
)
from domain.native_entities import SEGO
from domain.networth_timeline import NetworthTimelineQuery
from domain.transactions import Transactions, TxType
from infrastructure.repository.entity_account.entity_account_repository import (
    EntityAccountRepository,
)

from .test_manual_alternatives_flow import _at, _loan, _stake, env  # noqa: F401
from .test_synced_alternatives import _detail, _tx

CLOSED = (HistoricState.COMPLETED.value, HistoricState.DEFAULTED.value)


@pytest.fixture(params=["own entity", "entity never connected"])
def owner(env, request):  # noqa: F811
    """An entity that Finanze can connect to also takes investments by hand."""
    if request.param == "entity never connected":
        env.entity_id = SEGO.id
    return env


def _as_sent(entry, **changes):
    return {
        "id": str(entry.id),
        "key": entry.key,
        "name": entry.name,
        "structure": entry.structure.value,
        "category": entry.category,
        "state": entry.state.value,
        "amount": entry.amount,
        "pending_amount": entry.pending_amount,
        "currency": entry.currency,
        "start": entry.start.date().isoformat(),
        "interest_rate": entry.interest_rate,
        "maturity": entry.maturity.isoformat() if entry.maturity else None,
        **changes,
    }


async def _add(env, sent):  # noqa: F811
    held = await env.entries() if env.entity_id and await _has_position(env) else []
    await env.write(*[_as_sent(entry) for entry in held], sent)
    known = {entry.key for entry in held}
    [added] = [entry for entry in await env.entries() if entry.key not in known]
    return added.key


async def _has_position(env):  # noqa: F811
    imports = await env.imports.get_last_import_records()
    return any(record.entity_id == env.entity_id for record in imports)


async def _held(env, key):  # noqa: F811
    return next((entry for entry in await env.entries() if entry.key == key), None)


async def _records(env):  # noqa: F811
    result = await env.get_historic.execute(HistoricQueryRequest(limit=100))
    return {entry.manual_key.partition(":")[2]: entry for entry in result.entries}


async def _undo(env, key):  # noqa: F811
    record = (await _records(env))[key]
    await env.unsettle.execute(UnsettleManualInvestmentRequest(entry_id=record.id))


async def _gains(env, day):  # noqa: F811
    """What is held and what was earned at the end of a day."""
    points = await env.gains()
    last = points[max(known for known in points if known <= day)]
    return last.value, last.gain


async def _networth(env, day):  # noqa: F811
    timeline = await GetNetworthTimelineImpl(
        env.networth,
        AsyncMock(get=AsyncMock(return_value={"EUR": {}})),
        env.entities,
        AsyncMock(get_all=AsyncMock(return_value=[])),
        AsyncMock(),
    ).execute(NetworthTimelineQuery())
    points = [point for point in timeline.points if point.date <= day]
    last = max(points, key=lambda point: point.date)
    return last.breakdown.get(ProductType.ALTERNATIVE.value, Dezimal(0))


class TestOneInvestment:
    @pytest.mark.asyncio
    async def test_valued_sold_in_part_and_lost(self, owner):
        env = owner  # noqa: F811
        env.at(_at(2026, 3, 1))
        key = await _add(env, _stake(start="2026-02-01"))
        await env.value(key, date(2026, 3, 1), 1500)
        await env.sell_part(
            await env.entry(), _at(2026, 3, 1), amount=Dezimal(600), fees=Dezimal(5)
        )
        stake = await env.entry()
        assert stake.state == AlternativeState.PARTIALLY_SOLD
        assert (stake.pending_amount, stake.market_value) == (400, 900)

        await env.sell(stake, _at(2026, 3, 1), proceeds=Dezimal(0))

        assert await env.entries() == []
        record = (await _records(env))[key]
        assert record.state == HistoricState.DEFAULTED.value
        assert (record.invested, record.net_return) == (1000, 595)
        assert await _gains(env, date(2026, 3, 2)) == (0, -405)

        await _undo(env, key)

        stake = await env.entry()
        assert stake.state == AlternativeState.PARTIALLY_SOLD
        assert (stake.pending_amount, stake.market_value) == (400, 900)
        assert (await _records(env))[key].effective_maturity is None
        assert await _gains(env, date(2026, 3, 2)) == (900, 495)
        assert await _networth(env, date(2026, 3, 2)) == 900

    @pytest.mark.asyncio
    async def test_an_ending_told_late_is_shown_on_its_day(self, owner):
        env = owner  # noqa: F811
        env.at(_at(2026, 3, 1))
        key = await _add(env, _stake(start="2026-02-01"))
        for day in (5, 10):
            env.at(_at(2026, 3, day))
            await env.write(_as_sent(await env.entry()))
        env.at(_at(2026, 3, 20))

        await env.sell(await env.entry(), _at(2026, 3, 4), proceeds=Dezimal(0))

        assert await _gains(env, date(2026, 3, 3)) == (1000, 0)
        assert await _gains(env, date(2026, 3, 4)) == (0, -1000)
        assert await _networth(env, date(2026, 3, 4)) == 1000
        assert await _networth(env, date(2026, 3, 5)) == 0

        env.at(_at(2026, 3, 25))
        await _undo(env, key)

        for day in (4, 10, 21, 26):
            assert await _gains(env, date(2026, 3, day)) == (1000, 0)
            assert await _networth(env, date(2026, 3, day)) == 1000

    @pytest.mark.asyncio
    async def test_a_partial_sale_told_late_lowers_what_was_held_since(self, env):  # noqa: F811
        env.at(_at(2026, 3, 1))
        key = await _add(env, _stake(start="2026-02-01"))
        env.at(_at(2026, 3, 10))
        await env.write(_as_sent(await env.entry()))
        env.at(_at(2026, 3, 20))

        await env.sell_part(await _held(env, key), _at(2026, 3, 5), amount=Dezimal(300))

        assert await _networth(env, date(2026, 3, 4)) == 1000
        assert await _networth(env, date(2026, 3, 10)) == 700
        for day, held in ((4, 1000), (10, 700), (20, 700)):
            assert await _gains(env, date(2026, 3, day)) == (held, 0), day

    @pytest.mark.asyncio
    async def test_a_valuation_of_a_past_day_changes_both_charts(self, env):  # noqa: F811
        env.at(_at(2026, 3, 1))
        key = await _add(env, _stake(start="2026-02-01"))
        for day in (5, 10):
            env.at(_at(2026, 3, day))
            await env.write(_as_sent(await env.entry()))
        assert await _networth(env, date(2026, 3, 10)) == 1000

        await env.value(key, date(2026, 3, 4), 1600)

        assert await _networth(env, date(2026, 3, 4)) == 1000
        assert await _networth(env, date(2026, 3, 5)) == 1600
        assert await _gains(env, date(2026, 3, 5)) == (1600, 600)

    @pytest.mark.asyncio
    async def test_the_value_of_what_is_kept_counts_over_an_older_valuation(
        self,
        env,  # noqa: F811
    ):
        env.at(_at(2026, 3, 20))
        key = await _add(env, _stake(start="2026-02-01"))
        await env.value(key, date(2026, 3, 15), 2000)

        await env.sell_part(
            await env.entry(),
            _at(2026, 3, 10),
            amount=Dezimal(500),
            remaining_value=Dezimal(1200),
        )

        assert (await env.entry()).market_value == 1200
        assert [(v.date, v.value) for v in (await env.entry()).valuations] == [
            (date(2026, 3, 15), 2000),
            (date(2026, 3, 20), 1200),
        ]

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "bought, ended",
        [
            ("2024-02-01", _at(2025, 6, 1)),
            ("2024-02-01", _at(2026, 3, 1)),
            ("2026-03-01", _at(2026, 3, 1)),
        ],
    )
    @pytest.mark.parametrize("proceeds, gain", [(0, -1000), (2500, 1500)])
    async def test_written_down_when_it_was_already_over(
        self, owner, bought, ended, proceeds, gain
    ):
        env = owner  # noqa: F811
        env.at(_at(2026, 3, 1))
        key = await _add(env, _stake(start=bought))

        await env.sell(await env.entry(), ended, proceeds=Dezimal(proceeds))

        assert (await _records(env))[key].state in CLOSED
        assert await _gains(env, ended.date()) == (0, gain)
        assert await _gains(env, date(2026, 3, 10)) == (0, gain)
        if date.fromisoformat(bought) < ended.date():
            before = ended.date() - timedelta(days=1)
            assert await _gains(env, before) == (1000, 0)

    @pytest.mark.asyncio
    async def test_fixing_a_mistake_the_same_day_also_fixes_the_purchase(self, env):  # noqa: F811
        env.at(_at(2026, 3, 1))
        await _add(env, _stake(start="2026-02-01"))

        await env.write(
            _as_sent(
                await env.entry(),
                name="Acme Rockets",
                amount=1200,
                pending_amount=1200,
                start="2026-02-10",
            )
        )

        assert await env.txs() == [(date(2026, 2, 10), TxType.INVESTMENT, 1200)]
        [purchase] = (await env.transactions.get_by_entity(env.entity_id)).investment
        assert purchase.name == "Acme Rockets"
        assert await _gains(env, date(2026, 3, 5)) == (1200, 0)

    @pytest.mark.asyncio
    async def test_a_larger_amount_later_on_is_more_capital(self, env):  # noqa: F811
        env.at(_at(2026, 3, 1))
        await _add(env, _stake(start="2026-02-01"))
        env.at(_at(2026, 3, 10))

        await env.write(_as_sent(await env.entry(), amount=1200, pending_amount=1200))

        assert await env.txs() == [(date(2026, 2, 1), TxType.INVESTMENT, 1000)]
        assert await _gains(env, date(2026, 3, 9)) == (1000, 0)
        assert await _gains(env, date(2026, 3, 10)) == (1200, 0)

    @pytest.mark.asyncio
    async def test_a_purchase_changed_by_hand_is_left_alone(self, env):  # noqa: F811
        env.at(_at(2026, 3, 1))
        await _add(env, _stake(start="2026-02-01"))
        [purchase] = (await env.transactions.get_by_entity(env.entity_id)).investment
        purchase.amount = Dezimal(990)
        purchase.name = "First round"
        record = await env.historic_entry()
        await env.transactions.delete_by_id(purchase.id)
        await env.transactions.save(Transactions(investment=[purchase]))
        stored = await env.historic.get_by_id(record.id, fetch_related_txs=True)
        stored.related_txs = [purchase]
        await env.historic.upsert(stored)

        await env.write(
            _as_sent(await env.entry(), name="Acme 2", amount=1200, pending_amount=1200)
        )

        [kept] = (await env.transactions.get_by_entity(env.entity_id)).investment
        assert (kept.name, kept.amount) == ("First round", 990)


class TestLoans:
    @pytest.mark.asyncio
    async def test_the_last_interest_of_a_lost_loan_counts(self, owner):
        env = owner  # noqa: F811
        env.at(_at(2026, 3, 1))
        key = await _add(env, _loan(start="2026-02-01"))
        env.at(_at(2026, 3, 10))

        await env.sell(
            await env.entry(),
            _at(2026, 3, 10),
            interests=Dezimal(40),
            pending_capital=Dezimal(500),
        )

        assert (await _records(env))[key].state == HistoricState.DEFAULTED.value
        assert await _gains(env, date(2026, 3, 10)) == (0, -460)

    @pytest.mark.asyncio
    async def test_the_last_interest_counts_when_all_had_come_back(self, env):  # noqa: F811
        env.at(_at(2026, 3, 1))
        await _add(env, _loan(start="2026-02-01"))
        env.at(_at(2026, 3, 5))
        await env.sell_part(await env.entry(), _at(2026, 3, 5), amount=Dezimal(500))
        assert (await env.entry()).pending_amount == 0
        env.at(_at(2026, 3, 10))

        await env.sell(await env.entry(), _at(2026, 3, 10), interests=Dezimal(40))

        assert await _gains(env, date(2026, 3, 9)) == (0, 0)
        assert await _gains(env, date(2026, 3, 10)) == (0, 40)

    @pytest.mark.asyncio
    async def test_paid_back_in_part_the_day_it_was_lent(self, env):  # noqa: F811
        env.at(_at(2026, 3, 1))
        await _add(env, _loan(start="2026-03-01"))

        await env.sell_part(
            await env.entry(),
            _at(2026, 3, 1),
            amount=Dezimal(200),
            interests=Dezimal(15),
        )

        assert await _gains(env, date(2026, 3, 2)) == (300, 15)


class TestSeveralInvestments:
    @pytest.mark.asyncio
    async def test_two_rounds_of_the_same_company_are_told_apart(self, owner):
        env = owner  # noqa: F811
        env.at(_at(2026, 3, 1))
        first = await _add(env, _stake(start="2025-02-01"))
        second = await _add(env, _stake(start="2026-02-01", amount=300))
        await env.value(second, date(2026, 3, 1), 450)
        env.at(_at(2026, 3, 10))

        await env.sell(await _held(env, first), _at(2026, 3, 10), proceeds=Dezimal(0))

        [kept] = await env.entries()
        assert (kept.key, kept.market_value) == (second, 450)
        records = await _records(env)
        assert records[first].state == HistoricState.DEFAULTED.value
        assert records[second].effective_maturity is None
        assert await _gains(env, date(2026, 3, 9)) == (1450, 150)
        assert await _gains(env, date(2026, 3, 10)) == (450, -850)


class TestDisconnectedEntity:
    """What an entity reported is hidden once disconnected, as its positions are,
    while what was entered by hand in it stays."""

    @pytest.fixture
    def reported(self):
        txs = [
            _tx("Reported", TxType.INVESTMENT, 700, 300),
            _tx("Reported", TxType.SELL, 900, 100),
        ]
        return _detail("Reported", amount=Dezimal(700)), txs

    @pytest.mark.asyncio
    async def test_only_what_was_entered_by_hand_stays(self, env, reported):  # noqa: F811
        detail, txs = reported
        now = datetime.now(tzlocal())
        accounts = EntityAccountRepository(env.positions._db_client)
        account = await accounts.create(
            EntityAccount(id=uuid4(), entity_id=SEGO.id, created_at=now)
        )
        for tx in txs:
            tx.entity_account_id = account.id
        await env.transactions.save(Transactions(investment=txs))
        for days_ago, entries in ((200, [detail]), (90, [])):
            await env.positions.save(
                GlobalPosition(
                    id=uuid4(),
                    entity=SEGO,
                    entity_account_id=account.id,
                    date=now - timedelta(days=days_ago),
                    products={ProductType.ALTERNATIVE: AlternativeInvestments(entries)},
                )
            )
        env.entity_id = SEGO.id
        env.at(now - timedelta(days=30))
        key = await _add(
            env,
            _stake(start=(now - timedelta(days=60)).date().isoformat()),
        )
        record = (await _records(env))[key]
        record.id = uuid4()
        record.manual_key = None
        record.name = "Reported"
        record.source = DataSource.REAL
        record.entity_account_id = account.id
        record.related_txs = txs
        await env.historic.save([record])

        async def seen():
            history = await env.get_historic.execute(HistoricQueryRequest())
            excluded = [e.id for e in await env.entities.get_disabled_entities()]
            stored = await env.transactions.get_all(excluded_entities=excluded)
            return (
                {entry.name for entry in history.entries},
                {tx.name for tx in stored.investment},
            )

        both = {"Reported", "Acme Robots"}
        yesterday, old = now.date() - timedelta(days=1), now.date() - timedelta(150)
        assert await seen() == (both, both)
        assert await _gains(env, yesterday) == (1000, 200)
        assert await _networth(env, old) == 700

        await accounts.soft_delete_by_entity_id(SEGO.id)

        by_hand = {"Acme Robots"}
        assert await seen() == (by_hand, by_hand)
        assert await _gains(env, yesterday) == (1000, 0)
        assert await _networth(env, yesterday) == 1000


class _Expected:
    """An investment as it should be, worked out apart from the app."""

    def __init__(self, amount, start, is_loan):
        self.amount, self.start, self.is_loan = amount, start, is_loan
        self.pending = amount
        self.got_back = 0
        self.last_payment = 0
        self.is_sold_in_part = False
        self.valuations = {}
        self.closed = None

    @property
    def value(self):
        if self.closed:
            return 0
        if not self.valuations:
            return self.pending
        value, pending_then = self.valuations[max(self.valuations)]
        return max(value + self.pending - pending_then, 0)

    @property
    def gain(self):
        return self.got_back + self.value - self.amount


class _Player:
    """Does things in any order, some of them told days later."""

    def __init__(self, env, seed):  # noqa: F811
        self.env, self.random = env, random.Random(seed)
        self.today = date(2026, 3, 1)
        self.days_between = self.random.choice([0, 0, 1, 5])
        self.expected, self.log = {}, []

    def _noon(self, day):
        return datetime(day.year, day.month, day.day, 12, tzinfo=tzlocal())

    def _day_of(self, investment):
        if self.random.random() < 0.2:
            held = (self.today - investment.start).days
            return investment.start + timedelta(days=self.random.randint(0, held))
        ago = timedelta(days=self.random.choice([0, 0, 2]))
        return max(investment.start, self.today - ago)

    async def play(self, steps):
        await self.add()
        for _ in range(steps):
            self.today += timedelta(days=self.random.choice([0, self.days_between]))
            self.env.at(self._noon(self.today))
            action = self.random.choice(
                [self.add, self.value, self.sell_part, self.sell_part, self.close]
                + [self.undo, self.undo, self.save_again]
            )
            await action()
            await self.check()
        return await _gains(self.env, self.today)

    def _pick(self, wanted):
        known = [(key, e) for key, e in self.expected.items() if wanted(e)]
        return self.random.choice(known) if known else (None, None)

    async def add(self):
        if len(self.expected) == 3:
            return
        self.env.at(self._noon(self.today))
        start = self.today - timedelta(days=self.random.choice([0, 30, 400]))
        new = _Expected(
            self.random.choice([700, 1000]), start, self.random.random() < 0.4
        )
        sent = (_loan if new.is_loan else _stake)(
            amount=new.amount, start=start.isoformat()
        )
        self.log.append((self.today, "add", new.amount, start, new.is_loan))
        self.expected[await _add(self.env, sent)] = new

    async def save_again(self):
        await self.env.write(*[_as_sent(entry) for entry in await self.env.entries()])

    async def value(self):
        key, stake = self._pick(lambda e: not e.closed and not e.is_loan)
        if key is None:
            return
        day, value = self._day_of(stake), self.random.choice([0, 500, 2500])
        self.log.append((self.today, "value", day, value))
        saved = await self.env.value(key, day, value)
        stake.valuations[day] = (value, saved.pending_amount)

    async def sell_part(self):
        key, held = self._pick(lambda e: not e.closed)
        if key is None:
            return
        day = self._day_of(held)
        entry = await _held(self.env, key)
        if held.is_loan:
            amount = min(self.random.choice([0, 100, 600]), held.pending)
            interests = self.random.choice([0, 30]) if amount else 30
            self.log.append((self.today, "repaid", day, amount, interests))
            await self.env.sell_part(
                entry,
                self._noon(day),
                amount=Dezimal(amount),
                interests=Dezimal(interests),
            )
            held.pending -= amount
            held.got_back += amount + interests
            return
        amount, fees = self.random.choice([100, 600, 1500]), self.random.choice([0, 5])
        kept = self.random.choice([max(held.value - amount, 0), 300])
        self.log.append((self.today, "sell part", day, amount, fees, kept))
        await self.env.sell_part(
            entry,
            self._noon(day),
            amount=Dezimal(amount),
            fees=Dezimal(fees),
            remaining_value=Dezimal(kept),
        )
        held.pending = max(held.pending - amount, 0)
        held.got_back += amount - fees
        held.is_sold_in_part = True
        if kept != held.value:
            valued_since = held.valuations and max(held.valuations) > day
            held.valuations[self.today if valued_since else day] = (kept, held.pending)

    async def close(self):
        key, held = self._pick(lambda e: not e.closed)
        if key is None:
            return
        entry = await _held(self.env, key)
        # nothing is paid after the end
        day = self.today
        if held.is_loan:
            lost = self.random.choice([0, held.pending])
            interests = self.random.choice([0, 40])
            held.last_payment = held.pending - lost + interests
            told = {
                "interests": Dezimal(interests),
                "pending_capital": Dezimal(lost),
            }
        else:
            held.last_payment = self.random.choice([0, 300, 2000])
            lost = not held.last_payment
            told = {"proceeds": Dezimal(held.last_payment)}
        self.log.append((self.today, "close", day, told))
        await self.env.sell(entry, self._noon(day), **told)
        held.got_back += held.last_payment
        held.closed = CLOSED[1] if lost else CLOSED[0]

    async def undo(self):
        key, closed = self._pick(lambda e: e.closed)
        if key is None:
            return
        self.log.append((self.today, "undo"))
        await _undo(self.env, key)
        closed.got_back -= closed.last_payment
        closed.closed = None

    async def check(self):
        held = {entry.key: entry for entry in await self.env.entries()}
        records = await _records(self.env)
        assert set(records) == set(self.expected), self.log
        assert set(held) == {k for k, e in self.expected.items() if not e.closed}
        for key, expected in self.expected.items():
            record = records[key]
            assert record.invested == expected.amount, self.log
            assert (record.net_return or 0) == expected.got_back, self.log
            assert (record.state in CLOSED) == bool(expected.closed), self.log
            if expected.closed:
                assert record.state == expected.closed, self.log
                continue
            entry = held[key]
            assert entry.pending_amount == expected.pending, self.log
            assert entry.market_value == expected.value, self.log
            if entry.structure == AlternativeStructure.EQUITY:
                assert {v.date for v in entry.valuations} == set(expected.valuations)
                assert (
                    entry.state == AlternativeState.PARTIALLY_SOLD
                ) == expected.is_sold_in_part, self.log


@pytest.mark.asyncio
@pytest.mark.parametrize("seed", range(40))
async def test_any_order_adds_up(env, seed):  # noqa: F811
    if seed % 2:
        env.entity_id = SEGO.id
    player = _Player(env, seed)

    value, gain = await player.play(steps=12)

    assert value == sum(e.value for e in player.expected.values()), player.log
    assert gain == sum(e.gain for e in player.expected.values()), player.log
