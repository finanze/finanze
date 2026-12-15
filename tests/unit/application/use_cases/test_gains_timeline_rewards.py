"""Units received without paying for them. Generated histories are checked against
a calculation written apart from the engine: what the trades moved, added up."""

from datetime import date, datetime, timedelta
from random import Random
from uuid import uuid4

import pytest

from domain.dezimal import Dezimal
from domain.fetch_record import DataSource
from domain.gains_timeline import (
    AssetSnapshot,
    AssetValuation,
    GainsAssetFilter,
    GainsFlow,
    GainsQuality,
    GainsTimelineQuery,
    GainsWarning,
)
from domain.global_position import ProductType
from domain.transactions import TxType
from tests.unit.application.use_cases.test_get_gains_timeline import _build

D = Dezimal
START = date(2025, 1, 10)
CENT = D("0.01")


def _flow(kind, day, quantity, amount, fees=0, currency="EUR"):
    return GainsFlow(
        holder="entity|",
        product_type=ProductType.CRYPTO,
        asset_key="BTC",
        moment=datetime(day.year, day.month, day.day, 12),
        amount=D(amount),
        currency=currency,
        quantity=D(quantity),
        price=D(0),
        fees=D(fees),
        transaction_type=kind,
        entity_id="entity",
        source=DataSource.MANUAL,
    )


def _save(day, quantity, value, cost=None, currency="EUR", cost_currency=None):
    return AssetSnapshot(
        holder="MANUAL:entity",
        moment=datetime(day.year, day.month, day.day, 13),
        valuations=[
            AssetValuation(
                product_type=ProductType.CRYPTO,
                asset_key="BTC",
                currency=currency,
                quantity=D(quantity),
                market_value=D(value),
                cost_basis=D(cost) if cost is not None else None,
                cost_currency=cost_currency,
            )
        ]
        if quantity
        else [],
        entity_id="entity",
        source=DataSource.MANUAL,
    )


async def _timeline(saves, flows, until, rates=None, **query):
    use_case, _ = _build(saves, flows, rates=rates)
    return await use_case.execute(
        GainsTimelineQuery(
            assets=[GainsAssetFilter(product_type=ProductType.CRYPTO)],
            entities=[uuid4()],
            to_date=until,
            **query,
        )
    )


def _history(rng: Random, with_rewards=True):
    """Saves and trades of a coin as the app records them: each trade changes the
    holding in the same save, the first ones can be dated before it."""
    unit = D(rng.choice(["0.00001", "0.4", "3", "250", "64000.12"]))
    size = rng.choice(["0.00000123", "0.01", "1", "12345"])
    day = START + timedelta(days=40)
    quantity = cost = paid = received_cash = D(0)
    flows, saves = [], []
    price = unit
    for _ in range(rng.randint(1, 4)):
        bought = D(size) * D(rng.randint(1, 900))
        bought_on = START + timedelta(days=rng.randint(0, 40))
        reward = with_rewards and rng.random() < 0.4
        amount = D(0) if reward else bought * price * D(rng.randint(60, 140)) / D(100)
        fees = D(0) if reward else amount * D(rng.choice([0, 0, 1])) / D(100)
        flows.append(
            _flow(
                TxType.REWARD if reward else TxType.BUY,
                bought_on,
                bought,
                amount,
                fees,
            )
        )
        quantity += bought
        cost += amount + fees
        paid += amount + fees
    saves.append(_save(day, quantity, quantity * price, cost))
    for _ in range(rng.randint(0, 8)):
        day += timedelta(days=rng.randint(1, 25))
        price = price * D(rng.randint(70, 140)) / D(100)
        action = rng.choice(["REWARD", "REWARD", "BUY", "SELL", "PRICE"])
        if action == "REWARD" and with_rewards:
            moved = D(size) * D(rng.randint(1, 300))
            flows.append(_flow(TxType.REWARD, day, moved, 0))
            quantity += moved
        elif action == "BUY":
            moved = D(size) * D(rng.randint(1, 300))
            fees = moved * price / D(200)
            flows.append(_flow(TxType.BUY, day, moved, moved * price, fees))
            quantity += moved
            cost += moved * price + fees
            paid += moved * price + fees
        elif action == "SELL":
            moved = quantity * D(rng.randint(1, 99)) / D(100)
            flows.append(_flow(TxType.SELL, day, moved, moved * price))
            cost -= cost * moved / quantity
            quantity -= moved
            received_cash += moved * price
        saves.append(_save(day, quantity, quantity * price, cost))
    return saves, flows, day, quantity * price, paid - received_cash


class TestRewardsAgainstAnotherCalculation:
    @pytest.mark.asyncio
    async def test_the_gain_is_always_what_it_is_worth_less_what_was_paid(self):
        for seed in range(300):
            saves, flows, until, value, contributed = _history(Random(seed))

            result = await _timeline(saves, flows, until)

            last = result.points[-1].metrics
            assert abs(last.value - value) < CENT, seed
            assert abs(last.net_contributions - contributed) < CENT, seed
            assert abs(last.gain - (value - contributed)) < CENT, seed
            assert GainsWarning.UNRECONCILED_FLOWS not in result.warnings, seed
            assert GainsWarning.ORPHAN_SELLS not in result.warnings, seed
            assert result.quality != GainsQuality.DEGRADED, seed

    @pytest.mark.asyncio
    async def test_a_reward_adds_its_worth_to_the_gain_and_nothing_else(self):
        for seed in range(150):
            rng = Random(seed)
            saves, flows, until, value, _ = _history(rng, with_rewards=False)
            quantity = saves[-1].valuations[0].quantity
            price = value / quantity
            received = quantity * D(rng.randint(1, 60)) / D(100)
            day = until + timedelta(days=rng.randint(1, 9))
            unchanged = _save(day, quantity, value)
            rewarded = _save(day, quantity + received, value + received * price)

            before = (await _timeline([*saves, unchanged], flows, day)).points[-1]
            after = (
                await _timeline(
                    [*saves, rewarded],
                    [*flows, _flow(TxType.REWARD, day, received, 0)],
                    day,
                )
            ).points[-1]

            contributed = before.metrics.net_contributions
            assert after.metrics.net_contributions == contributed, seed
            assert (
                abs(after.metrics.gain - before.metrics.gain - received * price) < CENT
            ), seed

    @pytest.mark.asyncio
    async def test_any_range_of_the_history_agrees_with_all_of_it(self):
        for seed in range(60):
            rng = Random(seed)
            saves, flows, until, _, _ = _history(rng)
            first = saves[0].moment.date()
            if until <= first:
                continue
            start = first + timedelta(days=rng.randint(1, (until - first).days))

            whole = await _timeline(saves, flows, until)
            part = await _timeline(saves, flows, until, from_date=start)

            assert (
                abs(part.points[-1].metrics.value - whole.points[-1].metrics.value)
                < CENT
            ), seed
            assert GainsWarning.UNRECONCILED_FLOWS not in part.warnings, seed


class TestRewards:
    @pytest.mark.asyncio
    async def test_an_amount_on_a_reward_is_never_money_put_in(self):
        day = START + timedelta(days=10)
        result = await _timeline(
            [_save(START, 1, 100, 100), _save(day, 2, 200, 100)],
            [_flow(TxType.BUY, START, 1, 100), _flow(TxType.REWARD, day, 1, 100)],
            day,
        )

        last = result.points[-1].metrics
        assert last.net_contributions == D(100)
        assert last.gain == D(100)

    @pytest.mark.asyncio
    async def test_a_coin_only_ever_received_is_all_gain(self):
        day = START + timedelta(days=10)
        result = await _timeline(
            [_save(START, 5, 50, 0), _save(day, 5, 80, 0)],
            [_flow(TxType.REWARD, START - timedelta(days=3), 5, 0)],
            day,
        )

        last = result.points[-1].metrics
        assert (last.value, last.net_contributions, last.gain) == (D(80), D(0), D(80))

    @pytest.mark.asyncio
    async def test_without_its_transaction_more_units_still_count_as_money_in(self):
        day = START + timedelta(days=10)
        result = await _timeline(
            [_save(START, 1, 100, 100), _save(day, 2, 200, 100)],
            [_flow(TxType.BUY, START, 1, 100)],
            day,
        )

        assert result.points[-1].metrics.net_contributions == D(200)


class TestPaidInAnotherCurrency:
    RATES = {"EUR": {"USD": D(2)}, "USD": {"EUR": D("0.5")}}

    @pytest.mark.asyncio
    async def test_purchases_in_dollars_explain_a_holding_valued_in_euros(self):
        day = START + timedelta(days=10)
        result = await _timeline(
            [
                _save(START, 1, 100, 200, cost_currency="USD"),
                _save(day, 2, 240, 420, cost_currency="USD"),
            ],
            [
                _flow(TxType.BUY, START, 1, 200, currency="USD"),
                _flow(TxType.BUY, day, 1, 220, currency="USD"),
            ],
            day,
            rates=self.RATES,
        )

        last = result.points[-1].metrics
        assert last.value == D(240)
        assert last.net_contributions == D(210)
        assert last.gain == D(30)
        assert GainsWarning.UNRECONCILED_FLOWS not in result.warnings

    @pytest.mark.asyncio
    async def test_follows_the_currency_the_holding_was_valued_in_then(self):
        day = START + timedelta(days=10)
        result = await _timeline(
            [
                _save(START, 1, 100, 200, cost_currency="USD"),
                _save(day, 2, 240, 420, cost_currency="USD"),
            ],
            [_flow(TxType.BUY, START - timedelta(days=5), 1, 200, currency="USD")],
            START,
            rates=self.RATES,
        )

        last = result.points[-1].metrics
        assert (last.value, last.net_contributions) == (D(100), D(100))
