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
    async def test_with_the_taxes_of_a_country(self, client):
        response = await client.post(
            RENTAL_URL,
            json=_body(
                annual_amortizations=[],
                tax={
                    "country": "ES",
                    "regime": "home",
                    "building_amortization_rate": 0.03,
                    "building_share": 0.5,
                    "reduction_rate": 0.5,
                    "losses": "COMPENSATED_EXCEPT_INTERESTS",
                },
            ),
        )

        assert response.status_code == 200
        returns = (await response.get_json())["full_occupancy"]
        # 1000 of rent, 90 of costs, 250 of interests and 198000 * 1.5 % / 12
        assert returns["tax_detail"] == pytest.approx(
            {
                "costs": 90,
                "interests": 250,
                "amortizations": 247.5,
                "reduction": 206.25,
                "base": 206.25,
            }
        )
        assert returns["tax"] == pytest.approx(61.875)

    @pytest.mark.asyncio
    async def test_an_offer_with_its_projection_and_targets(self, client):
        response = await client.post(
            RENTAL_URL,
            json={
                "currency": "EUR",
                "purchase_price": 200000,
                "purchase_expense_rate": 0.1,
                "market_value": 200000,
                "rents": [{"amount": 1100}],
                "loans": [{"financed_rate": 0.8, "interest_rate": 0.03, "years": 30}],
                "projection": {
                    "years": 3,
                    "rent_growth": 0.02,
                    "value_growth": 0.03,
                    "sale_expense_rate": 0.05,
                    "yearly_returns": True,
                },
                "target_coc": 0.08,
            },
        )

        assert response.status_code == 200
        body = await response.get_json()
        assert body["own_capital"] == 60000
        assert body["gross_yield"] == pytest.approx(0.066)
        assert body["loan_payments"] == pytest.approx(674.57, abs=0.01)
        assert body["interests"] == pytest.approx(400)
        assert body["full_occupancy"]["debt_coverage"] == pytest.approx(
            1.6307, abs=1e-4
        )
        projection = body["projection"]
        assert [p["income"] for p in projection["periods"]] == pytest.approx(
            [13200, 13464, 13733.28]
        )
        assert projection["periods"][2]["market_value"] == pytest.approx(218545.4)
        assert projection["profit"] == projection["periods"][2]["profit"]
        assert projection["irr"] == pytest.approx(0.0787414)
        first, _, last = projection["yearly_returns"]
        assert first["coc"] == pytest.approx((13200 - 12 * 674.57) / 60000, abs=1e-5)
        assert first["irr"] < 0
        assert last["irr"] == projection["irr"]
        assert body["targets"]["max_purchase_price"] > 200000
        assert body["targets"]["min_rent"] < 1100

    @pytest.mark.asyncio
    async def test_compares_ways_to_pay_for_an_offer(self, client):
        mortgage = {"financed_rate": 0.7, "interest_rate": 0.03, "years": 25}
        personal = {
            "loan_amount": 25000,
            "interest_rate": 0.06,
            "years": 8,
            "pledged": 30000,
        }
        response = await client.post(
            RENTAL_URL,
            json={
                "currency": "EUR",
                "purchase_price": 150000,
                "purchase_expense_rate": 0.1,
                "market_value": 150000,
                "rents": [{"amount": 900}],
                "costs": [
                    {"amount": 2200, "frequency": "YEARLY", "tax_deductible": True}
                ],
                "vacancy_rate": 0.05,
                "annual_amortizations": [2700],
                "marginal_tax_rate": 0.3,
                "projection": {
                    "years": 10,
                    "value_growth": 0.02,
                    "sale_expense_rate": 0.05,
                },
                "buyer": {
                    "income": 2000,
                    "installments": 0,
                    "max_debt_ratio": 0.35,
                    "rent_share": 0.5,
                    "available_cash": 60000,
                },
                "financings": [[], [mortgage], [mortgage, personal]],
            },
        )

        assert response.status_code == 200
        none, one, two = (await response.get_json())["financings"]
        assert [x["own_capital"] for x in (none, one, two)] == [165000, 60000, 35000]
        assert two["pledged"] == 30000
        assert two["projection"]["cash_to_add"] == pytest.approx(19074, abs=1)
        assert one["projection"]["cash_to_add"] == 0
        assert one["with_vacancy"]["payback_months"] / 12 == pytest.approx(
            30.4, abs=0.05
        )
        assert [x["affordability"]["within_limits"] for x in (none, one, two)] == [
            False,
            True,
            True,
        ]
        assert two["affordability"]["debt_ratio"] == pytest.approx(826.46 / 2450, 1e-4)
        assert two["affordability"]["cash_left"] == 25000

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
        assert body["projection"] is None
        assert body["targets"] is None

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
            _body(loans=[{"loan_amount": 100000}]),
            _body(projection={"years": 0}),
            _body(projection={"rent_growth": 0.02}),
            _body(tax={"losses": "SOMETIMES"}),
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

    @pytest.mark.asyncio
    async def test_keeps_its_taxes(self, client):
        await client.post(
            SIGNUP_URL, json={"username": "testuser", "password": "securePass123"}
        )
        tax = {
            "country": "FR",
            "regime": "emptyMicro",
            "deduct_costs": False,
            "deduct_interests": False,
            "deduct_amortizations": False,
            "deduct_while_vacant": False,
            "building_amortization_rate": None,
            "building_share": None,
            "reduction_rate": 0.3,
            "reduction_base": "INCOME",
            "surcharge_rate": 0.172,
            "losses": "NOT_COMPENSATED",
        }
        entry = _property([_flow("RENT", {}, amount=1000)])
        entry["rental_data"]["tax"] = tax

        created = await client.post(
            REAL_ESTATE_URL, form={"data": json.dumps(entry)}, files={}
        )
        assert created.status_code < 300
        [saved] = await (await client.get(REAL_ESTATE_URL)).get_json()

        assert saved["rental_data"]["tax"] == tax
        returns = saved["analysis"]["full_occupancy"]
        assert returns["taxable_base"] == pytest.approx(700)
        assert returns["tax"] == pytest.approx(700 * 0.472)
