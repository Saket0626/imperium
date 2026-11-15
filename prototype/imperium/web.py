"""Local browser shell for the synthetic broker.

The session header, Host, Origin, and Sec-Fetch-Site checks are browser-UI
policy for this page. They do not authenticate hostile same-user code. Anyone
who can request the bootstrap HTML can read the per-launch token. This shell
does not grant a private capability.
"""

from __future__ import annotations

import argparse
import base64
import json
import hashlib
import hmac
import os
import re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import secrets
import sqlite3
import socket
import threading
import time

from .planning_preferences import PlanningPreferences
from .canvas_connection_setup import connection_options
from .broker import Broker, Busy, Rejected, SourceSnapshot
from .checker import check_scalar
from .cli import FIXTURE, DAY_FIXTURE, demo
from .source_day import SourceDayPlanner, DaySourceFault
from .runtime import LocalRuntime, RuntimeFault
from .companion import Companion
from .conversation_export import (
    ConversationRetentionError, ExportFormatError, MAX_EXPORT_BYTES, RetainedConversations,
    historical_preference_candidate, parse_conversation_export,
)
from .agent_session import AgentSession
from .browser_navigation import BrowserNavigation
from .extension_navigation import ExtensionNavigation
from .selected_uploads import UploadSession
from .simulated_email import EmailSend, GmailProvider, SimulatedEmailSend, SimulatedMailProvider
from .selected_calendar import SelectedCalendarFault
from .review_conversation import ReviewConversation
from .browser_selection import BrowserSelectionFault
from .browser_selection_inbox import BrowserSelectionInbox
from .browser_selection import BrowserSelectionStore
from .browser_read_consent import BrowserReadConsentFault
from .scoped_browser_selection import ScopedBrowserSelection
from .selected_text import SelectedTextFault
from .source_answers import SourceAnswers
from .source_obligations import SourceObligations
from .personal_context import PersonalContext
from .profile_answers import ProfileAnswers
from .local_user_memory import LocalUserMemory
from .speech_session import SpeechSession, SpeechSessionFault
from .asr_session import ASRSession, ASRSessionFault
from .file_asr import ASRError, WAV_CAP
from .speech_output import SpeechError, OUTPUT_CAP
from .reviewed_obligations import ReviewedObligations
from .reviewed_inputs import ReviewInputFault
from .planning_time import TimeFault
from .day_plan import DayPlanError

UI_DIR = Path(__file__).resolve().parent.parent / "ui"
BODY_CAP = 8192
UPLOAD_BODY_CAP = 131072
STRING_CAP = 1024
INT_DIGITS = 16
MAX_JSON_DEPTH = 8
# serve_forever ignores BaseServer.timeout. This bounds each accepted-socket
# read. The worker cap only schedules local handlers; it is not a flood control.
READ_TIMEOUT_SECONDS = 1
MAX_REQUEST_THREADS = 4
CAPABILITIES = {"booking-fixture", "memory-fixture", "source-fixture"}
PLACEHOLDER = "__IMPERIUM_SESSION__"
CSP = (
    "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; "
    "media-src blob:; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"
)
ASSETS = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/index.html": ("index.html", "text/html; charset=utf-8"),
    "/style.css": ("style.css", "text/css; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/microphone.js": ("microphone.js", "text/javascript; charset=utf-8"),
    "/capture-worklet.js": ("capture-worklet.js", "text/javascript; charset=utf-8"),
    "/pcm-capture.js": ("pcm-capture.js", "text/javascript; charset=utf-8"),
    "/reviewed.js": ("reviewed.js", "text/javascript; charset=utf-8"),
    "/selected-text.js": ("selected-text.js", "text/javascript; charset=utf-8"),
}
# Exact keys besides cmd. Values are str, int, or the capability enum.
COMMANDS = {
    "tracked-goals-list": {},
    "tracked-goal-create": {"title": "str"},
    "tracked-goal-criteria": {"id": "str", "epoch": "str", "revision": "int", "criteria": "str"},
    "tracked-goal-details": {"id": "str", "epoch": "str", "revision": "int", "criteria": "str", "target_date": "str"},
    "tracked-goal-milestone-add": {"id": "str", "epoch": "str", "revision": "int", "milestone_title": "str"},
    "tracked-goal-milestone-check": {"id": "str", "epoch": "str", "revision": "int", "milestone_id": "str", "done": "bool"},
    "tracked-goal-milestone-rename": {"id": "str", "epoch": "str", "revision": "int", "milestone_id": "str", "milestone_title": "str"},
    "tracked-goal-milestone-remove": {"id": "str", "epoch": "str", "revision": "int", "milestone_id": "str"},
    "tracked-goal-dependency": {"id": "str", "epoch": "str", "revision": "int", "dependency_id": "str", "linked": "bool"},
    "tracked-goal-transition": {"id": "str", "epoch": "str", "revision": "int", "state": "str"},
    "chat-appearance-set": {"theme": "str"},
    "review-admit": {"review_id":"str", "citation":"object", "quote":"str", "human":"object"},
    "review-inspect": {"limit":"int"},
    "review-read": {"ids":"ids"},
    "review-forget": {"id":"str"},
    "review-response-resolve": {"id":"str","source_sha256":"str","generation":"int","store_epoch":"str","human_confirmed":"bool"},
    "review-followup-set": {"id":"str","source_sha256":"str","generation":"int","store_epoch":"str","day":"str","zone":"str","human_confirmed":"bool"},
    "review-followup-remove": {"id":"str","source_sha256":"str","generation":"int","store_epoch":"str","human_confirmed":"bool"},
    "review-decision-prepare": {"id":"str","source_sha256":"str","generation":"int"},
    "review-decision-save": {"id":"str","source_sha256":"str","generation":"int","store_epoch":"str","decision":"object","human_confirmed":"bool"},
    "review-decision-revise": {"id":"str","source_sha256":"str","generation":"int","store_epoch":"str","decision":"object","supersedes":"str","human_confirmed":"bool"},
    "review-decision-candidates": {"id":"str","source_sha256":"str","generation":"int","store_epoch":"str"},
    "review-decision-list": {},
    "review-decision-forget": {"id":"str","store_epoch":"str","human_confirmed":"bool"},
    "review-propose": {"ids":"ids", "now":"str", "until":"str"},
    "asr-prepare": {},
    "asr-cancel": {},
    "asr-status": {},
    "speech-generate": {"text": "str"},
    "speech-cancel": {},
    "speech-status": {},
    "local-memory-save": {"kind": "str", "text": "str"},
    "local-memory-list": {},
    "local-memory-preference-history": {"id": "str", "store_epoch": "str", "kind": "str", "text": "str",
                                        "selection_proof": "str"},
    "professor-email-signoff": {},
    "professor-email-signoff-preferences": {},
    "professor-email-signoff-correct": {"id":"str", "store_epoch":"str", "text":"str", "new_text":"str"},
    "planning-preference-list": {},
    "planning-preference-save": {"note_id":"str","store_epoch":"str","kind":"str","text":"str","start":"str","end":"str", "selection_proof": "str"},
    "planning-preference-revoke": {"id":"str","note_id":"str","store_epoch":"str","kind":"str","text":"str","start":"str","end":"str", "selection_proof": "str"},
    "planning-preference-plan": {"id":"str","note_id":"str","store_epoch":"str","kind":"str","text":"str","start":"str","end":"str", "selection_proof": "str"},
    "canvas-work-window-review": {"id":"str","note_id":"str","store_epoch":"str","kind":"str","text":"str","start":"str","end":"str","selection_proof":"str"},
    "local-memory-plan": {"id": "str", "store_epoch": "str", "kind": "str", "text": "str", "selection_proof": "str"},
    "local-memory-plan-on-date": {"id": "str", "store_epoch": "str", "kind": "str", "text": "str",
                                  "selection_proof": "str", "day": "str", "zone": "str"},
    "local-memory-window-plan": {"id": "str", "store_epoch": "str", "kind": "str", "text": "str", "start": "str", "end": "str", "selection_proof": "str"},
    "local-memory-replace": {"id": "str", "store_epoch": "str", "kind": "str", "text": "str", "new_text": "str", "selection_proof": "str"},
    "local-memory-forget": {"id": "str", "store_epoch": "str", "kind": "str", "text": "str", "selection_proof": "str"},
    "conversation-history-list": {},
    "conversation-history-search": {"query":"str"},
    "conversation-history-transcript": {"source_id":"str","digest":"str","epoch":"str",
                                        "selection_proof":"str"},
    "conversation-history-review": {"source_id":"str","digest":"str","epoch":"str",
                                    "selection_proof":"str","index":"int"},
    "conversation-history-answer": {"source_id":"str","digest":"str","epoch":"str",
                                    "selection_proof":"str","index":"int","message_proof":"str",
                                    "question":"str","human_confirmed":"bool"},
    "conversation-history-reaffirm-preference": {"source_id":"str","digest":"str","epoch":"str",
                                    "selection_proof":"str","index":"int","message_proof":"str",
                                    "human_confirmed":"bool"},
    "conversation-history-exclude": {"source_id":"str","digest":"str","epoch":"str",
                                     "selection_proof":"str","human_confirmed":"bool"},
    "profile-open": {},
    "profile-list": {"as_of": "str"},
    "profile-author": {"kind": "str", "subject": "str", "text": "str", "valid_from": "str", "valid_until": "str", "supersedes": "str"},
    "profile-forget": {"id": "str"},
    "profile-find": {"as_of": "str", "question": "str"},
    "model-status": {},
    "model-start": {},
    "model-stop": {},
    "chat": {"text": "str"},
    "agent-chat": {"text": "str"},
    "agent-chat-save-preview": {"token": "str"},
    "agent-chat-save": {"token": "str", "human_confirmed": "bool"},
    "browser-prepare": {"text": "str"},
    "browser-launch": {"id": "str"},
    "browser-operation": {"id": "str"},
    "browser-cancel": {"id": "str"},
    "attachment-prepare": {"basename":"str"},
    "attachment-list": {},
    "calendar-prepare": {"basename":"str"},
    "calendar-list": {},
    "calendar-forget": {"id":"str"},
    "calendar-candidates": {"id":"str"},
    "canvas-connection-options": {},
    "canvas-prepare": {"basename":"str"},
    "canvas-list": {},
    "canvas-courses-prepare": {"basename":"str"},
    "canvas-courses-list": {},
    "canvas-courses-forget": {"id":"str"},
    "canvas-courses-preview": {"id":"str"},
    "canvas-course-choose": {"id":"str","review_id":"str","index":"int","human_selected":"bool"},
    "canvas-roster-prepare": {"basename":"str"},
    "canvas-roster-list": {},
    "canvas-roster-forget": {"id":"str"},
    "canvas-instructors-preview": {"id":"str","choice_id":"str"},
    "canvas-forget": {"id":"str"},
    "canvas-preview": {"id":"str"},
    "message-prepare": {"basename":"str"},
    "message-list": {},
    "message-forget": {"id":"str"},
    "message-preview": {"id":"str"},
    "message-candidates": {"id":"str"},
    "calendar-project": {"id":"str","start":"str","end":"str"},
    "attachment-forget": {"id":"str"},
    "attachment-answer": {"id":"str","question":"str"},
    "attachment-text-preview": {"id":"str","sha256":"str"},
    "attachment-tutor": {"id":"str","question":"str"},
    "contact-preview": {"id":"str","kind":"str"},
    "contact-bind": {"id":"str","kind":"str","review_id":"str","index":"int","human_selected":"bool","acknowledged":"bool"},
    "local-quote-draft": {"wording_id":"str","recipient_id":"str","recipient_kind":"str","binding_id":"str","purpose":"str"},
    "local-model-draft": {"wording_id":"str","recipient_id":"str","recipient_kind":"str","binding_id":"str","purpose":"str"},
    "local-draft": {"id":"str","kind":"str","binding_id":"str","body":"str"},
    "texting-status": {},
    "texting-setup-status": {},
    "texting-retention": {},
    "texting-reply-activity": {},
    "texting-inbox": {},
    "texting-request-draft": {"inbound": "str"},
    "texting-answer": {"inbound": "str", "body": "str", "text": "str"},
    "texting-reply-review": {"inbound": "str", "body": "str"},
    "texting-reply-approve": {"inbound": "str", "approval": "str", "body": "str"},
    "texting-reply-cancel": {"inbound": "str", "approval": "str"},
    "simulated-email-check": {"id":"str","kind":"str","binding_id":"str","body":"str"},
    "simulated-email-send": {"id":"str","kind":"str","binding_id":"str","body":"str","authorized":"bool"},
    "gmail-send": {"id":"str","kind":"str","binding_id":"str","body":"str","authorized":"bool"},
    "gmail-check": {"id":"str","kind":"str","binding_id":"str","body":"str"},
    "attachment-tutor-followup": {"id":"str","turn_id":"str","question":"str"},
    "attachment-candidates": {"id":"str"},
    "reviewed-day-plan": {},
    "reviewed-day-briefing": {},
    "local-day-briefing": {},
    "canvas-due-reminders": {},
    "canvas-upcoming-reminders": {},
    "reviewed-day-work-estimate": {"id":"str","expected_minutes":"int","minutes":"int","source_sha256":"str","generation":"int"},
    "reviewed-plan-on-date-work-estimate": {"day":"str","zone":"str","id":"str","expected_minutes":"int","minutes":"int","source_sha256":"str","generation":"int"},
    "reviewed-plan-on-date": {"day":"str","zone":"str"},
    "reviewed-deadlines-on-date": {"day":"str","zone":"str"},
    "reviewed-deadlines-next-seven": {"day":"str","zone":"str"},
    "reviewed-deadlines-previous-seven": {"day":"str","zone":"str"},
    "reviewed-plan-two-dates": {"day":"str","zone":"str"},
    "reviewed-plan-on-date-buffer": {"day":"str","zone":"str","minutes":"int"},
    "reviewed-plan-on-date-free": {"day":"str","zone":"str","start_local":"str","end_local":"str"},
    "reviewed-day-fixed-buffer": {"minutes":"int"},
    "reviewed-day-focus-break": {"after":"int","minutes":"int"},
    "reviewed-plan-on-date-focus-break": {"day":"str","zone":"str","after":"int","minutes":"int"},
    "reviewed-day-focus-break-with-transition": {"after":"int","minutes":"int","transition":"int"},
    "reviewed-plan-on-date-focus-break-with-transition": {"day":"str","zone":"str","after":"int","minutes":"int","transition":"int"},
    "reviewed-calendar-comparison": {},
    "reviewed-day-exclusion": {"start":"str","end":"str","human_confirmed":"bool"},
    "projection-review-open": {"attachment_id":"str","batch":"str","instance_id":"str"},
    "canvas-review-open": {"attachment_id":"str"},
    "source-links": {"id":"str","kind":"str"},
    "message-sitting": {"id":"str"},
    "message-turn": {"id":"str","text":"str"},
    "plan-review-open": {"attachment_id":"str","batch":"str","index":"int"},
    "plan-review-message": {"draft_id":"str","version":"int","text":"str"},
    "plan-review-preview": {"draft_id":"str","version":"int"},
    "plan-review-cancel": {"draft_id":"str","version":"int"},
    "browser-selection-saved": {},
    "browser-selection-saved-current": {"id":"str","sha256":"str"},
    "browser-selection-saved-preview": {"id":"str","sha256":"str"},
    "browser-selection-pending": {},
    "browser-selection-pending-current": {"origin":"str","generation":"int"},
    "browser-selection-confirm": {"id":"str","human_confirmed":"bool","acknowledged":"bool"},
    "browser-selection-cancel": {"id":"str"},
    "browser-read-status": {},
    "browser-read-preview-status": {"origin":"str","generation":"int"},
    "browser-read-issue": {"generation":"int","human_confirmed":"bool","acknowledged":"bool"},
    "browser-read-revoke": {},
    "browser-read-revoke-current": {"origin":"str","generation":"int"},
    "chat-clear": {},
    "ask-source": {"id": "str", "question": "str"},
    "load-obligation-fixture": {},
    "extract-obligations": {"id": "str"},
    "status": {},
    "demo": {},
    "recall": {},
    "inspect": {},
    "load-syllabus": {},
    "load-day-fixture": {},
    "plan-day": {"id": "str"},
    "grant": {"id": "str", "capability": "capability"},
    "revoke": {"id": "str"},
    "forget": {"id": "str"},
    "show": {"id": "str"},
    "admit": {"id": "str"},
    "issue": {"id": "str"},
    "reconcile": {"id": "str"},
    "plan": {"id": "str"},
    "check": {"value": "str"},
    "remember": {"id": "str", "value": "str", "grant": "str"},
    "prepare": {
        "venue": "str",
        "date": "str",
        "time": "str",
        "timezone": "str",
        "party_size": "int",
        "grant": "str",
        "valid_seconds": "int",
    },
}


CALENDAR_RETENTION_CHECK_INTERVAL = 60


class ImperiumServer(ThreadingHTTPServer):
    allow_reuse_address = True
    daemon_threads = True

    def __init__(self, state, port, token, native_service=None, browser_selection_origin=None, browser_selection_grant=None,
                 browser_selection_factory=None, readiness_key=None, inference_assets=None, inference_manifest=None, *, gmail_provider=None, texting_channel=None, sandbox_text_replies=False):
        if readiness_key is not None and (type(readiness_key) is not bytes or len(readiness_key)!=32):
            raise ValueError('readiness key')
        self.readiness_key=readiness_key
        self._selection_key=secrets.token_bytes(32)  # Per launch; never persisted or an account credential.
        if browser_selection_factory is not None and (not callable(browser_selection_factory)
                or browser_selection_origin is not None or browser_selection_grant is not None):
            raise ValueError('browser selection configuration')
        configured_runtime=LocalRuntime(inference_assets,inference_manifest) if inference_assets is not None or inference_manifest is not None else LocalRuntime()
        self.broker = Broker(state, prune_calendar_retention=True)
        self._calendar_retention_check_due = time.monotonic() + CALENDAR_RETENTION_CHECK_INTERVAL
        self.browser_selections = (browser_selection_factory(self.broker) if browser_selection_factory is not None else
            BrowserSelectionInbox(self.broker, browser_selection_origin, browser_selection_grant)
            if browser_selection_origin is not None else None)
        self.runtime = configured_runtime
        self.companion = Companion(self.runtime)
        self.agent = AgentSession(self.broker, self.runtime)
        self.native_service = native_service
        self.navigation = ExtensionNavigation(native_service.bridge) if native_service is not None else BrowserNavigation()
        self.uploads = UploadSession(self.broker, self.runtime)
        self.simulated_email = SimulatedEmailSend(self.broker.root / "simulated-email.sqlite3", SimulatedMailProvider())
        if type(sandbox_text_replies) is not bool:
            raise ValueError("sandbox_text_replies must be a boolean")
        self.texting_channel = texting_channel
        self.sandbox_text_replies = sandbox_text_replies
        self.gmail_email = None
        self.gmail_sender = None
        if gmail_provider is not None:
            if not isinstance(gmail_provider, GmailProvider):
                raise TypeError("Gmail provider required")
            self.gmail_sender = gmail_provider.sender
            self.gmail_email = EmailSend(self.broker.root / "gmail-send.sqlite3", gmail_provider)
        self.review_conversation = ReviewConversation(self.uploads)
        self.source_answers = SourceAnswers(self.broker, self.runtime)
        self.source_obligations = SourceObligations(self.broker, self.runtime)
        self.speech = SpeechSession()
        self.asr = ASRSession()
        self.token = token
        self.conversation_review_lock = threading.Lock()
        self.conversation_review_key = secrets.token_bytes(32)
        self._workers = threading.BoundedSemaphore(MAX_REQUEST_THREADS)
        try:
            super().__init__(("127.0.0.1", port), ImperiumHandler)
        except BaseException:
            self.server_close()
            raise

    def _selection_proof(self, domain, fields):
        raw=json.dumps([domain,fields],ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False).encode('utf-8')
        return hmac.new(self._selection_key,b'imperium-local-selection-v1\0'+raw,hashlib.sha256).hexdigest()

    def _require_selection(self, command, fields):
        note_commands={'local-memory-plan','local-memory-plan-on-date','local-memory-window-plan','local-memory-replace','local-memory-forget','local-memory-preference-history','planning-preference-save'}
        if command in note_commands:
            record={k:fields[k] for k in ('store_epoch','kind','text')}
            record['id']=fields['note_id' if command=='planning-preference-save' else 'id']
            domain='local-note'
        elif command in {'planning-preference-plan','planning-preference-revoke','canvas-work-window-review'}:
            record={k:fields[k] for k in ('id','note_id','store_epoch','kind','text','start','end')};domain='saved-window'
        else:return
        proof=fields.pop('selection_proof')
        if (type(proof) is not str or re.fullmatch('[0-9a-f]{64}',proof) is None
                or not hmac.compare_digest(proof,self._selection_proof(domain,record))):
            raise RuntimeFault({'local-memory-forget':'local-memory-forget-not-applied','local-memory-preference-history':'local-memory-history-unavailable','local-memory-replace':'local-memory-replace-not-applied','planning-preference-save':'planning-preference-save-not-applied','planning-preference-revoke':'planning-preference-revoke-not-applied'}.get(command,'local-memory-plan-unavailable-or-changed'))

    def _selection_reply(self, command, result):
        # Only known local-context result positions; never scan arbitrary source data.
        def note(value):
            if value.get('profile')!='local-user-statements-v1':raise RuntimeFault('local-selection-unavailable')
            rows=[]
            for row in value['records']:
                proof=self._selection_proof('local-note',dict(row,store_epoch=value['store_epoch']))
                rows.append(dict(row,selection_proof=proof))
            return dict(value,profile='local-user-statements-launch-v2',records=rows)
        def preference(value):
            if value.get('profile')!='explicit-absolute-work-preferences-v1':raise RuntimeFault('local-selection-unavailable')
            return dict(value,profile='explicit-absolute-work-preferences-launch-v2',records=[dict(row,selection_proof=self._selection_proof('saved-window',row)) for row in value['records']])
        def plan(value, window=False):
            expected='selected-work-exclusion-v1' if window else 'selected-local-plan-v1'
            if value.get('profile')!=expected:raise RuntimeFault('local-selection-unavailable')
            return dict(value,profile='selected-work-exclusion-launch-v2' if window else 'selected-local-plan-launch-v2',statement=note(value['statement']))
        if command in {'local-memory-save','local-memory-list','local-memory-forget','local-memory-replace','professor-email-signoff-preferences'}:return note(result)
        if command in {'local-memory-plan','local-memory-plan-on-date'}:return plan(result)
        if command=='local-memory-window-plan':return plan(result,True)
        if command=='planning-preference-plan':return dict(result,preference=preference(result['preference']),proposal=plan(result['proposal'],True))
        if command.startswith('planning-preference-'):return preference(result)
        return result

    def _attach_native_service(self, service):
        """Startup-only composition, before serve_forever or publication."""
        if self.native_service is not None:
            raise RuntimeFault('native-service-already-attached')
        navigation = ExtensionNavigation(service.bridge)
        self.navigation.close()
        self.native_service, self.navigation = service, navigation

    def service_actions(self):
        now = time.monotonic()
        if now >= self._calendar_retention_check_due:
            self._calendar_retention_check_due = now + CALENDAR_RETENTION_CHECK_INTERVAL
            try:
                self.broker.prune_expired_calendar_reviews()
            except (Busy, OSError, sqlite3.Error):
                # A busy or unavailable local store can be checked again later.
                pass
        super().service_actions()

    def server_close(self):
        self.review_conversation.cancel(close=True)
        self.uploads.close()
        if self.browser_selections is not None:
            self.browser_selections.close()
        self.navigation.close()
        if self.native_service is not None:
            self.native_service.close()
        self.agent.close()
        self.speech.close()
        self.asr.close()
        self.runtime.close()
        super().server_close()

    def process_request(self, request, client_address):
        try:
            request.settimeout(READ_TIMEOUT_SECONDS)
        except OSError:
            self.shutdown_request(request)
            return
        if not self._workers.acquire(blocking=False):
            _refuse_busy(request)
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, client_address)
        except Exception:
            self._workers.release()
            raise

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self._workers.release()

    @property
    def bound_port(self):
        return self.server_address[1]


def create_server(state, port=0, native_service=None, browser_selection_origin=None, browser_selection_grant=None,
                  browser_selection_factory=None, readiness_key=None, inference_assets=None, inference_manifest=None, *, gmail_provider=None, texting_channel=None, sandbox_text_replies=False):
    if type(port) is not int or not 0 <= port <= 65535:
        raise ValueError("port must be an integer from 0 through 65535")
    return ImperiumServer(state, port, secrets.token_urlsafe(32), native_service, browser_selection_origin,
        browser_selection_grant, browser_selection_factory, readiness_key,inference_assets,inference_manifest,gmail_provider=gmail_provider, texting_channel=texting_channel, sandbox_text_replies=sandbox_text_replies)


def service_url(server):
    return f"http://127.0.0.1:{server.bound_port}/"


class ImperiumHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    # Python 3.9 calls send_error for HTTP/2 before storing the parsed version.
    # The stock default is HTTP/0.9, which omits the status line. This profile
    # frames that early refusal. It does not accept HTTP/2 or HTTP/0.9.
    default_request_version = "HTTP/1.0"

    def log_message(self, fmt, *args):
        return

    def parse_request(self):
        if not super().parse_request():
            return False
        if self.request_version == "HTTP/0.9":
            self.request_version = "HTTP/1.0"
            self.send_error(505, "Invalid HTTP version (0.9)")
            return False
        return True

    def handle(self):
        try:
            super().handle()
        except (socket.timeout, TimeoutError, BrokenPipeError, ConnectionResetError):
            # A dropped client is not an acknowledgement and is not retried.
            self.close_connection = True

    def do_GET(self):
        self._static()

    def do_HEAD(self):
        self._static(head=True)

    def do_POST(self):
        self._api()

    def do_PUT(self):
        self._method()

    def do_DELETE(self):
        self._method()

    def do_OPTIONS(self):
        self._method()

    def do_PATCH(self):
        self._method()

    def _method(self):
        self._json(405, {"status": "refused", "reason": "method"})

    def _static(self, head=False):
        target = _origin_target(self.path)
        if self._copies("Transfer-Encoding"):
            self._json(400, {"status": "refused", "reason": "transfer-encoding"})
            return
        host = self._one("Host")
        if host is None or host != f"127.0.0.1:{self.server.bound_port}":
            self._json(403, {"status": "refused", "reason": "host"})
            return
        if target == '/_imperium/ready':
            nonce=self._one('X-Imperium-Launch-Nonce')
            if (head or self.server.readiness_key is None or type(nonce) is not str
                    or re.fullmatch('[0-9a-f]{64}',nonce) is None or self._copies('Content-Length')):
                self._json(403,{'status':'refused','reason':'readiness'})
                return
            port=self.server.bound_port
            message=b'imperium-owned-ready-v1\0'+str(port).encode('ascii')+b'\0'+nonce.encode('ascii')
            proof=hmac.new(self.server.readiness_key,message,hashlib.sha256).hexdigest()
            self._json(200,dict(profile='imperium-owned-ready-v1',nonce=nonce,port=port,proof=proof))
            return
        if target in {"/api", "/api/selected-text", "/api/selected-calendar", "/api/selected-message", "/api/selected-canvas", "/api/selected-canvas-courses", "/api/selected-canvas-roster", "/api/asr-file", "/api/conversation-preview"}:
            self._json(405, {"status": "refused", "reason": "method"})
            return
        if target not in ASSETS:
            self._json(404, {"status": "refused", "reason": "not-found"})
            return
        name, content_type = ASSETS[target]
        try:
            payload = (UI_DIR / name).read_bytes()
        except OSError:
            self._json(404, {"status": "refused", "reason": "not-found"})
            return
        if name == "index.html":
            try:
                theme = self.server.broker.chat_appearance()
            except sqlite3.Error:
                theme = "dark"
            payload = payload.replace(b"__IMPERIUM_CHAT_THEME__", theme.encode("ascii"), 1)
            token = _html_escape(self.server.token).encode("ascii")
            payload = payload.replace(PLACEHOLDER.encode("ascii"), token, 1)
            accounts = getattr(self.server, "native_setup_accounts", ())
            options = " ".join(name for name in ("canvas", "gmail", "gmail-saved", "google-calendar", "gmail-inbox", "google-workspace", "workspace-gmail-inbox", "workspace-calendar-read", "workspace-gmail-send", "workspace-consent-gmail-send", "sms", "messages-professor", "messages-route", "messages-calendar", "messages-voice", "lead-review") if name in accounts)
            payload = payload.replace(b"__IMPERIUM_SETUP_ACCOUNTS__", options.encode("ascii"), 1)
            discord = getattr(self.server, "discord_install_url", "")
            payload = payload.replace(b"__IMPERIUM_DISCORD_INSTALL__", _html_escape(discord).encode("ascii"), 1)
            payload = payload.replace(b"__IMPERIUM_DISCORD_HIDDEN__", b"" if discord else b"hidden", 1)
            oauth = bool(discord and getattr(self.server, "discord_oauth_enabled", False))
            payload = payload.replace(b"__IMPERIUM_DISCORD_OAUTH_HIDDEN__", b"" if oauth else b"hidden", 1)
            payload = payload.replace(b"__IMPERIUM_DISCORD_LEGACY_HIDDEN__", b"hidden" if oauth else b"", 1)
            payload = payload.replace(b"__IMPERIUM_DISCORD_OAUTH__", b"available" if oauth else b"", 1)
            signed_installation = oauth and getattr(self.server, "discord_signed_installation", False)
            payload = payload.replace(b"__IMPERIUM_DISCORD_SIGNED_INSTALLATION__",
                                      b"available" if signed_installation else b"", 1)
            browser_preview = isinstance(self.server.browser_selections, ScopedBrowserSelection)
            payload = payload.replace(b"__IMPERIUM_BROWSER_TEXT__", b"available" if browser_preview else b"", 1)
            publisher = getattr(self.server, "canvas_publisher_client", None)
            origin = publisher.origin if publisher is not None and "canvas" in accounts else ""
            from .canvas_connection_setup import INSTRUCTOR_DISCOVERY_SCOPES

            instructor = bool(origin and INSTRUCTOR_DISCOVERY_SCOPES.issubset(publisher.scopes))
            payload = payload.replace(b"__IMPERIUM_CANVAS_INSTRUCTOR__", b"available" if instructor else b"", 1)
            payload = payload.replace(b"__IMPERIUM_CANVAS_ORIGIN__", _html_escape(origin).encode("ascii"), 1)
        self._bytes(200, payload if not head else b"", content_type, len(payload) if head else None)

    def _api(self):
        target = _origin_target(self.path)
        if target not in {"/api", "/api/selected-text", "/api/selected-calendar", "/api/selected-message", "/api/selected-canvas", "/api/selected-canvas-courses", "/api/selected-canvas-roster", "/api/asr-file", "/api/conversation-preview"}:
            self._json(404, {"status": "refused", "reason": "not-found"})
            return
        if self._copies("Transfer-Encoding"):
            self._json(400, {"status": "refused", "reason": "transfer-encoding"})
            return
        host = self._one("Host")
        origin = self._one("Origin")
        fetch_site = self._one("Sec-Fetch-Site")
        content_type = self._one("Content-Type")
        supplied = self._one("X-Imperium-Session")
        if host != f"127.0.0.1:{self.server.bound_port}":
            self._json(403, {"status": "refused", "reason": "host"})
            return
        if origin != f"http://127.0.0.1:{self.server.bound_port}":
            self._json(403, {"status": "refused", "reason": "origin"})
            return
        if fetch_site != "same-origin":
            self._json(403, {"status": "refused", "reason": "fetch-site"})
            return
        if content_type != ("audio/wav" if target == "/api/asr-file" else "application/json"):
            self._json(403, {"status": "refused", "reason": "content-type"})
            return
        try:
            session_ok = isinstance(supplied, str) and secrets.compare_digest(supplied, self.server.token)
        except TypeError:
            session_ok = False
        if not session_ok:
            self._json(403, {"status": "refused", "reason": "session"})
            return
        if target == "/api/asr-file":
            self._asr_file()
            return
        if target == "/api/conversation-preview":
            body = self._body(MAX_EXPORT_BYTES, raw=True)
            if body is not None:
                self._preview_conversations(body)
            return
        body = self._body(UPLOAD_BODY_CAP) if target in {"/api/selected-text", "/api/selected-calendar", "/api/selected-message", "/api/selected-canvas", "/api/selected-canvas-courses", "/api/selected-canvas-roster"} else self._body()
        if body is None:
            return
        if target in {"/api/selected-text", "/api/selected-calendar", "/api/selected-message", "/api/selected-canvas", "/api/selected-canvas-courses", "/api/selected-canvas-roster"}:
            self._upload(body, {"/api/selected-canvas":"canvas", "/api/selected-canvas-courses":"canvas-courses",
                "/api/selected-canvas-roster":"canvas-roster", "/api/selected-message":"message",
                "/api/selected-calendar":"calendar", "/api/selected-text":"text"}[target])
            return
        try:
            command, fields = _allow(_parse_json(body))
        except _Client as error:
            self._json(400, {"status": "refused", "reason": error.reason})
            return
        try:
            self.server._require_selection(command,fields)
            if command in ("conversation-history-list", "conversation-history-search",
                           "conversation-history-transcript", "conversation-history-review", "conversation-history-answer",
                           "conversation-history-reaffirm-preference", "conversation-history-exclude"):
                store = RetainedConversations(self.server.broker)
                try:
                    if command in ("conversation-history-list", "conversation-history-search"):
                        epoch, entries, more = store.list_saved(fields.get("query"))
                        for entry in entries:
                            entry["selection_proof"] = self.server._selection_proof(
                                "conversation-history", [epoch, entry["source_id"], entry["digest"]])
                        result = {"status":"conversation-history", "epoch":epoch, "entries":entries, "more":more}
                    else:
                        proof = self.server._selection_proof(
                            "conversation-history", [fields["epoch"], fields["source_id"], fields["digest"]])
                        if not secrets.compare_digest(fields["selection_proof"].encode("utf-8"), proof.encode("ascii")):
                            raise ConversationRetentionError("Saved review is unavailable.")
                        if command == "conversation-history-transcript":
                            record = store.read(fields["source_id"], expected_epoch=fields["epoch"],
                                                expected_digest=fields["digest"])
                            result = {"status":"conversation-history-transcript", "source_id":fields["source_id"],
                                      "messages":[{key:message[key] for key in ("role", "text", "created_at")}
                                                  for message in record["messages"]]}
                        elif command in ("conversation-history-review", "conversation-history-answer",
                                       "conversation-history-reaffirm-preference"):
                            source_id, epoch, digest = (fields[key] for key in ("source_id", "epoch", "digest"))
                            index = fields["index"]

                            def read_current():
                                return store.read(source_id, expected_epoch=epoch, expected_digest=digest)

                            record = read_current()
                            if not 0 <= index < len(record["messages"]):
                                raise ConversationRetentionError("Saved message is unavailable.")
                            message = record["messages"][index]
                            message_proof = self.server._selection_proof(
                                "conversation-history-message", [epoch, source_id, digest, index])
                            if command == "conversation-history-review":
                                candidate = historical_preference_candidate(message)
                                result = {"status":"historical-message-review", "source_id":source_id,
                                          "index":index, "count":len(record["messages"]),
                                          "message":message, "message_proof":message_proof,
                                          "preference_candidate":candidate,
                                          "preference_text":message["text"].strip() if candidate else None}
                            else:
                                if not fields["human_confirmed"] or not secrets.compare_digest(
                                        fields["message_proof"].encode("utf-8"), message_proof.encode("ascii")):
                                    raise ConversationRetentionError("Saved message approval is unavailable.")
                                if command == "conversation-history-reaffirm-preference":
                                    reaffirmed = store.reaffirm_preference(source_id, epoch, digest, index, message)
                                    result = {"status": reaffirmed["status"]}
                                else:
                                    content = message["text"].encode("utf-8")
                                    snapshot = SourceSnapshot(source_id, content, "historical-message-v1",
                                                              hashlib.sha256(content).hexdigest(), "", 0, epoch)
                                    answer = self.server.source_answers.answer_reviewed_snapshot(
                                        snapshot, fields["question"], read_current)
                                    result = {"status":"historical-message-answer", "source_id":source_id,
                                              "index":index, "answer":answer["answer"],
                                              "quote":answer.get("quote")}
                        else:
                            store.exclude(fields["source_id"], reviewed_digest=fields["digest"],
                                          human_confirmed=fields["human_confirmed"], expected_epoch=fields["epoch"])
                            result = {"status":"conversation-excluded"}
                except (ConversationRetentionError, Busy, Rejected, RuntimeFault, OSError, sqlite3.Error):
                    result = {"status":"conversation-history-unavailable"}
            elif command == "canvas-connection-options":
                snapshot = None
                try:
                    if isinstance(self.server.browser_selections, ScopedBrowserSelection):
                        snapshot = self.server.browser_selections.snapshot()
                except Exception:
                    pass  # Preparation never echoes connector/private failures.
                result = connection_options(snapshot, native=getattr(self.server, "native_canvas_options", False),
                                            canvas_client=getattr(self.server, "canvas_publisher_client", None))
            elif command.startswith("browser-read-"):
                inbox = self.server.browser_selections
                if not isinstance(inbox, ScopedBrowserSelection):
                    result = {"status":"browser-read-unavailable"}
                elif command == "browser-read-status":
                    result = {"status":"browser-read-consent", **inbox.snapshot()}
                elif command == "browser-read-preview-status":
                    result = inbox.preview_status(fields["origin"], fields["generation"])
                elif command == "browser-read-issue":
                    result = {"status":"browser-read-consent", **inbox.issue_if_current(
                        fields["generation"],fields["human_confirmed"],fields["acknowledged"])}
                elif command == "browser-read-revoke-current":
                    result = {"status":"browser-read-consent", **inbox.revoke_if_current(
                        fields["origin"], fields["generation"])}
                else:
                    result = {"status":"browser-read-consent", **inbox.revoke()}
            elif command == "browser-selection-saved":
                result = BrowserSelectionStore(self.server.broker).inspect()
            elif command in {"browser-selection-saved-current", "browser-selection-saved-preview"}:
                result = BrowserSelectionStore(self.server.broker).current(
                    fields["id"], fields["sha256"], preview=command == "browser-selection-saved-preview")
            elif command.startswith("browser-selection-"):
                inbox = self.server.browser_selections
                if inbox is None:
                    result = {"status":"browser-selection-unavailable"}
                elif command == "browser-selection-pending":
                    result = inbox.pending()
                elif command == "browser-selection-pending-current":
                    result = (inbox.pending_if_current(fields["origin"], fields["generation"])
                              if isinstance(inbox, ScopedBrowserSelection) else {"status":"browser-selection-unavailable"})
                elif command == "browser-selection-confirm":
                    result = inbox.confirm(fields["id"], fields["human_confirmed"], fields["acknowledged"])
                else:
                    result = inbox.cancel(identity=fields["id"])
            elif command == "asr-prepare":
                result = self.server.asr.prepare()
            elif command == "asr-cancel":
                result = self.server.asr.cancel()
            elif command == "asr-status":
                result = self.server.asr.status()
            elif command == "speech-status":
                result = self.server.speech.status()
            elif command == "speech-cancel":
                result = self.server.speech.cancel()
            elif command == "speech-generate":
                clip = self.server.speech.generate(fields["text"])
                if type(clip.data) is not bytes or not 0 < len(clip.data) <= OUTPUT_CAP or clip.mime_type != "audio/wav" or clip.voice != "Samantha":
                    raise SpeechSessionFault("unavailable")
                result = {"status": "speech-clip", "audio_base64": base64.b64encode(clip.data).decode("ascii"),
                          "bytes": len(clip.data), "mime_type": clip.mime_type, "voice": clip.voice,
                          "authority": "audio-only", "playback": "manual browser control; not started by server"}
            elif command == "model-status":
                result = self.server.runtime.status()
            elif command == "model-start":
                result = self.server.runtime.start()
            elif command == "model-stop":
                self.server.asr.cancel()
                self.server.review_conversation.cancel()
                self.server.uploads.cancel()
                if self.server.browser_selections is not None:
                    if isinstance(self.server.browser_selections, ScopedBrowserSelection):
                        self.server.browser_selections.revoke()
                    else:
                        self.server.browser_selections.cancel()
                self.server.navigation.cancel()
                self.server.agent.clear()
                self.server.companion.clear()
                result = self.server.runtime.stop()
                if isinstance(self.server.browser_selections, ScopedBrowserSelection):
                    result = dict(result, browser_text_consent="revoked")
            elif command == "agent-chat":
                result = self.server.agent.answer(fields["text"])
            elif command == "agent-chat-save-preview":
                result = self.server.agent.preview_chat_save(fields["token"])
            elif command == "agent-chat-save":
                result = self.server.agent.save_reviewed_turn(fields["token"], fields["human_confirmed"])
            elif command == "browser-prepare":
                result = self.server.navigation.prepare(fields["text"])
            elif command == "browser-launch":
                result = self.server.navigation.launch(fields["id"])
            elif command == "browser-operation":
                result = self.server.navigation.status(fields["id"])
            elif command == "browser-cancel":
                result = self.server.navigation.cancel_operation(fields["id"])
            elif command in {"canvas-courses-prepare","canvas-roster-prepare"}:
                self.server.review_conversation.cancel()
                # UploadSession preserves only the current explicit course choice
                # for the expected roster step. A blanket cancel here would lose it.
                kind="canvas-courses" if command=="canvas-courses-prepare" else "canvas-roster"
                result=self.server.uploads.prepare(fields["basename"],kind)
            elif command in {"canvas-courses-list","canvas-roster-list"}:
                result=self.server.uploads.inspect("canvas-courses" if command=="canvas-courses-list" else "canvas-roster")
            elif command in {"canvas-courses-forget","canvas-roster-forget"}:
                self.server.review_conversation.cancel()
                result=self.server.uploads.forget(fields["id"],"canvas-courses" if command=="canvas-courses-forget" else "canvas-roster")
                self.server.agent.clear()
            elif command=="canvas-courses-preview":
                self.server.review_conversation.cancel()
                result=self.server.uploads.course_preview(fields["id"])
            elif command=="canvas-course-choose":
                result=self.server.uploads.course_choose(fields["id"],fields["review_id"],fields["index"],fields["human_selected"])
            elif command=="canvas-instructors-preview":
                self.server.review_conversation.cancel()
                result=self.server.uploads.instructor_preview(fields["id"],fields["choice_id"])
            elif command == "canvas-prepare":
                self.server.review_conversation.cancel()
                self.server.uploads.cancel()
                result = self.server.uploads.prepare(fields["basename"], "canvas")
            elif command == "canvas-list":
                result = self.server.uploads.inspect("canvas")
            elif command == "canvas-forget":
                self.server.review_conversation.cancel()
                result = self.server.uploads.forget(fields["id"], "canvas")
                self.server.agent.clear()
            elif command == "canvas-preview":
                self.server.review_conversation.cancel()
                result = self.server.uploads.canvas_preview(fields["id"])
            elif command == "message-prepare":
                self.server.review_conversation.cancel()
                self.server.uploads.cancel()
                result = self.server.uploads.prepare(fields["basename"], "message")
            elif command == "message-list":
                result = self.server.uploads.inspect("message")
            elif command == "message-forget":
                self.server.review_conversation.cancel()
                result = self.server.uploads.forget(fields["id"], "message")
                self.server.agent.clear()
            elif command == "message-preview":
                self.server.review_conversation.cancel()
                result = self.server.uploads.message_preview(fields["id"])
            elif command == "calendar-prepare":
                self.server.review_conversation.cancel()
                self.server.uploads.cancel()
                result = self.server.uploads.prepare(fields["basename"], "calendar")
            elif command == "calendar-list":
                result = self.server.uploads.inspect("calendar")
            elif command == "calendar-forget":
                self.server.review_conversation.cancel()
                result = self.server.uploads.forget(fields["id"], "calendar")
                self.server.agent.clear()
            elif command == "message-candidates":
                self.server.review_conversation.cancel()
                result = self.server.uploads.candidates(fields["id"], "message")
            elif command == "calendar-candidates":
                result = self.server.uploads.candidates(fields["id"], "calendar")
            elif command == "calendar-project":
                self.server.review_conversation.cancel()
                result = self.server.uploads.projection(fields["id"],fields["start"],fields["end"])
            elif command == "attachment-prepare":
                self.server.review_conversation.cancel()
                self.server.uploads.cancel()
                result = self.server.uploads.prepare(fields["basename"])
            elif command == "attachment-list":
                result = self.server.uploads.inspect()
            elif command == "attachment-forget":
                self.server.review_conversation.cancel()
                result = self.server.uploads.forget(fields["id"])
                self.server.agent.clear()
            elif command == "reviewed-day-plan":
                result = self.server.agent.reviewed_plan()
            elif command == "reviewed-plan-two-dates":
                choice = {key: fields[key] for key in ("day", "zone")}
                result = self.server.agent.reviewed_plan(selected_day=choice,include_following_day=True)
            elif command in {"reviewed-deadlines-on-date","reviewed-deadlines-next-seven","reviewed-deadlines-previous-seven"}:
                choice = {key: fields[key] for key in ("day", "zone")}
                result = self.server.agent.reviewed_plan(selected_day=choice, deadline_view=True,
                    deadline_week=command!="reviewed-deadlines-on-date",
                    deadline_past_week=command=="reviewed-deadlines-previous-seven")
            elif command in {"reviewed-plan-on-date", "reviewed-plan-on-date-buffer"}:
                choice = {key: fields[key] for key in ("day", "zone")}
                result = self.server.agent.reviewed_plan(selected_day=choice, fixed_buffer_minutes=fields.get("minutes"))
            elif command == "reviewed-plan-on-date-free":
                choice = {key: fields[key] for key in ("day", "zone")}
                free_time = {key: fields[key] for key in ("start_local", "end_local")}
                result = self.server.agent.reviewed_plan(selected_day=choice, selected_free_time=free_time)
            elif command == "reviewed-day-fixed-buffer":
                if not 1 <= fields["minutes"] <= 60:
                    raise Rejected("transition minutes out of range")
                result = self.server.agent.reviewed_plan(fixed_buffer_minutes=fields["minutes"])
            elif command in ("reviewed-day-focus-break","reviewed-plan-on-date-focus-break",
                              "reviewed-day-focus-break-with-transition","reviewed-plan-on-date-focus-break-with-transition"):
                from .day_plan import focus_break_choice
                timing = focus_break_choice({key:fields[key] for key in ("after","minutes","transition") if key in fields})
                day = {key:fields[key] for key in ("day","zone")} if "day" in fields else None
                result = self.server.agent.reviewed_plan(focus_break=timing,selected_day=day,include_window=True)
            elif command in ("reviewed-day-work-estimate","reviewed-plan-on-date-work-estimate"):
                estimate = {key:fields[key] for key in ("id","expected_minutes","minutes","source_sha256","generation")}
                day = {key:fields[key] for key in ("day","zone")} if command=="reviewed-plan-on-date-work-estimate" else None
                result = self.server.agent.reviewed_plan(work_estimate=estimate,selected_day=day,include_window=True)
            elif command in ("reviewed-calendar-comparison", "reviewed-day-briefing"):
                result = self.server.agent.reviewed_plan(include_window=True)
            elif command in {"local-day-briefing", "canvas-due-reminders", "canvas-upcoming-reminders"}:
                from .canvas_connection_setup import CanvasAuthFault

                current = self.server.agent.planning_guard()
                if command == "local-day-briefing":
                    result = self.server.agent.reviewed_plan(include_window=True)
                else:
                    result = {"status": command, "canvas_reminders": None, "effects": []}
                store = getattr(self.server, "canvas_assignment_store", None)
                if store is not None:
                    try:
                        same_account = store.assignment_view_guard()
                        read_reminders = store.upcoming_reminders if command == "canvas-upcoming-reminders" else store.due_reminders
                        reminders = read_reminders()
                        same_account()
                        result["canvas_reminders"] = reminders
                    except (CanvasAuthFault, Rejected, ValueError, sqlite3.Error):
                        result["canvas_reminders"] = None
                current()
            elif command == "reviewed-day-exclusion":
                if fields["human_confirmed"] is not True:
                    raise Rejected("explicit work exclusion approval required")
                result = self.server.agent.reviewed_plan(
                    work_exclusion={key:fields[key] for key in ("start","end")}, include_window=True)
            elif command in {"local-memory-plan", "local-memory-plan-on-date"}:
                planner = self.server.agent.reviewed_plan
                if command == "local-memory-plan-on-date":
                    choice = {key: fields[key] for key in ("day", "zone")}
                    def planner():
                        return self.server.agent.reviewed_plan(selected_day=choice, include_window=True)
                result = LocalUserMemory(self.server.broker).plan(fields["id"], fields["store_epoch"],
                    fields["kind"], fields["text"], planner, self.server.agent.planning_guard())
            elif command == "canvas-work-window-review":
                from .agent_session import canvas_work_binding
                auth = getattr(self.server,'canvas_auth',None)
                if auth is None:raise RuntimeFault('canvas-work-window-unavailable')
                try:
                    validate = PlanningPreferences(self.server.broker).review_exclusion(fields)
                    result = self.server.agent.stage_canvas_work_window(validate,canvas_work_binding(auth.snapshot()))
                except (Rejected, ValueError, sqlite3.Error, RuntimeFault):
                    raise RuntimeFault('canvas-work-window-unavailable') from None
            elif command.startswith("planning-preference-"):
                preferences = PlanningPreferences(self.server.broker)
                if command == "planning-preference-list":
                    result = preferences.read()
                elif command == "planning-preference-save":
                    result = preferences.save(**fields, now=self.server.agent._now, current=self.server.agent.planning_guard())
                elif command == "planning-preference-revoke":
                    result = preferences.revoke(fields)
                else:
                    result = preferences.plan(fields,self.server.agent.reviewed_plan,self.server.agent.planning_guard())
            elif command == "local-memory-window-plan":
                result = LocalUserMemory(self.server.broker).window_plan(fields["id"],fields["store_epoch"],
                    fields["kind"],fields["text"],fields["start"],fields["end"],self.server.agent.reviewed_plan,self.server.agent.planning_guard())
            elif command == "projection-review-open":
                result = self.server.review_conversation.open_projection(fields["attachment_id"],fields["batch"],fields["instance_id"])
            elif command == "canvas-review-open":
                result = self.server.review_conversation.open_canvas(fields["attachment_id"])
            elif command == "source-links":
                self.server.review_conversation.cancel()
                result = self.server.uploads.links(fields["id"],fields["kind"])
            elif command == "message-turn":
                self.server.review_conversation.cancel()
                result = self.server.uploads.message_turn(fields["id"],fields["text"])
            elif command == "message-sitting":
                self.server.review_conversation.cancel()
                result = self.server.uploads.sitting(fields["id"])
            elif command == "plan-review-open":
                result = self.server.review_conversation.open(fields["attachment_id"],fields["batch"],fields["index"])
            elif command == "plan-review-message":
                result = self.server.review_conversation.message(fields["draft_id"],fields["version"],fields["text"])
            elif command == "plan-review-preview":
                result = self.server.review_conversation.preview(fields["draft_id"],fields["version"])
            elif command == "plan-review-cancel":
                result = self.server.review_conversation.cancel_draft(fields["draft_id"],fields["version"])
            elif command == "attachment-candidates":
                result = self.server.uploads.candidates(fields["id"])
            elif command == "attachment-answer":
                result = self.server.uploads.answer(fields["id"],fields["question"])
            elif command == "attachment-text-preview":
                result = self.server.uploads.text_preview(fields["id"], fields["sha256"])
            elif command == "contact-preview":
                result = self.server.uploads.contact_preview(fields["id"],fields["kind"])
            elif command == "contact-bind":
                result = self.server.uploads.contact_bind(fields["id"],fields["kind"],fields["review_id"],fields["index"],fields["human_selected"],fields["acknowledged"])
            elif command == "local-quote-draft":
                result = self.server.uploads.quoted_draft(fields["wording_id"],fields["recipient_id"],fields["recipient_kind"],fields["binding_id"],fields["purpose"])
            elif command == "local-model-draft":
                result = self.server.uploads.model_draft(fields["wording_id"],fields["recipient_id"],fields["recipient_kind"],fields["binding_id"],fields["purpose"])
            elif command == "local-draft":
                result = self.server.uploads.local_draft(fields["id"],fields["kind"],fields["binding_id"],fields["body"])
                if self.server.gmail_sender is not None:
                    result["gmail_sender"] = self.server.gmail_sender
            elif command.startswith("texting-"):
                channel = self.server.texting_channel
                if channel is None:
                    result = {"status": "texting-unavailable"}
                elif command == "texting-status":
                    result = {"status": channel.consent_status()}
                elif command == "texting-setup-status":
                    status = channel.phone_link_status() if channel.supports_phone_link else channel.consent_status()
                    result = {"status": "texting-disabled" if status == "texting-link-unavailable" else status}
                elif command == "texting-retention":
                    result = channel.retention_summary()
                elif command == "texting-reply-activity":
                    result = channel.reply_activity()
                elif command == "texting-inbox":
                    result = channel.inbox()
                    if getattr(self.server, "native_text_replies", False) and channel.supports_phone_link:
                        result["native_setup"] = True
                    if not self.server.sandbox_text_replies and "can_reply" in result:
                        if result["can_reply"] and getattr(self.server, "native_text_replies", False):
                            result["native_reply"] = True
                        result["can_reply"] = False
                elif command == "texting-request-draft":
                    result = channel.request_draft(**fields)
                elif command == "texting-answer":
                    current = channel.request_draft(fields["inbound"])
                    if current.get("body") != fields["body"]:
                        result = {"status": "texting-refused"}
                    else:
                        answer = self.server.companion.answer(fields["text"], remember=False)
                        refreshed = channel.request_draft(fields["inbound"])
                        if refreshed.get("body") != fields["body"]:
                            result = {"status": "texting-refused"}
                        else:
                            result = dict(answer, inbound=fields["inbound"],
                                          history_scope="isolated SMS response",
                                          reply_status=refreshed.get("reply_status"))
                elif not self.server.sandbox_text_replies:
                    result = {"status": "texting-native-approval-required"}
                elif command == "texting-reply-review":
                    result = channel.review_reply(**fields)
                elif command == "texting-reply-approve":
                    try:
                        result = channel.approve_reply(**fields)
                    except (OSError, sqlite3.Error):
                        result = {"status": "texting-outcome-unknown"}
                else:
                    result = channel.cancel_reply(**fields)
            elif command in ("simulated-email-send", "simulated-email-check", "gmail-send", "gmail-check"):
                sender = self.server.gmail_email if command.startswith("gmail-") else self.server.simulated_email
                if sender is None:
                    raise RuntimeFault("gmail-not-configured")
                sending = command.endswith("-send")
                if sending and fields["authorized"] is not True:
                    raise RuntimeFault("email-send-authorization")
                draft = self.server.uploads.local_draft(
                    fields["id"], fields["kind"], fields["binding_id"], fields["body"]
                )
                try:
                    sent = sender.send(draft, authorized=True) if sending else sender.check_draft(draft)
                except (OSError, sqlite3.Error):
                    result = {"status": "outcome-unknown", "receipt": None}
                else:
                    result = {"status": sent.status, "receipt": sent.receipt.message_id if sent.receipt else None}
            elif command == "attachment-tutor-followup":
                result = self.server.uploads.tutor_followup(fields["id"],fields["turn_id"],fields["question"])
            elif command == "attachment-tutor":
                result = self.server.uploads.tutor(fields["id"],fields["question"])
            elif command == "chat":
                result = self.server.companion.answer(fields["text"])
            elif command == "chat-clear":
                with self.server.conversation_review_lock:
                    self.server.conversation_review_key = secrets.token_bytes(32)
                self.server.asr.cancel()
                self.server.review_conversation.cancel()
                self.server.uploads.cancel()
                if self.server.browser_selections is not None:
                    if isinstance(self.server.browser_selections, ScopedBrowserSelection):
                        self.server.browser_selections.revoke()
                    else:
                        self.server.browser_selections.cancel()
                self.server.navigation.cancel()
                self.server.agent.clear()
                result = self.server.companion.clear()
                if isinstance(self.server.browser_selections, ScopedBrowserSelection):
                    result = dict(result, browser_text_consent="revoked")
            elif command == "extract-obligations":
                result = self.server.source_obligations.extract(fields["id"])
            elif command == "ask-source":
                result = self.server.source_answers.answer(fields["id"], fields["question"])
            elif command == "profile-find":
                result = ProfileAnswers(PersonalContext(self.server.broker), self.server.runtime).answer(
                    "synthetic.invalid", "demo", fields["as_of"], fields["question"])
            else:
                result = _perform(self.server.broker, command, fields)
            result = self.server._selection_reply(command,result)
        except (BrowserSelectionFault, BrowserReadConsentFault):
            self._json(200, {"status":"rejected", "reason":"browser-selection-refused"})
            return
        except (SelectedTextFault, SelectedCalendarFault) as error:
            self._json(200, {"status":"rejected","reason":"attachment-"+error.reason})
            return
        except (SpeechError, SpeechSessionFault) as error:
            self._json(200, {"status": "rejected", "reason": error.reason, "authority": "audio-only"})
            return
        except (ASRSessionFault, ASRError) as error:
            self._json(200, {"status":"rejected", "reason":"asr-"+error.reason, "authority":"editable-text-only"})
            return
        except TimeFault:
            self._json(200, {"status":"rejected", "reason":"review-time", "authority":"proposal-only"})
            return
        except (ReviewInputFault, DayPlanError) as error:
            self._json(200, {"status":"rejected", "reason":"review-" + error.reason, "authority":"proposal-only"})
            return
        except DaySourceFault as error:
            self._json(200, {"status": "rejected", "reason": str(error), "authority": "proposal-only", "adapter": "synthetic-day"})
            return
        except RuntimeFault as error:
            self._json(200, {"status": "rejected", "reason": str(error), "authority": "text-only"})
            return
        except (Rejected, Busy) as error:
            self._json(200, {"status": "rejected", "reason": str(error), "adapter": "synthetic-only"})
            return
        except (OSError, ValueError):
            self._json(200, {"status": "rejected", "reason": "fixture unavailable", "adapter": "synthetic-only"})
            return
        self._json(200, result)

    def _copies(self, name):
        values = self.headers.get_all(name)
        return values or []

    def _one(self, name):
        values = self._copies(name)
        if len(values) != 1 or not isinstance(values[0], str):
            return None
        return values[0]

    def _upload(self, body, kind="text"):
        try:
            value = _parse_json(body)
            if type(value) is not dict or set(value)!={"id","basename","human_selected","acknowledged","chunks"}:
                raise _Client("fields")
            result = self.server.uploads.admit(value["id"],value["basename"],value["chunks"],
                value["human_selected"],value["acknowledged"],kind)
        except _Client as error:
            self._json(400,{"status":"refused","reason":error.reason});return
        except BrowserSelectionFault:
            self._json(200, {"status":"rejected", "reason":"browser-selection-refused"})
            return
        except (SelectedTextFault, SelectedCalendarFault) as error:
            self._json(200,{"status":"rejected","reason":"attachment-"+error.reason});return
        except (RuntimeFault, Rejected, Busy) as error:
            self._json(200,{"status":"rejected","reason":str(error)});return
        except (OSError, ValueError):
            self._json(200,{"status":"rejected","reason":"attachment-unavailable"});return
        self._json(200,result)

    def _asr_file(self):
        import uuid
        identity = self._one("X-Imperium-ASR-Id")
        epoch = self._one("X-Imperium-ASR-Epoch")
        try:
            if type(identity) is not str or len(identity) != 36 or str(uuid.UUID(identity)) != identity:
                raise ValueError("id")
            if (type(epoch) is not str or not epoch.isascii() or not epoch.isdigit()
                    or len(epoch) > 16 or (len(epoch) > 1 and epoch.startswith("0"))):
                raise ValueError("epoch")
            epoch = int(epoch)
            if self._one("X-Imperium-ASR-Acknowledged") != "local-only":
                raise ValueError("ack")
        except (ValueError, AttributeError):
            self._json(400, {"status":"refused", "reason":"asr-headers"})
            return
        body = self._body(WAV_CAP, raw=True)
        if body is None:
            return
        try:
            result = self.server.asr.recognize(identity, epoch, body)
        except (ASRSessionFault, ASRError) as error:
            self._json(200, {"status":"rejected", "reason":"asr-"+error.reason,
                             "authority":"editable-text-only"})
            return
        except (OSError, ValueError):
            self._json(200, {"status":"rejected", "reason":"asr-unavailable"})
            return
        self._json(200, result)

    def _preview_conversations(self, body):
        with self.server.conversation_review_lock:
            review_key = self.server.conversation_review_key
        digest = hashlib.sha256(body).hexdigest()
        save_fields = self._copies("X-Imperium-Conversation-Save")
        save = self._one("X-Imperium-Conversation-Save")
        index = self._one("X-Imperium-Conversation-Index")
        expected = self._one("X-Imperium-Conversation-Digest")
        offset_fields = self._copies("X-Imperium-Conversation-Offset")
        offset = self._one("X-Imperium-Conversation-Offset") if offset_fields else "0"
        if self._copies("X-Imperium-Conversation-Index") or self._copies("X-Imperium-Conversation-Digest") or offset_fields or save_fields:
            if (len(self._copies("X-Imperium-Conversation-Index")) != 1
                    or len(self._copies("X-Imperium-Conversation-Digest")) != 1
                    or not re.fullmatch(r"[0-9]|[1-4][0-9]", index or "")
                    or not re.fullmatch(r"0|[1-9][0-9]{1,3}", offset or "")
                    or int(offset) % 50
                    or (save_fields and (offset != "0" or not re.fullmatch(r"[a-f0-9]{64}", save or "")))
                    or expected != digest):
                self._json(400, {"status": "refused", "reason": "conversation-selection"})
                return
        try:
            rows = parse_conversation_export(body)
        except ExportFormatError:
            self._json(400, {"status": "refused", "reason": "conversation-format"})
            return
        if index is not None:
            if int(index) >= len(rows):
                self._json(400, {"status": "refused", "reason": "conversation-selection"})
                return
            row = rows[int(index)]
            start = int(offset)
            if start and start >= len(row.messages):
                self._json(400, {"status": "refused", "reason": "conversation-selection"})
                return
            save_proof = save_kind = previous_digest = reviewed_digest = None
            store = RetainedConversations(self.server.broker)
            if start == 0 and 0 < len(row.messages) <= 50:
                try:
                    save_kind, previous_digest, reviewed_digest = store.retention_review(row)
                    if save_kind in {"retained", "already-retained", "extended"}:
                        proof_input = f"{digest}:{index}:{save_kind}:{previous_digest or '-'}".encode("ascii")
                        save_proof = hmac.new(review_key, proof_input, hashlib.sha256).hexdigest()
                except (ConversationRetentionError, Busy, Rejected, OSError, sqlite3.Error):
                    pass
            if save_fields:
                try:
                    with self.server.conversation_review_lock:
                        if (self.server.conversation_review_key != review_key or save_proof is None
                                or not secrets.compare_digest(save, save_proof)):
                            raise ConversationRetentionError("Current review required.")
                        status = store.retain(row, reviewed_digest=reviewed_digest, human_confirmed=True,
                                              previous_digest=previous_digest)
                except (ConversationRetentionError, Busy, Rejected, OSError, sqlite3.Error):
                    self._json(409, {"status": "refused", "reason": "conversation-save"})
                    return
                self._json(200, {"status": status})
                return
            self._json(200, {
                "status": "conversation-review",
                "save_proof": save_proof,
                "save_kind": save_kind,
                "offset": start,
                "message_count": len(row.messages),
                "messages": [
                    {"role": msg.role, "created_at": msg.created_at,
                     "text": msg.text[:2000], "truncated": len(msg.text) > 2000}
                    for msg in row.messages[start:start + 50]
                ],
            })
            return
        self._json(200, {
            "status": "conversation-preview",
            "digest": digest,
            "count": len(rows),
            "conversations": [
                {"title": (row.title or "Untitled conversation")[:200], "created_at": row.created_at,
                 "message_count": len(row.messages)}
                for row in rows[:50]
            ],
        })

    def _body(self, cap=BODY_CAP, raw=False):
        length = _canonical_length(self._one("Content-Length"),cap)
        if length is None or (raw and length == 0):
            self._json(400, {"status": "refused", "reason": "body-size"})
            return None
        try:
            data = self.rfile.read(length)
        except (socket.timeout, TimeoutError):
            # Python 3.9 raises socket.timeout, which is not TimeoutError.
            # Python 3.10 made socket.timeout an alias of TimeoutError.
            self._json(400, {"status": "refused", "reason": "body-size"})
            return None
        if len(data) != length:
            self._json(400, {"status": "refused", "reason": "body-size"})
            return None
        if raw:
            return data
        try:
            return data.decode("utf-8")
        except UnicodeDecodeError:
            self._json(400, {"status": "refused", "reason": "json"})
            return None

    def _json(self, status, payload):
        encoded = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self._bytes(status, encoded, "application/json; charset=utf-8")

    def _bytes(self, status, payload, content_type, length=None):
        body = payload if length is None else b""
        size = len(payload) if length is None else length
        self.send_response(status)
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", CSP)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(size))
        self.send_header("Connection", "close")
        self.end_headers()
        if body and self.command != "HEAD":
            self.wfile.write(body)


class _Client(Exception):
    def __init__(self, reason):
        self.reason = reason


def _allow(payload):
    if not isinstance(payload, dict) or any(not isinstance(key, str) for key in payload):
        raise _Client("json")
    command = payload.get("cmd")
    if not isinstance(command, str) or command not in COMMANDS:
        raise _Client("command")
    spec = COMMANDS[command]
    if command == "tracked-goal-create":
        spec = {**spec, **{name: "str" for name in ("criteria", "target_date") if name in payload}}
    if set(payload) != {"cmd", *spec}:
        raise _Client("fields")
    fields = {}
    for name, kind in spec.items():
        value = payload[name]
        if kind == "str":
            if not isinstance(value, str):
                raise _Client("type")
        elif kind == "bool":
            if type(value) is not bool:
                raise _Client("type")
        elif kind == "int":
            if type(value) is not int:
                raise _Client("type")
        elif kind == "capability":
            if type(value) is not str or value not in CAPABILITIES:
                raise _Client("type")
        elif kind == "object":
            if type(value) is not dict:
                raise _Client("type")
        elif kind == "ids":
            if type(value) is not list or len(value) > 100 or any(type(item) is not str for item in value):
                raise _Client("type")
        else:
            raise _Client("type")
        fields[name] = value
    if command == "prepare" and not 1 <= fields["valid_seconds"] <= 86400:
        raise _Client("type")
    return command, fields


def _perform(broker, command, fields):
    if command == "tracked-goals-list":
        return broker.tracked_goals()
    if command == "tracked-goal-create":
        return broker.tracked_goals(**fields)
    if command in {"tracked-goal-transition", "tracked-goal-criteria", "tracked-goal-details",
                   "tracked-goal-milestone-add", "tracked-goal-milestone-check",
                   "tracked-goal-milestone-rename", "tracked-goal-milestone-remove", "tracked-goal-dependency"}:
        return broker.tracked_goals(update=fields)
    if command == "chat-appearance-set":
        return broker.set_chat_appearance(fields["theme"])
    if command.startswith("review-"):
        reviewed = ReviewedObligations(broker)
        if command == "review-admit":
            return reviewed.admit(fields["review_id"], fields["citation"], fields["quote"], fields["human"])
        if command == "review-inspect":
            return reviewed.inspect(fields["limit"])
        if command == "review-read":
            return reviewed.read(fields["ids"])
        if command == "review-forget":
            return reviewed.forget(fields["id"])
        if command == "review-response-resolve":
            return reviewed.resolve_response(fields["id"],fields["source_sha256"],fields["generation"],fields["store_epoch"],
                                             human_confirmed=fields["human_confirmed"])
        if command in ("review-followup-set","review-followup-remove"):
            binding = (fields["id"],fields["source_sha256"],fields["generation"],fields["store_epoch"])
            if command == "review-followup-set":
                return reviewed.set_followup(*binding,fields["day"],fields["zone"],human_confirmed=fields["human_confirmed"])
            return reviewed.remove_followup(*binding,human_confirmed=fields["human_confirmed"])
        if command == "review-decision-prepare":
            return reviewed.prepare_decision(fields["id"],fields["source_sha256"],fields["generation"])
        if command in ("review-decision-save","review-decision-revise"):
            return reviewed.save_decision(fields["id"],fields["source_sha256"],fields["generation"],
                                          fields["store_epoch"],fields["decision"],human_confirmed=fields["human_confirmed"],
                                          supersedes=fields.get("supersedes"))
        if command == "review-decision-candidates":
            return reviewed.decision_candidates(fields["id"],fields["source_sha256"],fields["generation"],fields["store_epoch"])
        if command == "review-decision-list":
            return reviewed.list_decisions()
        if command == "review-decision-forget":
            return reviewed.forget_decision(fields["id"],fields["store_epoch"],human_confirmed=fields["human_confirmed"])
        if command == "review-propose":
            return reviewed.propose(fields["ids"], fields["now"], fields["until"])
    if command == "local-memory-save":
        return LocalUserMemory(broker).save(fields["kind"], fields["text"])
    if command == "local-memory-replace":
        return LocalUserMemory(broker).replace(fields["id"], fields["store_epoch"], fields["kind"], fields["text"], fields["new_text"])
    if command == "local-memory-preference-history":
        return LocalUserMemory(broker).preference_history(fields["id"], fields["store_epoch"], fields["kind"], fields["text"])
    if command == "local-memory-list":
        return LocalUserMemory(broker).read()
    if command == "professor-email-signoff-correct":
        return LocalUserMemory(broker).correct_professor_email_signoff(
            fields["id"], fields["store_epoch"], fields["text"], fields["new_text"])
    if command == "professor-email-signoff-preferences":
        return LocalUserMemory(broker).professor_email_signoff_preferences()
    if command == "professor-email-signoff":
        return LocalUserMemory(broker).professor_email_signoff()
    if command == "local-memory-forget":
        return LocalUserMemory(broker).forget(fields["id"], fields["store_epoch"], fields["kind"], fields["text"])
    if command.startswith("profile-"):
        context = PersonalContext(broker)
        host, account, grant_id = "synthetic.invalid", "demo", "synthetic-profile"
        if command == "profile-open":
            return broker.grant(grant_id, "profile-fixture", reuse_active=True)
        if command == "profile-list":
            rows = context.applicable(host, account, fields["as_of"])
            return {"status": "profile", "rows": rows, "account_scope": "synthetic.invalid/demo", "authority": "context-only"}
        if command == "profile-forget":
            return context.forget(host, account, fields["id"])
        if command == "profile-author":
            return context.author(host, account, grant_id, fields["kind"], fields["subject"], fields["text"],
                                  fields["valid_from"] or None, fields["valid_until"] or None,
                                  fields["supersedes"] or None)

    if command == "status":
        return broker.status()
    if command == "inspect":
        return broker.inspect_state()
    if command == "demo":
        return demo(broker)
    if command == "recall":
        return broker.recall()
    if command == "check":
        return check_scalar(fields["value"])
    if command == "grant":
        return broker.grant(fields["id"], fields["capability"])
    if command == "revoke":
        return broker.revoke(fields["id"])
    if command == "forget":
        return broker.forget(fields["id"])
    if command == "show":
        return broker.show(fields["id"])
    if command == "admit":
        return broker.admit(fields["id"])
    if command == "issue":
        return broker.issue(fields["id"])
    if command == "reconcile":
        return broker.reconcile(fields["id"])
    if command == "plan":
        return broker.plan(fields["id"])
    if command == "remember":
        broker.remember(fields["id"], fields["value"], fields["grant"])
        return {"id": fields["id"], "state": "stored", "adapter": "synthetic-memory"}
    if command == "load-obligation-fixture":
        broker.register_source("fixture:obligations", (FIXTURE.parent / "obligations.txt").read_bytes(), "synthetic-v1", "obligations")
        return {"source": "fixture:obligations", "revision": "synthetic-v1", "adapter": "synthetic"}
    if command == "load-day-fixture":
        broker.register_source("fixture:day", DAY_FIXTURE.read_bytes(), "synthetic-v1", "day")
        return {"source": "fixture:day", "revision": "synthetic-v1", "adapter": "synthetic"}
    if command == "plan-day":
        return SourceDayPlanner(broker).propose(fields["id"])
    if command == "load-syllabus":
        broker.register_source("fixture:syllabus", FIXTURE.read_bytes(), "v1", "syllabus")
        return {"source": "fixture:syllabus", "revision": "v1", "adapter": "synthetic"}
    if command == "prepare":
        intent = {name: fields[name] for name in ("venue", "date", "time", "timezone", "party_size")}
        return broker.prepare(intent, fields["grant"], time.time() + fields["valid_seconds"])
    raise _Client("command")


def _canonical_length(raw, cap=BODY_CAP):
    """Accept one canonical decimal length before calling int.

    A long digit string is refused here. Integer conversion has its own digit
    limit and would raise before the body cap could apply.
    """
    if type(raw) is not str or not raw.isascii() or not raw.isdigit():
        return None
    if len(raw) > len(str(cap)) or (len(raw) > 1 and raw.startswith("0")):
        return None
    length = int(raw)
    if length > cap:
        return None
    return length


def _origin_target(path):
    """Admit only an origin-form request target that is already an exact path."""
    if type(path) is not str or path not in {*ASSETS, '/_imperium/ready', "/api", "/api/selected-text", "/api/selected-calendar", "/api/selected-message", "/api/selected-canvas", "/api/selected-canvas-courses", "/api/selected-canvas-roster", "/api/asr-file", "/api/conversation-preview"}:
        return None
    return path


def _parse_json(text):
    """Closed JSON subset. Duplicate keys, lone surrogates, and deep values never reach the broker."""
    if type(text) is not str:
        raise _Client("json")
    parser = _Json(text)
    value = parser.value()
    parser.skip()
    if parser.index != parser.length:
        raise _Client("json")
    return value


class _Json:
    def __init__(self, text):
        self.text = text
        self.length = len(text)
        self.index = 0
        self.depth = 0

    def value(self):
        self.skip()
        if self.index >= self.length:
            raise _Client("json")
        char = self.text[self.index]
        if char == "{":
            return self.object()
        if char == "[":
            return self.array()
        if char == '"':
            return self.string()
        if char == "t":
            return self.literal("true", True)
        if char == "f":
            return self.literal("false", False)
        if char == "n":
            return self.literal("null", None)
        if char == "-" or char.isascii() and char.isdigit():
            return self.number()
        raise _Client("json")

    def object(self):
        self._enter()
        self.index += 1
        result = {}
        self.skip()
        if self._peek("}"):
            self.index += 1
            self.depth -= 1
            return result
        while True:
            self.skip()
            if self.index >= self.length or self.text[self.index] != '"':
                raise _Client("json")
            key = self.string()
            self.skip()
            if not self._peek(":"):
                raise _Client("json")
            self.index += 1
            if key in result:
                raise _Client("json")
            result[key] = self.value()
            self.skip()
            if self._peek("}"):
                self.index += 1
                self.depth -= 1
                return result
            if not self._peek(","):
                raise _Client("json")
            self.index += 1

    def array(self):
        self._enter()
        self.index += 1
        result = []
        self.skip()
        if self._peek("]"):
            self.index += 1
            self.depth -= 1
            return result
        while True:
            result.append(self.value())
            self.skip()
            if self._peek("]"):
                self.index += 1
                self.depth -= 1
                return result
            if not self._peek(","):
                raise _Client("json")
            self.index += 1

    def string(self):
        self.index += 1
        chars = []
        pending = None
        while self.index < self.length:
            char = self.text[self.index]
            self.index += 1
            if char == '"':
                if pending is not None:
                    raise _Client("json")
                value = "".join(chars)
                try:
                    value.encode("utf-8")
                except UnicodeEncodeError:
                    raise _Client("json") from None
                return value
            if char == "\\":
                pending = self._escape(chars, pending)
                continue
            if ord(char) < 0x20 or pending is not None:
                raise _Client("json")
            self._push(chars, char)
        raise _Client("json")

    def number(self):
        start = self.index
        if self.text[self.index] == "-":
            self.index += 1
        if self.index >= self.length or not self.text[self.index].isascii() or not self.text[self.index].isdigit():
            raise _Client("json")
        if self.text[self.index] == "0":
            self.index += 1
        else:
            while self.index < self.length and self.text[self.index].isascii() and self.text[self.index].isdigit():
                self.index += 1
        if self.index < self.length and self.text[self.index] in ".eE+":
            raise _Client("json")
        token = self.text[start:self.index]
        digits = token[1:] if token.startswith("-") else token
        if not digits or len(digits) > INT_DIGITS or len(digits) > 1 and digits.startswith("0"):
            raise _Client("json")
        return int(token)

    def literal(self, text, value):
        if self.text[self.index:self.index + len(text)] != text:
            raise _Client("json")
        self.index += len(text)
        return value

    def skip(self):
        while self.index < self.length and self.text[self.index] in " \t\r\n":
            self.index += 1

    def _enter(self):
        self.depth += 1
        if self.depth > MAX_JSON_DEPTH:
            raise _Client("json")

    def _peek(self, char):
        return self.index < self.length and self.text[self.index] == char

    def _push(self, chars, char):
        if len(chars) >= STRING_CAP:
            raise _Client("json")
        chars.append(char)

    def _escape(self, chars, pending):
        if self.index >= self.length:
            raise _Client("json")
        char = self.text[self.index]
        self.index += 1
        simple = {"\"": "\"", "\\": "\\", "/": "/", "b": "\b", "f": "\f", "n": "\n", "r": "\r", "t": "\t"}
        if char in simple:
            if pending is not None:
                raise _Client("json")
            self._push(chars, simple[char])
            return None
        if char != "u":
            raise _Client("json")
        unit = self._hex_unit()
        if 0xD800 <= unit <= 0xDBFF:
            if pending is not None:
                raise _Client("json")
            return unit
        if 0xDC00 <= unit <= 0xDFFF:
            if pending is None:
                raise _Client("json")
            point = 0x10000 + ((pending - 0xD800) << 10) + (unit - 0xDC00)
            self._push(chars, chr(point))
            return None
        if pending is not None:
            raise _Client("json")
        self._push(chars, chr(unit))
        return None

    def _hex_unit(self):
        hex_digits = self.text[self.index:self.index + 4]
        if len(hex_digits) != 4 or not all(char in "0123456789abcdefABCDEF" for char in hex_digits):
            raise _Client("json")
        self.index += 4
        return int(hex_digits, 16)


def _refuse_busy(request):
    body = b'{"status":"refused","reason":"busy"}'
    message = (
        b"HTTP/1.1 503 Service Unavailable\r\n"
        b"Cache-Control: no-store\r\n"
        b"Content-Type: application/json; charset=utf-8\r\n"
        b"Content-Length: " + str(len(body)).encode("ascii") + b"\r\n"
        b"Connection: close\r\n\r\n" + body
    )
    try:
        request.sendall(message)
    except OSError:
        return


def _html_escape(value):
    return value.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


def main(argv=None):
    parser = argparse.ArgumentParser(description="Imperium local synthetic browser shell")
    parser.add_argument("--port", type=int, default=0)
    parser.add_argument("--state", type=Path, default=Path(__file__).resolve().parent.parent / ".state")
    parser.add_argument("--gmail-sender", help="Address of the authorized Gmail sender")
    parser.add_argument("--gmail-token-fd", type=int, help="Inherited descriptor with a Gmail OAuth access token")
    args = parser.parse_args(argv)
    if (args.gmail_sender is None) != (args.gmail_token_fd is None):
        parser.error("Gmail sender and token descriptor must be supplied together")
    gmail_provider = None
    if args.gmail_token_fd is not None:
        if args.gmail_token_fd < 3:
            parser.error("Gmail token requires a dedicated descriptor")
        try:
            with os.fdopen(args.gmail_token_fd, "rb") as credential:
                raw = credential.read(4098)
            gmail_provider = GmailProvider(args.gmail_sender, raw.removesuffix(b"\n").decode("ascii"))
        except (OSError, ValueError):
            parser.error("invalid Gmail credential or sender")
    server = create_server(args.state, args.port, gmail_provider=gmail_provider)
    print(service_url(server), flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        return 0
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
