"""Versioned wording preferences; presentation never grants execution authority."""

from copy import deepcopy
import math
import re
from typing import Any
import unicodedata


PRESETS: dict[str, dict[str, Any]] = {
    "butler": {
        "reference_sms": "You're free on Thursday at 12 and 2:30. Would you like for me to offer Joe both?",
        "delivery": "Formal, respectful and calm. Natural articulation.",
        "tone_guidance": "Use composed, courteous full sentences. Use 'I would' for advice when it fits.",
        "tone_example": "I would save a copy before editing, so you can return to the original.",
        "voice_reference": "British English preview reference only; no voice is installed or selected.",
    },
    "robotic": {
        "reference_sms": "You're free Thursday at 12 and 2:30. Should I offer Joe both?",
        "delivery": "Direct, measured, polished and concise.",
        "tone_guidance": "Lead with the answer or instruction. Use short, direct sentences with minimal preamble.",
        "tone_example": "Save a copy before editing. Keep the original available.",
        "voice_reference": None,
    },
    "friend": {
        "reference_sms": "Looks like you'll be free on Thursday at 12 and 2:30. Do you want me to offer Joe both?",
        "delivery": "Familiar, lightly formal and respectful.",
        "tone_guidance": "Use everyday words and natural contractions. Keep the phrasing easygoing and respectful.",
        "tone_example": "I'd save a copy first so you've got the original if you need it.",
        "voice_reference": None,
    },
}


def timezone_label(local, name):
    """Use the clock's local offset and season for familiar zone names."""
    region = {
        "America/Chicago": "Central",
        "America/New_York": "Eastern",
        "America/Denver": "Mountain",
        "America/Los_Angeles": "Pacific",
    }.get(name)
    if region:
        season = "Daylight" if local.dst() else "Standard"
        return f"{region} {season} Time"
    return "UTC" if name == "UTC" else f"{local.tzname()} ({name})"


DEFAULT_COMMUNICATION: dict[str, Any] = {
    "version": 1,
    "wording_profile": "friend",
    "channel_profiles": {},
    "analysis": {"enabled": False, "provider": "none"},
    "voice": {
        "voice_id": None,
        "stock_voice_id": "pocket-george",
        "accent": None,
        "language": None,
        "language_explicit": False,
        "speed": 1.0,
        "speed_explicit": False,
        "patience_ms": None,
        "expressiveness": 0.5,
        "pronunciations": {},
    },
}
CHANNELS = {"sms", "voice"}
_ENDING = re.compile(
    r"(?:bye|goodbye|good night|that(?:'s| is) all|let(?:'s| us) stop talking|"
    r"(?:i(?:'m| am) going to (?:sit quietly|rest|be quiet) (?:now|for a while)\.\s*)?"
    r"(?:i(?:'d| would) prefer not to talk|i (?:don't|do not) want to talk) (?:any more|anymore|right now))"
    r"(?:,?\s+(?:thanks|thank you))?"
)
# Explicit conversational exits only. These are not a work cancellation,
# ongoing listen-only preference, scheduled return, or a model intent guess.
# Whole-turn matching is deliberate: mentioning a goodbye in another request
# must not prevent the real request from reaching the model or reviewed tools.
_ENDING_MORE = re.compile(
    r"(?:(?:ok(?:ay)?|all right|alright|thanks|thank you)[,.!]? +|please +)?"
    r"(?:"
    r"(?:that(?:'s| is) enough|i(?:'m| am) (?:done talking|all set)) (?:for now|right now)"
    r"|no more questions(?: (?:for now|right now))?"
    r"|(?:let(?:'s| us)|we can) talk (?:later|another time)"
    r"|(?:talk to you|see you) later"
    r"|i(?:'ll| will) be back later"
    r"|i (?:need|would like|want) (?:a little quiet|some quiet time|some time alone)"
    r"|i(?:'d| would) prefer (?:some quiet time|some time alone)"
    r"|(?:leave|give) me some space (?:for now|right now)"
    r"|i (?:don't|do not) want to (?:keep talking|continue this conversation)(?: (?:for now|right now))?"
    r"|i(?:'m| am) going to (?:rest|sit quietly|be quiet) (?:now|for a while)"
    r")"
    r"(?:,? +(?:thanks|thank you|please))?"
)
_ENDING_QUESTION = re.compile(
    r"(?:can|could|may) we (?:please )?(?:stop talking (?:for now|right now|now)|talk later)"
    r"(?:,? +please)?\??"
)
_STYLE_PREVIEW = re.compile(r"preview style (butler|robotic|friend)")


def _text(value, maximum, *, nullable=False):
    if nullable and value is None:
        return
    if not isinstance(value, str) or not value.strip() or len(value) > maximum:
        raise ValueError("invalid-communication-text")
    if any(ord(char) < 32 or ord(char) == 127 for char in value):
        raise ValueError("invalid-communication-text")


def _number(value, minimum, maximum):
    if type(value) not in (int, float) or not math.isfinite(value) or not minimum <= value <= maximum:
        raise ValueError("invalid-voice-setting")


def validate_communication(value) -> dict[str, Any]:
    """Validate the closed communication schema and fill independent defaults."""
    if type(value) is not dict or set(value) - set(DEFAULT_COMMUNICATION):
        raise ValueError("invalid-communication-preferences")
    result = deepcopy(DEFAULT_COMMUNICATION)
    if "version" in value and (type(value["version"]) is not int or value["version"] != 1):
        raise ValueError("unsupported-communication-version")
    profile = value.get("wording_profile", "friend")
    if not isinstance(profile, str) or profile not in PRESETS:
        raise ValueError("invalid-wording-profile")
    result["wording_profile"] = profile
    channels = value.get("channel_profiles", {})
    if type(channels) is not dict or set(channels) - CHANNELS:
        raise ValueError("invalid-channel-profile")
    if any(not isinstance(item, str) or item not in PRESETS for item in channels.values()):
        raise ValueError("invalid-channel-profile")
    result["channel_profiles"] = deepcopy(channels)
    analysis = value.get("analysis", {})
    if type(analysis) is not dict or set(analysis) - {"enabled", "provider"}:
        raise ValueError("invalid-expression-settings")
    result["analysis"].update(deepcopy(analysis))
    if (
        type(result["analysis"]["enabled"]) is not bool
        or type(result["analysis"]["provider"]) is not str
        or result["analysis"]["provider"]
        not in {
            "none",
            "hume-expression",
        }
    ):
        raise ValueError("invalid-expression-settings")
    if result["analysis"]["enabled"] and result["analysis"]["provider"] == "none":
        raise ValueError("expression-provider-required")
    voice = value.get("voice", {})
    if type(voice) is not dict or set(voice) - set(result["voice"]):
        raise ValueError("invalid-voice-setting")
    result["voice"].update(deepcopy(voice))
    # Older stored speeds may have been explicitly chosen; preserve them.
    if "speed" in voice and "speed_explicit" not in voice:
        result["voice"]["speed_explicit"] = True
    if type(result["voice"]["speed_explicit"]) is not bool:
        raise ValueError("invalid-voice-setting")
    # Preserve the effective language of older saved voice preferences.
    if "language" in voice and "language_explicit" not in voice:
        result["voice"]["language_explicit"] = bool(voice["language"])
    if type(result["voice"]["language_explicit"]) is not bool:
        raise ValueError("invalid-voice-setting")
    if result["voice"]["language_explicit"] and not result["voice"]["language"]:
        raise ValueError("invalid-voice-setting")
    for name in ("voice_id", "accent", "language"):
        _text(result["voice"][name], 96, nullable=True)
    from .pocket_voice_catalog import STOCK_VOICES

    stock = result["voice"]["stock_voice_id"]
    if not isinstance(stock, str) or stock not in STOCK_VOICES:
        raise ValueError("invalid-stock-voice")
    _number(result["voice"]["speed"], 0.5, 2.0)
    _number(result["voice"]["expressiveness"], 0.0, 1.0)
    patience = result["voice"]["patience_ms"]
    if patience is not None and (type(patience) is not int or not 500 <= patience <= 2500):
        raise ValueError("invalid-voice-setting")
    pronunciations = result["voice"]["pronunciations"]
    if type(pronunciations) is not dict or len(pronunciations) > 64:
        raise ValueError("invalid-pronunciations")
    for name, pronunciation in pronunciations.items():
        _text(name, 80)
        _text(pronunciation, 160)
    return result


def validate_preferences(preferences) -> dict[str, Any]:
    if type(preferences) is not dict:
        raise ValueError("preferences-object-required")
    result = deepcopy(preferences)
    if "communication" in result:
        result["communication"] = validate_communication(result["communication"])
    return result


def update_preferences(preferences, patch):
    """Merge only the known communication subobjects; preserve unrelated prefs."""
    result = validate_preferences(preferences)
    if type(patch) is not dict:
        raise ValueError("preferences-object-required")
    changes = deepcopy(patch)
    if "briefing_categories" in changes:
        from .policy import briefing_categories

        briefing_categories(changes["briefing_categories"])
    if "briefing_public_sources" in changes:
        from .public_briefing import selected_providers

        selected_providers(changes["briefing_public_sources"])
    if "communication" in changes:
        update = changes.pop("communication")
        if type(update) is not dict:
            raise ValueError("invalid-communication-preferences")
        communication = validate_communication(result.get("communication", {}))
        for key, value in update.items():
            if key in {"voice", "analysis"} and type(value) is dict:
                communication[key].update(value)
                if key == "voice" and "speed" in value:
                    communication[key]["speed_explicit"] = value.get("speed_explicit", True)
                if key == "voice" and "language" in value:
                    communication[key]["language_explicit"] = value.get(
                        "language_explicit", bool(value["language"])
                    )
            else:
                communication[key] = value
        result["communication"] = validate_communication(communication)
    result.update(changes)
    return validate_preferences(result)


def effective_profile(preferences, channel="sms"):
    if channel not in CHANNELS:
        raise ValueError("invalid-communication-channel")
    communication = validate_communication(preferences.get("communication", {}))
    return communication["channel_profiles"].get(channel, communication["wording_profile"])


def preview_profile(profile_id):
    if not isinstance(profile_id, str) or profile_id not in PRESETS:
        raise ValueError("invalid-wording-profile")
    return PRESETS[profile_id]["reference_sms"]


def _preference_text(text, channel):
    text = text.strip()
    return text.rstrip(".!?。！？ ") if channel == "voice" else text


_VOICE_SPEED_PREFIX = r"(?:(?:please )|(?:(?:could|can|would) you(?: please)? ))?"
_VOICE_SPEED_SUFFIX = r"(?:,? please)?"
VOICE_SPEED_CONTROLS = frozenset({"talk slower", "talk faster", "normal speaking speed"})
_VOICE_SPEED_PATTERNS = (
    (
        "talk slower",
        re.compile(_VOICE_SPEED_PREFIX + r"(?:talk|speak) (?:slower|more slowly)" + _VOICE_SPEED_SUFFIX),
    ),
    (
        "talk faster",
        re.compile(
            _VOICE_SPEED_PREFIX
            + r"(?:talk|speak) (?:a little )?(?:faster|more quickly)"
            + _VOICE_SPEED_SUFFIX
        ),
    ),
    (
        "normal speaking speed",
        re.compile(
            _VOICE_SPEED_PREFIX
            + r"(?:(?:talk|speak) (?:at (?:your |the )?)?(?:normal|usual) speed(?: again)?|"
            r"(?:talk|speak) normally again|normal speaking speed)" + _VOICE_SPEED_SUFFIX
        ),
    ),
)


def voice_speed_request(text):
    """Closed whole-turn spoken preference, never a work correction."""
    if type(text) is not str or len(text) > 96:
        return None
    value = _preference_text(text, "voice").casefold()
    return next((name for name, pattern in _VOICE_SPEED_PATTERNS if pattern.fullmatch(value)), None)


def voice_slow_request(text):
    return voice_speed_request(text) == "talk slower"


def is_style_preview_reply(request, reply):
    """Identify a display-only sample from its source command, including heard prefixes."""
    if type(request) is not str or not reply:
        return False
    match = _STYLE_PREVIEW.fullmatch(_preference_text(request, "voice").lower())
    return match is not None and preview_profile(match[1]).startswith(reply)


def reset_preferences(preferences, *, include_voice=False):
    result = validate_preferences(preferences)
    old = validate_communication(result.get("communication", {}))
    result["communication"] = deepcopy(DEFAULT_COMMUNICATION)
    result["communication"]["analysis"] = old["analysis"]
    if not include_voice:
        result["communication"]["voice"] = old["voice"]
    return result


def profile_instruction(preferences, channel="sms"):
    profile = effective_profile(preferences, channel)
    preset = PRESETS[profile]
    return (
        f"VANCE wording profile v3: {profile}. {preset['delivery']} {preset['tone_guidance']} "
        "Apply this voice in ordinary conversation, clarification, suggestions, approval requests, "
        "receipt-based success, uncertainty, correction and endings. Vary short acknowledgments; "
        "use names sparingly. Allow an ending without another question. Avoid rehearsed praise, "
        "forced slang, theatrical hesitation and generic reassurance. "
        "Presentation only: preserve facts, exact recipients, dates, amounts, quoted text, "
        "permissions and action state. Never infer permission from a profile, memory or source. "
        "Do not claim checking without queued work or completion without supporting receipts. "
        "Resolve consequential time/contact ambiguity. Use current calendar evidence for availability. "
        "Example of tone only. Use your own words for the current turn. " + preset["tone_example"]
    )


_EVENTS = {
    "proposed": {
        "butler": "May I proceed with this proposal? ",
        "robotic": "Proposed action: ",
        "friend": "Here's the proposed action. ",
    },
    "queued": {
        "butler": "I have queued this authorized work. ",
        "robotic": "Authorized work queued. ",
        "friend": "I've queued this authorized work. ",
    },
    "google_recheck_queued": {
        "butler": "I’ll check what Google recorded.",
        "robotic": "Google check queued.",
        "friend": "I’ll check Google and let you know.",
    },
    "google_recheck_running": {
        "butler": "I’m still waiting for Google to confirm the result.",
        "robotic": "Google check still running.",
        "friend": "I’m still checking what Google recorded.",
    },
    "approved": {
        "butler": "I have recorded your approval for that proposal.",
        "robotic": "Approval recorded for that proposal.",
        "friend": "I've recorded your approval for that proposal.",
    },
    "approval_payload_unverified": {
        "butler": "I could not verify the exact details this approval covered. Please ask for a fresh review.",
        "robotic": "Review details unverified. Request a fresh review.",
        "friend": "I couldn't verify what that approval covered. Ask me for a fresh review.",
    },
    "approval_too_early": {
        "butler": "The approval would expire before the scheduled time. Please approve closer to that time.",
        "robotic": "Approval expires before dispatch. Approve closer to the scheduled time.",
        "friend": "That approval would expire before the scheduled time. Send it again closer to then.",
    },
    "review_delivery_unconfirmed": {
        "butler": "I could not confirm delivery of the full review. I have not applied your approval.",
        "robotic": "Full review delivery unconfirmed. Approval was not applied.",
        "friend": "I couldn't confirm the full review got through, so I haven't applied your approval.",
    },
    "status_review_unconfirmed": {
        "butler": "I have not been able to confirm delivery of the full review. The request is still on hold.",
        "robotic": "Review delivery unconfirmed. Request on hold.",
        "friend": "I can't confirm the full review reached you. I'm holding the request for now.",
    },
    "status_review_failed": {
        "butler": "Delivery of the full review failed. I have not carried out the request.",
        "robotic": "Review delivery failed. Request not dispatched.",
        "friend": "The full review didn't get through, so I haven't carried out the request.",
    },
    "status_review_delivered": {
        "butler": "Delivery of the full review is confirmed. The request is waiting for exact approval.",
        "robotic": "Full review delivered. Request is waiting for exact approval.",
        "friend": "The full review went through. The request is waiting for exact approval.",
    },
    "review-contact-stale": {
        "butler": "The saved contact changed or expired. Please confirm the current address for a fresh review.",
        "robotic": "Saved contact changed or expired. Confirm the current address for a fresh review.",
        "friend": "The saved contact changed or expired. Give me the current address when you ask for a fresh review.",
    },
    "status_correction_hold": {
        "butler": "I have placed this request on hold while the correction is unresolved.",
        "robotic": "Request on hold while the correction is unresolved.",
        "friend": "I'm holding this request while the correction is unresolved.",
    },
    "status_request_expired": {
        "butler": "The request expired before I could dispatch it.",
        "robotic": "Request expired before dispatch.",
        "friend": "The request expired before it was dispatched.",
    },
    "status_write_not_submitted": {
        "butler": "The request ended before I could dispatch it.",
        "robotic": "Request stopped before dispatch.",
        "friend": "The request stopped before dispatch.",
    },
    "status_write_rate_limited": {
        "butler": "Google declined the request because it reached a rate limit.",
        "robotic": "Google rejected the request due to a rate limit.",
        "friend": "Google hit a rate limit and turned down the request.",
    },
    "approval_before_review": {
        "butler": "Your approval came before I could confirm delivery. Please read the review and send APPROVE again.",
        "robotic": "Approval preceded confirmed delivery. Review the proposal and send APPROVE again.",
        "friend": "Your approval came in before I could confirm delivery. Take a look at the review and send APPROVE again.",
    },
    "in_progress": {
        "butler": "The task is still in progress. I do not yet have a verified result.",
        "robotic": "In progress. The result is unverified.",
        "friend": "I'm still working on it. I don't have a verified result yet.",
    },
    "earlier_work_in_progress": {
        "butler": "I am still working on {detail}. I do not yet have a verified result.",
        "robotic": "Still working on {detail}. The result is unverified.",
        "friend": "I'm still working on {detail}. I don't have a verified result yet.",
    },
    "review_ready": {
        "butler": "I have prepared an exact proposal for SMS review. ",
        "robotic": "Proposal saved for SMS review. ",
        "friend": "I've saved the proposal for SMS review. ",
    },
    "review_ready_native": {
        "butler": "I have prepared the exact proposal for review. ",
        "robotic": "Exact proposal saved. ",
        "friend": "I've saved the exact proposal for you to review. ",
    },
    "clarification": {"butler": "Please clarify: ", "robotic": "Clarify: ", "friend": "Could you clarify: "},
    "mail_recipient_choices": {
        "butler": "Whom should I address the email to, ",
        "robotic": "Which recipient, ",
        "friend": "Who should I email, ",
    },
    "mail_recipient_handoff_address": {
        "butler": "Please provide the exact email address for the draft we discussed.",
        "robotic": "Reply with the exact email address for that draft.",
        "friend": "What's the exact email address for the draft we discussed?",
    },
    "mail_recipient_repeat": {
        "butler": "I could not confirm the recipient. ",
        "robotic": "Recipient unclear. ",
        "friend": "I didn't catch the exact name. ",
    },
    "mail_recipient_address": {
        "butler": "Could you give me the exact email address for ",
        "robotic": "What is the exact email address for ",
        "friend": "What's the email address for ",
    },
    "correction": {
        "butler": "The correction is: ",
        "robotic": "Correction: ",
        "friend": "Here's the correction: ",
    },
    "uncertain": {
        "butler": "I could not verify the outcome. ",
        "robotic": "Outcome unverified. ",
        "friend": "I couldn't verify how it turned out. ",
    },
    "failed": {
        "butler": "I could not complete that request. ",
        "robotic": "Request failed. ",
        "friend": "I couldn't complete that request. ",
    },
    "google_client_setup_failed": {
        "butler": "Google rejected the connection setup. Please check the activity view for details.",
        "robotic": "Google connection setup rejected. See the activity view.",
        "friend": "Google rejected VANCE's connection setup. The activity view has the details.",
    },
    "calendar_coverage_incomplete": {
        "butler": "I could not verify availability for the full time window.",
        "robotic": "Availability for the full time window is unverified.",
        "friend": "I couldn't verify the full time window on your calendar.",
    },
    "model_timeout": {
        "butler": "I could not prepare a reply in time.",
        "robotic": "Reply timed out.",
        "friend": "I ran out of time before I could answer.",
    },
    "model_retry_queued": {
        "butler": "The reply took longer than expected. Your request is queued for another attempt.",
        "robotic": "Reply timed out. Another attempt is queued.",
        "friend": "I ran out of time on that reply. I've queued another try.",
    },
    "lane_work_details": {
        "butler": "Please give me the full work request with its exact details here, so I can prepare the correct review.",
        "robotic": "Give the complete work request in the current conversation for review.",
        "friend": "Could you give me the full work request here, including the details? I'll prepare the review from that.",
    },
    "unproposed_request_corrected": {
        "butler": "I have set aside the earlier request. Could you give me the full corrected request for review?",
        "robotic": "Earlier request stopped. Give the full corrected request for review.",
        "friend": "I stopped the earlier request. Could you give me the full updated details?",
    },
    "calendar_correction_checking": {
        "butler": "I will check whether Google Calendar saved the original booking. Any change will need your approval.",
        "robotic": "Original booking unconfirmed. Checking whether Google Calendar saved it. Approval required for changes.",
        "friend": "I'm checking whether Google Calendar saved the original booking. Any change will need your approval.",
    },
    "calendar_correction_unverified": {
        "butler": "I could not verify the original booking in Google Calendar. The change is still on hold.",
        "robotic": "Original booking unverified in Google Calendar. Change on hold.",
        "friend": "I couldn't verify the original booking in Google Calendar, so the change is on hold.",
    },
    "calendar_refresh_checking": {
        "butler": "I will check the current booking in Google Calendar before preparing another review.",
        "robotic": "Checking the current booking in Google Calendar. A fresh review is required.",
        "friend": "I'm checking the current booking in Google Calendar before preparing a new review.",
    },
    "calendar_refresh_unverified": {
        "butler": "I could not prepare a new review from the current booking. The change is on hold.",
        "robotic": "Fresh review unavailable. The change is on hold.",
        "friend": "I couldn't prepare a new review from the current booking, so the change is on hold.",
    },
    "calendar_refresh_guests_changed": {
        "butler": "The guest list has changed since the review. Please confirm the exact guest list for a new review.",
        "robotic": "The guest list changed. Confirm the exact list for a new review.",
        "friend": "The guest list changed since the review. Please confirm who should be invited before we try again.",
    },
    "calendar_correction_review": {
        "butler": "Google Calendar confirmed the original booking. I have prepared an update to that event. ",
        "robotic": "Original booking confirmed in Google Calendar. Update drafted. ",
        "friend": "Google Calendar already saved the original booking. I've prepared an update to it. ",
    },
    "calendar_invitees_unverified": {
        "butler": "Whom should I invite? Please include each exact email address with the meeting details, or say no guests.",
        "robotic": "Confirm the guest list. Include each exact email address with the meeting details, or say no guests.",
        "friend": "Who should be on the invite? Include each exact email address with the meeting details, or say no guests.",
    },
    "calendar_guest_question": {
        "butler": "Whom should I invite? Please give each exact email address, or say no guests.",
        "robotic": "Confirm the guest list. Give each exact email address, or say no guests.",
        "friend": "Who should be on the invite? Give me each exact email address, or say no guests.",
    },
    "calendar_review_stale": {
        "butler": "The event changed in Google Calendar. I will need a new review before updating it.",
        "robotic": "The event changed in Google Calendar. A new review is required.",
        "friend": "The event changed in Google Calendar, so we'll need a new review before I update it.",
    },
    "model_context_limit": {
        "butler": "There is more detail than I can process at once. Please repeat only the essential details.",
        "robotic": "Too much text to process at once. Repeat the key details.",
        "friend": "There's more text here than I can handle in one turn. Could you repeat just the key details?",
    },
    "model_context_reference": {
        "butler": "I could not find the earlier reference. Could you tell me which detail or task you mean?",
        "robotic": "Earlier reference unavailable. Which detail or task do you mean?",
        "friend": "I couldn't find the earlier reference. Could you remind me which detail or task you mean?",
    },
    "transcript_readback": {
        "butler": "I could not make out part of your request. Could you please repeat it?",
        "robotic": "Part of that was unclear. Please repeat your request.",
        "friend": "I missed part of that. Could you say it again?",
    },
    "transcript_readback_retry": {
        "butler": "Could you please repeat your request a little louder?",
        "robotic": "Please repeat your request at a higher volume.",
        "friend": "Could you say that a little louder?",
    },
    "transcript_readback_rephrase": {
        "butler": "Could you please put your request another way?",
        "robotic": "Please rephrase your request.",
        "friend": "Could you try saying it a different way?",
    },
    "transcript_readback_clock": {
        "butler": "Could you please repeat the time, including AM or PM?",
        "robotic": "Please repeat the time and include AM or PM.",
        "friend": "Could you say the time again, with AM or PM?",
    },
    "transcript_clock_context": {
        "butler": "Which request and time did you mean?",
        "robotic": "Please repeat the request and the time.",
        "friend": "Which request did you mean, and what time?",
    },
    "transcript_clock_heard": {
        "butler": "I heard ",
        "robotic": "I heard ",
        "friend": "I heard ",
    },
    "transcript_candidate": {
        "butler": "I may have heard ",
        "robotic": "Possible wording ",
        "friend": "I think I heard ",
    },
    "ending": {"butler": "Of course.", "robotic": "Understood.", "friend": "All right."},
    "ack": {"butler": "Certainly.", "robotic": "Understood.", "friend": "Got it."},
    "pause": {"butler": "I'll give you a moment.", "robotic": "I'll wait.", "friend": "Take your time."},
    "wait_for_change": {
        "butler": "Of course. What would you like me to change?",
        "robotic": "Paused. What should I change?",
        "friend": "Okay, I'll pause. What should I change?",
    },
    "listen_only_started": {
        "butler": "I'll listen. Say you can answer now whenever you'd like me to respond.",
        "robotic": 'Listening. Say "you can answer now" to resume replies.',
        "friend": 'I\'ll wait and listen. Say "you can answer now" when you want a reply.',
    },
    "listen_only_resumed": {
        "butler": "I'm ready to respond.",
        "robotic": "Replies resumed.",
        "friend": "I'm here and ready to reply.",
    },
    "text_handoff": {
        "butler": "We can continue our conversation here.",
        "robotic": "You can continue here by text.",
        "friend": "We can pick up here by text.",
    },
    "text_handoff_calendar_guests": {
        "butler": "For the Calendar draft, please reply with each guest's email address, or say no guests.",
        "robotic": "Calendar draft: reply with each guest's email address or say no guests.",
        "friend": "For the Calendar draft, send me each guest's email address or say no guests.",
    },
    "text_handoff_calendar_clock": {
        "butler": "For the Calendar request, may I have the start and end times, with AM or PM?",
        "robotic": "Calendar request: reply with the start and end times, including AM or PM.",
        "friend": "What are the start and end times for that Calendar request? Include AM or PM.",
    },
    "text_handoff_calendar_period": {
        "butler": "For the Calendar request, would you please confirm AM or PM?",
        "robotic": "Calendar request: confirm AM or PM.",
        "friend": "Did you mean AM or PM for that Calendar request?",
    },
    "text_handoff_queued": {
        "butler": "I have queued a text so we can continue there.",
        "robotic": "Text queued.",
        "friend": "I've queued a text so we can pick up there.",
    },
    "text_handoff_failed": {
        "butler": "The text did not go through. We can continue on this call.",
        "robotic": "Text delivery failed. We can continue here.",
        "friend": "The text didn't go through. We can keep talking here.",
    },
    "text_handoff_uncertain": {
        "butler": "I could not confirm delivery of the text. We can continue on this call.",
        "robotic": "Text delivery is unconfirmed. We can continue here.",
        "friend": "I couldn't confirm the text went through. We can keep talking here.",
    },
    "text_handoff_arrived": {
        "butler": "The text was delivered. We can continue on this call or in your text thread.",
        "robotic": "The text was delivered. We can continue by voice or text.",
        "friend": "The text was delivered. We can keep talking here or pick up by text.",
    },
    "text_handoff_route_unavailable": {
        "butler": "The text was delivered. I can continue with you on this call while that thread is unavailable.",
        "robotic": "Text delivered. The thread is unavailable. We can continue here.",
        "friend": "The text was delivered. That thread is unavailable right now. We can keep talking here.",
    },
    "text_handoff_question_unavailable": {
        "butler": "The text was delivered. A fresh Calendar request is needed. We can continue on this call.",
        "robotic": "Text delivered. A fresh Calendar request is needed. We can continue here.",
        "friend": "The text was delivered. We'll need a fresh Calendar request. We can keep talking here.",
    },
    "text_handoff_recipient_unavailable": {
        "butler": "The text was delivered. Please repeat the email request on this call or by text.",
        "robotic": "Text delivered. Repeat the email request here or by text.",
        "friend": "The text was delivered. Can you repeat the email request here or in the text thread?",
    },
    "text_handoff_unavailable": {
        "butler": "That text thread is unavailable at the moment. We can continue on this call.",
        "robotic": "The text thread is unavailable. We can continue here.",
        "friend": "The text thread is unavailable right now. We can keep talking here.",
    },
}

MODEL_FAILURE_EVENTS = {
    "reasoning-deadline-exceeded": "model_timeout",
    "reasoning-context-limit": "model_context_limit",
}


def render_event(event, detail="", preferences=None, channel="sms"):
    """Caller chooses the actual state; literal critical details are never rewritten."""
    if event not in _EVENTS or not isinstance(detail, str):
        raise ValueError("invalid-wording-event")
    prefix = _EVENTS[event][effective_profile(preferences or {}, channel)]
    if event == "earlier_work_in_progress":
        return prefix.format(detail=detail)
    return prefix + ((" " if detail else "") + detail if event in {"ending", "ack", "approved"} else detail)


def is_ending(text):
    """Recognize standalone closings without matching a mixed request."""
    normalized = text.strip().casefold().replace("’", "'").rstrip(".! ")
    return any(
        pattern.fullmatch(normalized) is not None for pattern in (_ENDING, _ENDING_MORE, _ENDING_QUESTION)
    )


def _pronunciation_text(text, limit):
    return (
        1 <= len(text) <= limit
        and text[0].isalpha()
        and all(unicodedata.category(char)[0] in "LM" or char in " '’-‐‑" for char in text)
    )


def _pronunciation_command(text, preferences, channel):
    result = {"kind": "preview", "preferences": preferences, "external_work_authority": False}
    usage = "Use voice pronunciation set NAME as GUIDE, preview NAME, or reset NAME."
    match = re.fullmatch(r"voice pronunciation (?:(set) (.+?) as (.+)|(preview|reset) (.+))", text, re.I)
    if match is None:
        return result | {"reply": usage}
    verb = (match[1] or match[4]).lower()
    name = unicodedata.normalize("NFC", (match[2] or match[5]).strip())
    guide = unicodedata.normalize("NFC", match[3].strip()) if match[3] is not None else None
    if verb == "set" and (
        not _pronunciation_text(name, 80) or guide is None or not _pronunciation_text(guide, 160)
    ):
        return result | {
            "reply": "Use letters, spaces, apostrophes or hyphens for the name and spoken guide."
        }
    if not name or len(name) > 80:
        return result | {"reply": usage}
    communication = validate_communication(preferences.get("communication", {}))
    saved = communication["voice"]["pronunciations"]
    key = next(
        (item for item in saved if unicodedata.normalize("NFC", item).casefold() == name.casefold()), name
    )
    if verb == "preview":
        if key not in saved:
            return result | {"reply": f"I don't have a saved pronunciation for {name}."}
        if not _pronunciation_text(key, 80) or not _pronunciation_text(saved[key], 160):
            return result | {
                "reply": "Reset this saved entry and use letters, spaces, apostrophes or hyphens."
            }
        if channel == "sms":
            return result | {
                "reply": f"The saved guide for {key} is {saved[key]}. Preview it in the local voice lab."
            }
        return result | {"reply": f"Pronunciation preview: {key}.", "pronunciation_preview": True}
    if verb == "reset":
        if key not in saved:
            return result | {"reply": f"I don't have a saved pronunciation for {name}."}
        del saved[key]
        reply = f"Reset the pronunciation for {key}."
    else:
        if key not in saved and len(saved) >= 64:
            return result | {"reply": "Reset a saved pronunciation before adding another."}
        saved[key] = guide
        reply = f"Saved the pronunciation for {key} as {guide}."
    return result | {
        "kind": "update",
        "preferences": preferences | {"communication": communication},
        "reply": reply,
    }


def parse_preference_command(text, preferences, channel="sms"):
    """Interpret only explicit presentation commands from authenticated owner input."""
    if not isinstance(text, str) or channel not in CHANNELS:
        return None
    text = _preference_text(text, channel)
    command = text.lower()
    if channel == "voice" and (speed_control := voice_speed_request(text)):
        command = speed_control
    result = validate_preferences(preferences)
    if command == "voice pronunciation" or command.startswith("voice pronunciation "):
        return _pronunciation_command(text, result, channel)
    kind = "update"
    match = _STYLE_PREVIEW.fullmatch(command)
    if match:
        return {
            "kind": "preview",
            "preferences": result,
            "reply": preview_profile(match[1]),
            "style_preview": match[1],
            "external_work_authority": False,
        }
    elif command in {"voice analysis on", "voice analysis off"}:
        enabled = command.endswith(" on")
        result = update_preferences(
            result, {"communication": {"analysis": {"enabled": enabled, "provider": "hume-expression"}}}
        )
        reply = (
            "Vocal analysis preference enabled. Audio sharing still requires consent for this session and approved provider access."
            if enabled
            else "Vocal analysis preference is off."
        )
    elif command == "style reset":
        result = reset_preferences(result)
        reply = "Wording reset to Friend. Voice settings are preserved."
    elif command.startswith(("voice locale ", "voice language ", "voice accent ")):
        current = validate_communication(result.get("communication", {}))["voice"]
        language = current["language"] if current["language_explicit"] else None
        accent = current["accent"]
        kind = "guidance"
        chunks = command.split()
        valid = True
        if chunks[:2] == ["voice", "locale"] and len(chunks) == 4:
            language = None if chunks[2] == "default" else chunks[2]
            accent = None if chunks[3] == "default" else chunks[3]
        elif chunks[:2] == ["voice", "language"] and len(chunks) == 3:
            language = None if chunks[2] == "default" else chunks[2]
        elif chunks[:2] == ["voice", "accent"] and len(chunks) == 3:
            accent = None if chunks[2] == "default" else chunks[2]
        else:
            valid = False
        # Explicit owner settings use a primary language and a matching
        # exact BCP47-style regional locale. Existing saved values remain
        # intact until an explicit valid update/reset.
        match = re.fullmatch(r"([a-z]{2,3})(?:-([a-z]{4}))?-([a-z]{2}|[0-9]{3})", accent or "", re.I)
        if language is not None:
            language_match = re.fullmatch(
                r"([a-z]{2,3})(?:-[a-z]{4})?(?:-(?:[a-z]{2}|[0-9]{3}))?", language, re.I
            )
            valid = valid and language_match is not None
            if language_match is not None:
                language = language_match[1].lower()
        if accent is not None:
            valid = valid and match is not None and (language is None or match[1].lower() == language)
        if valid:
            if match:
                accent = "-".join(
                    part
                    for part in (match[1].lower(), match[2].title() if match[2] else None, match[3].upper())
                    if part
                )
            result = update_preferences(
                result,
                {
                    "communication": {
                        "voice": {
                            "language": language,
                            "language_explicit": language is not None,
                            "accent": accent,
                        }
                    }
                },
            )
            kind = "update"
            reply = f"Speaking locale saved: {language or 'automatic language'}, {accent or 'automatic region'}. Local playback uses a matching installed voice where available."
        else:
            reply = "Choose a language such as en and a matching region such as en-GB, or default for automatic. Your saved locale is unchanged."
    elif match := re.fullmatch(r"style here (butler|robotic|friend|reset)", command):
        communication = validate_communication(result.get("communication", {}))
        if match[1] == "reset":
            communication["channel_profiles"].pop(channel, None)
            reply = "This channel will use your default wording style."
        else:
            communication["channel_profiles"][channel] = match[1]
            reply = f"I'll use the {match[1].title()} wording style here."
        result["communication"] = communication
    elif match := re.fullmatch(
        r"(?:style (butler|robotic|friend)|use (butler|robotic|friend) style)", command
    ):
        profile = match[1] or match[2]
        result = update_preferences(result, {"communication": {"wording_profile": profile}})
        # A normal switch replaces an override for this channel, if one exists.
        result["communication"]["channel_profiles"].pop(channel, None)
        reply = f"I'll use the {profile.title()} wording style."
    elif command == "voice speed adaptive":
        result = update_preferences(
            result, {"communication": {"voice": {"speed": 1.0, "speed_explicit": False}}}
        )
        reply = "Voice speed reset to normal. Opt-in analysis may suggest small temporary changes where supported."
    elif match := re.fullmatch(r"voice patience (default|[0-9]{1,6})", command):
        patience = None if match[1] == "default" else int(match[1])
        if patience is not None and not 500 <= patience <= 2500:
            kind = "guidance"
            reply = (
                "Choose a voice patience between 500 and 2500 milliseconds, or use voice patience default."
            )
        else:
            result = update_preferences(result, {"communication": {"voice": {"patience_ms": patience}}})
            reply = (
                "Restored the usual pause before a voice turn ends."
                if patience is None
                else f"I'll wait at least {patience / 1000:g} seconds of quiet before ending a voice turn."
            )
    elif command in VOICE_SPEED_CONTROLS or re.fullmatch(r"voice speed [0-9]+(?:\.[0-9]+)?", command):
        current = validate_communication(result.get("communication", {}))["voice"]["speed"]
        if command == "talk slower":
            speed = max(0.5, round(current - 0.1, 2))
        elif command == "talk faster":
            speed = min(2.0, round(current + 0.1, 2))
        elif command == "normal speaking speed":
            speed = 1.0
        else:
            speed = float(command.split()[-1])
        result = update_preferences(result, {"communication": {"voice": {"speed": speed}}})
        rate = f"{speed:g} times normal"
        if speed == 1.0:
            rate = "normal speed (1×)"
        reply = {
            "butler": f"I've saved your speaking speed at {rate}. It applies where the voice supports it.",
            "robotic": f"Speed saved: {rate}. Voice support varies.",
            "friend": f"I've set it to {rate}. It'll apply if your voice supports it.",
        }[effective_profile(result, channel)]
    else:
        return None
    return {"kind": kind, "preferences": result, "reply": reply, "external_work_authority": False}
