import json
from datetime import date, timedelta

import pytest

RENTAL_URL = "/api/v1/calculations/rental"
REAL_ESTATE_URL = "/api/v1/real-estate"
SIGNUP_URL = "/api/v1/signup"
YESTERDAY = (date.today() - timedelta(days=1)).isoformat()


def _body(**overrides) -> dict:
    return {
        "currency": "EUR",
        "purchase_price": 180000,
        "purchase_expenses": [18000],
        "market_value": 200000,
        "rents": [{"amount": 1000}],
        "costs": [
            {"amount": 60, "tax_deductible": True},
            {"amount": 360, "frequency": "YEARLY", "tax_deductible": True},
        ],
        "loans": [
            {
                "amount": 1800,
                "frequency": "QUARTERLY",
                "installment_interests": 750,
                "loan_amount": 140000,
                "principal_outstanding": 130000,
                "until": "2090-01-05",
            }
        ],
        "vacancy_rate": 0.05,
        "annual_amortizations": [2000],
        "marginal_tax_rate": 0.3,
        **overrides,
    }


def _flow(subtype, payload, **payment) -> dict:
    return {
        "flow_subtype": subtype,
        "description": subtype,
        "payload": payload,
        "periodic_flow": {
            "name": subtype,
            "currency": "EUR",
            "flow_type": "EARNING" if subtype == "RENT" else "EXPENSE",
            "frequency": "MONTHLY",
            "since": "2020-01-05",
            **payment,
        },
    }


def _property(flows) -> dict:
    return {
        "basic_info": {"name": "Flat", "is_residence": False, "is_rented": True},
        "location": {},
        "purchase_info": {
            "date": "2020-01-05",
            "price": 180000,
            "expenses": [{"concept": "Tax", "amount": 18000}],
        },
        "valuation_info": {
            "estimated_market_value": 200000,
            "valuations": [
                {"date": "2024-01-05", "amount": 200000, "market_value": True}
            ],
        },
        "currency": "EUR",
        "rental_data": {
            "marginal_tax_rate": 0.3,
            "vacancy_rate": 0.05,
            "amortizations": [
                {
                    "concept": "Building",
                    "base_amount": 66666,
                    "amount": 2000,
                    "percentage": 3,
                }
            ],
        },
        "flows": flows,
    }


class TestCalculateRental:
    @pytest.mark.asyncio
    async def test_returns_the_whole_analysis(self, client):
        response = await client.post(RENTAL_URL, json=_body())

        assert response.status_code == 200
        body = await response.get_json()
        assert body["total_cost"] == 198000
        assert body["own_capital"] == 58000
        assert body["equity"] == 70000
        assert body["total_expenses"] == pytest.approx(690)
        assert body["vacancy_rate"] == 0.05
        assert body["vacancy_loss"] == 50
        assert body["full_occupancy"]["cashflow"] == pytest.approx(310)
        assert body["with_vacancy"]["cashflow"] == pytest.approx(260)
        assert body["with_vacancy"]["coc"] == pytest.approx(0.0537931)
        assert body["with_vacancy"]["net_cashflow"] == pytest.approx(127)

    @pytest.mark.asyncio
    async def test_minimal_request(self, client):
        response = await client.post(
            RENTAL_URL,
            json={"currency": "EUR", "purchase_price": 0, "market_value": 0},
        )

        assert response.status_code == 200
        body = await response.get_json()
        assert body["full_occupancy"]["roi"] is None
        assert body["with_vacancy"] is None

    @pytest.mark.asyncio
    async def test_skips_what_is_no_longer_paid(self, client):
        response = await client.post(
            RENTAL_URL,
            json=_body(
                rents=[
                    {"amount": 1000},
                    {"amount": 500, "enabled": False},
                    {"amount": 500, "until": YESTERDAY},
                ]
            ),
        )

        assert (await response.get_json())["full_occupancy"]["income"] == 1000

    @pytest.mark.asyncio
    async def test_converts_currencies(self, client):
        response = await client.post(
            RENTAL_URL, json=_body(rents=[{"amount": 1250, "currency": "USD"}])
        )

        assert (await response.get_json())["full_occupancy"]["income"] == 1000

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "body",
        [
            {},
            _body(purchase_price=None),
            _body(purchase_price="a lot"),
            _body(rents=[{"amount": 10, "frequency": "SOMETIMES"}]),
            _body(rents=[{"frequency": "MONTHLY"}]),
            _body(rents=[{"amount": 10, "until": "soon"}]),
            _body(rents=[{"amount": 10, "currency": "XYZ"}]),
        ],
    )
    async def test_invalid_requests(self, client, body):
        response = await client.post(RENTAL_URL, json=body)

        assert response.status_code == 400
        assert (await response.get_json())["code"] == "INVALID_REQUEST"


class TestSavedProperty:
    @pytest.mark.asyncio
    async def test_the_list_and_the_endpoint_give_the_same_figures(self, client):
        await client.post(
            SIGNUP_URL, json={"username": "testuser", "password": "securePass123"}
        )
        entry = _property(
            [
                _flow("RENT", {}, amount=1000),
                _flow("RENT", {}, amount=300, enabled=False),
                _flow("COST", {"tax_deductible": True}, amount=60),
                _flow("COST", {"tax_deductible": True}, amount=360, frequency="YEARLY"),
                _flow("SUPPLY", {"tax_deductible": True}, amount=40, until=YESTERDAY),
                _flow(
                    "LOAN",
                    {
                        "loan_amount": 140000,
                        "principal_outstanding": 130000,
                        "monthly_interests": 750,
                    },
                    amount=1800,
                    frequency="QUARTERLY",
                    until="2090-01-05",
                ),
            ]
        )

        created = await client.post(
            REAL_ESTATE_URL, form={"data": json.dumps(entry)}, files={}
        )
        assert created.status_code < 300
        [listed] = await (await client.get(REAL_ESTATE_URL)).get_json()
        calculated = await (await client.post(RENTAL_URL, json=_body())).get_json()

        assert listed["analysis"] == calculated
        assert all(flow["outdated_since"] is None for flow in listed["flows"])
