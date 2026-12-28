from decimal import Decimal
from typing import Optional

from domain.rental_calculator import RentalTaxLosses, RentalTaxReductionBase
from pydantic import BaseModel, Field


class RentalTaxInput(BaseModel):
    country: Optional[str] = Field(
        default=None,
        pattern=r"^[A-Z]{2}$",
        description="Country that taxes the rent. Only informative.",
    )
    deduct_costs: bool = Field(
        default=True, description="Whether the tax deductible costs are subtracted."
    )
    deduct_interests: bool = Field(
        default=True, description="Whether the loan interests are subtracted."
    )
    deduct_amortizations: bool = Field(
        default=True, description="Whether the depreciation is subtracted."
    )
    deduct_while_vacant: bool = Field(
        default=True,
        description="Whether all that is also subtracted for the time without tenants. Not in Spain.",
    )
    building_amortization_rate: Optional[Decimal] = Field(
        default=None,
        ge=0,
        le=1,
        description="Yearly depreciation of the building as a fraction, on top of any other amortization, e.g. 0.03 in Spain. Needs building_share.",
    )
    building_share: Optional[Decimal] = Field(
        default=None,
        ge=0,
        le=1,
        description="Fraction of the whole cost that is building and not land.",
    )
    reduction_rate: Decimal = Field(
        default=Decimal(0),
        ge=0,
        le=1,
        description="Fraction that is not taxed, e.g. 0.5 for most Spanish leases of a habitual home signed since 2023-05-26.",
    )
    reduction_base: RentalTaxReductionBase = Field(
        default=RentalTaxReductionBase.PROFIT,
        description="Whether the reduction is on the rent or on what is left after the deductions.",
    )
    surcharge_rate: Decimal = Field(
        default=Decimal(0),
        ge=0,
        le=1,
        description="Added to the marginal tax rate, e.g. the French social levies.",
    )
    losses: RentalTaxLosses = Field(
        default=RentalTaxLosses.NOT_COMPENSATED,
        description="Whether a loss lowers the tax of other income. In Spain, except the part of the interests.",
    )
