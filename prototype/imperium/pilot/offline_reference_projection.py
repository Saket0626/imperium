"""Read-only public fact projection; no model, provider or work authority.

The renderer expresses structured relations, not per-country answers. Every
asserted value comes directly from the immutable, dated reference selection.
Unknown relations fail closed instead of inventing a sentence.
"""

import re

from .offline_geography import retrieve
from .offline_geography_pack import REVIEWED_ON, SOURCES
from .offline_science_reference import answer as science_answer
from .profiles import effective_profile
from .quick_replies import QuickReply


ROUTE = "offline-public-reference"
_PERSON_YEAR = re.compile(r"^([^,]{1,120}), ([1-9][0-9]{3})$")
_OLD_NAME_YEAR = re.compile(r"^([^;]{1,120}); ([1-9][0-9]{3})$")
_YEAR = re.compile(r"^[1-9][0-9]{3}$")


def _article_subject(subject):
    # The pack represents a place-qualified entity as "entity, city".
    # Verbalize that generic relation without copying a comma splice into
    # speech or treating the location as part of the proper name.
    entity, separator, place = subject.partition(", ")
    if entity.startswith("Present "):
        entity = "present " + entity.removeprefix("Present ")
    return "The " + entity + (" in " + place if separator and place else "")


def render_fact(fact):
    """Closed relation grammar; works with other literal subject/value pairs."""
    subject, predicate, value = fact.subject, fact.predicate, fact.value
    if not all(type(item) is str and 1 <= len(item) <= 160 for item in (subject, predicate, value)):
        return None
    if predicate == "national capital":
        return f"{value} is the capital of {subject}."
    if predicate == "winning capital design competition entry" and (match := _PERSON_YEAR.fullmatch(value)):
        return f"The winning capital design entry for {subject} was by {match[1]} in {match[2]}."
    if predicate == "capital selected by" and (match := _PERSON_YEAR.fullmatch(value)):
        return f"{subject} was selected as capital by {match[1]} in {match[2]}."
    if predicate == "built for":
        return f"{_article_subject(subject)} was built for the {value}."
    if predicate == "opening year" and _YEAR.fullmatch(value):
        return f"{_article_subject(subject)} opened in {value}."
    if predicate == "former name and renaming year" and (match := _OLD_NAME_YEAR.fullmatch(value)):
        return f"{subject} was formerly called {match[1]} and was renamed in {match[2]}."
    if predicate.startswith("establishment as ") and _YEAR.fullmatch(value):
        return f"{subject} was established as {predicate.removeprefix('establishment as ')} in {value}."
    return None


def _publishers(facts):
    ordered = list(dict.fromkeys(SOURCES[fact.source].publisher for fact in facts))
    if len(ordered) == 1:
        return ordered[0]
    return ", ".join(ordered[:-1]) + " and " + ordered[-1]


def answer(text, preferences, *, channel, now):
    selection = retrieve(text, now=now)
    if selection is None:
        return science_answer(text, preferences, channel=channel, now=now)
    profile = effective_profile(preferences, channel)
    receipt = {"kind": ROUTE, **selection.evidence()}
    # The host-visible review timestamp is pack review, not live retrieval.
    reviewed = REVIEWED_ON.strftime("%B %d, %Y")
    if selection.status == "not-covered":
        reply = {
            "friend": "I don't have that in my saved offline references, so I can't verify it here.",
            "butler": "I have no saved offline reference for that question, so I cannot verify it here.",
            "robotic": "No matching saved offline reference. Unable to verify.",
        }[profile]
    elif selection.status == "stale":
        reply = {
            "friend": f"My saved reference was last reviewed {reviewed}. I can't confirm it's current for this session.",
            "butler": f"My saved reference was last reviewed {reviewed}. I cannot confirm it is current for this session.",
            "robotic": f"Saved reference last reviewed {reviewed}; current validity unverified.",
        }[profile]
    else:
        sentences = [render_fact(fact) for fact in selection.facts]
        if selection.status != "covered" or not sentences or any(sentence is None for sentence in sentences):
            return None
        publishers = _publishers(selection.facts)
        facts = " ".join(sentences)
        attribution = {
            "friend": f"My saved sources: {publishers}. Pack reviewed {reviewed}.",
            "butler": f"The saved sources are {publishers}. The pack was reviewed {reviewed}.",
            "robotic": f"Saved sources: {publishers}. Pack reviewed {reviewed}.",
        }[profile]
        reply = f"{facts} {attribution}"
    return QuickReply(reply, ROUTE, (receipt,))
