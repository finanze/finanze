import logging
import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field, replace
from datetime import date, datetime, time, timedelta
from enum import Enum
from hashlib import sha1
from typing import Any, Optional
from uuid import uuid4

import httpx
from dateutil.relativedelta import relativedelta
from dateutil.tz import tzlocal

from domain.constants import CAPITAL_GAINS_BASE_TAX
from domain.dezimal import Dezimal, sum_of
from domain.fetch_record import DataSource
from domain.fetch_result import FetchOptions
from domain.global_position import (
    AlternativeCategory,
    AlternativeDetail,
    AlternativeInfo,
    AlternativeInterestPayment,
    AlternativeInvestments,
    AlternativeState,
    AlternativeStructure,
    HistoricalPosition,
    ProductType,
    RealEstateCFDetail,
    RealEstateCFInvestments,
    UnreadProduct,
)
from domain.native_entities import SEGO
from domain.transactions import (
    AlternativeTx,
    BaseInvestmentTx,
    RealEstateCFTx,
    Transactions,
    TxType,
)
from infrastructure.client.entity.financial.sego.sego_client import SegoAPIClient

CENT = Dezimal("0.01")
WALLET_PAGE_SIZE = 100
WALLET_MAX_PAGES = 30
WALLET_SUCCESS_CODE = "000000"
WALLET_MEMORY = timedelta(days=360)
WALLET_TAG_REGEX = re.compile(r"(?:^|;)operacion:(.*?);type:([^;]+)")
WALLET_TAG_DATE_REGEX = re.compile(r";date:([^;]+)")
# days between a payment and the movement that withholds its taxes
WITHHOLDING_WINDOW = timedelta(days=5)

INTEREST_PAYMENTS = {
    "vencimiento": AlternativeInterestPayment.AT_MATURITY,
    "mensual": AlternativeInterestPayment.MONTHLY,
    "trimestral": AlternativeInterestPayment.QUARTERLY,
    "semestral": AlternativeInterestPayment.SEMIANNUALLY,
    "anual": AlternativeInterestPayment.YEARLY,
}


class SegoSection(str, Enum):
    VENTURE = "VENTURE"
    CREATIVE = "CREATIVE"
    REAL_ESTATE = "REAL_ESTATE"

    @property
    def product_type(self) -> ProductType:
        if self == SegoSection.REAL_ESTATE:
            return ProductType.REAL_ESTATE_CF
        return ProductType.ALTERNATIVE


CONTAINERS = {
    ProductType.ALTERNATIVE: AlternativeInvestments,
    ProductType.REAL_ESTATE_CF: RealEstateCFInvestments,
}
TITLE_FIELDS = {
    SegoSection.VENTURE: "nombreProyecto",
    SegoSection.CREATIVE: "proyectoNombre",
    SegoSection.REAL_ESTATE: "nombre",
}


class SegoOutcome(str, Enum):
    HELD = "HELD"
    RETURNED = "RETURNED"
    SOLD = "SOLD"
    FAILED = "FAILED"
    # the round was not completed and the money went back
    CANCELLED = "CANCELLED"


ROUND_OUTCOMES = {
    "financiado": (SegoOutcome.HELD, AlternativeState.ACTIVE),
    "devuelto": (SegoOutcome.RETURNED, AlternativeState.REPAID),
    "disputa": (SegoOutcome.HELD, AlternativeState.DISPUTE),
    "sin-exito": (SegoOutcome.CANCELLED, AlternativeState.FAILED),
    "no-financiado": (SegoOutcome.CANCELLED, AlternativeState.FAILED),
    "pre-funding": (SegoOutcome.HELD, AlternativeState.FUNDING),
    "ronda-abierta": (SegoOutcome.HELD, AlternativeState.FUNDING),
    "overfunding": (SegoOutcome.HELD, AlternativeState.FUNDING),
    "en-estudio": (SegoOutcome.HELD, AlternativeState.FUNDING),
    "publicado": (SegoOutcome.HELD, AlternativeState.FUNDING),
    "privado": (SegoOutcome.HELD, AlternativeState.FUNDING),
    "pendiente": (SegoOutcome.HELD, AlternativeState.FUNDING),
}
STAKE_OUTCOMES = {
    "activa": (SegoOutcome.HELD, AlternativeState.ACTIVE),
    "venta-parcial": (SegoOutcome.HELD, AlternativeState.PARTIALLY_SOLD),
    "ipo": (SegoOutcome.HELD, AlternativeState.LISTED),
    "vendida": (SegoOutcome.HELD, AlternativeState.SOLD),
    "fallida": (SegoOutcome.FAILED, AlternativeState.FAILED),
}
# stakes the investor may have told SEGO how much they were sold for
DIVESTED_STATES = {
    AlternativeState.PARTIALLY_SOLD,
    AlternativeState.LISTED,
    AlternativeState.SOLD,
    AlternativeState.FAILED,
}
REAL_ESTATE_STATES = {
    AlternativeState.FUNDING: "UNDER_REVIEW",
    AlternativeState.DISPUTE: "DISPUTE",
    AlternativeState.REPAID: "COMPLETED",
}


@dataclass
class SegoPurchase:
    amount: Dezimal
    date: Optional[datetime]


@dataclass
class SegoReturn:
    type: TxType
    amount: Dezimal
    date: datetime
    # SEGO is correcting it, so its amount is not reliable yet
    under_review: bool = False


@dataclass
class SegoMovement:
    project: str
    type: str
    amount: Dezimal
    date: datetime


@dataclass
class SegoProject:
    section: SegoSection
    slug: str
    project_id: int
    # as SEGO calls it, which two projects may share
    title: str
    lending: bool = True
    outcome: SegoOutcome = SegoOutcome.HELD
    state: AlternativeState = AlternativeState.ACTIVE
    purchases: list[SegoPurchase] = field(default_factory=list)
    name: str = ""
    interest_rate: Optional[Dezimal] = None
    start: Optional[datetime] = None
    maturity: Optional[date] = None
    info: Optional[AlternativeInfo] = None
    recovered: Dezimal = field(default_factory=lambda: Dezimal(0))
    ended: Optional[datetime] = None
    # why what SEGO tells of it could not be understood
    error: Optional[Exception] = None

    @property
    def product_type(self) -> ProductType:
        return self.section.product_type

    @property
    def amount(self) -> Dezimal:
        return round(sum_of(purchase.amount for purchase in self.purchases), 2)

    @property
    def pending(self) -> Dezimal:
        if self.outcome != SegoOutcome.HELD:
            return Dezimal(0)
        return max(self.amount - self.recovered, Dezimal(0))


def _decimal(value: Any) -> Optional[Dezimal]:
    """A figure that may come as a number or as Spanish text («1.234,56 €»)."""
    if isinstance(value, str):
        value = re.sub(r"[^\d.,-]", "", value)
        if "," in value:
            value = value.replace(".", "").replace(",", ".")
    if value is None or value == "":
        return None
    return Dezimal(str(value))


def _euros(value: Any) -> Dezimal:
    return round(abs(_decimal(value) or Dezimal(0)), 2)


def _rate(value: Any) -> Optional[Dezimal]:
    rate = _decimal(value)
    return round(rate / 100, 6) if rate is not None else None


def _moment(value: Any) -> Optional[datetime]:
    if not value:
        return None
    moment = datetime.fromisoformat(value)
    return moment if moment.tzinfo else moment.replace(tzinfo=tzlocal())


def _day(value: Any) -> Optional[date]:
    moment = _moment(value)
    return moment.astimezone(tzlocal()).date() if moment else None


def _months(value: Any) -> int:
    return int(float(_decimal(value) or 0))


def _name_key(name: str) -> str:
    return " ".join(name.split()).casefold()


class SegoProjects:
    """The Venture, Creative and Real Estate sections of SEGO, which share how a
    project is invested in and returned but not how they tell it. The ones that
    fail are told apart and do not stop the rest."""

    def __init__(self, client: SegoAPIClient):
        self._client = client
        self._log = logging.getLogger(__name__)

    async def held(self) -> HistoricalPosition:
        async def is_held(project: SegoProject) -> bool:
            if project.outcome == SegoOutcome.HELD:
                await self._date(project)
                await self._read_recovered(project)
            return project.outcome == SegoOutcome.HELD

        return await self._positions(is_held)

    async def history(self) -> HistoricalPosition:
        async def is_history(project: SegoProject) -> bool:
            if project.outcome == SegoOutcome.CANCELLED:
                return False
            await self._date(project)
            if not project.lending:
                await self._read_divestment(project)
            return True

        return await self._positions(is_history)

    async def transactions(
        self, registered_txs: set[str], options: FetchOptions
    ) -> Transactions:
        projects, failures = await self._load()
        # reading everything again without what is stored, the payments the wallet
        # forgot are unknown: the stored ones stay and the next sync, which knows
        # them, completes the rest
        incomplete = options.deep and any(
            project.section == SegoSection.REAL_ESTATE
            and project.outcome == SegoOutcome.HELD
            and project.start is not None
            and project.start < datetime.now(tzlocal()) - WALLET_MEMORY
            for project in projects
        )
        txs: list[BaseInvestmentTx] = []

        async def read(project: SegoProject):
            await self._date(project)
            stored = [
                tx
                for tx in options.stored_investment_txs
                if tx.name == project.name and tx.product_type == project.product_type
            ]
            txs.extend(
                await self._project_txs(
                    project,
                    registered_txs,
                    stored,
                    fill_gaps=not incomplete
                    or project.section != SegoSection.REAL_ESTATE,
                )
            )

        unread = await self._read_each(projects, failures, read)
        return Transactions(investment=txs, incomplete=incomplete, unread=unread)

    # ---------- Projects ----------
    async def _load(self) -> tuple[list[SegoProject], dict[ProductType, Exception]]:
        """The projects of every section and why the ones missing could not be read."""
        sections = (
            (
                SegoSection.VENTURE,
                self._client.get_venture_investments,
                self._map_venture,
            ),
            (
                SegoSection.CREATIVE,
                self._client.get_creative_investments,
                self._map_creative,
            ),
            (
                SegoSection.REAL_ESTATE,
                self._client.get_real_estate_investments,
                self._map_real_estate,
            ),
        )
        projects: list[SegoProject] = []
        failures: dict[ProductType, Exception] = {}
        for section, read, map_row in sections:
            by_slug: dict[str, SegoProject] = {}
            try:
                for row in await read():
                    project = self._map_row(section, row, map_row)
                    if project is None:
                        continue
                    known = by_slug.setdefault(project.slug, project)
                    if known is not project:
                        known.purchases += project.purchases
                        known.error = known.error or project.error
            except Exception as e:
                self._log.exception("Could not read SEGO %s", section.value)
                failures.setdefault(section.product_type, e)
            else:
                projects += by_slug.values()

        self._make_names_unique(projects)
        return projects, failures

    @staticmethod
    def _map_row(section: SegoSection, row: dict, map_row) -> Optional[SegoProject]:
        if row.get("tipoEstadoPagoId") == "reserva":
            return None
        project = SegoProject(
            section=section,
            slug=str(row.get("slug") or ""),
            project_id=int(row.get("proyectoId") or 0),
            title=(row.get(TITLE_FIELDS[section]) or "").strip(),
        )
        try:
            if not project.slug or not project.title or row.get("importe") is None:
                raise ValueError(f"Incomplete SEGO {section.value} project")
            if _euros(row["importe"]) == 0:
                return None
            return replace(project, **map_row(row))
        except Exception as e:
            project.error = e
            return project

    async def _read_each(
        self,
        projects: list[SegoProject],
        failures: dict[ProductType, Exception],
        read: Callable[[SegoProject], Awaitable[None]],
    ) -> list[UnreadProduct]:
        done: list[SegoProject] = []
        for project in projects:
            try:
                if project.error:
                    raise project.error
                await read(project)
            except Exception as e:
                self._log.exception("Could not read SEGO project %s", project.slug)
                failures.setdefault(project.product_type, e)
            else:
                done.append(project)
        return [
            UnreadProduct(
                product_type=product_type,
                error=error,
                read={p.name for p in done if p.product_type == product_type},
            )
            for product_type, error in failures.items()
        ]

    async def _positions(
        self, belongs: Callable[[SegoProject], Awaitable[bool]]
    ) -> HistoricalPosition:
        entries: dict[ProductType, list] = {}

        async def read(project: SegoProject):
            if await belongs(project):
                detail = (
                    self._real_estate_detail(project)
                    if project.section == SegoSection.REAL_ESTATE
                    else self._alternative_detail(project)
                )
                entries.setdefault(project.product_type, []).append(detail)

        unread = await self._read_each(*await self._load(), read)
        return HistoricalPosition(
            {
                product_type: CONTAINERS[product_type](details)
                for product_type, details in entries.items()
            },
            unread=unread,
        )

    def _map_venture(self, row: dict) -> dict:
        lending = row.get("tipoProyectoId") == "prestamo"
        outcome, state = self._round_outcome(row.get("tipoEstadoProyectoCodigo"))
        stake_state = row.get("tipoEstadoProyectoFinanciadoId") or "activa"
        if not lending and outcome == SegoOutcome.RETURNED:
            outcome = SegoOutcome.CANCELLED
        elif state == AlternativeState.ACTIVE and stake_state in STAKE_OUTCOMES:
            stake = STAKE_OUTCOMES[stake_state]
            if not lending or stake[0] == SegoOutcome.FAILED:
                outcome, state = stake
        elif state == AlternativeState.ACTIVE:
            self._log.warning("Unknown SEGO Venture state %s", stake_state)

        start = _moment(row.get("fechaInicioPrestamo")) or _moment(
            row.get("fechaCierre")
        )
        months = _months(row.get("plazoPrestamo"))
        maturity = _day(row.get("fechaVencimiento"))
        if lending and maturity is None and start and months:
            maturity = start.date() + relativedelta(months=months)

        return dict(
            lending=lending,
            outcome=outcome,
            state=state,
            purchases=[
                SegoPurchase(
                    _euros(row.get("importe")), _moment(row.get("fechaCierre"))
                )
            ],
            interest_rate=_rate(row.get("tipoInteres")) if lending else None,
            start=start,
            maturity=maturity if lending else None,
            info=AlternativeInfo(
                # named the other way round: these are the worth of the company
                # when the round closed and now
                entry_company_value=_decimal(row.get("preMoney")),
                company_value=_decimal(row.get("postMoney")),
                tax_relief=bool(row.get("hasIncentivosFiscales")),
                variable_interest=row.get("tipoInteresesGanancias") == "fijo-variable",
                interest_payment=self._interest_payment(
                    row.get("tipoPagoInteresesNombre")
                ),
            ),
        )

    def _map_creative(self, row: dict) -> dict:
        outcome, state = self._round_outcome(row.get("tipoEstadoRondaId"))
        invested_at = _moment(row.get("fechaInversion"))
        start = _moment(row.get("fechaInicioPrestamo")) or invested_at
        maturity = _day(row.get("fechaEstimadaDevolucion"))
        if maturity is None and start:
            maturity = start.date() + relativedelta(
                months=_months(row.get("plazoMeses"))
            )
        return dict(
            lending=True,
            outcome=outcome,
            state=state,
            purchases=[SegoPurchase(_euros(row.get("importe")), invested_at)],
            interest_rate=_rate(row.get("tipoInteres")),
            start=start,
            maturity=maturity,
            info=AlternativeInfo(
                interest_payment=AlternativeInterestPayment.AT_MATURITY
            ),
        )

    def _map_real_estate(self, row: dict) -> dict:
        outcome, state = self._round_outcome(row.get("tipoEstadoRondaId"))
        invested_at = _moment(row.get("fechaCreacion"))
        lending = (row.get("tipoInversion") or "").lower() != "equity"
        return dict(
            lending=lending,
            outcome=outcome,
            state=state,
            purchases=[SegoPurchase(_euros(row.get("importe")), invested_at)],
            interest_rate=_rate(row.get("tipoInteres")) if lending else None,
            start=invested_at,
            maturity=invested_at.date()
            + relativedelta(months=_months(row.get("plazoMeses")))
            if invested_at
            else None,
        )

    def _round_outcome(
        self, code: Optional[str]
    ) -> tuple[SegoOutcome, AlternativeState]:
        if code not in ROUND_OUTCOMES:
            self._log.warning("Unknown SEGO project state %s", code)
            return SegoOutcome.HELD, AlternativeState.ACTIVE
        return ROUND_OUTCOMES[code]

    @staticmethod
    def _interest_payment(name: Optional[str]) -> Optional[AlternativeInterestPayment]:
        text = (name or "").lower()
        return next(
            (payment for word, payment in INTEREST_PAYMENTS.items() if word in text),
            None,
        )

    async def _date(self, project: SegoProject):
        """Venture does not tell when an investment was made, so it takes the day
        its round closed or, while it is open, the one of its payment."""
        now = datetime.now(tzlocal())
        for purchase in project.purchases:
            if purchase.date is None or purchase.date > now:
                paid = [
                    movement.date
                    for movement in await self._movements(project)
                    if movement.type == "pago"
                ]
                purchase.date = max(paid, default=now)
        project.purchases.sort(key=lambda purchase: purchase.date)
        if project.start is None or project.start > now:
            project.start = project.purchases[0].date
        if project.section == SegoSection.REAL_ESTATE and project.maturity is None:
            project.maturity = project.start.date()
        if project.outcome in (SegoOutcome.RETURNED, SegoOutcome.FAILED):
            expected = datetime.combine(
                project.maturity or project.start.date(), time.min, tzinfo=tzlocal()
            )
            project.ended = min(expected, now)

    @staticmethod
    def _make_names_unique(projects: list[SegoProject]):
        """Investments are told apart by their name, and a company can raise
        money more than once."""
        used: set[str] = set()
        for project in sorted(projects, key=lambda p: (p.project_id, p.slug)):
            name, repeated = project.title, 1
            while _name_key(name) in used:
                repeated += 1
                name = f"{project.title} ({repeated})"
            project.name = name
            used.add(_name_key(name))

    # ---------- What came back ----------
    async def _read_recovered(self, project: SegoProject):
        if project.section == SegoSection.VENTURE and not project.lending:
            await self._read_divestment(project)
            return
        if project.state == AlternativeState.FUNDING:
            return
        project.recovered = sum_of(
            item.amount
            for item in await self._returns(project, only_principal=True)
            if item.type == TxType.REPAYMENT
        )

    async def _read_divestment(self, project: SegoProject):
        """Nobody tells SEGO that a stake was sold but the investor, in a form
        of its web. Until then the stake is still held."""
        if (
            project.section != SegoSection.VENTURE
            or project.lending
            or project.state not in DIVESTED_STATES
        ):
            return
        try:
            detail = await self._client.get_venture_investment(project.slug)
        except httpx.HTTPStatusError as e:
            if e.response.status_code != 404:
                raise
            detail = {}
        updated = _moment(detail.get("ultimaActualizacion"))
        project.recovered = _euros(detail.get("desinvertido"))
        kind = (detail.get("tipoDesinversion") or "").upper()
        if project.outcome == SegoOutcome.FAILED:
            project.ended = updated or project.ended
        elif project.recovered > 0 and (
            kind == "TOTAL"
            or (project.state == AlternativeState.SOLD and kind != "PARCIAL")
        ):
            project.outcome = SegoOutcome.SOLD
            project.state = AlternativeState.SOLD
            project.ended = updated or datetime.now(tzlocal())

    async def _returns(
        self, project: SegoProject, only_principal: bool = False
    ) -> list[SegoReturn]:
        if project.section == SegoSection.REAL_ESTATE:
            types = {
                "devolucion-importe": TxType.REPAYMENT,
                "ganancias": TxType.INTEREST,
                "ganancias-extraordinarias": TxType.INTEREST,
            }
            returns = [
                SegoReturn(types[movement.type], movement.amount, movement.date)
                for movement in await self._movements(project)
                if movement.type in types
            ]
        elif project.section == SegoSection.CREATIVE:
            returns = [
                self._map_return(
                    row,
                    TxType.REPAYMENT
                    if row.get("isDevolucionPrincipal")
                    else TxType.INTEREST,
                )
                for row in await self._client.get_creative_returns(project.project_id)
            ]
        else:
            repayments = await self._client.get_venture_repayments(project.project_id)
            interests = (
                []
                if only_principal
                else await self._client.get_venture_interests(project.project_id)
            )
            returns = [
                *(self._map_return(row, TxType.REPAYMENT) for row in repayments),
                *(self._map_return(row, TxType.INTEREST) for row in interests),
            ]
        # a payment that was not made yet has no amount
        return sorted(
            (item for item in returns if item and item.amount > 0),
            key=lambda item: item.date,
        )

    @staticmethod
    def _map_return(row: dict, tx_type: TxType) -> Optional[SegoReturn]:
        moment = _moment(row.get("fechaDevolucion"))
        if moment is None:
            return None
        return SegoReturn(
            type=tx_type,
            amount=_euros(row.get("importe")),
            date=moment,
            under_review=bool(row.get("hasTicketsPendientes")),
        )

    async def _movements(self, project: SegoProject) -> list[SegoMovement]:
        key = _name_key(project.title)
        return [
            movement for movement in await self._wallet() if movement.project == key
        ]

    async def _wallet(self) -> list[SegoMovement]:
        """The movements of the last year, the only ones SEGO keeps."""
        movements = []
        for page in range(1, WALLET_MAX_PAGES + 1):
            rows = await self._client.get_movements(page) or []
            movements += [m for m in map(self._map_movement, rows) if m]
            if len(rows) < WALLET_PAGE_SIZE:
                break
        return movements

    @staticmethod
    def _map_movement(row: dict) -> Optional[SegoMovement]:
        tag = WALLET_TAG_REGEX.search(row.get("tag") or "")
        if (
            tag is None
            or "Factoring" in (row.get("plataforma") or "")
            or (row.get("resultCode") or WALLET_SUCCESS_CODE) != WALLET_SUCCESS_CODE
        ):
            return None
        tag_date = WALLET_TAG_DATE_REGEX.search(row["tag"])
        moment = None
        if tag_date:
            try:
                moment = datetime.strptime(
                    tag_date.group(1), "%d/%m/%Y %H:%M:%S"
                ).replace(tzinfo=tzlocal())
            except ValueError:
                pass
        moment = moment or _moment(row.get("fechaMovimiento"))
        if moment is None:
            return None
        return SegoMovement(
            project=_name_key(tag.group(1)),
            type=tag.group(2),
            amount=_euros(row.get("amount")),
            date=moment,
        )

    # ---------- Positions ----------
    @staticmethod
    def _alternative_detail(project: SegoProject) -> AlternativeDetail:
        return AlternativeDetail(
            id=uuid4(),
            key=project.slug,
            name=project.name,
            structure=AlternativeStructure.LENDING
            if project.lending
            else AlternativeStructure.EQUITY,
            category=AlternativeCategory.AUDIOVISUAL
            if project.section == SegoSection.CREATIVE
            else AlternativeCategory.OTHER
            if project.lending
            else AlternativeCategory.STARTUP,
            state=project.state,
            amount=project.amount,
            pending_amount=project.pending,
            currency="EUR",
            start=project.start,
            last_invest_date=project.purchases[-1].date,
            interest_rate=project.interest_rate,
            maturity=project.maturity,
            info=project.info if project.info != AlternativeInfo() else None,
            ended=project.ended,
        )

    @staticmethod
    def _real_estate_detail(project: SegoProject) -> RealEstateCFDetail:
        business_type = "LENDING" if project.lending else "EQUITY"
        return RealEstateCFDetail(
            id=uuid4(),
            name=project.name,
            amount=project.amount,
            pending_amount=project.pending,
            currency="EUR",
            interest_rate=project.interest_rate or Dezimal(0),
            start=project.start,
            last_invest_date=project.purchases[-1].date,
            maturity=project.maturity,
            type=business_type,
            business_type=business_type,
            state=REAL_ESTATE_STATES.get(project.state, "IN_PROGRESS"),
        )

    # ---------- Transactions ----------
    async def _project_txs(
        self,
        project: SegoProject,
        registered_txs: set[str],
        stored: list[BaseInvestmentTx],
        fill_gaps: bool,
    ) -> list[BaseInvestmentTx]:
        def stored_total(tx_type: TxType) -> Dezimal:
            return sum_of(tx.amount for tx in stored if tx.type == tx_type)

        invested = stored_total(TxType.INVESTMENT)
        repaid = stored_total(TxType.REPAYMENT)
        if project.outcome == SegoOutcome.CANCELLED:
            if invested - repaid < CENT:
                return []
            return [
                self._tx(
                    project,
                    TxType.REPAYMENT,
                    invested - repaid,
                    datetime.now(tzlocal()),
                    key="cancelled",
                )
            ]

        drafts = self._investment_txs(project, invested)
        if project.section == SegoSection.VENTURE and not project.lending:
            drafts += await self._sale_txs(project, stored_total(TxType.SELL))
        elif project.state != AlternativeState.FUNDING and not (
            project.outcome == SegoOutcome.RETURNED
            and project.amount - repaid < CENT
            and stored_total(TxType.INTEREST) > 0
        ):
            drafts += await self._return_txs(
                project, repaid, stored, registered_txs, fill_gaps
            )
        return [tx for tx in drafts if tx.ref not in registered_txs]

    def _investment_txs(
        self, project: SegoProject, invested: Dezimal
    ) -> list[BaseInvestmentTx]:
        """What was put in and is not stored yet. SEGO tells the total of each
        project, so the latest purchases are the ones missing."""
        txs = []
        total = project.amount
        for purchase in reversed(project.purchases):
            amount = min(purchase.amount, total - invested)
            if amount < CENT:
                break
            txs.append(
                self._tx(
                    project,
                    TxType.INVESTMENT,
                    amount,
                    purchase.date,
                    key=str(total),
                )
            )
            total -= amount
        return txs

    async def _sale_txs(
        self, project: SegoProject, sold: Dezimal
    ) -> list[BaseInvestmentTx]:
        await self._read_divestment(project)
        amount = project.recovered - sold
        if amount < CENT:
            return []
        return [
            self._tx(
                project,
                TxType.SELL,
                amount,
                project.ended or datetime.now(tzlocal()),
                key=str(project.recovered),
            )
        ]

    async def _return_txs(
        self,
        project: SegoProject,
        repaid: Dezimal,
        stored: list[BaseInvestmentTx],
        registered_txs: set[str],
        fill_gaps: bool,
    ) -> list[BaseInvestmentTx]:
        returns = await self._returns(project)
        fill_gaps = fill_gaps and project.outcome == SegoOutcome.RETURNED
        if fill_gaps:
            returns += await self._old_real_estate_returns(project, returns, stored)

        txs: list[BaseInvestmentTx] = []
        missing = project.amount - repaid
        refs = set(registered_txs)
        for item in returns:
            if item.under_review:
                continue
            amount = item.amount
            if item.type == TxType.REPAYMENT:
                amount = min(amount, missing)
                if amount < CENT:
                    continue
            tx = self._tx(
                project,
                item.type,
                amount,
                item.date,
                key=f"{item.date.isoformat()}_{item.amount}",
            )
            if tx.ref in refs:
                continue
            refs.add(tx.ref)
            if item.type == TxType.REPAYMENT:
                missing -= amount
            txs.append(tx)

        if (
            fill_gaps
            and missing >= CENT
            and not any(item.under_review for item in returns)
        ):
            last = max((item.date for item in returns), default=None)
            txs.append(
                self._tx(
                    project,
                    TxType.REPAYMENT,
                    missing,
                    last or project.ended,
                    key="returned",
                )
            )
        await self._withhold(project, txs)
        return txs

    async def _old_real_estate_returns(
        self,
        project: SegoProject,
        returns: list[SegoReturn],
        stored: list[BaseInvestmentTx],
    ) -> list[SegoReturn]:
        """The wallet only goes back a year. What was returned before is told by
        the previous version of the list, with a single date and its earnings."""
        if project.section != SegoSection.REAL_ESTATE:
            return []
        known = {item.type for item in returns} | {tx.type for tx in stored}
        old = []
        for row in await self._client.get_real_estate_returns():
            moment = _moment(row.get("fechaDevolucion"))
            if row.get("slug") != project.slug or moment is None:
                continue
            if TxType.REPAYMENT not in known:
                old.append(
                    SegoReturn(TxType.REPAYMENT, _euros(row.get("importe")), moment)
                )
            earned = _euros(row.get("rendimiento"))
            if earned > 0 and TxType.INTEREST not in known:
                old.append(SegoReturn(TxType.INTEREST, earned, moment))
        return old

    async def _withhold(self, project: SegoProject, txs: list[BaseInvestmentTx]):
        """The taxes withheld from each payment, as the wallet tells them. Older
        payments left it, so theirs are worked out."""
        payments = [tx for tx in txs if tx.type == TxType.INTEREST]
        if not payments:
            return
        withheld = [
            movement
            for movement in await self._movements(project)
            if movement.type == "pago-retencion-inversor"
        ]
        for day in sorted({tx.date.date() for tx in payments}):
            same_day = [tx for tx in payments if tx.date.date() == day]
            movements = [
                movement
                for movement in withheld
                if abs(movement.date.date() - day) <= WITHHOLDING_WINDOW
            ]
            withheld = [m for m in withheld if m not in movements]
            paid = sum_of(tx.amount for tx in same_day)
            taxes = sum_of(movement.amount for movement in movements)
            for tx in same_day:
                if movements:
                    tx.retentions = round(taxes * tx.amount / paid, 2)
                else:
                    tx.retentions = round(tx.amount * CAPITAL_GAINS_BASE_TAX, 2)
                    tx.retentions_estimated = True
                tx.net_amount = tx.amount - tx.retentions

    @staticmethod
    def _tx(
        project: SegoProject, tx_type: TxType, amount: Dezimal, day: datetime, key: str
    ) -> BaseInvestmentTx:
        tx_class = (
            RealEstateCFTx
            if project.section == SegoSection.REAL_ESTATE
            else AlternativeTx
        )
        ref = f"S_{project.section.value}_{project.slug}_{tx_type.value}_{key}"
        amount = round(amount, 2)
        return tx_class(
            id=uuid4(),
            ref=sha1(ref.encode("UTF-8")).hexdigest(),
            name=project.name,
            amount=amount,
            currency="EUR",
            type=tx_type,
            date=day,
            entity=SEGO,
            product_type=project.product_type,
            fees=Dezimal(0),
            retentions=Dezimal(0),
            net_amount=amount,
            source=DataSource.REAL,
        )
