"""Versioned public reference facts, not canned conversational replies.

Six intentionally limited regional examples. Each fact is structured and
paraphrased from a cited authoritative source; no original passages, user
records, provider credentials, instructions or live observations.
"""

from dataclasses import dataclass
from datetime import date
from types import MappingProxyType


VERSION = "vance-offline-geography-reference-v1"
REVIEWED_ON = date(2026, 11, 28)
MAX_REVIEW_AGE_DAYS = 365


@dataclass(frozen=True)
class Source:
    publisher: str
    url: str
    title: str
    reviewed_on: date = REVIEWED_ON


@dataclass(frozen=True)
class Fact:
    subject: str
    predicate: str
    value: str
    source: str


@dataclass(frozen=True)
class Record:
    country: str
    region: str
    capital: str
    facts: tuple[Fact, ...]


SOURCES = MappingProxyType(
    {
        "un-2025": Source(
            "UN Statistics Division",
            "https://unstats.un.org/UNSDWebsite/publications/pocketbook/world-stats-pocketbook-2025.pdf",
            "World Statistics Pocketbook 2025, country profiles",
        ),
        "au-nca": Source(
            "Australia National Capital Authority",
            "https://www.nca.gov.au/education/canberras-history/walter-burley-griffin",
            "Walter Burley Griffin",
        ),
        "ca-parks": Source(
            "Parks Canada",
            "https://parks.canada.ca/culture/designation/lieu-site/capitale-capital",
            "Canada's Capital National Historic Event",
        ),
        "fr-paris": Source(
            "City of Paris",
            "https://www.paris.fr/pages/sur-les-traces-des-expositions-universelles-de-paris-18705",
            "Sur les traces des expositions universelles de Paris",
        ),
        "ar-culture": Source(
            "Government of Argentina",
            "https://www.argentina.gob.ar/node/438078",
            "Teatro Colón - 116 años de historia",
        ),
        "jp-tmg": Source(
            "Tokyo Metropolitan Government",
            "https://www.english.metro.tokyo.lg.jp/w/000-101-007591",
            "Tokyo's History, Geography, and Population",
        ),
        "ke-wildlife": Source(
            "Kenya Ministry of Tourism and Wildlife",
            "https://www.tourism.go.ke/wp-content/uploads/2021/07/WILDLIFE-POLICY-2020.pdf",
            "Wildlife Policy 2020, section 1.1.3",
        ),
    }
)


def record(country, region, capital, *details):
    return Record(country, region, capital, (Fact(country, "national capital", capital, "un-2025"), *details))


# One example per populated continental region; this is not a complete
# country list. Dates/relations are historical or stable, with a review TTL.
RECORDS = MappingProxyType(
    {
        item.country.casefold(): item
        for item in (
            record(
                "Australia",
                "Oceania",
                "Canberra",
                Fact(
                    "Canberra",
                    "winning capital design competition entry",
                    "Walter Burley Griffin, 1912",
                    "au-nca",
                ),
            ),
            record(
                "Canada",
                "North America",
                "Ottawa",
                Fact("Ottawa", "capital selected by", "Queen Victoria, 1857", "ca-parks"),
            ),
            record(
                "France",
                "Europe",
                "Paris",
                Fact("Eiffel Tower, Paris", "built for", "1889 Universal Exhibition", "fr-paris"),
            ),
            record(
                "Argentina",
                "South America",
                "Buenos Aires",
                Fact("Present Teatro Colón building, Buenos Aires", "opening year", "1908", "ar-culture"),
            ),
            record(
                "Japan",
                "Asia",
                "Tokyo",
                Fact("Tokyo", "former name and renaming year", "Edo; 1868", "jp-tmg"),
            ),
            record(
                "Kenya",
                "Africa",
                "Nairobi",
                Fact(
                    "Nairobi National Park",
                    "establishment as Kenya's first national park",
                    "1946",
                    "ke-wildlife",
                ),
            ),
        )
    }
)
