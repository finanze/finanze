from datetime import datetime
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from domain.dezimal import Dezimal
from domain.fetch_record import DataSource
from domain.fetch_result import FetchOptions
from domain.global_position import ProductType
from domain.native_entities import URBANITAE
from domain.transactions import RealEstateCFTx, TxType
from infrastructure.client.entity.financial.urbanitae.urbanitae_fetcher import (
    UrbanitaeFetcher,
)

PROJECT = "Lyon | Proyecto Rhône"


def _tx(id_, type_, amount, day, name=PROJECT, project_id=None, extra=None, **kwargs):
    return {
        "id": id_,
        "type": type_,
        "status": "COMPLETED",
        "amount": amount,
        "fee": 0.0,
        "projectId": project_id,
        "timestamp": f"{day}T10:00:00.000+0000",
        "externalProviderData": {
            "currency": "EUR",
            "argumentValue": name,
            "extraData": name if extra is None else extra,
        },
        **kwargs,
    }


def _invest(id_="inv-1", amount=1000.0, day="2025-01-10", project_id="P1", **kwargs):
    return _tx(id_, "INVESTMENT", amount, day, project_id=project_id, **kwargs)


def _project(
    invested=1000.0, active=1000.0, returned=None, name=PROJECT, project_id="P1"
):
    return {
        "projectId": project_id,
        "projectName": name,
        "investedQuantity": invested,
        "investedQuantityActive": active,
        "returnQuantity": returned,
    }


def _stored(ref, type_, amount, retentions="0", name=PROJECT):
    return RealEstateCFTx(
        id=uuid4(),
        ref=ref,
        name=name,
        amount=Dezimal(amount),
        currency="EUR",
        type=type_,
        date=datetime(2025, 3, 1),
        entity=URBANITAE,
        source=DataSource.REAL,
        product_type=ProductType.REAL_ESTATE_CF,
        fees=Dezimal(0),
        retentions=Dezimal(retentions),
        net_amount=Dezimal(amount) - Dezimal(retentions),
    )


async def _fetch(raw_txs, projects, stored=(), country="ESP"):
    fetcher = UrbanitaeFetcher()
    fetcher._client = AsyncMock()
    fetcher._client.get_transactions.return_value = raw_txs
    fetcher._client.get_investments.return_value = projects
    fetcher._client.get_project_detail.return_value = {"fiscalCountry": country}
    return await fetcher.transactions(
        {tx.ref for tx in stored}, FetchOptions(stored_investment_txs=list(stored))
    )


def _amounts(result):
    return {
        tx.ref: (str(tx.amount), str(tx.net_amount), str(tx.retentions))
        for tx in result.investment
        if tx.type != TxType.INVESTMENT
    }


def _total(result, type_):
    return sum((tx.amount for tx in result.investment if tx.type == type_), Dezimal(0))


class TestPayoutSplit:
    @pytest.mark.asyncio
    async def test_finished_project_with_withholding(self):
        result = await _fetch(
            [_invest(), _tx("p1", "RENTS", 1081.0, "2025-12-01")],
            [_project(active=0.0, returned=1100.0)],
        )

        assert _amounts(result) == {
            "p1-REPAYMENT": ("1000.00", "1000.00", "0"),
            "p1-INTEREST": ("100.00", "81.00", "19.00"),
        }

    @pytest.mark.asyncio
    async def test_partial_return_of_a_running_project(self):
        result = await _fetch(
            [
                _tx("p2", "RENTS", 41.44, "2025-11-11"),
                _tx("p1", "RENTS", 363.8, "2025-09-30"),
                _invest(),
            ],
            [_project(active=684.42, returned=405.24)],
        )

        assert _total(result, TxType.REPAYMENT) == Dezimal("315.58")
        assert _total(result, TxType.INTEREST) == Dezimal("89.66")
        for ref, paid in (("p1", "363.80"), ("p2", "41.44")):
            parts = [tx for tx in result.investment if tx.ref.startswith(ref)]
            assert sum((tx.net_amount for tx in parts), Dezimal(0)) == Dezimal(paid)
            assert all(tx.retentions == 0 for tx in parts)

    @pytest.mark.asyncio
    async def test_periodic_interest_without_returned_capital(self):
        result = await _fetch(
            [_invest(), _tx("p1", "RENTS", 16.2, "2025-04-01")],
            [_project(returned=20.0)],
        )

        assert _amounts(result) == {"p1-INTEREST": ("20.00", "16.20", "3.80")}

    @pytest.mark.asyncio
    async def test_later_payouts_do_not_repeat_what_is_already_stored(self):
        stored = [
            _stored("inv-1", TxType.INVESTMENT, "1000"),
            _stored("p1-INTEREST", TxType.INTEREST, "20.00", retentions="3.80"),
        ]

        result = await _fetch(
            [
                _invest(),
                _tx("p1", "RENTS", 16.2, "2025-04-01"),
                _tx("p2", "RENTS", 1016.2, "2025-07-01"),
            ],
            [_project(active=0.0, returned=1040.0)],
            stored,
        )

        assert _amounts(result) == {
            "p2-REPAYMENT": ("1000.00", "1000.00", "0"),
            "p2-INTEREST": ("20.00", "16.20", "3.80"),
        }

    @pytest.mark.asyncio
    async def test_loss_only_returns_capital(self):
        result = await _fetch(
            [_invest(), _tx("p1", "RENTS", 900.0, "2025-12-01")],
            [_project(active=0.0, returned=900.0)],
        )

        assert _amounts(result) == {"p1-REPAYMENT": ("900.00", "900.00", "0")}

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "project",
        [
            _project(returned=None),
            _project(returned=10.0),
            _project(returned=500.0),
            _project(name="Other", project_id="P2", returned=20.0),
        ],
        ids=["no-return", "return-below-paid", "return-above-paid", "other-project"],
    )
    async def test_waits_when_the_figures_do_not_add_up(self, project):
        result = await _fetch([_tx("p1", "RENTS", 16.2, "2025-04-01")], [project])

        assert result.investment == []

    @pytest.mark.asyncio
    async def test_ignores_payouts_that_are_not_completed(self):
        result = await _fetch(
            [
                _tx("p1", "RENTS", 16.2, "2025-04-01"),
                _tx("p2", "RENTS", 16.2, "2025-07-01", status="PENDING"),
            ],
            [_project(returned=20.0)],
        )

        assert list(_amounts(result)) == ["p1-INTEREST"]


class TestAppreciation:
    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "country, name, expected",
        [
            ("ESP", PROJECT, ("100.00", "81.00", "19.00", True)),
            (None, PROJECT, ("100.00", "81.00", "19.00", True)),
            ("ITA", "Unknown", ("100.00", "81.00", "19.00", True)),
            ("ITA", PROJECT, ("81.00", "81.00", "0.00", False)),
        ],
        ids=["spanish", "no-country", "unknown-project", "foreign"],
    )
    async def test_withholding_is_only_assumed_in_spain(self, country, name, expected):
        result = await _fetch(
            [_tx("a1", "APPRECIATION", 81.0, "2025-12-01", name=name)],
            [_project()],
            country=country,
        )

        [tx] = result.investment
        assert (
            str(tx.amount),
            str(tx.net_amount),
            str(tx.retentions),
            tx.retentions_estimated,
        ) == expected


class TestRenamedProject:
    OLD = "Lyon | Rhône"

    @pytest.mark.asyncio
    async def test_payout_with_the_old_name_finds_its_project(self):
        result = await _fetch(
            [
                _invest(name=self.OLD),
                _tx("p1", "RENTS", 16.2, "2025-04-01", name=self.OLD),
            ],
            [_project(returned=20.0)],
        )

        assert {tx.name for tx in result.investment} == {PROJECT}
        assert "p1-INTEREST" in _amounts(result)

    @pytest.mark.asyncio
    async def test_renames_stored_movements(self):
        stored = [
            _stored("inv-1", TxType.INVESTMENT, "1000", name=self.OLD),
            _stored("p1-INTEREST", TxType.INTEREST, "20", "3.8", name=self.OLD),
            _stored("inv-2", TxType.INVESTMENT, "500", name="Porto"),
        ]

        result = await _fetch(
            [
                _invest(extra=self.OLD),
                _invest("inv-2", 500.0, name="Porto", project_id="P2"),
                _tx("p1", "RENTS", 16.2, "2025-04-01"),
            ],
            [
                _project(returned=20.0),
                _project(name="Porto", project_id="P2", invested=500.0, active=500.0),
            ],
            stored,
        )

        assert result.investment == []
        assert result.renamed_investments == {"inv-1": PROJECT, "p1-INTEREST": PROJECT}

    @pytest.mark.asyncio
    async def test_keeps_the_movement_name_when_the_project_is_unknown(self):
        result = await _fetch([_invest(name="Closed", project_id="P9")], [_project()])

        assert [tx.name for tx in result.investment] == ["Closed"]
