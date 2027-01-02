from datetime import date, timedelta
from unittest.mock import AsyncMock, MagicMock

import pytest

from domain.dezimal import Dezimal
from domain.instrument import InstrumentDataRequest, InstrumentType
from infrastructure.client.instrument.quefondos_client import QueFondosClient

ISIN, PLAN = "LU0996182563", "N5396"
FUND = InstrumentType.MUTUAL_FUND


def _results(section, **names):
    return "".join(
        f'<tr class="par"><td class="fondo"><a href="/es/{section}/ficha/index.html'
        f'?isin={code}" title="Consultar el informe : {name}">{name}</a></td>'
        '<td class="valor">20,262430</td></tr>'
        for code, name in names.items()
    )


def _product(code=PLAN, value="1.020,262430 EUR", currency="EUR", priced_on=None):
    day = (priced_on or date.today()).strftime("%d/%m/%Y")
    rows = {
        "Valor liquidativo: ": value,
        "Patrimonio (miles de euros):": "215.909,79",
        "Fecha: ": day,
        "Fecha de constituci&oacute;n: ": "26/11/2020",
        "Divisa: ": currency,
    }
    return (
        f"<title>ACCIONES &amp; BONOS (H) ({code}) · GESTORA (ES) - Informe</title>"
        + "".join(
            f'<p>\n <span class="floatleft">{label}</span>'
            f'<span class="floatright">{text}</span>\n</p>'
            for label, text in rows.items()
        )
    )


# what it shows, with a 200, for a code it does not have
UNKNOWN = "<title>Ficha: {NFONDO} ({ISIN}) · {NP02}</title>"


def _client(**pages):
    """Answers with the page of each section, funds or plans."""

    async def get(url, params, timeout):
        page = pages[url.removeprefix(QueFondosClient.BASE_URL).split("/")[1]]
        response = MagicMock(
            raise_for_status=MagicMock(
                side_effect=page if isinstance(page, Exception) else None
            )
        )
        response.text = AsyncMock(return_value=page)
        return response

    client = QueFondosClient()
    client._session = MagicMock(get=AsyncMock(side_effect=get))
    return client


def _asked(client):
    return [
        (call.args[0].removeprefix(QueFondosClient.BASE_URL), call.kwargs["params"])
        for call in client._session.get.await_args_list
    ]


@pytest.mark.asyncio
async def test_searches_funds_and_plans_by_name_the_closest_first():
    client = _client(
        fondos=_results(
            "fondos",
            ES0137642015="FONDO ESPAÑA INDEXA",
            ES0148019005="INDEXA RV ESPAÑA, FI",
            LU2572257124="INDEXA MSCI WORLD UCITS ETF DIS",
        ),
        planes=_results("planes", N5137="INDEXA ESPAÑA &amp; BONOS"),
    )

    found = await client.search(InstrumentDataRequest(type=FUND, name="Índexa españa"))

    assert [(entry.isin, entry.name) for entry in found] == [
        ("N5137", "INDEXA ESPAÑA & BONOS"),
        ("ES0137642015", "FONDO ESPAÑA INDEXA"),
        ("ES0148019005", "INDEXA RV ESPAÑA, FI"),
    ]
    assert {entry.type for entry in found} == {FUND}
    # it only knows the names without accents, but with their ñ
    assert [(path, params["nfondoSpell"]) for path, params in _asked(client)] == [
        ("/fondos/buscador/resumen.html", "INDEXA ESPAÑA"),
        ("/planes/buscador/resumen.html", "INDEXA ESPAÑA"),
    ]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("code", "section"), [(ISIN, "fondos"), (PLAN, "planes"), (PLAN.lower(), "planes")]
)
async def test_searches_by_code_only_where_it_can_be(code, section):
    client = _client(**{section: _results(section, **{code.upper(): "PRODUCTO"})})

    [found] = await client.search(InstrumentDataRequest(type=FUND, isin=code))

    assert (found.isin, found.name) == (code.upper(), "PRODUCTO")
    [(path, params)] = _asked(client)
    assert path == f"/{section}/buscador/resumen.html"
    assert params["isinSpell"] == code.upper()


@pytest.mark.asyncio
async def test_finds_nothing():
    client = _client(fondos="<table></table>", planes="<table></table>")

    assert await client.search(InstrumentDataRequest(type=FUND, name="nada")) == []


@pytest.mark.asyncio
@pytest.mark.parametrize("type", [InstrumentType.ETF, InstrumentType.STOCK])
async def test_only_searches_funds(type):
    client = _client()

    assert await client.search(InstrumentDataRequest(type=type, isin=ISIN)) == []
    client._session.get.assert_not_awaited()


@pytest.mark.asyncio
async def test_a_failed_search_is_not_an_empty_one():
    client = _client(fondos=RuntimeError("HTTP 503"), planes="")

    with pytest.raises(RuntimeError):
        await client.search(InstrumentDataRequest(type=FUND, name="indexa"))


@pytest.mark.asyncio
@pytest.mark.parametrize(("code", "section"), [(ISIN, "fondos"), (PLAN, "planes")])
async def test_reads_the_last_price(code, section):
    client = _client(**{section: _product(code)})

    info = await client.get_instrument_info(code, FUND)

    assert info.name == "ACCIONES & BONOS (H)"
    assert (info.price, info.currency) == (Dezimal("1020.262430"), "EUR")
    assert _asked(client) == [(f"/{section}/ficha/index.html", {"isin": code})]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "page",
    [
        pytest.param(UNKNOWN, id="unknown"),
        pytest.param(_product(value="0,000010 EUR"), id="without a price"),
        # its price is turned into euros
        pytest.param(_product(currency="USD"), id="in another currency"),
        pytest.param(
            _product(priced_on=date.today() - timedelta(days=90)), id="closed long ago"
        ),
    ],
)
async def test_no_info_without_a_price_to_trust(page):
    assert await _client(planes=page).get_instrument_info(PLAN, FUND) is None


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("query", "type"), [("Indexa Bolsa", FUND), (ISIN, InstrumentType.ETF)]
)
async def test_only_knows_the_price_of_funds_by_their_code(query, type):
    client = _client()

    assert await client.get_instrument_info(query, type) is None
    client._session.get.assert_not_awaited()
