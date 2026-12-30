"""Where the companies behind an instrument are and what they do.

Regions and sectors only speak of the shares: whatever else a fund holds, like
bonds or cash, counts apart, so what is told of an instrument adds up to 100.
What is missing up to there is not known, and is never shared out.
"""

from datetime import datetime, timedelta
from enum import Enum
from typing import Iterable, Optional, Sequence
from uuid import UUID

from pydantic import Field
from pydantic.dataclasses import dataclass

from domain.dezimal import Dezimal
from domain.exception.exceptions import InvalidInstrumentExposure
from domain.fetch_record import DataSource
from domain.global_position import (
    AssetType,
    EquityType,
    FundDetail,
    GlobalPosition,
    ProductType,
    StockDetail,
)
from domain.instrument_code import instrument_code

EXPOSURE_PRODUCTS = [ProductType.STOCK_ETF, ProductType.FUND]
HUNDRED = Dezimal(100)
ZERO = Dezimal(0)
# how far the regions of a fund can be from the part of it in shares: further
# away one of the two is wrong
_MAX_GAP = Dezimal("0.1")
# what is lost by rounding, or in shares nobody classified
_ROUNDING = Dezimal(1)
_COMPLETE = Dezimal(90)
_WEIGHT_DECIMALS = 4
# companies hardly ever move, and what funds hold changes little by little
_STOCK_FOR = timedelta(days=90)
_FUND_FOR = timedelta(days=60)
_INCOMPLETE_FOR = timedelta(days=7)
_RETRY_AFTER = timedelta(days=1)
# the user can ask before that, but not for what was answered a moment ago
_FORCED_AFTER = timedelta(hours=1)
UNKNOWN = "UNKNOWN"


class ExposureDimension(str, Enum):
    REGION = "REGION"
    SECTOR = "SECTOR"


class Region(str, Enum):
    UNITED_STATES = "UNITED_STATES"
    CANADA = "CANADA"
    LATIN_AMERICA = "LATIN_AMERICA"
    UNITED_KINGDOM = "UNITED_KINGDOM"
    EUROZONE = "EUROZONE"
    REST_OF_EUROPE = "REST_OF_EUROPE"
    EMERGING_EUROPE = "EMERGING_EUROPE"
    MIDDLE_EAST = "MIDDLE_EAST"
    AFRICA = "AFRICA"
    JAPAN = "JAPAN"
    AUSTRALASIA = "AUSTRALASIA"
    DEVELOPED_ASIA = "DEVELOPED_ASIA"
    EMERGING_ASIA = "EMERGING_ASIA"


class Sector(str, Enum):
    BASIC_MATERIALS = "BASIC_MATERIALS"
    COMMUNICATION_SERVICES = "COMMUNICATION_SERVICES"
    CONSUMER_CYCLICAL = "CONSUMER_CYCLICAL"
    CONSUMER_DEFENSIVE = "CONSUMER_DEFENSIVE"
    ENERGY = "ENERGY"
    FINANCIAL_SERVICES = "FINANCIAL_SERVICES"
    HEALTHCARE = "HEALTHCARE"
    INDUSTRIALS = "INDUSTRIALS"
    REAL_ESTATE = "REAL_ESTATE"
    TECHNOLOGY = "TECHNOLOGY"
    UTILITIES = "UTILITIES"


class AssetBucket(str, Enum):
    EQUITY = "EQUITY"
    FIXED_INCOME = "FIXED_INCOME"
    CASH = "CASH"
    COMMODITY = "COMMODITY"
    CRYPTO = "CRYPTO"
    OTHER = "OTHER"


class ExposureSource(str, Enum):
    MANUAL = "MANUAL"
    ENTITY = "ENTITY"
    FINANCE_DATABASE = "FINANCE_DATABASE"
    YAHOO = "YAHOO"
    FINECT = "FINECT"
    FINANCIAL_TIMES = "FINANCIAL_TIMES"
    EXTRAETF = "EXTRAETF"
    JUSTETF = "JUSTETF"


class InstrumentKind(str, Enum):
    STOCK = "STOCK"
    ETF = "ETF"
    MUTUAL_FUND = "MUTUAL_FUND"
    PENSION_FUND = "PENSION_FUND"
    PRIVATE_EQUITY = "PRIVATE_EQUITY"


_NOT_IN_SHARES = {bucket.value for bucket in AssetBucket} - {AssetBucket.EQUITY.value}
EXPOSURE_CODES: dict[ExposureDimension, frozenset[str]] = {
    ExposureDimension.REGION: frozenset({r.value for r in Region} | _NOT_IN_SHARES),
    ExposureDimension.SECTOR: frozenset({s.value for s in Sector} | _NOT_IN_SHARES),
}

_COUNTRIES = {
    Region.UNITED_STATES: "US",
    Region.CANADA: "CA",
    Region.LATIN_AMERICA: (
        "AG AI AN AR AW BB BM BO BR BS BZ CL CO CR CU CW DM DO EC FK GD GF GP GT GY HN"
        " HT JM KN KY LC MQ MS MX NI PA PE PR PY SR SV SX TC TT UY VC VE VG VI"
    ),
    Region.UNITED_KINGDOM: "GB GG IM JE",
    Region.EUROZONE: (
        "AD AT BE BG CY DE EE ES FI FR GR HR IE IT LT LU LV MC ME MT NL PT SI SK SM XK"
    ),
    Region.REST_OF_EUROPE: "CH DK FO GI GL IS LI NO SE",
    Region.EMERGING_EUROPE: (
        "AL AM AZ BA BY CZ GE HU KG KZ MD MK PL RO RS RU TJ TM TR UA UZ"
    ),
    Region.MIDDLE_EAST: "AE BH IL IQ IR JO KW LB OM PS QA SA SY YE",
    Region.AFRICA: (
        "AO BF BI BJ BW CD CF CG CI CM CV DJ DZ EG ER ET GA GH GM GN GQ GW KE KM LR LS"
        " LY MA MG ML MR MU MW MZ NA NE NG RE RW SC SD SL SN SO SS ST SZ TD TG TN TZ UG"
        " ZA ZM ZW"
    ),
    Region.JAPAN: "JP",
    Region.AUSTRALASIA: "AU FJ NC NZ PF PG",
    Region.DEVELOPED_ASIA: "BN HK KR MO SG TW",
    Region.EMERGING_ASIA: "BD BT CN ID IN KH LA LK MM MN MV MY NP PH PK TH TL VN",
}
_REGION_BY_COUNTRY = {
    country: region
    for region, countries in _COUNTRIES.items()
    for country in countries.split()
}


def region_of(country: Optional[str]) -> Optional[Region]:
    """The region of an ISO 3166-1 alpha-2 country, None when it is in none."""
    return _REGION_BY_COUNTRY.get((country or "").upper())


Weights = dict[str, Dezimal]


@dataclass(frozen=True)
class InstrumentComposition:
    """What a source says of an instrument, as percentages of all it holds."""

    source: ExposureSource
    assets: dict[AssetBucket, Dezimal] = Field(default_factory=dict)
    regions: dict[Region, Dezimal] = Field(default_factory=dict)
    sectors: dict[Sector, Dezimal] = Field(default_factory=dict)

    def weights(self, dimension: ExposureDimension) -> Weights:
        """What it tells in that dimension, empty when it does not hold up."""
        of_shares = (
            self.regions if dimension == ExposureDimension.REGION else self.sectors
        )
        shares = {
            code.value: weight for code, weight in of_shares.items() if weight > 0
        }
        # a negative one is borrowed money or a bet against something
        assets = {
            bucket: weight for bucket, weight in self.assets.items() if weight > 0
        }
        if not assets:
            return _rounded(_at_most_all(shares))

        scale = HUNDRED / sum(assets.values(), ZERO)
        in_shares = assets.pop(AssetBucket.EQUITY, ZERO)
        weights = {bucket.value: weight * scale for bucket, weight in assets.items()}
        if in_shares * scale < _ROUNDING:
            return _rounded(_to_all(weights))

        told = sum(shares.values(), ZERO)
        if abs(told - in_shares) <= in_shares * _MAX_GAP:
            missing = in_shares - told
            fix = in_shares / told if missing <= _ROUNDING else Dezimal(1)
            weights.update(
                {code: weight * fix * scale for code, weight in shares.items()}
            )
        return _rounded(weights)


def _at_most_all(weights: Weights) -> Weights:
    total = sum(weights.values(), ZERO)
    return _to_all(weights) if total > HUNDRED - _ROUNDING else weights


def _to_all(weights: Weights) -> Weights:
    total = sum(weights.values(), ZERO)
    return {code: weight * HUNDRED / total for code, weight in weights.items()}


def _rounded(weights: Weights) -> Weights:
    rounded = {code: round(w, _WEIGHT_DECIMALS) for code, w in weights.items()}
    return {code: weight for code, weight in rounded.items() if weight > 0}


@dataclass
class InstrumentExposure:
    dimension: ExposureDimension
    weights: Weights
    source: ExposureSource
    updated_at: datetime

    @property
    def manual(self) -> bool:
        return self.source == ExposureSource.MANUAL

    @property
    def known(self) -> Dezimal:
        return min(sum(self.weights.values(), ZERO), HUNDRED)

    @property
    def complete(self) -> bool:
        return self.known >= _COMPLETE

    def is_worse_than(self, stored: "InstrumentExposure") -> bool:
        """Whether it tells so much less that the stored one is better kept."""
        return not self.complete and self.known < stored.known


def best_exposure(
    dimension: ExposureDimension,
    compositions: Sequence[InstrumentComposition],
    now: datetime,
) -> Optional[InstrumentExposure]:
    """The first one that tells nearly all, or else the one that tells most."""
    best: Optional[InstrumentExposure] = None
    for composition in compositions:
        weights = composition.weights(dimension)
        if not weights:
            continue
        exposure = InstrumentExposure(dimension, weights, composition.source, now)
        if exposure.complete:
            return exposure
        if best is None or exposure.known > best.known:
            best = exposure
    return best


def tells_all(compositions: Sequence[InstrumentComposition]) -> bool:
    """Whether between them they leave nothing to ask to another source."""
    return all(
        any(
            sum(composition.weights(dimension).values(), ZERO) >= _COMPLETE
            for composition in compositions
        )
        for dimension in ExposureDimension
    )


def composition_by_asset_type(
    asset_type: Optional[AssetType],
) -> Optional[InstrumentComposition]:
    """What can be told of a fund from the only thing its entity says of it."""
    bucket = {
        AssetType.FIXED_INCOME: AssetBucket.FIXED_INCOME,
        AssetType.MONEY_MARKET: AssetBucket.CASH,
    }.get(asset_type)
    if bucket is None:
        return None
    return InstrumentComposition(source=ExposureSource.ENTITY, assets={bucket: HUNDRED})


def check_manual_weights(
    dimension: ExposureDimension, kind: InstrumentKind, weights: Weights
) -> Weights:
    """What the user says of an instrument, without its empty parts."""
    given = {code: weight for code, weight in weights.items() if weight != 0}
    if not given:
        raise InvalidInstrumentExposure("Nothing was given")
    unknown = set(given) - EXPOSURE_CODES[dimension]
    if unknown:
        raise InvalidInstrumentExposure(f"Unknown codes: {', '.join(sorted(unknown))}")
    if any(not weight.val.is_finite() or weight < 0 for weight in given.values()):
        raise InvalidInstrumentExposure("Weights must be positive")
    if sum(given.values(), ZERO) > HUNDRED:
        raise InvalidInstrumentExposure("Weights add up to more than 100")
    if kind == InstrumentKind.STOCK and list(given.values()) != [HUNDRED]:
        raise InvalidInstrumentExposure("A stock has only one")
    return given


@dataclass
class RegisteredInstrument:
    id: UUID
    # its ISIN, or whatever else the app follows it by when it has none
    key: str
    kind: InstrumentKind
    name: str
    issuer: Optional[str] = None
    asset_type: Optional[AssetType] = None
    # the last time its exposure was looked for, and whether it was answered
    checked_at: Optional[datetime] = None
    answered: bool = False
    exposures: list[InstrumentExposure] = Field(default_factory=list)

    @property
    def code(self) -> Optional[str]:
        return instrument_code(self.key)

    def exposure(self, dimension: ExposureDimension) -> Optional[InstrumentExposure]:
        """What the user said of it goes before what was found."""
        found = [e for e in self.exposures if e.dimension == dimension]
        return next((e for e in found if e.manual), next(iter(found), None))

    def found_exposure(
        self, dimension: ExposureDimension
    ) -> Optional[InstrumentExposure]:
        return next(
            (e for e in self.exposures if e.dimension == dimension and not e.manual),
            None,
        )

    def is_due(self, now: datetime, force: bool = False) -> bool:
        """Whether it is time to look for its exposure, again or at last."""
        if self.code is None:
            return False
        if self.checked_at is None:
            return True
        if force:
            return not self.answered or now - self.checked_at >= _FORCED_AFTER
        found = [self.found_exposure(dimension) for dimension in ExposureDimension]
        if not self.answered:
            wait = _RETRY_AFTER
        elif not all(exposure and exposure.complete for exposure in found):
            wait = _INCOMPLETE_FOR
        elif self.kind == InstrumentKind.STOCK:
            wait = _STOCK_FOR
        else:
            wait = _FUND_FOR
        return now - self.checked_at >= wait


@dataclass
class HeldInstrument:
    """A stock, ETF or fund of the latest positions, with all the entities that
    hold it together."""

    key: str
    kind: InstrumentKind
    name: str
    ticker: Optional[str]
    issuer: Optional[str]
    asset_type: Optional[AssetType]
    # what each entity says it is worth, with its currency
    values: list[tuple[Dezimal, str]]

    @property
    def code(self) -> Optional[str]:
        return instrument_code(self.key)


def instrument_key(
    isin: Optional[str], ticker: Optional[str], name: Optional[str]
) -> str:
    """What a holding is followed by: the same one in every entity when it has
    an ISIN."""
    return (isin or ticker or name or "").strip().upper()


def held_instruments(positions: Iterable[GlobalPosition]) -> list[HeldInstrument]:
    entries: dict[str, list[StockDetail | FundDetail]] = {}
    for position in positions:
        for product_type in EXPOSURE_PRODUCTS:
            for entry in getattr(position.products.get(product_type), "entries", []):
                ticker = getattr(entry, "ticker", None)
                key = instrument_key(entry.isin, ticker, entry.name)
                if key:
                    entries.setdefault(key, []).append(entry)

    held = []
    for key, same in entries.items():
        # what an entity says goes before what was typed in, and shares are what
        # an ETF is taken for when nobody knows better
        same.sort(key=lambda e: (e.source != DataSource.REAL, e.type != EquityType.ETF))
        first = same[0]
        held.append(
            HeldInstrument(
                key=key,
                kind=InstrumentKind(first.type.value),
                name=first.name,
                ticker=getattr(first, "ticker", None),
                issuer=next((e.issuer for e in same if e.issuer), None),
                asset_type=next(
                    (t for e in same if (t := getattr(e, "asset_type", None))), None
                ),
                values=[
                    (e.market_value, e.currency) for e in same if e.market_value > 0
                ],
            )
        )
    return held


@dataclass
class ExposureLookup:
    """What the sources know of an instrument. When one that could have
    completed it failed it is not answered, so it is asked again soon."""

    compositions: list[InstrumentComposition]
    answered: bool = True


@dataclass
class InstrumentProfilesUpdate:
    registered: int
    # the ones with something new, not just found again
    updated: int
    # the ones that may have more to tell, as a source failed
    unanswered: int


@dataclass
class ManualExposureRequest:
    key: str
    dimension: ExposureDimension
    # None to go back to what was found
    weights: Optional[dict[str, Dezimal]]


@dataclass
class ExposureQuery:
    currency: str
    products: Optional[list[ProductType]] = None
    entities: Optional[list[UUID]] = None


@dataclass
class ExposureSlice:
    # a region or sector, an asset bucket other than EQUITY, or UNKNOWN
    code: str
    value: Dezimal
    percentage: Dezimal


@dataclass
class ExposureHolding:
    key: str
    kind: InstrumentKind
    name: str
    value: Dezimal
    code: Optional[str] = None
    ticker: Optional[str] = None
    issuer: Optional[str] = None
    region: Optional[InstrumentExposure] = None
    sector: Optional[InstrumentExposure] = None


@dataclass
class PortfolioExposure:
    currency: str
    total: Dezimal
    regions: list[ExposureSlice]
    sectors: list[ExposureSlice]
    holdings: list[ExposureHolding]


def distribute(
    holdings: Sequence[ExposureHolding], dimension: ExposureDimension
) -> list[ExposureSlice]:
    """What the holdings add up to in each region or sector, largest first and
    what is not known last."""
    values: Weights = {}
    total = ZERO
    for holding in holdings:
        exposure = (
            holding.region if dimension == ExposureDimension.REGION else holding.sector
        )
        weights = dict(exposure.weights) if exposure else {}
        left = HUNDRED - sum(weights.values(), ZERO)
        if left > 0:
            weights[UNKNOWN] = left
        for code, weight in weights.items():
            part = holding.value * weight / HUNDRED
            values[code] = values.get(code, ZERO) + part
        total += holding.value
    if total <= 0:
        return []
    slices = [
        ExposureSlice(
            code=code,
            value=round(value, 2),
            percentage=round(value * HUNDRED / total, 2),
        )
        for code, value in values.items()
    ]
    slices = [part for part in slices if part.value > 0]
    return sorted(slices, key=lambda s: (s.code == UNKNOWN, -s.value, s.code))
