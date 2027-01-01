import pytest

URL = "/api/v1/calculations/loan"


def _body(**overrides) -> dict:
    return {
        "principal": 150000,
        "interest_rate": 0.03,
        "first_installment": "2027-01-01",
        "installments": 300,
        "repayment_fee_rate": 0.01,
        **overrides,
    }


@pytest.mark.asyncio
async def test_returns_the_loan_installment_by_installment(client):
    response = await client.post(URL, json=_body())

    assert response.status_code == 200
    result = await response.get_json()
    assert result["start"] == "2026-12-01"
    assert result["scenarios"] == []
    loan = result["loan"]
    assert loan["first_installment"] == 711.32
    assert loan["interests"] == 63394.69
    assert loan["end"] == "2051-12-01"
    assert len(loan["periods"]) == 300
    assert loan["periods"][0] == {
        "date": "2027-01-01",
        "interests": 375,
        "principal": 336.32,
        "repaid": 0,
        "fee": 0,
        "outstanding": 149663.68,
    }


@pytest.mark.asyncio
async def test_compares_repayments(client):
    response = await client.post(
        URL,
        json=_body(
            rate_changes=[{"date": "2031-12-01", "interest_rate": 0.04}],
            scenarios=[
                [{"amount": 15000, "date": "2030-01-01"}],
                [
                    {
                        "amount": 50,
                        "date": "2028-01-01",
                        "frequency": "MONTHLY",
                        "until": "2029-12-31",
                        "effect": "INSTALLMENT",
                    }
                ],
            ],
            returns=[0, 0.02],
        ),
    )

    assert response.status_code == 200
    shorter, cheaper = (await response.get_json())["scenarios"]
    assert shorter["installments"] == 262
    assert shorter["interests"] == 62276.45
    assert shorter["break_even_return"] == 0.039164
    assert shorter["advantages"][0] == shorter["savings"]
    assert cheaper["repaid"] == 1200
    assert cheaper["installments_saved"] == 0
    assert cheaper["installment_drop"] > 0


@pytest.mark.asyncio
async def test_pays_the_principal_in_other_ways(client):
    linear, interest_only = [
        await (await client.post(URL, json=_body(**overrides))).get_json()
        for overrides in (
            {"amortization": "CONSTANT_PRINCIPAL", "interest_only_installments": 12},
            {"amortization": "INTEREST_ONLY"},
        )
    ]

    assert linear["loan"]["first_installment"] == 375
    assert linear["loan"]["periods"][12]["principal"] == 520.83
    assert interest_only["loan"]["interests"] == 112500
    assert interest_only["loan"]["periods"][-1]["principal"] == 150000


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("overrides", "message"),
    [
        ({"principal": 0}, "principal"),
        ({"principal": "a lot"}, "principal"),
        ({"installments": None}, "installment"),
        ({"installments": None, "installment": 100}, "cover the interests"),
        ({"first_installment": "soon"}, "first_installment"),
        ({"frequency": "DAILY"}, "frequency"),
        ({"amortization": "NEVER"}, "amortization"),
        (
            {"scenarios": [[{"amount": 1, "date": "2020-01-01"}]]},
            "before the loan starts",
        ),
    ],
)
async def test_rejects_wrong_data(client, overrides, message):
    response = await client.post(URL, json=_body(**overrides))

    assert response.status_code == 400
    result = await response.get_json()
    assert result["code"] == "INVALID_REQUEST"
    assert message in result["message"]


@pytest.mark.asyncio
async def test_rejects_an_empty_request(client):
    response = await client.post(URL, json={})

    assert response.status_code == 400
