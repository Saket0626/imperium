"""Render carrier speech from account settings and plain assistant text."""

import re
import unicodedata
from xml.etree import ElementTree as ET

from .profiles import _pronunciation_text


# Explicit Standard voices. Enhanced variants can carry a different rate.
_VOICES = {
    "en-US": ("julie", "kate", "dave", "salli", "joey"),
    "en-GB": ("emma", "bridget", "simon"),
    "en-AU": ("nicole",),
    "en-IN": ("raveena",),
    "es-ES": ("esperanza", "violeta", "jorge"),
    "es-MX": ("rosa",),
    "es-US": ("penelope", "miguel"),
    "fr-FR": ("jolie", "bernard"),
    "fr-CA": ("chantal",),
    "de-DE": ("katrin", "stefan"),
    "it-IT": ("paola", "luca"),
    "ja-JP": ("masako", "kenji"),
    "nl-NL": ("ruben",),
    "ru-RU": ("nadiya", "anatoli"),
}
_VOICE_LOCALE = {f"bandwidth:{voice}": locale for locale, voices in _VOICES.items() for voice in voices}
_LOCALES = {locale.lower(): locale for locale in _VOICES}
_ACCENTS = {"british english": "en-GB", "american english": "en-US", "australian english": "en-AU"}
_NON_XML = re.compile(r"[^\x09\x0a\x0d\x20-\ud7ff\ue000-\ufffd\U00010000-\U0010ffff]")
_XML_LANG = "{http://www.w3.org/XML/1998/namespace}lang"


def _locale(value):
    return _LOCALES.get((value or "").strip().lower().replace("_", "-"))


def gather_language(settings):
    return _locale(settings.get("language")) or "en-US"


def _speak_names(parent, text, pronunciations):
    rules = [
        (unicodedata.normalize("NFC", name), guide)
        for name, guide in pronunciations.items()
        if _pronunciation_text(name, 80) and _pronunciation_text(guide, 160)
    ]
    if not rules:
        parent.text = text
        return
    rules.sort(key=lambda rule: len(rule[0]), reverse=True)
    alternatives = "|".join(f"({re.escape(name)})" for name, _ in rules)
    names = re.compile(r"(?<![\w.@+/'’‐‑-])(?:" + alternatives + r")(?![\w@+/'’‐‑-]|\.[\w/])", re.I)
    text = unicodedata.normalize("NFC", text)
    previous = None
    offset, remaining = 0, 800
    for match in names.finditer(text):
        assert match.lastindex is not None
        guide = rules[match.lastindex - 1][1]
        growth = max(0, len(guide) - len(match[0]))
        if growth > remaining:
            continue
        if len(parent) >= 24:
            break
        if previous is None:
            parent.text = text[: match.start()]
        else:
            previous.tail = text[offset : match.start()]
        previous = ET.SubElement(parent, "sub", alias=guide)
        previous.text = match[0]
        remaining -= growth
        offset = match.end()
    if previous is None:
        parent.text = text
    else:
        previous.tail = text[offset:]


def pronunciation_preview(text, pronunciations):
    """Apply the same bounded aliases to a renderer that takes plain speech."""
    preview = ET.Element("preview")
    _speak_names(preview, text, pronunciations)
    return (preview.text or "") + "".join(
        (alias.get("alias") or "") + (alias.tail or "") for alias in preview
    )


def speak(parent, text, settings=None, *, pronounce=False, style_preview=None):
    """Only the renderer creates markup. Alias guides stay out of receipts."""
    text = _NON_XML.sub("", text)
    if not text.strip():
        return
    settings = settings or {}
    language = _locale(settings.get("language"))
    requested_voice = (settings.get("voice_id") or "").strip().lower()
    locale = _VOICE_LOCALE.get(requested_voice)
    attrs = {"locale": "en_US"}
    if style_preview == "butler":
        attrs, locale, language = {"voice": "emma"}, "en-GB", "en-GB"
    elif locale:
        attrs = {"voice": requested_voice.removeprefix("bandwidth:")}
    else:
        accent = settings.get("accent")
        locale = _locale(accent) or _ACCENTS.get((accent or "").strip().lower()) or language
        if locale:
            attrs = {"voice": _VOICES[locale][0]}

    output = ET.SubElement(parent, "SpeakSentence", attrs)
    speed = round(settings.get("speed", 1.0) * 100)
    if speed != 100:
        output = ET.SubElement(output, "prosody", rate=f"{speed}%")
    if language and language != locale:
        output = ET.SubElement(output, "lang", {_XML_LANG: language})
    _speak_names(output, text, settings.get("pronunciations", {}) if pronounce else {})
