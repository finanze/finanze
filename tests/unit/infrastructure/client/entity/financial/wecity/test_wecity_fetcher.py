from dataclasses import replace
from datetime import datetime
from unittest.mock import AsyncMock, MagicMock

import pytest
import pytest_asyncio

from domain.dezimal import Dezimal
from domain.fetch_result import FetchOptions
from domain.global_position import ProductType
from infrastructure.client.entity.financial.wecity.wecity_fetcher import WecityFetcher


def _make_fetcher(investments, transactions=()):
    bodies = {
        "/customers/me/wallet": {"return": {"LW": {"balance": 12345}}},
        "/customers/me/invests-all": {"return": {"data": investments}},
        "/customers/me/transactions": {"return": list(transactions)},
    }

    async def request(_method, url):
        response = MagicMock(ok=True)
        path = url.removeprefix(fetcher._client.BASE_URL)
        response.json = AsyncMock(return_value=bodies[path])
        return response

    fetcher = WecityFetcher()
    fetcher._client._session = MagicMock(request=request)
    return fetcher


@pytest_asyncio.fixture(autouse=True)
async def _clear_client_cache():
    yield
    await WecityFetcher()._client.get_investments.cache.clear()
    await WecityFetcher()._client.get_transactions.cache.clear()


class TestUserWhoNeverInvested:
    @pytest.mark.asyncio
    async def test_position_keeps_the_wallet(self):
        position = await _make_fetcher([]).global_position()

        assert position.products[ProductType.ACCOUNT].entries[0].total == Dezimal(
            "123.45"
        )
        assert position.products[ProductType.REAL_ESTATE_CF].entries == []

    @pytest.mark.asyncio
    async def test_historic_is_empty(self):
        fetcher = _make_fetcher([])

        transactions = await fetcher.transactions(set(), FetchOptions())
        historical = await fetcher.historical_position()

        assert transactions.investment == []
        assert historical.positions[ProductType.REAL_ESTATE_CF].entries == []


@pytest.mark.asyncio
async def test_populated_list_is_not_taken_as_no_investments():
    with pytest.raises(AttributeError):
        await _make_fetcher([{"id": 1}]).historical_position()


PROJECT = "Sevilla Triana"


def _payout(amount, day, label="Intereses ordinarios", name=PROJECT):
    return {
        "date": int(datetime(2026, 3, day, 12).timestamp()),
        "type": "moneyback",
        "label": label,
        "title": f" {name}",
        "amount": amount,
    }


def _project(gross, net, withheld, country="España", name=PROJECT):
    return {
        "opportunity": {"name": name, "pais": country},
        "interests": {
            "total_brutos": gross,
            "total_netos": net,
            "retencion": {"importe": withheld},
        },
    }


async def _fetch(transactions, *projects, stored=()):
    fetcher = _make_fetcher(dict(enumerate(projects)), transactions)
    result = await fetcher.transactions(
        {tx.ref for tx in stored}, FetchOptions(stored_investment_txs=list(stored))
    )
    await fetcher._client.get_transactions.cache.clear()
    await fetcher._client.get_investments.cache.clear()
    return result.investment


def _amounts(txs):
    return [
        (
            str(tx.amount),
            str(tx.net_amount),
            str(tx.retentions),
            tx.retentions_estimated,
        )
        for tx in txs
    ]


class TestWithholding:
    @pytest.mark.asyncio
    async def test_is_the_one_wecity_reports(self):
        txs = await _fetch(
            [_payout(500, 1, "Devolución de capital"), _payout(74, 2)],
            _project(100, 74, 26, "Italia"),
        )

        assert _amounts(txs) == [
            ("500.00", "500.00", "0", False),
            ("100.00", "74.00", "26.00", False),
        ]

    @pytest.mark.asyncio
    async def test_is_shared_out_among_the_payouts_of_the_project(self):
        payouts = [
            _payout(27.01, 1),
            _payout(0.03, 2, "Intereses penalización amortización anticipada"),
            _payout(53.96, 3),
        ]

        txs = await _fetch(payouts, _project(100, 81, 19))

        assert sum((tx.retentions for tx in txs), Dezimal(0)) == Dezimal(19)
        assert _amounts(txs)[0] == ("33.35", "27.01", "6.34", False)
        assert all(tx.amount == tx.net_amount + tx.retentions for tx in txs)

    @pytest.mark.asyncio
    async def test_new_payouts_do_not_repeat_what_is_already_stored(self):
        first = _payout(74, 1)
        stored = await _fetch([first], _project(100, 74, 26, "Italia"))

        txs = await _fetch(
            [first, _payout(88, 5)],
            _project(200, 162, 38, "Italia"),
            stored=stored,
        )

        assert _amounts(txs) == [("100.00", "88.00", "12.00", False)]

    @pytest.mark.asyncio
    async def test_more_stored_than_reported_leaves_none_for_the_new_ones(self):
        first = _payout(81, 1)
        [stored] = await _fetch([first], _project(100, 81, 19))
        stored = replace(stored, retentions=Dezimal(20))

        txs = await _fetch(
            [first, _payout(10, 5)], _project(110, 91, 19), stored=[stored]
        )

        assert _amounts(txs) == [("10.00", "10.00", "0.00", False)]

    @pytest.mark.asyncio
    async def test_nothing_withheld_is_not_missing_data(self):
        txs = await _fetch([_payout(100, 1)], _project(100, 100, 0, "Francia"))

        assert _amounts(txs) == [("100.00", "100.00", "0.00", False)]

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "project",
        [
            _project(0, 0, 0),
            _project(50, 40.5, 9.5),
            _project(100, 81, 19, name="Otro"),
            {"opportunity": {"name": PROJECT, "pais": "España"}, "interests": None},
        ],
        ids=["not-yet", "another-total", "other-project", "no-interests"],
    )
    async def test_is_worked_out_without_data(self, project):
        txs = await _fetch([_payout(81, 1)], project)

        assert _amounts(txs) == [("100.00", "81.00", "19.00", True)]

    @pytest.mark.asyncio
    async def test_is_not_assumed_in_other_countries(self):
        txs = await _fetch([_payout(81, 1)], _project(0, 0, 0, "Portugal"))

        assert _amounts(txs) == [("81.00", "81.00", "0.00", False)]
