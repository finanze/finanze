"""Region and sector of the portfolio through the real use cases, on a migrated
database: what is registered, looked for, classified by hand and added up."""

import asyncio
import json
import sqlite3
from dataclasses import replace
from datetime import datetime, timedelta
from io import BytesIO
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

import httpx
import pytest
import pytest_asyncio
from dateutil.tz import tzlocal
from quart.datastructures import FileStorage

from application.ports.ai_client import AIClient
from application.use_cases import update_instrument_profiles as update_module
from application.use_cases.get_portfolio_exposure import GetPortfolioExposureImpl
from application.use_cases.set_instrument_exposure import SetInstrumentExposureImpl
from application.use_cases.suggest_instrument_exposure import (
    SuggestInstrumentExposureImpl,
)
from application.use_cases.update_instrument_profiles import (
    UpdateInstrumentProfilesImpl,
)
from domain.ai import (
    AIClientFeature,
    AIGeneration,
    AIGenerationStatus,
    AIInputModality,
    AIModel,
    AIModelCapability,
    AIReasoningEffort,
)
from domain.data_init import DatasourceInitContext
from domain.dezimal import Dezimal
from domain.exception.exceptions import (
    AIProviderError,
    AIProviderErrorCode,
    ExecutionConflict,
    TooManyRequests,
)
from domain.external_integration import ExternalIntegrationId
from domain.global_position import (
    AssetType,
    EquityType,
    FundDetail,
    FundInvestments,
    FundType,
    GlobalPosition,
    ProductType,
    StockDetail,
    StockInvestments,
)
from domain.instrument_exposure import (
    AssetBucket,
    ExposureLookup,
    ExposureSource,
    InstrumentComposition,
    Region,
    Sector,
)
from domain.native_entities import F24, IBKR
from domain.settings import AIConfig, AIProviderEntry, PartialSettings
from infrastructure.ai.ai_task_runner import AITaskRunner
from infrastructure.ai_exposure.ai_instrument_exposure_suggester import (
    AIInstrumentExposureSuggester,
)
from infrastructure.ai_import import import_document
from infrastructure.ai_import.import_document import ImportDocumentReader
from infrastructure.controller.config import quart
from infrastructure.controller.exception_handler import register_exception_handlers
from infrastructure.controller.routes.portfolio_exposure import portfolio_exposure
from infrastructure.controller.routes.set_instrument_exposure import (
    set_instrument_exposure,
)
from infrastructure.controller.routes.suggest_instrument_exposure import (
    suggest_instrument_exposure,
)
from infrastructure.controller.routes.update_instrument_profiles import (
    update_instrument_profiles,
)
from infrastructure.repository.db.client import DBClient
from infrastructure.repository.db.upgrader import DatabaseUpgrader
from infrastructure.repository.db.version_registry import versions
from infrastructure.repository.instrument.instrument_repository import (
    InstrumentRepository,
)
from infrastructure.repository.position.position_repository import (
    PositionSQLRepository,
)

D = Dezimal
URL = "/api/v1/assets/instruments/exposure"
APPLE, WORLD, PLAN = "US0378331005", "IE00B4L5Y983", "N5396"
TECHNOLOGY = InstrumentComposition(
    ExposureSource.FINANCE_DATABASE,
    regions={Region.UNITED_STATES: D(100)},
    sectors={Sector.TECHNOLOGY: D(100)},
)
WORLD_SHARES = InstrumentComposition(
    ExposureSource.FINECT,
    {AssetBucket.EQUITY: D(98), AssetBucket.CASH: D(2)},
    {Region.UNITED_STATES: D(70), Region.JAPAN: D(28)},
    {Sector.TECHNOLOGY: D(98)},
)


def _stock(isin, value, ticker="", type=EquityType.STOCK, currency="EUR"):
    return StockDetail(
        id=uuid4(),
        name=f"Name of {isin or ticker}",
        ticker=ticker,
        isin=isin,
        shares=D(1),
        market_value=D(value),
        currency=currency,
        type=type,
        initial_investment=D(value),
    )


def _plan(value):
    return FundDetail(
        id=uuid4(),
        name="Bond plan",
        isin=PLAN,
        market=None,
        shares=D(1),
        market_value=D(value),
        currency="EUR",
        type=FundType.PENSION_FUND,
        asset_type=AssetType.FIXED_INCOME,
        initial_investment=D(value),
    )


AI_MODEL = ("OPENAI", "gpt-6")
ANSWER = {
    "assets_basis": "PUBLISHED",
    "areas_basis": "PUBLISHED",
    "sectors_basis": "ESTIMATE",
    "as_of": "2026-11",
    "sources": ["https://manager.example/fund"],
    "assets": [{"code": "EQUITY", "weight": 90}, {"code": "CASH", "weight": 10}],
    "areas": [{"code": "US", "weight": 60.5}, {"code": "JP", "weight": 39.5}],
    "sectors": [{"code": "ENERGY", "weight": 100}],
}
ORIGIN = {
    "basis": "PUBLISHED",
    "provider": "OPENAI",
    "model": "gpt-6",
    "as_of": "2026-11",
    "links": ["https://manager.example/fund"],
}


class FakeAIClient(AIClient):
    def __init__(self):
        self.capabilities = {
            AIModelCapability.STRUCTURED_OUTPUT,
            AIModelCapability.REASONING,
            AIModelCapability.WEB_SEARCH,
        }
        self.modalities = {AIInputModality.TEXT}
        self.answers = [json.dumps(ANSWER)]
        self.status = AIGenerationStatus.COMPLETED
        self.requests = []

    async def setup(self, payload):
        pass

    def features(self):
        return {AIClientFeature.GENERATION, AIClientFeature.ATTACHMENTS}

    async def get_model(self, model_id, credentials):
        return AIModel(
            model_id, model_id, self.capabilities, input_modalities=self.modalities
        )

    async def generate(self, request, credentials):
        self.requests.append(request)
        answer = self.answers[0]
        if isinstance(answer, Exception):
            raise answer
        return AIGeneration(status=self.status, text=answer)


class _App:
    def __init__(self, client, connection, tmp_path):
        self.connection = connection
        self.known = {APPLE: TECHNOLOGY, WORLD: WORLD_SHARES}
        self.answered = True
        self.provider = AsyncMock()
        self.provider.lookup.side_effect = self._lookup
        self.positions = PositionSQLRepository(client)
        self.instruments = InstrumentRepository(client)
        self.entity_port = AsyncMock()
        self.entity_port.get_disabled_entities.return_value = []
        rates = AsyncMock()
        rates.get.return_value = {"EUR": {"USD": D("1.25")}}

        self.update_uc = UpdateInstrumentProfilesImpl(
            self.instruments, self.provider, self.positions, self.entity_port
        )
        set_uc = SetInstrumentExposureImpl(self.instruments, self.positions)
        get_uc = GetPortfolioExposureImpl(
            self.instruments, self.positions, self.entity_port, rates
        )

        self.ai = FakeAIClient()
        self.other_ai = FakeAIClient()
        self.integrations = AsyncMock()
        self.integrations.get_payload.return_value = {"api_key": "k"}
        self.config = AsyncMock()
        self.priorities(AI_MODEL)
        suggester = AIInstrumentExposureSuggester(
            self.config,
            AITaskRunner(
                self.integrations,
                {
                    ExternalIntegrationId.OPENAI: self.ai,
                    ExternalIntegrationId.ANTHROPIC: self.other_ai,
                },
            ),
            ImportDocumentReader(AsyncMock()),
        )
        self.sheets = AsyncMock()
        suggester._session = self.sheets
        suggest_uc = SuggestInstrumentExposureImpl(self.positions, suggester)

        static_dir = tmp_path / "static"
        static_dir.mkdir()
        app = quart(static_dir)
        register_exception_handlers(app)

        @app.route(URL, methods=["GET"])
        async def get_route():
            return await portfolio_exposure(get_uc)

        @app.route(URL, methods=["PUT"])
        async def set_route():
            return await set_instrument_exposure(set_uc)

        @app.route(f"{URL}/suggestion", methods=["POST"])
        async def suggest_route():
            return await suggest_instrument_exposure(suggest_uc)

        @app.route(f"{URL}/update", methods=["POST"])
        async def update_route():
            return await update_instrument_profiles(self.update_uc)

        self.http = app.test_client()

    async def _lookup(self, instrument):
        composition = self.known.get(instrument.key)
        return ExposureLookup([composition] if composition else [], self.answered)

    def looked_for(self):
        keys = [call.args[0].key for call in self.provider.lookup.await_args_list]
        self.provider.lookup.reset_mock()
        return sorted(keys)

    def forget_when_checked(self):
        self.connection.execute("UPDATE instruments SET checked_at = NULL")
        self.connection.commit()

    def checked_hours_ago(self, hours):
        when = datetime.now(tzlocal()) - timedelta(hours=hours)
        self.connection.execute(
            "UPDATE instruments SET checked_at = ?", (when.isoformat(),)
        )
        self.connection.commit()

    async def hold(self, entity=IBKR, stocks=(), funds=()):
        products = {}
        if stocks:
            products[ProductType.STOCK_ETF] = StockInvestments(list(stocks))
        if funds:
            products[ProductType.FUND] = FundInvestments(list(funds))
        await self.positions.save(
            GlobalPosition(id=uuid4(), entity=entity, products=products)
        )

    async def update(self, params=""):
        response = await self.http.post(f"{URL}/update{params}")
        assert response.status_code == 200
        return await response.get_json()

    async def exposure(self, params=""):
        response = await self.http.get(f"{URL}?base_currency=EUR{params}")
        assert response.status_code == 200
        return await response.get_json()

    def priorities(self, *entries):
        self.config.load_sections.return_value = PartialSettings(
            ai=AIConfig(providers=[AIProviderEntry(*entry) for entry in entries])
        )

    async def suggest(self, key=WORLD, file=None, **form):
        response = await self.http.post(
            f"{URL}/suggestion",
            form={"key": key, **form},
            files={"file": file} if file else None,
        )
        return response.status_code, await response.get_json()

    async def classify(self, key, dimension, weights, ai=None):
        response = await self.http.put(
            URL,
            json={"key": key, "dimension": dimension, "weights": weights, "ai": ai},
        )
        body = await response.get_json() if response.status_code != 204 else None
        return response.status_code, body and body["code"]

    async def holding(self, key):
        [holding] = [h for h in (await self.exposure())["holdings"] if h["key"] == key]
        return holding


@pytest_asyncio.fixture
async def app(tmp_path):
    connection = sqlite3.connect(":memory:")
    connection.row_factory = sqlite3.Row
    client = DBClient(connection)
    await DatabaseUpgrader(
        client, versions, DatasourceInitContext(config=AsyncMock())
    ).upgrade()
    yield _App(client, connection, tmp_path)
    connection.close()


def _slices(slices):
    return {s["code"]: (s["value"], s["percentage"]) for s in slices}


@pytest.mark.asyncio
async def test_adds_up_the_portfolio_by_region_and_sector(app):
    await app.hold(IBKR, [_stock(APPLE, 125, "AAPL", currency="USD")], [_plan(50)])
    await app.hold(
        F24, [_stock(WORLD, 200, "IWDA", EquityType.ETF), _stock("", 50, "san")]
    )

    assert await app.update() == {"registered": 3, "updated": 3, "unanswered": 0}
    exposure = await app.exposure()

    assert (exposure["currency"], exposure["total"]) == ("EUR", 400)
    assert _slices(exposure["regions"]) == {
        "UNITED_STATES": (240, 60),
        "JAPAN": (56, 14),
        "FIXED_INCOME": (50, 12.5),
        "CASH": (4, 1),
        "UNKNOWN": (50, 12.5),
    }
    assert _slices(exposure["sectors"]) == {
        "TECHNOLOGY": (296, 74),
        "FIXED_INCOME": (50, 12.5),
        "CASH": (4, 1),
        "UNKNOWN": (50, 12.5),
    }
    [world, apple, plan, unlisted] = exposure["holdings"]
    assert (world["key"], world["kind"], world["value"]) == (WORLD, "ETF", 200)
    assert world["region"]["source"] == "FINECT"
    assert world["region"]["weights"] == {"UNITED_STATES": 70, "JAPAN": 28, "CASH": 2}
    assert (apple["code"], apple["ticker"], apple["value"]) == (APPLE, "AAPL", 100)
    assert (plan["key"], plan["region"]["source"]) == (PLAN, "ENTITY")
    assert (unlisted["key"], unlisted["code"]) == ("SAN", None)
    assert unlisted["region"] is unlisted["sector"] is None


@pytest.mark.asyncio
async def test_only_of_some_products_or_entities(app):
    await app.hold(IBKR, [_stock(APPLE, 100)], [_plan(50)])
    await app.hold(F24, [_stock(WORLD, 200)])

    assert (await app.exposure("&product_type=FUND"))["total"] == 50
    assert (await app.exposure(f"&entity={F24.id}"))["total"] == 200
    app.entity_port.get_disabled_entities.return_value = [IBKR]
    assert (await app.exposure())["total"] == 200


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "query", ["", "?base_currency=EUR&product_type=X", "?base_currency=EUR&entity=1"]
)
async def test_rejects_a_wrong_query(app, query):
    response = await app.http.get(URL + query)

    assert response.status_code == 400


@pytest.mark.asyncio
async def test_is_not_looked_for_again_until_it_is_time(app, monkeypatch):
    app.known.pop(WORLD)
    await app.hold(stocks=[_stock(APPLE, 1), _stock(WORLD, 1, type=EquityType.ETF)])

    def in_days(days):
        class Later(datetime):
            @classmethod
            def now(cls, tz=None):
                return datetime.now(tz) + timedelta(days=days)

        monkeypatch.setattr(update_module, "datetime", Later)

    await app.update()
    assert app.looked_for() == [WORLD, APPLE]
    assert await app.update() == {"registered": 0, "updated": 0, "unanswered": 0}
    assert app.looked_for() == []

    app.answered = False
    in_days(7)
    assert (await app.update())["unanswered"] == 1
    assert app.looked_for() == [WORLD]
    # it could not be known whether nobody knows it
    app.known[WORLD] = WORLD_SHARES
    in_days(8)
    assert (await app.update())["updated"] == 1
    assert app.looked_for() == [WORLD]


@pytest.mark.asyncio
async def test_the_user_can_ask_for_all_of_it_again(app):
    await app.hold(stocks=[_stock(APPLE, 1), _stock(WORLD, 1, type=EquityType.ETF)])
    await app.update()
    app.looked_for()
    app.checked_hours_ago(2)
    app.known[WORLD] = TECHNOLOGY

    assert await app.update("?force=true") == {
        "registered": 0,
        "updated": 1,
        "unanswered": 0,
    }
    assert app.looked_for() == [WORLD, APPLE]
    # nor again and again
    assert (await app.update("?force=true"))["updated"] == 0
    assert app.looked_for() == []


@pytest.mark.asyncio
async def test_asking_again_loses_nothing_when_the_sources_fail(app):
    await app.hold(stocks=[_stock(WORLD, 1, type=EquityType.ETF)])
    await app.update()
    await app.classify(WORLD, "SECTOR", {"ENERGY": 100})
    before = await app.holding(WORLD)
    app.checked_hours_ago(2)
    app.known.clear()
    app.answered = False

    assert await app.update("?force=true") == {
        "registered": 0,
        "updated": 0,
        "unanswered": 1,
    }
    assert await app.holding(WORLD) == before
    # and the ones that failed can be asked for at once
    app.looked_for()
    await app.update("?force=true")
    assert app.looked_for() == [WORLD]


@pytest.mark.asyncio
async def test_the_user_can_ask_for_one_of_them_only(app):
    await app.hold(
        stocks=[
            _stock(APPLE, 1),
            _stock(WORLD, 1, type=EquityType.ETF),
            _stock("", 1, "san"),
        ]
    )
    await app.update()
    app.looked_for()
    app.known[WORLD] = app.known[APPLE] = WORLD_SHARES

    # even if it was answered a moment ago
    assert await app.update(f"?key={APPLE}") == {
        "registered": 0,
        "updated": 1,
        "unanswered": 0,
    }
    assert app.looked_for() == [APPLE]

    for nobody_knows in ("SAN", "US5949181045"):
        response = await app.http.post(f"{URL}/update?key={nobody_knows}")
        assert response.status_code == 404
    assert app.looked_for() == []


@pytest.mark.asyncio
async def test_what_was_found_is_kept_when_there_is_nothing_better(app, monkeypatch):
    await app.hold(stocks=[_stock(WORLD, 1, type=EquityType.ETF)])
    await app.update()
    app.known[WORLD] = InstrumentComposition(
        ExposureSource.EXTRAETF, {AssetBucket.EQUITY: D(98), AssetBucket.CASH: D(2)}
    )
    app.forget_when_checked()

    assert (await app.update())["updated"] == 0
    assert app.looked_for() == [WORLD, WORLD]
    assert (await app.holding(WORLD))["region"]["source"] == "FINECT"


@pytest.mark.asyncio
async def test_one_that_turns_out_to_be_an_etf_is_looked_for_as_such(app):
    await app.hold(stocks=[_stock(WORLD, 1)])
    await app.update()
    app.looked_for()

    await app.hold(F24, [_stock(WORLD, 1, type=EquityType.ETF)])

    assert (await app.update())["registered"] == 0
    assert app.looked_for() == [WORLD]


@pytest.mark.asyncio
async def test_two_updates_at_once(app):
    await app.hold(stocks=[_stock(APPLE, 1)])
    going_on = asyncio.Event()

    async def wait(_):
        await going_on.wait()
        return ExposureLookup([])

    app.provider.lookup.side_effect = wait
    first = asyncio.create_task(app.update_uc.execute())
    while not app.provider.lookup.await_count:
        await asyncio.sleep(0)

    with pytest.raises(ExecutionConflict):
        await app.update_uc.execute()
    going_on.set()
    await first


@pytest.mark.asyncio
async def test_the_user_can_classify_and_go_back(app):
    await app.hold(stocks=[_stock(WORLD, 100, type=EquityType.ETF)])
    await app.update()

    assert await app.classify(WORLD, "REGION", {"JAPAN": 60, "CASH": 10}) == (204, None)
    region = (await app.holding(WORLD))["region"]
    assert (region["source"], region["weights"]) == (
        "MANUAL",
        {"JAPAN": 60, "CASH": 10},
    )
    assert _slices((await app.exposure())["regions"])["UNKNOWN"] == (30, 30)
    assert (await app.holding(WORLD))["sector"]["source"] == "FINECT"

    # and it stays whatever is found later
    app.forget_when_checked()
    await app.update()
    assert (await app.holding(WORLD))["region"]["source"] == "MANUAL"

    assert await app.classify(WORLD, "REGION", None) == (204, None)
    assert (await app.holding(WORLD))["region"]["source"] == "FINECT"


@pytest.mark.asyncio
async def test_the_user_can_classify_what_has_no_isin(app):
    await app.hold(stocks=[_stock("", 100, "san")])
    await app.update()

    assert await app.classify(" san ", "SECTOR", {"ENERGY": 100}) == (204, None)
    assert (await app.holding("SAN"))["sector"]["weights"] == {"ENERGY": 100}
    await app.update()
    assert app.looked_for() == []


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("key", "dimension", "weights", "answer"),
    [
        ("NOBODY", "REGION", {"JAPAN": 100}, (404, "INSTRUMENT_NOT_FOUND")),
        ("NOBODY", "REGION", None, (404, "INSTRUMENT_NOT_FOUND")),
        (APPLE, "REGION", {"JAPAN": 60}, (400, "INVALID_INSTRUMENT_EXPOSURE")),
        (APPLE, "REGION", {"ENERGY": 100}, (400, "INVALID_INSTRUMENT_EXPOSURE")),
        (APPLE, "COLOUR", {"JAPAN": 100}, (400, "INVALID_REQUEST")),
        (APPLE, "REGION", {"JAPAN": "x"}, (400, "INVALID_REQUEST")),
        (APPLE, "REGION", ["JAPAN"], (400, "INVALID_REQUEST")),
        ("", "REGION", {"JAPAN": 100}, (400, "INVALID_REQUEST")),
        (None, "REGION", {"JAPAN": 100}, (400, "INVALID_REQUEST")),
    ],
)
async def test_rejects_a_wrong_classification(app, key, dimension, weights, answer):
    await app.hold(stocks=[_stock(APPLE, 100)])

    assert await app.classify(key, dimension, weights) == answer
    assert (await app.holding(APPLE))["region"] is None


def _fund(sheet=None):
    return replace(_plan(100), info_sheet_url=sheet, asset_type=None)


@pytest.mark.asyncio
async def test_an_ai_proposes_without_saving_anything(app):
    await app.hold(stocks=[_stock(WORLD, 100, type=EquityType.ETF)])

    status, suggestion = await app.suggest(webSearch="true")

    assert status == 200
    assert (suggestion["provider"], suggestion["model"]) == AI_MODEL
    assert suggestion["web_searched"] is True
    assert suggestion["region"]["weights"] == {
        "UNITED_STATES": 54.45,
        "JAPAN": 35.55,
        "CASH": 10,
    }
    assert suggestion["region"]["ai"] == ORIGIN
    assert suggestion["sector"]["weights"] == {"ENERGY": 90, "CASH": 10}
    assert suggestion["sector"]["ai"] == {
        **ORIGIN,
        "basis": "ESTIMATE",
        "as_of": None,
    }
    [request] = app.ai.requests
    assert request.web_searches
    assert request.reasoning_effort == AIReasoningEffort.MEDIUM
    # what the user has in it is nobody's business
    assert json.loads(request.messages[0].content.split("\n", 1)[1]) == {
        "name": f"Name of {WORLD}",
        "code": WORLD,
        "kind": "ETF",
    }
    assert (await app.holding(WORLD))["region"] is None


@pytest.mark.asyncio
async def test_what_an_ai_fills_in_gives_way_to_a_source(app):
    await app.hold(stocks=[_stock(WORLD, 100, type=EquityType.ETF)])
    world = app.known.pop(WORLD)
    await app.update()

    saved = await app.classify(WORLD, "REGION", {"JAPAN": 100}, ORIGIN)
    assert saved == (204, None)
    region = (await app.holding(WORLD))["region"]
    assert (region["source"], region["manual"]) == ("AI", False)
    assert region["ai"] == ORIGIN

    app.known[WORLD] = world
    app.forget_when_checked()
    await app.update()
    region = (await app.holding(WORLD))["region"]
    assert (region["source"], region["ai"]) == ("FINECT", None)


@pytest.mark.asyncio
async def test_what_an_ai_says_over_other_data_stays_until_the_user_goes_back(app):
    await app.hold(stocks=[_stock(WORLD, 100, type=EquityType.ETF)])
    await app.update()

    await app.classify(WORLD, "REGION", {"JAPAN": 100}, ORIGIN)
    app.forget_when_checked()
    await app.update()
    region = (await app.holding(WORLD))["region"]
    assert (region["source"], region["manual"]) == ("AI", True)

    await app.classify(WORLD, "REGION", None)
    assert (await app.holding(WORLD))["region"]["source"] == "FINECT"


@pytest.mark.asyncio
async def test_the_user_can_remove_what_an_ai_filled_in(app):
    await app.hold(stocks=[_stock(WORLD, 100, type=EquityType.ETF)])
    await app.classify(WORLD, "REGION", {"JAPAN": 100}, ORIGIN)
    await app.classify(WORLD, "REGION", {"AFRICA": 100}, ORIGIN)
    assert (await app.holding(WORLD))["region"]["weights"] == {"AFRICA": 100}

    await app.classify(WORLD, "REGION", None)

    assert (await app.holding(WORLD))["region"] is None


@pytest.mark.asyncio
async def test_goes_to_the_next_model_when_one_fails(app):
    await app.hold(stocks=[_stock(WORLD, 100, type=EquityType.ETF)])
    app.priorities(AI_MODEL, ("ANTHROPIC", "claude"))
    app.ai.answers = [AIProviderError(AIProviderErrorCode.UNAVAILABLE, "down")]

    status, suggestion = await app.suggest()

    assert (status, suggestion["provider"]) == (200, "ANTHROPIC")


@pytest.mark.asyncio
async def test_the_model_chosen_for_once_is_the_only_one_asked(app):
    await app.hold(stocks=[_stock(WORLD, 100, type=EquityType.ETF)])
    chosen = json.dumps({"provider": "ANTHROPIC", "model": "claude"})

    _, suggestion = await app.suggest(model=chosen)
    assert suggestion["provider"] == "ANTHROPIC"

    app.other_ai.answers = [
        AIProviderError(AIProviderErrorCode.INSUFFICIENT_FUNDS, "no money")
    ]
    assert await app.suggest(model=chosen) == (
        502,
        {"code": "AI_MODEL_FAILED", "reason": "INSUFFICIENT_FUNDS"},
    )
    assert app.ai.requests == []


@pytest.mark.asyncio
async def test_a_model_that_searches_goes_first_to_search(app):
    await app.hold(stocks=[_stock(WORLD, 100, type=EquityType.ETF)])
    app.priorities(AI_MODEL, ("ANTHROPIC", "claude"))
    app.ai.capabilities = {AIModelCapability.STRUCTURED_OUTPUT}

    assert (await app.suggest(webSearch="true"))[1]["provider"] == "ANTHROPIC"
    assert (await app.suggest())[1]["provider"] == "OPENAI"

    # without any, it says what it can, and not that it was published
    app.priorities(AI_MODEL)
    _, suggestion = await app.suggest(webSearch="true")
    assert suggestion["web_searched"] is False
    assert suggestion["region"]["ai"]["basis"] == "ESTIMATE"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("answer", "status", "reason"),
    [
        ("not json", AIGenerationStatus.COMPLETED, "INVALID_RESPONSE"),
        ("{}", AIGenerationStatus.COMPLETED, "INVALID_RESPONSE"),
        (
            json.dumps({**ANSWER, "sectors": [{"code": "FOOD", "weight": 1}]}),
            AIGenerationStatus.COMPLETED,
            "INVALID_RESPONSE",
        ),
        (
            json.dumps({**ANSWER, "areas": [{"code": "US", "weight": None}]}),
            AIGenerationStatus.COMPLETED,
            "INVALID_RESPONSE",
        ),
        (json.dumps(ANSWER), AIGenerationStatus.INCOMPLETE, "INCOMPLETE"),
        (None, AIGenerationStatus.REFUSED, "REFUSED"),
        (TooManyRequests(), AIGenerationStatus.COMPLETED, "RATE_LIMITED"),
    ],
)
async def test_tells_why_the_model_failed(app, answer, status, reason):
    await app.hold(stocks=[_stock(WORLD, 100, type=EquityType.ETF)])
    app.ai.answers, app.ai.status = [answer], status

    assert await app.suggest() == (502, {"code": "AI_MODEL_FAILED", "reason": reason})


@pytest.mark.asyncio
async def test_reads_the_answer_after_what_it_tells_of_its_search(app):
    await app.hold(stocks=[_stock(WORLD, 100, type=EquityType.ETF)])
    app.ai.answers = [f"I looked at {{two}} pages.\n{json.dumps(ANSWER)}"]

    assert (await app.suggest())[0] == 200


@pytest.mark.asyncio
async def test_an_ai_that_knows_nothing_proposes_nothing(app):
    await app.hold(stocks=[_stock(WORLD, 100, type=EquityType.ETF)])
    app.ai.answers = [json.dumps({**ANSWER, "assets": [], "areas": [], "sectors": []})]

    status, suggestion = await app.suggest()

    assert status == 200
    assert suggestion["region"] is suggestion["sector"] is None


@pytest.mark.asyncio
async def test_there_is_no_model_to_ask(app):
    await app.hold(stocks=[_stock(WORLD, 100, type=EquityType.ETF)])
    nobody = (422, {"code": "AI_NO_MODEL", "reason": None})

    app.ai.capabilities = {AIModelCapability.DECISIONS}
    assert await app.suggest() == nobody
    app.priorities()
    assert await app.suggest() == nobody
    app.integrations.get_payload.return_value = None
    assert await app.suggest(model=json.dumps(dict(provider="OPENAI", model="x"))) == (
        nobody
    )


@pytest.mark.asyncio
async def test_reads_the_document_of_the_user(app):
    await app.hold(stocks=[_stock(WORLD, 100, type=EquityType.ETF)])

    status, suggestion = await app.suggest(
        file=FileStorage(BytesIO(b"Japan 100 %"), "sheet.txt"),
        instructions="Class A",
    )

    assert (status, suggestion["document_read"]) == (200, True)
    assert suggestion["region"]["ai"]["basis"] == "PUBLISHED"
    prompt = app.ai.requests[0].messages[0].content
    assert "<document>\nJapan 100 %\n</document>" in prompt
    assert "Class A" in prompt


@pytest.mark.asyncio
async def test_a_picture_needs_a_model_that_sees(app):
    await app.hold(stocks=[_stock(WORLD, 100, type=EquityType.ETF)])

    def picture():
        return FileStorage(BytesIO(b"\x89PNG\r\n\x1a\n" + bytes(20)), "sheet.png")

    assert await app.suggest(file=picture()) == (
        422,
        {"code": "AI_VISION_UNSUPPORTED", "reason": None},
    )
    app.ai.modalities = {AIInputModality.TEXT, AIInputModality.IMAGE}
    assert (await app.suggest(file=picture()))[0] == 200
    assert len(app.ai.requests[0].messages[0].attachments) == 1


@pytest.mark.asyncio
async def test_a_document_that_cannot_be_read(app):
    await app.hold(stocks=[_stock(WORLD, 100, type=EquityType.ETF)])

    assert await app.suggest(file=FileStorage(BytesIO(b"%PDF-broken"), "a.pdf")) == (
        422,
        {"code": "AI_INVALID_DOCUMENT", "reason": "UNSUPPORTED_FILE_FORMAT"},
    )


@pytest.mark.asyncio
async def test_the_sheet_of_the_entity_helps_when_it_can_be_read(app, monkeypatch):
    await app.hold(funds=[_fund("https://bank.example/kid.pdf?apiKey=secret")])
    assert (await app.holding(PLAN))["has_sheet"] is True
    response = Mock(ok=True, read=AsyncMock(return_value=b"%PDF-1.4"))
    app.sheets.get.return_value = response
    monkeypatch.setattr(
        import_document, "_pdf_texts", lambda _: ["At least 75 % in shares of Japan"]
    )

    _, suggestion = await app.suggest(PLAN, entitySheet="true")
    assert suggestion["document_read"] is True
    content = app.ai.requests[-1].messages[0].content
    assert "At least 75 % in shares of Japan" in content
    assert "secret" not in content

    for failure in (
        {"side_effect": httpx.ConnectError("down")},
        {"return_value": Mock(ok=False)},
        {"return_value": Mock(ok=True, read=AsyncMock(return_value=b"<html>"))},
    ):
        app.sheets.get.configure_mock(**{"side_effect": None, **failure})
        status, suggestion = await app.suggest(PLAN, entitySheet="true")
        assert (status, suggestion["document_read"]) == (200, False)

    app.sheets.get.reset_mock()
    await app.suggest(PLAN)
    app.sheets.get.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("form", "status"),
    [
        ({"key": "NOBODY"}, 404),
        ({"key": " "}, 400),
        ({"model": "gpt"}, 400),
        ({"model": "[1]"}, 400),
        ({"model": '{"provider": "OPENAI"}'}, 400),
        ({"instructions": "x" * 1001}, 400),
    ],
)
async def test_rejects_a_wrong_suggestion_request(app, form, status):
    await app.hold(stocks=[_stock(WORLD, 100, type=EquityType.ETF)])

    assert (await app.suggest(**form))[0] == status


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "origin", ["AI", {"provider": "OPENAI"}, {**ORIGIN, "basis": "GUESS"}]
)
async def test_rejects_a_wrong_origin(app, origin):
    await app.hold(stocks=[_stock(WORLD, 100, type=EquityType.ETF)])

    assert await app.classify(WORLD, "REGION", {"JAPAN": 100}, origin) == (
        400,
        "INVALID_REQUEST",
    )
