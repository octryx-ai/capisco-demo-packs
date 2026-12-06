"""Country names as written in Online Retail II, mapped to ISO 3166-1 alpha-2 codes and a sales region.

Names without a country code (Channel Islands, European Community, West Indies, Unspecified) keep no code: they
appear in tables but not on the map.
"""
from __future__ import annotations

HOME = "United Kingdom"
ISO2 = {
    "United Kingdom": "GB", "EIRE": "IE", "Germany": "DE", "France": "FR", "Netherlands": "NL", "Spain": "ES",
    "Switzerland": "CH", "Belgium": "BE", "Portugal": "PT", "Australia": "AU", "Italy": "IT", "Norway": "NO",
    "Sweden": "SE", "Cyprus": "CY", "Finland": "FI", "Austria": "AT", "Denmark": "DK", "Greece": "GR",
    "Japan": "JP", "USA": "US", "Poland": "PL", "United Arab Emirates": "AE", "Israel": "IL", "Hong Kong": "HK",
    "Singapore": "SG", "Malta": "MT", "Iceland": "IS", "Canada": "CA", "Lithuania": "LT", "RSA": "ZA",
    "Bahrain": "BH", "Brazil": "BR", "Thailand": "TH", "Korea": "KR", "Lebanon": "LB", "Bermuda": "BM",
    "Nigeria": "NG", "Czech Republic": "CZ", "Saudi Arabia": "SA",
}
EUROPE = {"IE", "DE", "FR", "NL", "ES", "CH", "BE", "PT", "IT", "NO", "SE", "CY", "FI", "AT", "DK", "GR", "PL",
          "MT", "IS", "LT", "CZ"}
EUROPE_WITHOUT_CODE = {"Channel Islands", "European Community"}
COUNTRY_COLUMNS = ("country", "iso2", "region", "is_home", "source")
REGIONS = ("United Kingdom", "Europe", "Rest of world", "Unknown")


def region_of(country: str) -> str:
    code = ISO2.get(country)
    if country == HOME:
        return "United Kingdom"
    if code in EUROPE or country in EUROPE_WITHOUT_CODE:
        return "Europe"
    if code:
        return "Rest of world"
    return "Unknown"


def country_rows(names, source: str) -> list:
    """One row per country name seen in the data; the mapping itself is part of this pack."""
    return [(name, ISO2.get(name, ""), region_of(name), "true" if name == HOME else "false", source)
            for name in sorted(set(names))]
