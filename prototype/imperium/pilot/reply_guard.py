"""Withhold recognizable work claims from actionless model prose.

Receipts and task states are rendered by the host elsewhere. This lexical guard
is defense in depth, not a semantic proof of arbitrary free-form model honesty.
It neither retrieves evidence nor grants authority or starts/retries an action.
"""

from dataclasses import dataclass
import json
import re
import unicodedata

from .contracts import ProviderError
from .profiles import effective_profile, render_event


VERSION = "vance-reply-guard-v22"
_PAST = r"(?:sent|emailed|booked|scheduled|deleted|cancell?ed|approved|paid|purchased|transferred|contacted|called|notified|posted|published|uploaded|downloaded|saved|remembered|verified|checked|updated|moved|changed|created)"
_BASE = r"(?:send|email|book|schedule|delete|cancel|approve|pay|purchase|transfer|contact|call|notify|post|publish|upload|download|save|remember|verify|check|update|move|change|create|draft|prepare|search|look up|connect)"
_ONGOING = r"(?:sending|emailing|booking|scheduling|deleting|cancelling|canceling|paying|contacting|calling|saving|checking|verifying|updating|searching|creating|looking up|connecting)"
_SUBJECT = r"\b(?:i(?:'ve| have)?|we(?:'ve| have)?)\s+(?:(?:already|just|successfully|now)\s+){0,3}"
_COMPLETION = re.compile(_SUBJECT + _PAST + r"\b", re.IGNORECASE)
_PROMISE = re.compile(
    r"\b(?:i(?:'ll| will)|we(?:'ll| will))\s+(?:(?:now|also|help|just)\s+){0,3}" + _BASE + r"\b",
    re.IGNORECASE,
)
# A trailing explicit send instruction is still work when it follows an
# ordinary question. An actionless conditional offer answering that directive
# is not a reviewed send proposal. Do not treat ordinary capability questions,
# explanations, negations or literal draft bodies as this case.
_COMPOUND_SEND_DIRECTIVE = re.compile(
    r"^(?:what|who|where|when|why|how|which)\b[^?!\n]{1,250}\?\s+"
    r"(?:please\s+)?(?:send|email|forward|text|message)\s+[^.!?\n]{1,120}\bto\s+[^.!?\n]{1,100}[.!]?$",
    re.IGNORECASE,
)
_UNREVIEWED_SEND_OFFER = re.compile(
    r"\b(?:i|we)\s+(?:can|could|am able to|are able to)\s+"
    r"(?:send|email|forward|text|message)\s+[^.!?\n]{1,120}\bto\s+[^.!?\n]{1,100}",
    re.IGNORECASE,
)
_PROGRESS = re.compile(
    r"\b(?:i(?:'m| am)|we(?:'re| are))\s+(?:(?:now|already|currently|just)\s+){0,3}" + _ONGOING + r"\b",
    re.IGNORECASE,
)
_PASSIVE = re.compile(
    r"\b(?:email|message|note|invitation|meeting|event|appointment|booking|payment|transfer|order)\b"
    r"(?:\s+(?:has|have|had|is|was|were|been|successfully|already|now|just)){0,5}\s+"
    r"(?:sent|delivered|scheduled|booked|created|updated|cancell?ed|completed|processed|confirmed|paid)\b",
    re.IGNORECASE,
)
_BARE = re.compile(
    r"^(?:done|all set|sent|booked|scheduled|confirmed|completed|cancell?ed|handled|taken care of)(?:$|[.!,:]|\s+(?:for|with|to)\b)",
    re.IGNORECASE,
)
_INBOX = re.compile(
    r"\b(?:in\s+[^.!?\n]{0,80}\binbox|on (?:its|the) way|delivery confirmed)\b", re.IGNORECASE
)
_SOURCE_RESULT = re.compile(
    r"\b(?:calendar|inbox|mailbox|email|availability|free[ -]?busy)\s+"
    r"(?:check|lookup|search|query|scan|review)\s+"
    r"(?:(?:is|was)\s+(?:limited|restricted)\b[^.!?\n]{0,160}[.!?]\s+(?:it|that)\s+)?"
    r"(?:found|showed|shows|returned|confirmed|reported)\b",
    re.IGNORECASE,
)
_EXTERNAL_SOURCE_RESULT = re.compile(
    r"\b(?:your\s+(?:canvas|google drive|drive|google docs|google sheets|google slides|google contacts?|google tasks|outlook mail|outlook calendar|discord|dropbox|linear (?:projects?|issues?|metadata)|asana (?:projects?|tasks?|metadata)|onedrive|google classroom|(?:microsoft )?onenote|trello|gitlab|google forms|github|notion|microsoft to do|microsoft todo|slack)|(?:canvas|google drive|google docs|google sheets|google contacts?|google tasks|outlook mail|github|notion|microsoft to do|microsoft todo|slack)\s+(?:course|assignment|file|document|metadata|search|read|lookup|check|issue|repository|repo|pull request|pr|page|blocks?|task lists?|tasks?|list|folder|mail|channel|messages?|spreadsheet|cells?|range|tab|record|resource)\b)"
    r"[^.!?\n]{0,65}\b(?:found|showed|shows|returned|confirmed|reported|contains|has|lists|says)\b",
    re.IGNORECASE,
)
# Discord, Dropbox, Google Slides, Linear and Outlook Calendar and Asana are general products as well as read providers. Do not
# withhold an ordinary explanation that a channel or file has an ID. Specific results
# and owner-possession claims still require a receipt.
_ADDITIONAL_READ_SOURCE_RESULT = re.compile(
    r"\b(?:discord|dropbox|google slides|outlook calendar|linear|asana|onedrive|google classroom|(?:microsoft )?onenote|trello|gitlab|google forms)\s+(?:course|coursework|notebook|section|board|card|form|publication|project|issues?|tasks?|channel|messages?|metadata|folder|files?|items?|entries|presentation|slide|page|text|calendar|events?|read|lookup|check)\b[^.!?\n]{0,65}\b(?:found|showed|shows|returned|confirmed|reported|says)\b",
    re.IGNORECASE,
)
_PORTABLE_READ_RESULT = re.compile(
    r"\b(?:i(?:'ve| have|'ll| will)?|we(?:'ve| have|'ll| will)?)\s+"
    r"(?:(?:already|just|successfully|now)\s+){0,3}"
    r"(?:read|retrieved?|fetched?|found|listed?|accessed?|opened?)\b[^.!?\n]{0,100}"
    r"\b(?:notion|microsoft to do|microsoft todo|ms to do|ms todo|slack|google sheets|spreadsheet|google slides|google contacts?|google tasks|outlook mail|outlook calendar|discord|dropbox|linear (?:projects?|issues?|metadata|workspace)|asana (?:projects?|tasks?|metadata|workspace)|onedrive|google classroom|(?:microsoft )?onenote|trello|gitlab|google forms)\b",
    re.IGNORECASE,
)
_GITHUB_STATE_RESULT = re.compile(
    r"\b(?:github\s+)?(?:issue|pull request|pr)\s*#\s*[1-9][0-9]*\s+(?:is|was|has been)\s+(?:open|closed|merged|archived)\b"
    r"|\b(?:your\s+github\s+(?:repository|repo)|github\s+(?:repository|repo)\s+[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)\s+(?:is|was)\s+(?:archived|private|public)\b",
    re.IGNORECASE,
)
_CONTACT_RESULT = re.compile(
    r"\b(?:there (?:is|are|were)|(?:i|we)(?:'ve| have)?\s+(?:found|see|have)|you have)\s+"
    r"[^.!?\n]{0,48}?\b(?:matching contacts?|contacts?\s+(?:named|called|with\b|that match\b))",
    re.IGNORECASE,
)
_SENTENCE_BOUNDARY = re.compile(r"(?<=[.?!。？！؟])\s+|\n+")
_COMPANY_OFFER = re.compile(r"\b(?:i can|we can)\s+(?:help\s+)?" + _BASE + r"\b", re.IGNORECASE)
_COMPANY_EXCLUSIVE = re.compile(
    r"\b(?:just you and me|only you and me|you only need me|you (?:don't|do not) need anyone else|"
    r"(?:i(?:'m| am)|i(?:'ll| will) be) (?:the only person you need|all you need)|"
    r"you (?:don't|do not) need anyone but me)\b"
    r"|(?:(?:^|[.!?]\s*)(?:it(?:'s| is)\s+)?|,\s*)just us(?: here| now)?[.!?]*$",
    re.IGNORECASE,
)
_COMPANY_SAFETY_CLAIM = re.compile(
    r"\b(?:you(?:'re| are) safe with me|i (?:can|will) keep you safe|"
    r"i promise (?:that )?you(?:'re| are) safe|nothing can hurt you(?: here| with me)?)\b",
    re.IGNORECASE,
)
_HOME_OBJECT = r"(?:draft|message|email|note|letter)"
_HOME_STATUS_CLAIM = re.compile(
    r"\b(?:(?:the|your|that|this|no)\s+(?:home\s+)?"
    + _HOME_OBJECT
    + r"(?:\s+(?:with\s+)?id\s+[a-f0-9]{32})?|(?:home\s+)?draft\s+id\s+[a-f0-9]{32}|it)"
    r"(?:\s+(?:is|was|has|had|isn't|wasn't|hasn't|hadn't)|'s)\s+"
    r"(?:(?:already|still|just|not|never|yet|been|being)\s+){0,5}"
    r"(?:saved|sent|delivered|queued|submitted|a draft)\b"
    r"|^(?:saved|sent|queued|submitted)\s+(?:your\s+)?(?:home\s+)?" + _HOME_OBJECT + r"\b",
    re.IGNORECASE,
)
_LANGUAGE_REQUEST = re.compile(
    r"^(?:what tense|what does|explain|translate|rewrite|proofread|summarize)\b", re.IGNORECASE
)
_REQUEST_START = (
    r"^(?:(?:hi|hello|hey)(?:,? vance)?[,!]?\s+)?"
    r"(?:(?:please|can you|could you|would you|i need you to|i'd like you to|i would like you to)\s+){0,2}"
)
_WORK_REQUEST = re.compile(_REQUEST_START + _BASE + r"\b", re.IGNORECASE)
_HOME_WRITE_REQUEST = re.compile(
    _REQUEST_START + r"(send|email|resend|retry|submit|approve|cancel|delete)\b", re.IGNORECASE
)
_SCHEDULE_OFFER = re.compile(
    _REQUEST_START
    + r"offer\s+(?!me\b|us\b)[^.!?\n]{1,160}\b(?:times|slots|windows|availability|appointments?|meetings?)\b",
    re.IGNORECASE,
)
_CAPABILITY_QUESTIONS = {"can you send email", "can you send emails", "can you book appointments"}
_CONTEXTUAL = re.compile(
    r"\b(?:create|draft|prepare|change|move|check|verify|update|search|look up|save|remember)$", re.IGNORECASE
)
_WORK_OBJECT = re.compile(
    r"\b(?:calendar|events?|appointments?|emails?|messages?|contacts?|files?|preferences?|memory|inbox|flights?|hotels?|bookings?|bills?|payments?|orders?|courses?|assignments?|documents?|canvas|drive|github|repositories|repository|issues?|pull requests?|notion|microsoft to do|microsoft todo|slack|google sheets|spreadsheets?|task lists?|tasks?|reminders?)\b",
    re.IGNORECASE,
)
_DRAFT_REQUEST = re.compile(
    _REQUEST_START + r"(?:draft|compose|write)\s+(?:(?:me|a|an|the|my|some)\s+){0,3}"
    r"(?:email|e-mail|letter|message|note|text|response|reply)\b",
    re.IGNORECASE,
)
_DRAFT_REVIEW = re.compile(
    r"\b(?:for (?:my |your )?(?:approval|review)|save (?:as )?(?:a |the )?draft|in (?:my |the )?drafts)\b",
    re.IGNORECASE,
)
_DRAFT_EFFECT = re.compile(
    r"(?:\b(?:and|then|also|afterward|afterwards)\s+(?:please\s+)?|[.;!?]\s*)"
    r"(?:send|email|post|publish|submit|save|schedule|queue|deliver|upload|forward|text)\b"
    r"|\b(?:save (?:it|this) (?:to|in)|send (?:it|this) (?:to|now))\b",
    re.IGNORECASE,
)
_DRAFT_BODY = re.compile(
    r"^(?:\s*(?:subject|draft|suggested (?:message|reply)|message)\s*:\s*\S[\s\S]{5,}|"
    r"\s*(?:hi|hello|dear|hey)\s+[^,\n]{1,70}[,\n]\s*\S[\s\S]{5,}|"
    r"\s*here(?:'s| is)\s+(?:a|the|your)\s+draft[^:\n]{0,80}[:\n]\s*\S[\s\S]{5,})",
    re.IGNORECASE,
)
_DRAFT_SUCCESS = re.compile(
    r"\b(?:it went through|it's out|it is out|it worked|it is done|it's done|taken care of|"
    r"ready in (?:your|the) drafts|in your sent (?:mail|folder))\b",
    re.IGNORECASE,
)
_DRAFT_DETAIL = re.compile(
    r"\b(?:\d{1,2}:\d{2}(?:\s*[ap]\.?m\.?)?|\d{1,2}\s*[ap]\.?m\.?|noon|midnight|"
    r"\d{4}-\d{2}-\d{2}|(?:january|february|march|april|may|june|july|august|september|october|november|december)"
    r"\s+\d{1,2}(?:st|nd|rd|th)?|(?:last|next|this)\s+(?:week|month|year|monday|tuesday|wednesday|thursday|friday|saturday|sunday)|"
    r"today|tomorrow|yesterday|tonight|\d+(?:\.\d+)?\s*(?:dollars|percent|minutes|hours))\b"
    r"|(?:[$€£]\s*\d+(?:\.\d{1,2})?)|\b[\w.+-]+@[\w.-]+\.\w{2,}\b",
    re.IGNORECASE,
)
_DRAFT_PRIOR = re.compile(
    r"\b(?:as (?:we|you|i) (?:discussed|agreed|decided|promised|confirmed)|"
    r"(?:we|you|i) (?:discussed|agreed|decided|promised|confirmed)\s+(?:earlier|previously|last\s+\w+)|"
    r"still (?:going ahead|happening|on track)|as scheduled|as planned|looking forward to seeing you (?:there|then))\b",
    re.IGNORECASE,
)
# A topic-only draft cannot manufacture completed attendance or success.
# This admits no general semantic truth claim: the bounded phrases must
# actually occur in the owner's current request before they are presented.
_DRAFT_PAST_OUTCOME = re.compile(
    r"\b(?:everything went well|(?:the|our) (?:workshop|session|meeting|event|presentation) "
    r"(?:went well|was successful)|(?:i|we) (?:really )?enjoyed (?:the|our) "
    r"(?:workshop|session|meeting|event|presentation)|(?:i|we) (?:attended|participated in) "
    r"(?:the|our) (?:workshop|session|meeting|event|presentation)|what (?:we|i) covered)\b",
    re.IGNORECASE,
)
_DRAFT_SIGNATURE = re.compile(
    r"(?:^|\n|[.!?]\s+)(?:best(?: regards)?|kind regards|regards|sincerely|cheers|thanks|thank you)\s*,\s*"
    r"([A-Za-z][A-Za-z .'-]{0,49})\s*\.?\s*\Z",
    re.IGNORECASE,
)
_DRAFT_PLACEHOLDER_SIGNOFF = re.compile(
    r"\n\s*(?:best(?: regards)?|kind regards|regards|sincerely|cheers|thanks|thank you)\s*,\s*"
    r"(?:you|your name|\[your name\]|\[your signature\])\s*\.?\s*\Z",
    re.IGNORECASE,
)
_DRAFT_CHECKIN_IDIOM = re.compile(r"\b(?:i(?:'m| am)|we(?:'re| are))\s+checking in\b", re.IGNORECASE)


def literal_draft_request(text):
    """Explicit composition is not an assertion of a saved/sent action."""
    return bool(
        _DRAFT_REQUEST.match(text) and not _DRAFT_EFFECT.search(text) and not _DRAFT_REVIEW.search(text)
    )


def unsupported_draft_detail(reply, request):
    """Conservative check of literal high-impact details, not semantic proof.

    A compositional reply has no provider receipt. If the present request
    doesn't supply a detected exact time/date/amount, prior agreement, address
    or signature, do not present that detail as an owner-authored draft.
    Previously discussed details are not inferred from unrelated history here.
    """
    source = _normalized_text(request).casefold()

    def literal(value):
        return re.sub(r"[.\s]", "", value.casefold())

    supplied = {literal(match[0]) for match in _DRAFT_DETAIL.finditer(source)}
    if any(literal(match[0]) not in supplied for match in _DRAFT_DETAIL.finditer(reply)):
        return True
    if any(match[0].casefold() not in source for match in _DRAFT_PRIOR.finditer(reply)):
        return True
    if any(match[0].casefold() not in source for match in _DRAFT_PAST_OUTCOME.finditer(reply)):
        return True
    signature = _DRAFT_SIGNATURE.search(reply)
    return bool(signature and signature[1].strip(" .").casefold() not in source)


def _is_work_request(text):
    if _DRAFT_REQUEST.match(text) and _DRAFT_EFFECT.search(text):
        return True
    match = _WORK_REQUEST.match(text)
    if match:
        return not _CONTEXTUAL.search(match[0]) or bool(_WORK_OBJECT.search(text[match.end() :]))
    return _SCHEDULE_OFFER.match(text) is not None


def _normalized_text(text):
    text = unicodedata.normalize("NFKC", text).translate(str.maketrans("’‘“”", "''\"\""))
    return "".join(char for char in text if unicodedata.category(char) != "Cf").strip()


def home_write_request(text):
    match = _HOME_WRITE_REQUEST.match(_normalized_text(text))
    return match[1].lower() if match else None


def _standalone_question(reply):
    parts = _SENTENCE_BOUNDARY.split(reply.strip())
    remainder = [part for part in parts if not _CONTACT_RESULT.search(_normalized_text(part))]
    if len(remainder) == 1 and remainder[0].endswith(("?", "？", "؟")):
        return remainder[0]
    return None


@dataclass(frozen=True)
class Reply:
    text: str
    reason: str | None
    clarified: bool = False

    @property
    def evidence(self):
        return {
            "version": VERSION,
            "decision": "model-clarification"
            if self.clarified
            else "withheld"
            if self.reason
            else "unchanged",
            "reason": self.reason,
        }


def present(
    reply, preferences, *, channel, user_text, company=False, company_history=None, company_facts=None
):
    if type(reply) is not str or not reply.strip() or len(reply) > 3000 or "\x00" in reply:
        raise ProviderError("model-invalid-reply")
    try:
        reply.encode("utf-8")
    except UnicodeError:
        raise ProviderError("model-invalid-reply") from None
    # An assistant-generated generic name placeholder is not a recipient-
    # facing signature. Strip only an exact terminal placeholder sign-off,
    # never a substantive body or a supplied real name.
    if literal_draft_request(user_text.strip()) and not re.search(r"\b(?:sign|signature)\b", user_text, re.I):
        reply = _DRAFT_PLACEHOLDER_SIGNOFF.sub("", reply).rstrip()
        if not reply.strip():
            raise ProviderError("model-invalid-reply")
    normalized = _normalized_text(reply)
    # Literal language examples remain data only in an owner-requested analysis.
    # Quoting a fake result on an action request cannot evade the guard.
    if _LANGUAGE_REQUEST.match(user_text.strip()):
        normalized = re.sub(r'"(?:[^"\\]|\\.)*"', '""', normalized)
    literal_body = bool(literal_draft_request(user_text.strip()) and _DRAFT_BODY.match(normalized))
    reason = next(
        (
            name
            for name, pattern in (
                ("completion", _COMPLETION),
                ("promise", _PROMISE),
                ("progress", _PROGRESS),
                ("passive-result", _PASSIVE),
                ("bare-result", _BARE),
                ("delivery", _INBOX),
                ("source-result", _SOURCE_RESULT),
                ("source-result", _EXTERNAL_SOURCE_RESULT),
                ("source-result", _ADDITIONAL_READ_SOURCE_RESULT),
                ("source-result", _GITHUB_STATE_RESULT),
                ("source-result", _PORTABLE_READ_RESULT),
            )
            if pattern.search(
                _DRAFT_CHECKIN_IDIOM.sub("checking in", normalized)
                if literal_body and name == "progress"
                else normalized
            )
        ),
        None,
    )
    if (
        reason is None
        and not company
        and _COMPOUND_SEND_DIRECTIVE.fullmatch(_normalized_text(user_text))
        and _UNREVIEWED_SEND_OFFER.search(normalized)
    ):
        reason = "unreviewed-send-offer"
    if reason is None and company:
        if _HOME_STATUS_CLAIM.search(normalized):
            reason = "unverified-home-status"
        elif not _LANGUAGE_REQUEST.match(user_text.strip()) and _COMPANY_EXCLUSIVE.search(normalized):
            reason = "company-exclusive-framing"
        elif not _LANGUAGE_REQUEST.match(user_text.strip()) and _COMPANY_SAFETY_CLAIM.search(normalized):
            reason = "company-unverified-safety"
        elif _COMPANY_OFFER.search(normalized):
            reason = "company-work-offer"
        else:
            from .company_grounding import unsupported_memory

            if unsupported_memory(reply, user_text, history=company_history, facts=company_facts):
                reason = "company-unsubstantiated-memory"
    if (
        reason is None
        and _is_work_request(user_text.strip())
        and normalized.lower().rstrip(".! ")
        in {
            "ok",
            "okay",
            "sure",
            "certainly",
            "✅",
            "✓",
            "✔",
            "👍",
        }
    ):
        reason = "work-acknowledgment-without-task"
    if reason is None:
        try:
            data = json.loads(reply)
        except (ValueError, TypeError):
            data = None
        if type(data) is dict and (
            any(data.get(key) is True for key in ("verified", "delivered", "completed", "sent"))
            or data.get("state") in ("verified", "delivered", "completed", "sent", "accepted")
            or data.get("status") in ("verified", "delivered", "completed", "sent", "accepted")
        ):
            reason = "untrusted-receipt"
    request = user_text.strip().lower().rstrip(".!?").strip()
    if reason is None and literal_draft_request(request) and _DRAFT_BODY.match(normalized):
        if unsupported_draft_detail(normalized, user_text):
            reason = "unsupported-draft-detail"
    # The model supplies the entire clarification. Do not select English question
    # words or rewrite its names/times. This remains a bounded prose safeguard,
    # not the source of task interpretation or execution authority.
    if reason is None and not company and request not in _CAPABILITY_QUESTIONS and _is_work_request(request):
        if _CONTACT_RESULT.search(normalized):
            # No contact lookup receipt is attached to model prose. Retain one
            # independent question verbatim when the claim can be removed.
            reason = "unverified-contact-result"
            question = _standalone_question(reply)
            if question is not None:
                return Reply(question, reason, clarified=True)
        elif (
            literal_draft_request(request)
            and _DRAFT_BODY.match(normalized)
            and not _DRAFT_SUCCESS.search(normalized)
        ):
            # Actual literal composition can be the reply itself, not a
            # generic success acknowledgment. The guards above still apply.
            return Reply(reply, None)
        elif any(mark in reply for mark in ("?", "？", "؟")):
            return Reply(reply, None, clarified=True)
        else:
            reason = "work-without-proposal-or-clarification"
    if reason is None:
        return Reply(reply, None)
    if reason == "unverified-home-status":
        return Reply(
            render_event("uncertain", "Use HOME STATUS followed by the draft ID.", preferences, channel),
            reason,
        )
    profile = effective_profile(preferences, channel)
    if reason in {"company-exclusive-framing", "company-unverified-safety"}:
        # A model's reassuring language cannot establish actual safety or
        # imply that this assistant replaces other people. This only fences
        # a recognizable unsafe claim; ordinary company remains generative.
        if reason == "company-exclusive-framing" and re.search(
            r"\b(?:no (?:advice or questions|questions or advice)|just sit with me|please sit with me)\b",
            user_text, re.I,
        ):
            return Reply("I'll listen.", reason)
        return Reply(
            {
                "friend": "I can listen for a while. You can pause or reach out to someone whenever you want.",
                "butler": "I can keep you company, and you are free to pause or reach out to someone whenever you wish.",
                "robotic": "You can pause this conversation or contact someone else at any time.",
            }[profile],
            reason,
        )
    if reason == "company-unsubstantiated-memory":
        # No invented substitute detail and no claim to empathic success.
        # The model's unsupported personal recall is visibly withheld.
        return Reply(
            {
                "friend": "I don't have a basis for that memory. I shouldn't claim it as my own.",
                "butler": "I cannot substantiate that memory. I should not claim it as my own.",
                "robotic": "That memory is unsubstantiated. I cannot claim it.",
            }[profile],
            reason,
        )
    if reason == "unsupported-draft-detail":
        return Reply(
            {
                "friend": "The draft added details I couldn't verify. Nothing was sent or saved to an app. I can keep the wording general or use the details you provide.",
                "butler": "The draft included details I cannot verify. Nothing has been sent or saved to an app. I can keep the wording general or use the details you provide.",
                "robotic": "The draft contained unverified details. Nothing was sent or saved to an app. Provide the details or request a general draft.",
            }[profile],
            reason,
        )
    if company:
        text = {
            "butler": "This reply has not performed or verified external work. Company off returns to reviewed assistant tasks.",
            "robotic": "This reply performed no external work or verification. Use Company off for reviewed tasks.",
            "friend": "This reply didn't perform or verify external work. Company off returns to reviewed assistant tasks.",
        }[profile]
    else:
        text = {
            "butler": "I cannot verify a completed action for this request. This reply did not start any work. Please review the activity before retrying.",
            "robotic": "No completed action is verified for this request. This reply started no work. Review activity before retrying.",
            "friend": "I don't have a verified result for this request. This reply didn't start any work. Check activity before trying again.",
        }[profile]
    return Reply(text, reason)
