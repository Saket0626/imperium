"""Small, explicitly requested, versioned offline science reference library.

Facts are independent paraphrases of reviewed public educational sources,
not prompt templates or answers to ordinary conversations. No user/provider
data, operational recommendation, network access, model call or work authority.
"""

from dataclasses import dataclass
from datetime import date, datetime
import re
from types import MappingProxyType

from .offline_geography_pack import Fact, Source
from .profiles import effective_profile
from .quick_replies import QuickReply


VERSION = "vance-offline-science-reference-v1"
ROUTE = "offline-public-reference"
INDEX_ROUTE = "offline-science-reference-index"
REVIEWED_ON = date(2026, 11, 28)
MAX_REVIEW_AGE_DAYS = 365
SOURCES = MappingProxyType(
    {
        "nasa-sky": Source(
            "NASA Space Place",
            "https://spaceplace.nasa.gov/blue-sky/en/",
            "Why Is the Sky Blue?",
            REVIEWED_ON,
        ),
        "nasa-seasons": Source(
            "NASA Space Place",
            "https://spaceplace.nasa.gov/seasons/en/",
            "What Causes the Seasons?",
            REVIEWED_ON,
        ),
        "usgs-density": Source(
            "U.S. Geological Survey",
            "https://www.usgs.gov/water-science-school/science/water-density",
            "Water Density",
            REVIEWED_ON,
        ),
        "nasa-moon": Source(
            "NASA Science",
            "https://science.nasa.gov/moon/top-moon-questions/",
            "Top Moon Questions",
            REVIEWED_ON,
        ),
        "nasa-gravity": Source(
            "NASA Space Place",
            "https://spaceplace.nasa.gov/what-is-gravity/en/",
            "What Is Gravity?",
            REVIEWED_ON,
        ),
        "nasa-stars": Source(
            "NASA Science",
            "https://science.nasa.gov/exoplanets/stars/",
            "Stars in an Exoplanet World",
            REVIEWED_ON,
        ),
    }
)


@dataclass(frozen=True)
class Topic:
    label: str
    aliases: tuple[str, ...]
    facts: tuple[Fact, Fact]


TOPICS = (
    Topic(
        "Sky color",
        ("sky color", "blue sky", "sky blue"),
        (
            Fact(
                "Earth's sky",
                "mechanism",
                "Air molecules scatter shorter visible wavelengths more strongly than longer red wavelengths.",
                "nasa-sky",
            ),
            Fact(
                "Earth's sky",
                "observed color",
                "Scattered blue light arrives from many directions, contributing to the blue appearance of a clear daytime sky.",
                "nasa-sky",
            ),
        ),
    ),
    Topic(
        "Sunsets",
        ("sunset", "sunsets", "red sunsets", "red sunset"),
        (
            Fact(
                "Sunsets",
                "path through air",
                "Near sunset, sunlight passes through a longer atmospheric path before reaching an observer.",
                "nasa-sky",
            ),
            Fact(
                "Sunsets",
                "observed color",
                "More of the shorter blue wavelengths are scattered away along that path, allowing red and yellow light to dominate.",
                "nasa-sky",
            ),
        ),
    ),
    Topic(
        "Seasons",
        ("seasons", "earth seasons", "earth's seasons"),
        (
            Fact(
                "Earth's seasons",
                "mechanism",
                "Earth's rotational axis is tilted; as Earth orbits the Sun, the tilt changes which hemisphere receives more direct sunlight.",
                "nasa-seasons",
            ),
            Fact(
                "Earth's seasons",
                "hemispheres",
                "The hemispheres experience opposite seasons; changing Earth-Sun distance is not the principal cause.",
                "nasa-seasons",
            ),
        ),
    ),
    Topic(
        "Floating ice",
        ("floating ice", "ice floats", "water density", "ice density"),
        (
            Fact(
                "Ordinary water ice",
                "molecular structure",
                "Freezing water forms a crystalline arrangement with molecules farther apart on average than in the liquid.",
                "usgs-density",
            ),
            Fact(
                "Ordinary water ice",
                "density",
                "Ordinary ice is less dense than liquid water, which accounts for its ability to float.",
                "usgs-density",
            ),
        ),
    ),
    Topic(
        "Moon phases",
        ("moon phases", "lunar phases", "phases of the moon"),
        (
            Fact(
                "Moon phases",
                "mechanism",
                "Except during a lunar eclipse, sunlight illuminates roughly half the Moon; we see different portions of that half as it orbits.",
                "nasa-moon",
            ),
            Fact(
                "Moon phases",
                "cycle",
                "The cycle from one new Moon to the next is about 29.5 days, longer than its roughly 27.3-day orbit around Earth.",
                "nasa-moon",
            ),
        ),
    ),
    Topic(
        "Gravity",
        ("gravity", "gravitational pull"),
        (
            Fact(
                "Gravity",
                "mass and distance",
                "Masses attract each other; the gravitational interaction grows with mass and weakens as distance increases.",
                "nasa-gravity",
            ),
            Fact(
                "Gravity",
                "orbits",
                "Gravity holds the Moon in its orbit around Earth and the planets in their orbits around the Sun.",
                "nasa-gravity",
            ),
        ),
    ),
    Topic(
        "Neutron stars",
        ("neutron stars", "neutron star"),
        (
            Fact(
                "Neutron stars",
                "formation",
                "After the collapse of the core of some massive stars in a supernova, a neutron star can remain.",
                "nasa-stars",
            ),
            Fact(
                "Neutron stars",
                "matter",
                "In the compressed remnant, electrons and protons can combine to form neutrons; the resulting star is extremely dense.",
                "nasa-stars",
            ),
        ),
    ),
)
_ALIASES = MappingProxyType({alias: topic for topic in TOPICS for alias in topic.aliases})
_INDEX = re.compile(r"^(?:show|list|read|open) (?:the )?saved science references[?.!]?$", re.I | re.ASCII)
_QUERY = re.compile(
    r"^(?:(?:show|read|open)(?: me)? (?:the )?)?saved science reference (?:on|about) ([a-z][a-z0-9' -]{0,50})[?.!]?$",
    re.I | re.ASCII,
)
# A compound, correction or work instruction must remain ordinary input, even
# if somebody begins it with the reference vocabulary.
_MIXED = re.compile(
    r"\b(?:and|or|then|actually|instead|send|email|message|text|book|schedule|remind|delete|post|publish|forward|approve|pay|buy|transfer|write|draft|search|current|today|live|latest)\b",
    re.I | re.ASCII,
)


def _fresh(now):
    if type(now) is not str:
        return False
    try:
        instant = datetime.fromisoformat(now.replace("Z", "+00:00"))
        return (
            instant.utcoffset() is not None
            and 0 <= (instant.date() - REVIEWED_ON).days <= MAX_REVIEW_AGE_DAYS
        )
    except (ValueError, OverflowError):
        return False


def _receipt(status, facts=()):
    return {
        "kind": ROUTE,
        "version": VERSION,
        "status": status,
        "intent": "science-topic",
        "reviewed_on": REVIEWED_ON.isoformat(),
        "facts": [
            {
                "subject": fact.subject,
                "predicate": fact.predicate,
                "value": fact.value,
                "source_id": fact.source,
                "publisher": SOURCES[fact.source].publisher,
                "url": SOURCES[fact.source].url,
                "reviewed_on": REVIEWED_ON.isoformat(),
            }
            for fact in facts
        ],
    }


def answer(text, preferences, *, channel, now):
    """Explicit library request only; never replace ordinary science chat."""
    if (
        type(text) is not str
        or not 1 <= len(text) <= 180
        or not text.isascii()
        or any(ord(ch) < 32 for ch in text)
    ):
        return None
    query = " ".join(text.strip().split())
    if _INDEX.fullmatch(query):
        names = ", ".join(topic.label.lower() for topic in TOPICS)
        return QuickReply(
            f"Saved science topics: {names}. Ask for a saved science reference on a topic. These are offline educational sources, not live observations.",
            INDEX_ROUTE,
        )
    match = _QUERY.fullmatch(query)
    if match is None or _MIXED.search(match.group(1)):
        return None
    topic = _ALIASES.get(match.group(1).strip().lower())
    profile = effective_profile(preferences, channel)
    reviewed = REVIEWED_ON.strftime("%B %d, %Y")
    if not _fresh(now):
        body = {
            "friend": f"My saved science pack was reviewed {reviewed}. I can't confirm that it's current for this session.",
            "butler": f"The saved science pack was reviewed {reviewed}. I cannot confirm its current validity.",
            "robotic": f"Saved science pack reviewed {reviewed}; current validity unverified.",
        }[profile]
        return QuickReply(body, ROUTE, (_receipt("stale"),))
    if topic is None:
        body = {
            "friend": "I don't have that topic in my saved science references. Try listing saved science references.",
            "butler": "That topic is not in the saved science library. You may list the available references.",
            "robotic": "No saved science reference for that topic. List saved science references for coverage.",
        }[profile]
        return QuickReply(body, ROUTE, (_receipt("not-covered"),))
    publishers = ", ".join(dict.fromkeys(SOURCES[fact.source].publisher for fact in topic.facts))
    facts = " ".join(fact.value for fact in topic.facts)
    attribution = {
        "friend": f"My saved source: {publishers}. Pack reviewed {reviewed}.",
        "butler": f"The saved source is {publishers}. The pack was reviewed {reviewed}.",
        "robotic": f"Saved source: {publishers}. Pack reviewed {reviewed}.",
    }[profile]
    return QuickReply(
        f"Saved reference: {topic.label}. {facts} {attribution}", ROUTE, (_receipt("covered", topic.facts),)
    )
