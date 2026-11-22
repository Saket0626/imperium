"""Owner-only Bandwidth BXML callbacks over the shared durable voice journal."""

import base64
from datetime import datetime, timezone
import hmac
import re
from xml.etree import ElementTree as ET

from .bandwidth import MAX_BYTES, _ACCOUNT, _APPLICATION, _CONTENT_TYPE, _json, _matches
from .bandwidth_media import MEDIA_PATH, _STREAM, _STREAM_NAME, BandwidthMediaOffer
from .bandwidth_speech import _NON_XML, gather_language, speak
from .contracts import Evidence, ProviderError
from .provider_time import fresh_provider_time, parse_provider_time
from .voice import VoiceTurnAdapter, _xml


_CALL = re.compile(r"c-[A-Za-z0-9-]{1,94}")
_USER = re.compile(r"[A-Za-z0-9_-]{1,63}")
_PASSWORD = re.compile(r"[A-Za-z0-9_-]{24,63}")
_KEYPAD_DIGIT = re.compile(r"[0-9*#]")
BANDWIDTH_VOICE_PREFIX = "/voice/bandwidth/"
_CALL_QUERY = r"call=(" + _CALL.pattern + ")"
_TURN_QUERY = _CALL_QUERY + r"&turn=([1-9][0-9]?)"
_SPEECH_TIMEOUT = "Speech timeout elapsed before transcription"
_MEDIA_EVENTS = {
    "mediaStreamStarted": "media-stream-started",
    "mediaStreamRejected": "media-stream-rejected",
    "mediaStreamStopped": "media-stream-stopped",
}
_MEDIA_CAUSES = {
    "media-stream-started": (),
    "media-stream-rejected": ("connection-error", "duplicate", "error", "track-limit"),
    "media-stream-stopped": ("closed", "connection-error", "error"),
}
_ROUTES = {
    "initiate": (re.compile(r""), "initiate"),
    "auth": (re.compile(_CALL_QUERY), "gather"),
    "turn": (re.compile(_TURN_QUERY + r"(?:&handoff=(1))?"), "gather"),
    "result": (re.compile(_TURN_QUERY), "redirect"),
    "disconnect": (re.compile(r""), "disconnect"),
    "media-status": (re.compile(_CALL_QUERY + r"&offer=([a-f0-9]{32})"), None),
    "keypad": (re.compile(_CALL_QUERY + r"&offer=([a-f0-9]{32})"), "dtmf"),
}


class BandwidthVoiceAdapter(VoiceTurnAdapter):
    """Basic auth for Initiate/Disconnect and separately scoped BXML links."""

    call_pattern = _CALL

    def __init__(
        self, database, *, application_id, callback_username, callback_password, speech_options, **options
    ):
        if (
            not _matches(_APPLICATION, application_id)
            or not _matches(_USER, callback_username)
            or not _matches(_PASSWORD, callback_password)
            or not callable(speech_options)
        ):
            raise ValueError("invalid-bandwidth-voice-configuration")
        self.application_id = application_id
        self._username, self._password = callback_username, callback_password
        self.speech_options = speech_options
        super().__init__(
            database, account_pattern=_ACCOUNT, route_binding=["bandwidth-voice", application_id], **options
        )

    def _credentials(self, endpoint, query):
        if not query:
            return self._username, self._password
        identity = f"bandwidth-voice:v1:{self.account_sid}:{self.application_id}:{endpoint}?{query}"
        password = hmac.digest(self._password.encode("ascii"), identity.encode("ascii"), "sha256").hex()
        return "vance-call", password[:48]

    def prepare_media(self, call_id, *, keypad_stop=False):
        """Reserve the streaming lane for an explicit host after the owner PIN."""
        return BandwidthMediaOffer(
            "wss://" + self.base_url.removeprefix("https://"),
            self.account_sid,
            call_id,
            authorized=self._reserve_media(call_id),
            stream_status=lambda offer: self._callback_attributes(
                "media-status", f"call={call_id}&offer={offer}", "streamEvent"
            ),
            keypad=(
                lambda offer: self._callback_attributes("keypad", f"call={call_id}&offer={offer}", "dtmf")
            )
            if keypad_stop
            else None,
        )

    def authenticates(self, endpoint, query, authorization):
        if type(authorization) is not str or len(authorization) > 256:
            return False
        scheme, _, value = authorization.partition(" ")
        if scheme.lower() != "basic":
            return False
        username, password = self._credentials(endpoint, query)
        expected = base64.b64encode(f"{username}:{password}".encode("ascii")).decode("ascii")
        return value.isascii() and hmac.compare_digest(value, expected)

    def _callback_attributes(self, endpoint, query, verb):
        username, password = self._credentials(endpoint, query)
        return {
            verb + "Url": f"{self.base_url}{BANDWIDTH_VOICE_PREFIX}{endpoint}?{query}",
            verb + "Method": "POST",
            "username": username,
            "password": password,
        }

    @staticmethod
    def _hangup(message=None):
        root = ET.Element("Response")
        if message:
            speak(root, message)
        ET.SubElement(root, "Hangup")
        return _xml(root)

    def _gather(self, call_id, sequence, text, *, ready_reply=False, handoff_wait=False):
        with self._db(read_only=True) as db:
            call = db.execute("SELECT * FROM voice_calls WHERE call_sid=?", (call_id,)).fetchone()
        if not call or not self._live(call) or not call["authenticated"] or call["sequence"] != sequence - 1:
            return self._hangup()
        options = self.speech_options(call_id, sequence - 1 if ready_reply else None)
        if options is None:
            return self._hangup()
        settings, pronunciation, preview = options
        root = ET.Element("Response")
        target = root
        if sequence <= 99:
            language = gather_language(settings)
            query = f"call={call_id}&turn={sequence}" + ("&handoff=1" if handoff_wait else "")
            target = ET.SubElement(
                root,
                "Gather",
                input="speech",
                language=language,
                speechModel="phone_call" if language == "en-US" else "default",
                speechTimeout="10",
                **self._callback_attributes("turn", query, "gather"),
            )
        speak(target, text, settings, pronounce=pronunciation, style_preview=preview)
        if sequence > 99:
            ET.SubElement(root, "Hangup")
        current = (
            self._reply_current(call_id, sequence - 1)
            if ready_reply
            else self._permit(call_id, "voice.reply")
        )
        if not current:
            return self._hangup()
        return _xml(root)

    def _waiting(self, call_sid, sequence, *, pause=2, poll=None, announce=False):
        root = ET.Element("Response")
        if announce:
            speak(root, "I'm still working on that.")
        ET.SubElement(root, "Pause", duration=str(pause))
        ET.SubElement(
            root,
            "Redirect",
            **self._callback_attributes("result", f"call={call_sid}&turn={sequence}", "redirect"),
        )
        return _xml(root)

    def receive(
        self,
        endpoint,
        event_type,
        match,
        event,
        *,
        note_turn,
        verify_replay,
        on_authenticated=None,
        on_keypad_stop=None,
    ):
        call_id = event.get("callId")
        created = parse_provider_time(event.get("eventTime"))
        if (
            (event_type is not None and event.get("eventType") != event_type)
            or event.get("direction") != "inbound"
            or event.get("parentCallId") is not None
            or (event.get("from"), event.get("to")) != (self.owner_number, self.service_number)
            or not _matches(_CALL, call_id)
            or (match.lastindex and match[1] != call_id)
            or not fresh_provider_time(created, self.clock())
        ):
            raise ProviderError("bandwidth-voice-invalid-event")
        if endpoint == "disconnect":
            return self._disconnect(call_id, created, event)
        if endpoint == "media-status":
            return self._media_status(call_id, match[2], created, event)
        if endpoint == "keypad":
            if not _matches(_KEYPAD_DIGIT, event.get("digit")) or on_keypad_stop is None:
                raise ProviderError("bandwidth-voice-invalid-keypad")
            if event["digit"] == "*":
                on_keypad_stop(call_id, match[2], created)
            return None
        if endpoint == "initiate":
            return self._initiate(call_id)
        if endpoint == "result":
            return self._render_result(call_id, int(match[2]), None)
        with self._db(read_only=True) as db:
            call = db.execute("SELECT * FROM voice_calls WHERE call_sid=?", (call_id,)).fetchone()
        if call is None:
            raise ProviderError("voice-unknown-call")
        if endpoint == "auth":
            digits = event.get("digits", "")
            if type(digits) is not str or len(digits) > 6 or event.get("text"):
                raise ProviderError("bandwidth-voice-invalid-gather")
            return self._authenticate_call(
                call, digits, verify_replay=verify_replay, on_authenticated=on_authenticated
            )
        speech = event.get("text", "")
        if type(speech) is not str or len(speech) > 2000 or event.get("digits") or _NON_XML.search(speech):
            raise ProviderError("bandwidth-voice-invalid-gather")
        return self._submit_turn(
            call,
            int(match[2]),
            "" if speech == _SPEECH_TIMEOUT else speech,
            note_turn=lambda sid, sequence: note_turn(sid, sequence, provider_time=created),
            handoff_wait=match[3] is not None,
        )

    def _initiate(self, call_id):
        if not self._permit(call_id, "voice.inbound"):
            return self._hangup()
        with self._db() as db:
            call = self._open_call(db, call_id, "inbound")
            if not self._live(call) or call["auth_attempted"]:
                return self._hangup()
        root = ET.Element("Response")
        gather = ET.SubElement(
            root,
            "Gather",
            input="dtmf",
            maxDigits="6",
            firstDigitTimeout="12",
            **self._callback_attributes("auth", f"call={call_id}", "gather"),
        )
        speak(gather, "I'm Vance, your AI assistant. Enter your current six digit call code.")
        return _xml(root)

    def _disconnect(self, call_id, created, event):
        with self._db() as db:
            # A terminal callback can overtake Initiate. Keep it terminal across reopen.
            db.execute(
                "INSERT OR IGNORE INTO voice_calls(call_sid,direction,state,expires) VALUES(?,'inbound','closed',?)",
                (call_id, self.clock()),
            )
            self._close_call(db, call_id)
        data = {"status": "disconnected", "conversation_verified": False}
        answered = parse_provider_time(event.get("answerTime"))
        ended = parse_provider_time(event.get("endTime"))
        if (
            answered is not None
            and ended is not None
            and 0 <= ended - answered <= 86400
            and ended <= created + 30
        ):
            data["duration_seconds"] = int(ended - answered)
        return Evidence(
            "bandwidth",
            "voice.call",
            call_id,
            datetime.fromtimestamp(created, timezone.utc).isoformat(),
            data,
        )

    def _media_status(self, call_id, offer_id, created, event):
        kind, stream = event.get("eventType"), event.get("mediaStream")
        destination = "wss://" + self.base_url.removeprefix("https://") + MEDIA_PATH + offer_id
        if (
            type(kind) is not str
            or kind not in _MEDIA_EVENTS
            or type(stream) is not dict
            or not _matches(_STREAM, stream.get("id"))
            or stream.get("destination") != destination
            or stream.get("name") != _STREAM_NAME
            or stream.get("type") != "WebSocket"
            or stream.get("tracks") != ["inbound"]
        ):
            raise ProviderError("bandwidth-voice-invalid-media-status")
        # A terminal notification can arrive after Disconnect or a process restart.
        with self._db(read_only=True) as db:
            if not db.execute("SELECT 1 FROM voice_media_offers WHERE call_sid=?", (call_id,)).fetchone():
                raise ProviderError("bandwidth-voice-unoffered-media-status")
        status = _MEDIA_EVENTS[kind]
        data = {
            "status": status,
            "call_id": call_id,
            "source": "carrier-callback",
            "conversation_verified": False,
        }
        cause = event.get("cause")
        if _MEDIA_CAUSES[status]:
            data["cause"] = cause if cause in _MEDIA_CAUSES[status] else "other"
        return Evidence(
            "bandwidth",
            "voice.media",
            stream["id"],
            datetime.fromtimestamp(created, timezone.utc).isoformat(),
            data,
        )


def dispatch_bandwidth_voice(runtimes, environ, *, on_authenticated=None, on_keypad_stop=None):
    path = environ.get("PATH_INFO", "")
    if not path.startswith(BANDWIDTH_VOICE_PREFIX) or environ.get("SCRIPT_NAME", ""):
        return "404 Not Found", None, b""
    endpoint = path.removeprefix(BANDWIDTH_VOICE_PREFIX)
    query = environ.get("QUERY_STRING", "")
    route = _ROUTES.get(endpoint)
    if route is None or type(query) is not str or (endpoint == "keypad" and on_keypad_stop is None):
        return "404 Not Found", None, b""
    match = route[0].fullmatch(query)
    if match is None:
        return "404 Not Found", None, b""
    if environ.get("REQUEST_METHOD") != "POST":
        return "405 Method Not Allowed", None, b""
    authorization = environ.get("HTTP_AUTHORIZATION")
    candidates = [
        runtime for runtime in runtimes if runtime.adapter.authenticates(endpoint, query, authorization)
    ]
    if len(candidates) != 1:
        return "403 Forbidden", None, b""
    content_type = environ.get("CONTENT_TYPE", "")
    if type(content_type) is not str or not _CONTENT_TYPE.fullmatch(content_type):
        return "415 Unsupported Media Type", None, b""
    length = environ.get("CONTENT_LENGTH", "")
    if (
        environ.get("HTTP_TRANSFER_ENCODING")
        or type(length) is not str
        or not re.fullmatch(r"[1-9][0-9]{0,7}", length)
    ):
        return "400 Bad Request", None, b""
    if int(length) > MAX_BYTES:
        return "413 Payload Too Large", None, b""
    try:
        raw = environ["wsgi.input"].read(int(length))
        if len(raw) != int(length):
            raise ValueError("truncated-callback")
        event = _json(raw)
        if type(event) is not dict:
            raise ValueError("invalid-callback")
    except (AttributeError, KeyError, OSError, RecursionError, TypeError, ValueError):
        return "400 Bad Request", None, b""
    runtime = candidates[0]
    if (event.get("accountId"), event.get("applicationId")) != (
        runtime.adapter.account_sid,
        runtime.adapter.application_id,
    ):
        return "403 Forbidden", None, b""
    try:
        result = runtime.adapter.receive(
            endpoint,
            route[1],
            match,
            event,
            note_turn=runtime.note_turn,
            verify_replay=runtime.verify_pin_replay,
            on_authenticated=on_authenticated,
            on_keypad_stop=on_keypad_stop,
        )
        if endpoint in {"disconnect", "media-status"}:
            runtime.record_status(result)
            return "204 No Content", None, b""
        if endpoint == "keypad":
            return "204 No Content", None, b""
        return "200 OK", "application/xml; charset=utf-8", result.encode("utf-8")
    except ProviderError:
        return "403 Forbidden", None, b""
    except Exception:
        return "503 Service Unavailable", None, b""
