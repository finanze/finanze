"""What Yahoo tells of a company, in its own words, as the app names it."""

from typing import Optional

from domain.instrument_exposure import ExposureSource, InstrumentComposition
from infrastructure.client.instrument.compositions import company_composition

_COUNTRIES = {
    "Argentina": "AR", "Australia": "AU", "Austria": "AT", "Bahamas": "BS",
    "Bahrain": "BH", "Bangladesh": "BD", "Belgium": "BE", "Bermuda": "BM",
    "Brazil": "BR", "British Virgin Islands": "VG", "Bulgaria": "BG", "Canada": "CA",
    "Cayman Islands": "KY", "Chile": "CL", "China": "CN", "Colombia": "CO",
    "Costa Rica": "CR", "Croatia": "HR", "Cyprus": "CY", "Czech Republic": "CZ",
    "Czechia": "CZ", "Denmark": "DK", "Egypt": "EG", "Estonia": "EE",
    "Faroe Islands": "FO", "Finland": "FI", "France": "FR", "Georgia": "GE",
    "Germany": "DE", "Ghana": "GH", "Gibraltar": "GI", "Greece": "GR",
    "Guernsey": "GG", "Hong Kong": "HK", "Hungary": "HU", "Iceland": "IS",
    "India": "IN", "Indonesia": "ID", "Ireland": "IE", "Isle of Man": "IM",
    "Israel": "IL", "Italy": "IT", "Ivory Coast": "CI", "Japan": "JP", "Jersey": "JE",
    "Jordan": "JO", "Kazakhstan": "KZ", "Kenya": "KE", "Kuwait": "KW", "Latvia": "LV",
    "Liechtenstein": "LI", "Lithuania": "LT", "Luxembourg": "LU", "Macao": "MO",
    "Macau": "MO", "Malaysia": "MY", "Malta": "MT", "Mauritius": "MU", "Mexico": "MX",
    "Monaco": "MC", "Morocco": "MA", "Netherlands": "NL", "New Zealand": "NZ",
    "Nigeria": "NG", "Norway": "NO", "Oman": "OM", "Pakistan": "PK", "Panama": "PA",
    "Peru": "PE", "Philippines": "PH", "Poland": "PL", "Portugal": "PT",
    "Puerto Rico": "PR", "Qatar": "QA", "Romania": "RO", "Russia": "RU",
    "Saudi Arabia": "SA", "Singapore": "SG", "Slovakia": "SK", "Slovenia": "SI",
    "South Africa": "ZA", "South Korea": "KR", "Spain": "ES", "Sri Lanka": "LK",
    "Sweden": "SE", "Switzerland": "CH", "Taiwan": "TW", "Thailand": "TH",
    "Turkey": "TR", "Ukraine": "UA", "United Arab Emirates": "AE",
    "United Kingdom": "GB", "United States": "US", "Uruguay": "UY", "Vietnam": "VN",
}  # fmt: skip


def yahoo_composition(
    country: Optional[str], sector: Optional[str]
) -> Optional[InstrumentComposition]:
    return company_composition(
        ExposureSource.YAHOO,
        _COUNTRIES.get(country or ""),
        (sector or "").upper().replace(" ", "_"),
    )
