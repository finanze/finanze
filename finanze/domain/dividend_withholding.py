"""What is expected to be withheld from a dividend before it reaches the user.

The country of the issuer withholds first. Then the entity that pays it may
withhold for the country the user is resident in, from what is left. What each
one does is told by rules with their source, never worked out here.
"""

import datetime as dt
import re
from dataclasses import dataclass, field
from enum import Enum
from typing import Mapping, Optional
from uuid import UUID

from domain.dezimal import Dezimal
from domain.money import currency_precision, round_money

# for whatever other country has no rule of its own
ANY_COUNTRY = "*"

HUNDRED = Dezimal(100)
ZERO = Dezimal(0)
# how far what was withheld can be from what was expected because of exchange
# rates, as a share of the dividend
_WITHHELD_TOLERANCE = Dezimal("0.001")
# certificates of foreign shares, property companies and partnerships have the
# ISIN of any other share and are taxed in another way
_DEPOSITARY_RECEIPT = re.compile(r"\b(ADRS?|ADS|GDRS?)\b", re.IGNORECASE)
_TAXED_APART = re.compile(r"\bREITS?\b|\bL\.?P\.?$", re.IGNORECASE)
_CANADIAN_UNITS = re.compile(r"[.\-]UN\b", re.IGNORECASE)


class PayerKind(str, Enum):
    STOCK = "STOCK"
    # ETFs too
    FUND = "FUND"


class WithholdingEvidence(str, Enum):
    ENTITY = "ENTITY"
    ISSUER = "ISSUER"
    # statements of clients of the entity
    CLIENTS = "CLIENTS"
    PRESS = "PRESS"
    # what is usually done, not seen at the entity
    USUAL = "USUAL"


class WithholdingNote(str, Enum):
    W8BEN = "W8BEN"
    LOCAL_IBAN = "LOCAL_IBAN"


@dataclass(frozen=True)
class DividendPayer:
    isin: str
    kind: PayerKind
    name: str = ""
    ticker: str = ""

    @property
    def country(self) -> str:
        return self.isin[:2]

    @property
    def looks_a_receipt(self) -> bool:
        return self.kind == PayerKind.STOCK and bool(
            _DEPOSITARY_RECEIPT.search(self.name)
        )

    @property
    def taxed_apart(self) -> bool:
        if self.kind != PayerKind.STOCK:
            return False
        return bool(_TAXED_APART.search(self.name.strip())) or (
            self.country == "CA" and bool(_CANADIAN_UNITS.search(self.ticker))
        )


@dataclass(frozen=True)
class WithholdingRule:
    # whose tax it is
    country: str
    # None when it is not known, so nothing is expected
    rate: Optional[Dezimal]
    evidence: WithholdingEvidence = WithholdingEvidence.USUAL
    source: Optional[str] = None
    note: Optional[WithholdingNote] = None
    since: Optional[dt.date] = None
    until: Optional[dt.date] = None
    kind: Optional[PayerKind] = None
    entity_id: Optional[UUID] = None
    isin: Optional[str] = None

    def applies(self, day: dt.date) -> bool:
        return (self.since is None or self.since <= day) and (
            self.until is None or day <= self.until
        )


@dataclass(frozen=True)
class WithholdingEstimate:
    origin: WithholdingRule
    # None when the issuer is of the country of the user: its tax is only one
    residence: Optional[WithholdingRule]
    checked_on: dt.date

    @property
    def rate(self) -> Dezimal:
        if self.residence is None:
            return self.origin.rate
        left = HUNDRED - self.origin.rate
        return self.origin.rate + left * self.residence.rate / HUNDRED

    def withheld_from(self, amount: Dezimal, currency: Optional[str]) -> Dezimal:
        origin = round_money(amount * self.origin.rate / HUNDRED, currency)
        if self.residence is None:
            return origin
        left = amount - origin
        return origin + round_money(left * self.residence.rate / HUNDRED, currency)

    def explains(
        self, amount: Dezimal, withheld: Dezimal, currency: Optional[str]
    ) -> bool:
        """Whether this is what was withheld, give or take the rounding."""
        cent = Dezimal(1) / Dezimal(10) ** currency_precision(currency)
        difference = abs(self.withheld_from(amount, currency) - withheld)
        return difference <= max(cent, amount * _WITHHELD_TOLERANCE)


@dataclass(frozen=True)
class DividendWithholdingRules:
    checked_on: dt.date
    # what the country of an issuer withholds
    origin: list[WithholdingRule]
    # what it does at an entity, which goes before the rest
    origin_at_entity: list[WithholdingRule]
    # issuers that are not taxed where their ISIN says
    issuers: list[WithholdingRule]
    # what entities withhold for the country of the user. The ones without an
    # entity are for those that have none, and tell all they may do
    residence: list[WithholdingRule]
    # the certificates of foreign shares, whose name may not tell it, with the
    # ISIN of the share behind each one, or None when it is not known
    depositary_receipts: Mapping[str, Optional[str]] = field(default_factory=dict)

    def _is_receipt(self, payer: DividendPayer) -> bool:
        return payer.looks_a_receipt or (
            payer.kind == PayerKind.STOCK and payer.isin in self.depositary_receipts
        )

    def taxed_as_its_country(self, payer: DividendPayer) -> bool:
        """Whether what was withheld from it tells about others of its country."""
        return (
            not payer.taxed_apart
            and not self._is_receipt(payer)
            and all(rule.isin != payer.isin for rule in self.issuers)
        )

    def estimates(
        self, residence: str, entity_id: UUID, payer: DividendPayer, day: dt.date
    ) -> list[WithholdingEstimate]:
        """The ways it may have been withheld that day: none when it cannot be
        told, and more than one when only the user can tell."""
        if payer.taxed_apart:
            return []
        at_entity = [rule for rule in self.residence if rule.entity_id == entity_id]
        by_entity = [
            rule
            for rule in at_entity
            or [rule for rule in self.residence if rule.entity_id is None]
            if rule.country == residence and rule.applies(day)
        ]
        if not by_entity:
            return []
        estimates = []
        for origin in self._origin(residence, entity_id, payer, day):
            own_taxes = [None] if origin.country == residence else by_entity
            estimates.extend(
                WithholdingEstimate(origin, own_tax, self.checked_on)
                for own_tax in own_taxes
            )
        return estimates

    def _origin(
        self, residence: str, entity_id: UUID, payer: DividendPayer, day: dt.date
    ) -> list[WithholdingRule]:
        if self._is_receipt(payer):
            return self._origin_of_receipt(residence, payer, day)
        rules = (
            self._of_issuer(payer)
            or _of_country(
                [rule for rule in self.origin_at_entity if rule.entity_id == entity_id],
                payer,
                day,
            )
            or _of_country(self.origin, payer, day)
        )
        return [rule for rule in rules if rule.rate is not None]

    def _origin_of_receipt(
        self, residence: str, receipt: DividendPayer, day: dt.date
    ) -> list[WithholdingRule]:
        """Whoever gives it out takes off the tax of the share behind it, the
        same at every entity. What happens with a share of the country of the
        user is not known."""
        isin = self.depositary_receipts.get(receipt.isin)
        if isin is None:
            return []
        share = DividendPayer(isin, receipt.kind)
        rules = self._of_issuer(share) or _of_country(self.origin, share, day)
        return [
            rule
            for rule in rules
            if rule.rate is not None and rule.country != residence
        ]

    def _of_issuer(self, payer: DividendPayer) -> list[WithholdingRule]:
        return [rule for rule in self.issuers if rule.isin == payer.isin]


def _of_country(
    rules: list[WithholdingRule], payer: DividendPayer, day: dt.date
) -> list[WithholdingRule]:
    rules = [
        rule for rule in rules if rule.kind in (None, payer.kind) and rule.applies(day)
    ]
    return [rule for rule in rules if rule.country == payer.country] or [
        rule for rule in rules if rule.country == ANY_COUNTRY
    ]
