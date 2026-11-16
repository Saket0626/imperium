"""Paired startup plus an unconfigured private auth-channel component.

No import-time listener, native presenter, account connection or Chrome setup.
The channel requires explicit owned descriptors and publisher configuration.
"""
import argparse
import base64
from contextlib import contextmanager
from dataclasses import dataclass
import os
import secrets
import signal
import sqlite3
import stat
import sys
from pathlib import Path
from typing import Optional

from .canvas_connection_setup import INSTRUCTOR_DISCOVERY_SCOPES
from .native_bridge_service import NativeService
from .native_configuration import PublishedConfiguration
from .web import create_server, service_url
from .runtime import RuntimeFault, LocalRuntime
from .scoped_browser_selection import ScopedBrowserSelection
from .selection_wire import SelectionReceiver


class PairedApplication:
    def __init__(self, state, port, extension_id, config_directory, source_origin=None, readiness_key=None,
                 inference_assets=None, inference_manifest=None, *, auth_socket=None, auth_epoch=None, canvas_client=None,
                 gmail_client_id=None, protected_lease=None, gmail_protected_lease=None, calendar_client_id=None,
                 inbox_client_id=None, pdf_socket=None, texting_channel=None, messages_origin_current=None,
                 messages_professor_claim=None, messages_professor_outcome=None, messages_route_control=None, lead_review_control=None,
                 messages_conversation=None, messages_route=None, messages_factory=None, messages_professor_release=None,
                 voice_handoff=None, messages_attach=None, workspace_authorization=None, discord_application_id=None, discord_oauth_enabled=False, discord_signed_installation=False):
        self.publication = self.service = self.server = self.auth_control = None
        self.auth_cleanup = None
        self._unadopted_auth_socket = None
        self._messages_detach = None
        self._pdf_lease = None
        self._messages_conversation = self._voice_worker = self._voice_speech = self._voice_consent = None
        if pdf_socket is not None:
            if auth_socket is None or canvas_client is None:raise RuntimeFault("native-pdf-configuration")
        if not Path(state).is_absolute() or '..' in Path(state).parts:
            raise RuntimeFault('native-state-directory')
        inference={}
        if inference_assets is not None or inference_manifest is not None:
            # Validate fixed launch configuration before publishing/creating state.
            LocalRuntime(inference_assets,inference_manifest)
            inference=dict(inference_assets=inference_assets,inference_manifest=inference_manifest)
        if protected_lease is not None and (auth_socket is None or canvas_client is None or not callable(protected_lease)):
            raise RuntimeFault('native-auth-configuration')
        if gmail_protected_lease is not None and (auth_socket is None or gmail_client_id is None
                                                 or not callable(gmail_protected_lease)):
            raise RuntimeFault('native-auth-configuration')
        if workspace_authorization is not None:
            from .gmail_authorization import GoogleWorkspaceAuthorization

            if auth_socket is None or type(workspace_authorization) is not GoogleWorkspaceAuthorization:
                raise RuntimeFault('native-auth-configuration')
        messages_calendar_request = None
        configured_messages = any(value is not None for value in (
            messages_conversation, messages_route, messages_factory,
        ))
        if messages_attach is not None and (messages_factory is None or not callable(messages_attach)):
            raise RuntimeFault('native-auth-configuration')
        if configured_messages:
            # The development worker is excluded from the frozen release payload.
            from .messages_conversation import MessagesConversation, MessagesRoute
            if (auth_socket is None or type(messages_route) is not MessagesRoute
                    or (messages_factory is None and (
                        type(messages_conversation) is not MessagesConversation
                        or not messages_conversation.bound_to(messages_route, state)))
                    or (messages_factory is not None and (
                        not callable(messages_factory) or messages_conversation is not None))
                    or any(callback is not None for callback in (
                        messages_origin_current, messages_professor_claim,
                        messages_professor_outcome, messages_route_control, messages_professor_release,
                    ))):
                raise RuntimeFault('native-auth-configuration')
        if voice_handoff is not None:
            from .voice_calls import MessagesVoiceConfig
            if not configured_messages or type(voice_handoff) is not MessagesVoiceConfig:
                raise RuntimeFault('native-auth-configuration')
            if (messages_conversation is not None and not messages_conversation.matches_voice_scope(
                    messages_route, (voice_handoff.route.profile, voice_handoff.route.business))):
                raise RuntimeFault('native-auth-configuration')
        if messages_origin_current is not None and (auth_socket is None or canvas_client is None
                                                    or not callable(messages_origin_current)):
            raise RuntimeFault('native-auth-configuration')
        if messages_professor_claim is not None and (messages_origin_current is None
                                                     or not callable(messages_professor_claim)):
            raise RuntimeFault('native-auth-configuration')
        if messages_professor_outcome is not None and (messages_origin_current is None
                                                       or not callable(messages_professor_outcome)):
            raise RuntimeFault('native-auth-configuration')
        if messages_professor_release is not None and (messages_professor_claim is None
                                                        or not callable(messages_professor_release)):
            raise RuntimeFault('native-auth-configuration')
        if messages_route_control is not None and (auth_socket is None
                or type(messages_route_control) is not tuple or len(messages_route_control) != 3
                or not all(map(callable, messages_route_control))):
            raise RuntimeFault('native-auth-configuration')
        if lead_review_control is not None and (auth_socket is None or type(lead_review_control) is not tuple
                or len(lead_review_control) != 2 or not all(map(callable, lead_review_control))):
            raise RuntimeFault('native-auth-configuration')
        server_options = dict(inference)
        if texting_channel is not None:
            server_options['texting_channel'] = texting_channel
        google_configured = any(value is not None for value in (gmail_client_id, calendar_client_id, inbox_client_id, workspace_authorization))
        standalone_control = (google_configured or texting_channel is not None or configured_messages
                              or messages_route_control is not None or lead_review_control is not None)
        if any(value is not None for value in (auth_socket, auth_epoch, canvas_client)) or standalone_control:
            if auth_socket is None or auth_epoch is None or (canvas_client is None and not standalone_control):
                raise RuntimeFault('native-auth-configuration')
            _control_socket(auth_socket,auth_epoch,canvas_client, gmail_only=standalone_control)
            self._unadopted_auth_socket = auth_socket
        self._messages_conversation = messages_conversation
        try:
            if messages_factory is not None:
                workspace = Path(state)
                if workspace.resolve() != workspace:
                    raise RuntimeFault('native-state-directory')
                workspace.mkdir(mode=0o700, exist_ok=True)
                info = workspace.stat()
                if info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) != 0o700:
                    raise RuntimeFault('native-state-directory')
            if pdf_socket is not None:self._pdf_lease=CanvasPDFLeaseReceiver(pdf_socket,auth_epoch,canvas_client)
            self.publication = PublishedConfiguration(config_directory)
            if source_origin is None:
                self.service = NativeService(extension_id)
                self.server = create_server(state, port, native_service=self.service, readiness_key=readiness_key,**server_options)
            else:
                self.server = create_server(state, port, readiness_key=readiness_key, browser_selection_factory=
                    lambda broker:ScopedBrowserSelection(broker, source_origin),**server_options)
                receiver = SelectionReceiver('chrome-extension://' + extension_id + '/',self.server.browser_selections)
                self.service = NativeService(extension_id, selection_receiver=receiver)
                self.server._attach_native_service(self.service)
            if configured_messages:
                if messages_factory is not None:
                    messages_conversation = messages_factory(Path(state), self.server.runtime)
                    if (type(messages_conversation) is not MessagesConversation
                            or not messages_conversation.bound_to(messages_route, state)
                            or not messages_conversation.uses_runtime(self.server.runtime)):
                        if type(messages_conversation) is MessagesConversation:
                            messages_conversation.close()
                        raise RuntimeFault('native-auth-configuration')
                    self._messages_conversation = messages_conversation
                if voice_handoff is not None:
                    from .speech_session import SpeechSession
                    self._voice_speech = SpeechSession()
                    try:
                        self._voice_worker, self._voice_consent = voice_handoff.open(
                            Path(state), messages_route, messages_conversation, self._voice_speech)
                    except (ValueError, OSError) as error:
                        raise RuntimeFault('native-auth-configuration') from error
                messages_route_control = (
                    messages_conversation.route_status, messages_conversation.resume_after_opt_out,
                    messages_conversation.pause_route,
                )
                if calendar_client_id is not None or (
                        workspace_authorization is not None
                        and 'calendar-read' in workspace_authorization.requested_purposes):
                    messages_calendar_request = messages_conversation.pending_calendar_request
                if (canvas_client is not None and INSTRUCTOR_DISCOVERY_SCOPES.issubset(canvas_client.scopes)
                        and (gmail_client_id is not None or (
                            workspace_authorization is not None
                            and 'gmail-send' in workspace_authorization.requested_purposes))):
                    messages_origin_current = messages_conversation.professor_origin_current
                    messages_professor_claim = messages_conversation.claim_pending_professor_review
                    messages_professor_release = messages_conversation.release_professor_claim
                    messages_professor_outcome = messages_conversation.publish_professor_outcome
                messages_conversation.limit_owned_reviews(
                    professor=messages_professor_claim is not None,
                    calendar=messages_calendar_request is not None,
                )
            if discord_application_id is not None:
                from .discord_install import user_install_url
                self.server.discord_install_url = user_install_url(discord_application_id)
                self.server.discord_oauth_enabled = discord_oauth_enabled
                self.server.discord_signed_installation = discord_signed_installation
            self.server.native_text_replies = texting_channel is not None
            self.server.native_canvas_options = readiness_key is not None or canvas_client is not None
            self.server.canvas_publisher_client = canvas_client
            self.server.native_setup_accounts = tuple(name for name, enabled in (
                ('canvas', canvas_client is not None), ('gmail', gmail_client_id is not None),
                ('gmail-saved', gmail_protected_lease is not None), ('google-calendar', calendar_client_id is not None),
                ('gmail-inbox', inbox_client_id is not None),
                ('google-workspace', workspace_authorization is not None),
                ('workspace-gmail-inbox', workspace_authorization is not None
                 and 'gmail-inbox' in workspace_authorization.requested_purposes),
                ('workspace-calendar-read', workspace_authorization is not None
                 and 'calendar-read' in workspace_authorization.requested_purposes),
                ('workspace-gmail-send', canvas_client is not None and workspace_authorization is not None
                 and 'gmail-send' in workspace_authorization.requested_purposes),
                ('workspace-consent-gmail-send', canvas_client is None and workspace_authorization is not None
                 and 'gmail-send' in workspace_authorization.requested_purposes),
                ('sms', texting_channel is not None and texting_channel.supports_phone_link),
                ('messages-professor', messages_professor_claim is not None),
                ('messages-route', messages_route_control is not None),
                ('messages-voice', self._voice_consent is not None),
                ('messages-calendar', messages_calendar_request is not None),
                ('lead-review', lead_review_control is not None)) if enabled)
            if auth_socket is not None:
                self.auth_control = CanvasAuthControlService(auth_socket,auth_epoch,canvas_client,broker=self.server.broker,
                    runtime=self.server.runtime, gmail_client_id=gmail_client_id, protected_lease=protected_lease,
                    gmail_protected_lease=gmail_protected_lease, calendar_client_id=calendar_client_id,
                    inbox_client_id=inbox_client_id, pdf_lease=self._pdf_lease, planning_agent=self.server.agent,
                    texting_channel=texting_channel, messages_origin_current=messages_origin_current,
                    messages_professor_claim=messages_professor_claim, messages_professor_outcome=messages_professor_outcome,
                    messages_route_control=messages_route_control, lead_review_control=lead_review_control,
                    messages_professor_release=messages_professor_release,
                    messages_calendar_request=messages_calendar_request, messages_voice_consent=self._voice_consent,
                    messages_calendar_worker=messages_conversation if messages_calendar_request else None,
                    workspace_authorization=workspace_authorization)
                self._unadopted_auth_socket = None
                self.server.canvas_auth = self.auth_control._auth
                self.server.canvas_assignment_store = self.auth_control._assignment_store
                self.server.canvas_tutoring = self.auth_control._tutoring
            self.publication.publish(self.service.configuration())
            if messages_attach is not None:
                detach = messages_attach(messages_conversation)
                if not callable(detach):
                    raise RuntimeFault('native-auth-configuration')
                self._messages_detach = detach
        except BaseException:
            self.close()
            raise

    def receive_voice(self, ingress):
        worker = self._voice_worker
        return worker.receive(ingress) if worker is not None else "refused"

    def review_voice_handoff(self, expires_at):
        return self._voice_consent.review(expires_at) if self._voice_consent is not None else None

    def approve_voice_handoff(self, review, *, human_confirmed):
        return self._voice_consent is not None and self._voice_consent.approve(
            review, human_confirmed=human_confirmed)

    def revoke_voice_handoff(self, *, human_confirmed):
        return self._voice_consent is not None and self._voice_consent.revoke(human_confirmed=human_confirmed)

    def close(self):
        if self._voice_consent is not None:
            self._voice_consent.close()
            self._voice_consent = None
        if self._voice_worker is not None:
            self._voice_worker.close()
            self._voice_worker = None
        if self._voice_speech is not None:
            self._voice_speech.close()
            self._voice_speech = None
        if self._messages_conversation is not None:
            self._messages_conversation.close()
            self._messages_conversation = None
        server, service, publication, auth = self.server, self.service, self.publication, self.auth_control
        raw = self._unadopted_auth_socket
        if self._pdf_lease is not None:self._pdf_lease.close();self._pdf_lease=None
        self.server = self.service = self.publication = self.auth_control = self._unadopted_auth_socket = None
        try:
            detach, self._messages_detach = self._messages_detach, None
            if detach is not None:
                detach()
        finally:
            self._close_owned_resources(auth, raw, server, service, publication)

    def _close_owned_resources(self, auth, raw, server, service, publication):
        try:
            if auth is not None:
                self.auth_cleanup = auth.close()
            elif raw is not None:
                raw.close()
        finally:
            try:
                if server is not None: server.server_close()
            finally:
                try:
                    if service is not None: service.close()
                finally:
                    if publication is not None: publication.close()


def main(argv=None, *, publisher_client=None, gmail_client_id=None, protected_enabled=False, calendar_client_id=None, inbox_client_id=None, canvas_catalog=None, pdf_enabled=False, texting_factory=None, sms_pilot_sha256=None,
         messages_factory=None, messages_route=None, messages_attach=None, workspace_publisher=None, discord_application_id=None, discord_oauth_enabled=False, discord_signed_installation=False):
    parser = argparse.ArgumentParser(description='Explicit local paired navigation server; no Chrome setup')
    parser.add_argument('--state', required=True)
    parser.add_argument('--extension-id', required=True)
    parser.add_argument('--config-directory', required=True)
    parser.add_argument('--port', type=int, default=0)
    parser.add_argument('--source-origin', help='Opt-in selected-text origin; local consent starts disabled')
    parser.add_argument('--inference-assets', help='Reviewed fixed local asset root; never an HTTP option')
    parser.add_argument('--inference-manifest', help='Reviewed fixed runtime manifest; never an HTTP option')
    parser.add_argument('--owned-readiness', action='store_true', help='Read exactly32 launch-proof bytes from closed stdin')
    parser.add_argument('--owned-auth-fd', type=int, help='Internal inherited connected UNIX descriptor; not a user setting')
    parser.add_argument('--owned-storage-fd', type=int, help=argparse.SUPPRESS)
    parser.add_argument('--owned-pdf-fd', type=int, help=argparse.SUPPRESS)
    parser.add_argument('--owned-sms-fd', type=int, help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    app = None
    auth_socket = storage_socket = pdf_socket = sms_socket = None
    def terminate(signum, frame):
        raise KeyboardInterrupt()
    previous = signal.signal(signal.SIGTERM, terminate)
    previous_int = signal.getsignal(signal.SIGINT)
    result = 0
    try:
        options = {'source_origin':args.source_origin} if args.source_origin is not None else {}
        if args.inference_assets is not None or args.inference_manifest is not None:
            options.update(inference_assets=args.inference_assets,inference_manifest=args.inference_manifest)
        if args.owned_readiness:
            key=sys.stdin.buffer.read(33)
            if len(key)!=32:raise ValueError('readiness framing')
            options['readiness_key']=key
        catalog = None
        if canvas_catalog is not None:
            from .canvas_institution_catalog import InstitutionCatalog
            from .source_release import _read
            path, pin = canvas_catalog
            catalog = InstitutionCatalog.from_pinned_bytes(_read(Path(path)), pin)
        messages_digest = None
        if any(value is not None for value in (messages_factory, messages_route, messages_attach)):
            from .messages_conversation import messages_route_digest
            if (not callable(messages_factory) or args.owned_auth_fd is None
                    or (messages_attach is not None and not callable(messages_attach))
                    or any(value is not None for value in (
                        calendar_client_id, inbox_client_id,
                        texting_factory, sms_pilot_sha256, args.owned_sms_fd,
                        args.owned_storage_fd, args.owned_pdf_fd,
                    ))):
                raise ValueError('Messages pilot configuration')
            if catalog is not None and (workspace_publisher is None or publisher_client is not None):
                raise ValueError('Messages catalog professor configuration')
            if workspace_publisher is None and (publisher_client is None) != (gmail_client_id is None):
                raise ValueError('Messages professor pilot configuration')
            messages_digest = messages_route_digest(messages_route)
        if args.owned_storage_fd is not None and (
                protected_enabled is not True or args.owned_auth_fd is None
                or args.owned_storage_fd < 3 or args.owned_storage_fd == args.owned_auth_fd
                or (type(publisher_client) is not CanvasPublicClient and gmail_client_id is None and catalog is None)):
            raise ValueError('storage descriptor')
        if args.owned_sms_fd is not None:
            if (sms_pilot_sha256 is None or texting_factory is not None or args.owned_auth_fd is None
                    or args.owned_sms_fd < 3 or args.owned_sms_fd in
                    (args.owned_auth_fd, args.owned_storage_fd, args.owned_pdf_fd)):
                raise ValueError('SMS pilot descriptor')
            sms_socket = socket.socket(fileno=args.owned_sms_fd)
            relay = _SmsRelayClient(sms_socket, sms_pilot_sha256)
            texting_factory = relay.channel
        if sms_pilot_sha256 is not None and (texting_factory is None or type(sms_pilot_sha256) is not str
                                             or not re.fullmatch('[a-f0-9]{64}', sms_pilot_sha256)):
            raise ValueError('SMS pilot pin')
        if texting_factory is not None and (not callable(texting_factory) or args.owned_auth_fd is None):
            raise ValueError('SMS owner descriptor')
        if workspace_publisher is not None:
            from .source_setup import review_workspace_publisher
            from .gmail_authorization import GoogleWorkspaceAuthorization
            workspace_publisher = review_workspace_publisher(workspace_publisher)
            if any(value is not None for value in (
                    gmail_client_id, calendar_client_id, inbox_client_id,
                    texting_factory)):
                raise ValueError('Workspace publisher conflicts with another account channel')
            if messages_digest is not None:
                calendar_only = publisher_client is None and catalog is None
                if calendar_only and not _messages_calendar_only_workspace(workspace_publisher):
                    raise ValueError('Messages Workspace Calendar configuration')
                if not calendar_only and 'gmail-send' not in workspace_publisher['purposes']:
                    raise ValueError('Messages Workspace professor configuration')
        if args.owned_auth_fd is not None:
            if (not args.owned_readiness or args.owned_auth_fd < 3
                    or all(value is None for value in (publisher_client, gmail_client_id, calendar_client_id, inbox_client_id, catalog, texting_factory, messages_factory, workspace_publisher))
                    or (publisher_client is not None and type(publisher_client) is not CanvasPublicClient)):
                raise ValueError('auth descriptor')
            auth_socket = socket.socket(fileno=args.owned_auth_fd)
            epoch,client = _read_auth_initialization(auth_socket,
                gmail_only_client_id=gmail_client_id if publisher_client is None or inbox_client_id is not None else None,
                calendar_client_id=calendar_client_id if publisher_client is None or inbox_client_id is not None else None,
                inbox_client_id=inbox_client_id, catalog=catalog, sms_enabled=texting_factory is not None,
                sms_pilot_sha256=sms_pilot_sha256, messages_digest=messages_digest, workspace_publisher=workspace_publisher,
                messages_professor_client_id=gmail_client_id if messages_digest and publisher_client is not None else None)
            if catalog is None and client != publisher_client: raise ValueError('publisher mismatch')
            if messages_digest is not None and client is not None:
                if not INSTRUCTOR_DISCOVERY_SCOPES.issubset(client.scopes):
                    raise ValueError('Messages professor instructor scopes')
            options.update(auth_socket=auth_socket,auth_epoch=epoch,canvas_client=client, gmail_client_id=gmail_client_id, calendar_client_id=calendar_client_id, inbox_client_id=inbox_client_id)
            if workspace_publisher is not None:
                options['workspace_authorization'] = GoogleWorkspaceAuthorization(
                    workspace_publisher['client_id'], purposes=tuple(workspace_publisher['purposes']))
        if messages_digest is not None:
            state = Path(args.state)
            if not state.is_absolute() or '..' in state.parts or state.resolve() != state:
                raise ValueError('Messages state directory')
            options.update(messages_factory=messages_factory, messages_route=messages_route,
                           messages_attach=messages_attach)
        if texting_factory is not None:
            from .text_channel import TextChannel
            state = Path(args.state)
            if not state.is_absolute() or '..' in state.parts:
                raise ValueError('SMS state directory')
            channel = texting_factory(state)
            if type(channel) is not TextChannel or channel.pilot_sha256 != sms_pilot_sha256:
                raise ValueError('SMS factory result')
            options['texting_channel'] = channel
        if args.owned_storage_fd is not None:
            storage_socket = socket.socket(fileno=args.owned_storage_fd)
            if client is not None:
                options['protected_lease'] = CanvasProtectedLeaseReceiver(storage_socket, client, args.config_directory)
            if gmail_client_id is not None:
                # Only one controller worker adopts a lease at a time. Each receiver
                # rejects the other provider's profile even on the common owner socket.
                options['gmail_protected_lease'] = GmailProtectedLeaseReceiver(storage_socket, args.config_directory)
        if args.owned_pdf_fd is not None:
            if (pdf_enabled is not True or args.owned_auth_fd is None or type(client) is not CanvasPublicClient or
                    args.owned_pdf_fd<3 or args.owned_pdf_fd in (args.owned_auth_fd,args.owned_storage_fd)):
                raise ValueError('pdf descriptor')
            pdf_socket=socket.socket(fileno=args.owned_pdf_fd)
            options['pdf_socket']=pdf_socket
        if discord_application_id is not None:
            options.update(discord_application_id=discord_application_id, discord_oauth_enabled=discord_oauth_enabled,
                           discord_signed_installation=discord_signed_installation)
        app = PairedApplication(args.state, args.port, args.extension_id, args.config_directory, **options)
        pdf_socket = None  # PairedApplication owns an explicitly admitted private mailbox
        auth_socket = None  # PairedApplication now owns the validated endpoint
        print(service_url(app.server), flush=True)
        app.server.serve_forever()
    except KeyboardInterrupt:
        pass
    except Exception:
        result = 1
    finally:
        signal.signal(signal.SIGTERM, signal.SIG_IGN)
        signal.signal(signal.SIGINT, signal.SIG_IGN)
        try:
            if app is not None:
                app.close()
                if app.auth_cleanup is not None and (not app.auth_cleanup['operation_finished'] or not app.auth_cleanup['owned_child_cleanup_confirmed']):
                    result = 1
            if auth_socket is not None:
                auth_socket.close()
        except Exception:
            result = 1
        finally:
            if sms_socket is not None:
                sms_socket.close()
            if storage_socket is not None:
                storage_socket.close()
            if pdf_socket is not None:
                pdf_socket.close()
            signal.signal(signal.SIGINT, previous_int)
            signal.signal(signal.SIGTERM, previous)
    if result:
        sys.stderr.write('Imperium paired startup unavailable.\n')
    return result



# An explicitly owned private channel component. Not wired to the launcher,
# renderer, native presenter or a listening socket by importing this module.
import json
import re
import select
import socket
import struct
import threading
import time
from urllib.parse import parse_qsl, urlsplit
from .canvas_connection_setup import CanvasPublicAuthorization, CanvasPublicClient

_CONTROL_CAP = 16384
_STATE_KEYS = frozenset(('profile','origin','generation','phase','authority','connection_id','user_id',
    'identity','credential_retention','requested_scopes','scope_evidence','account_read','processing','learning','action_authority'))
_PHASES = frozenset(('disconnected','authorizing','exchanging','connected','refresh-required','refreshing',
    'expired','declined','clock-refused','reconnect-required','closed'))


class CanvasControlFault(ValueError):
    pass


def _control_unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError()
        result[key] = value
    return result


def _control_socket(sock, epoch, client, *, gmail_only=False):
    try:
        if (type(sock) is not socket.socket or sock.family != socket.AF_UNIX
                or sock.getsockopt(socket.SOL_SOCKET,socket.SO_TYPE) != socket.SOCK_STREAM
                or type(epoch) is not str or re.fullmatch('[0-9a-f]{32}',epoch) is None
                or (type(client) is not CanvasPublicClient and not (gmail_only and client is None))):
            raise ValueError()
        sock.getpeername()  # connected endpoint only; no socket discovery
        sock.set_inheritable(False)
        sock.setblocking(False)
    except Exception:
        invalid = True
    else:
        invalid = False
    if invalid: raise CanvasControlFault('auth-control-configuration')


def _control_exact(sock, count, stop, deadline=None):
    data = bytearray()
    while len(data) < count:
        if stop.is_set() or (deadline is not None and time.monotonic() >= deadline):
            raise ValueError()
        ready,_,_ = select.select([sock],[],[],.025)
        if ready:
            try: block = sock.recv(count-len(data))
            except BlockingIOError: continue
            if not block: raise ValueError()
            data.extend(block)
    return bytes(data)


def _control_receive(sock, stop, first_deadline=None):
    # Idle is allowed; once a frame starts it must finish in two seconds.
    first = _control_exact(sock,1,stop,first_deadline)
    deadline = time.monotonic()+2
    if first_deadline is not None: deadline = min(deadline,first_deadline)
    size = struct.unpack('>I',first+_control_exact(sock,3,stop,deadline))[0]
    if not 1 <= size <= _CONTROL_CAP: raise ValueError()
    raw = _control_exact(sock,size,stop,deadline)
    return json.loads(raw.decode('utf-8'),object_pairs_hook=_control_unique,
        parse_constant=lambda _:(_ for _ in ()).throw(ValueError()))


def _control_send(sock, stop, value):
    raw = json.dumps(value,ensure_ascii=True,allow_nan=False,separators=(',',':')).encode()
    if not 1 <= len(raw) <= _CONTROL_CAP: raise ValueError()
    packet = struct.pack('>I',len(raw))+raw
    deadline = time.monotonic()+2
    while packet:
        if stop.is_set() or time.monotonic() >= deadline: raise ValueError()
        _,ready,_ = select.select([],[sock],[],.025)
        if ready:
            try: count = sock.send(packet)
            except BlockingIOError: continue
            if count <= 0: raise ValueError()
            packet = packet[count:]


class CanvasPDFBinaryChannel:
    """One admitted, token-free native PDF exchange; not an HTTP/status route."""
    def __init__(self, sock, approval, stop, current):
        if (type(sock) is not socket.socket or sock.family!=socket.AF_UNIX or
                sock.getsockopt(socket.SOL_SOCKET,socket.SO_TYPE)!=socket.SOCK_STREAM or sock.fileno()<3):
            raise ValueError('pdf-channel')
        sock.getpeername();sock.set_inheritable(False);sock.setblocking(False)
        self._socket,self._approval,self._stop,self._used=sock,dict(approval),stop,False
        self._use_lock=threading.Lock()
        self._current=current

    def close(self):
        self._stop.set()
        try:self._socket.shutdown(socket.SHUT_RDWR)
        except OSError:pass
        self._socket.close()

    def extract(self, content, *, timeout=3):
        import hashlib,math
        with self._use_lock:
            if self._used:raise CanvasControlFault('pdf-channel-unavailable')
            self._used=True
        try:
            if (type(content) is not bytes or not 5<=len(content)<=1048576 or not content.startswith(b'%PDF-') or
                    type(timeout) not in (int,float) or not math.isfinite(timeout) or not 0<timeout<=5):raise ValueError()
            digest=hashlib.sha256(content).hexdigest();deadline=time.monotonic()+timeout
            def admitted():
                if self._stop.is_set() or time.monotonic()>=deadline:return False
                return (self._current(dict(self._approval),digest) is True and not self._stop.is_set()
                        and time.monotonic()<deadline)
            if not admitted():raise ValueError()
            header=json.dumps(dict(profile='canvas-native-pdf-frame-v1',approval=self._approval,
                                   content_sha256=digest,content_length=len(content)),sort_keys=True,separators=(',',':'),allow_nan=False).encode('ascii')
            if len(header)>2048:raise ValueError()
            for raw in (struct.pack('>I',len(header)),header,struct.pack('>I',len(content)),content):
                remaining=memoryview(raw)
                while remaining:
                    if not admitted():raise ValueError()
                    if select.select([],[self._socket],[],min(.025,max(0,deadline-time.monotonic())))[1]:
                        try:count=self._socket.send(remaining)
                        except BlockingIOError:continue
                        if count<=0:raise ValueError()
                        remaining=remaining[count:]
            if not admitted():raise ValueError()
            self._socket.shutdown(socket.SHUT_WR)
            size=struct.unpack('>I',_control_exact(self._socket,4,self._stop,deadline))[0]
            if not 1<=size<=262144:raise ValueError()
            raw=_control_exact(self._socket,size,self._stop,deadline)
            value=json.loads(raw.decode('utf-8'),object_pairs_hook=_control_unique,
                             parse_constant=lambda _:(_ for _ in ()).throw(ValueError()))
            _pdf_text_result(value,digest)
            # Exactly one response on this one-use stream, including its EOF.
            while True:
                if not admitted():raise ValueError()
                if select.select([self._socket],[],[],.025)[0]:
                    try:extra=self._socket.recv(1)
                    except BlockingIOError:continue
                    if extra:raise ValueError()
                    break
            if not admitted():raise ValueError()
            return value
        except Exception:raise CanvasControlFault('pdf-channel-unavailable') from None
        finally:self.close()


def _pdf_text_result(value,digest):
    keys={'profile','content_sha256','mode','page_count','pages','has_text_gaps','reading_order_verified','recipient_verified'}
    if (type(value) is not dict or set(value)!=keys or value['profile']!='canvas-pdf-native-text-candidate-v1' or
            value['content_sha256']!=digest or value['mode']!='PDFKit native text; no OCR' or
            type(value['page_count']) is not int or not 1<=value['page_count']<=20 or type(value['pages']) is not list or
            len(value['pages'])!=value['page_count'] or type(value['has_text_gaps']) is not bool or
            value['reading_order_verified'] is not False or value['recipient_verified'] is not False):raise ValueError()
    total=0;gaps=False
    for index,page in enumerate(value['pages'],1):
        if (type(page) is not dict or set(page)!={'page','text','native_text_present'} or type(page['page']) is not int or
                page['page']!=index or type(page['text']) is not str or type(page['native_text_present']) is not bool):raise ValueError()
        size=len(page['text'].encode('utf-8'));total+=size;empty=not page['text'].strip()
        if size>16384 or total>32768 or page['native_text_present']==empty:raise ValueError()
        gaps=gaps or empty
    if value['has_text_gaps']!=gaps:raise ValueError()


class CanvasPDFLeaseReceiver:
    """Private native mailbox; one descriptor and source tuple per operation."""
    def __init__(self, owner_socket, epoch, client):
        if (type(owner_socket) is not socket.socket or owner_socket.family!=socket.AF_UNIX or
                owner_socket.getsockopt(socket.SOL_SOCKET,socket.SO_TYPE)!=socket.SOCK_DGRAM or owner_socket.fileno()<3 or
                type(client) is not CanvasPublicClient or type(epoch) is not str or not re.fullmatch('[a-f0-9]{32}',epoch)):
            raise CanvasControlFault('pdf-lease-configuration')
        owner_socket.getpeername();owner_socket.set_inheritable(False);owner_socket.setblocking(False)
        self._owner,self._epoch,self._origin=owner_socket,epoch,client.origin
        self._stop=threading.Event();self._lock=threading.Lock();self._active=None;self._last=0

    def _valid(self,value):
        fields={'profile','epoch','ticket','sequence','origin','connection_id','user_id','generation','course_id','file_id','metadata_sha256','purpose'}
        return (type(value) is dict and set(value)==fields and value['profile']=='canvas-native-pdf-lease-v1' and
            value['epoch']==self._epoch and value['origin']==self._origin and value['purpose']=='local-syllabus-pdf-text' and
            type(value['ticket']) is str and re.fullmatch('[a-f0-9]{32}',value['ticket']) is not None and
            type(value['sequence']) is int and 1<=value['sequence']<2**63 and type(value['generation']) is int and 0<=value['generation']<2**63 and
            type(value['connection_id']) is str and re.fullmatch('[A-Za-z0-9_-]{32}',value['connection_id']) is not None and
            all(type(value[k]) is str and re.fullmatch('[1-9][0-9]{0,18}',value[k]) and int(value[k])<2**63 for k in ('user_id','course_id','file_id')) and
            type(value['metadata_sha256']) is str and re.fullmatch('[a-f0-9]{64}',value['metadata_sha256']) is not None)

    @contextmanager
    def acquire(self, approval, current):
        import array,os
        if not self._lock.acquire(False):raise CanvasControlFault('pdf-lease-unavailable')
        channel=None;descriptors=array.array('i')
        try:
            if (self._stop.is_set() or not self._valid(approval) or approval['sequence']<=self._last or not callable(current)):raise ValueError()
            self._last=approval['sequence'] # Every valid attempt consumes its native sequence, including cancellation.
            if current(dict(approval),None) is not True:raise ValueError()
            deadline=time.monotonic()+2;discarded=0
            while not self._stop.is_set() and time.monotonic()<deadline and current(dict(approval),None) is True:
                if not select.select([self._owner],[],[],.025)[0]:continue
                raw,ancillary,flags,_=self._owner.recvmsg(2048,socket.CMSG_SPACE(4*array.array('i').itemsize))
                for level,kind,data in ancillary:
                    if level==socket.SOL_SOCKET and kind==socket.SCM_RIGHTS:descriptors.frombytes(data[:len(data)-len(data)%descriptors.itemsize])
                for fd in descriptors:os.set_inheritable(fd,False)
                if flags&(socket.MSG_TRUNC|socket.MSG_CTRUNC) or len(descriptors)!=1 or len(ancillary)!=1:raise ValueError()
                actual=json.loads(raw.decode('ascii'),object_pairs_hook=_control_unique)
                if self._valid(actual) and actual['sequence']<approval['sequence']:
                    for fd in descriptors:os.close(fd)
                    descriptors=array.array('i');discarded+=1
                    if discarded>8:raise ValueError()
                    continue
                if not self._valid(actual) or actual!=approval:raise ValueError()
                fd=descriptors.pop();sock=None
                try:sock=socket.socket(fileno=fd);channel=CanvasPDFBinaryChannel(sock,approval,threading.Event(),current)
                except BaseException:
                    if sock is not None:sock.close()
                    else:os.close(fd)
                    raise
                self._active=channel
                if self._stop.is_set() or current(dict(approval),None) is not True:raise ValueError()
                break
            else:raise ValueError()
        except BaseException as error:
            if channel is not None:channel.close()
            self._active=None;self._lock.release()
            if not isinstance(error,Exception):raise
            raise CanvasControlFault('pdf-lease-unavailable') from None
        finally:
            for fd in descriptors:os.close(fd)
        try:yield channel
        finally:
            channel.close();self._active=None;self._lock.release()

    def close(self):
        self._stop.set()
        active=self._active
        if active is not None:active.close()
        try:self._owner.shutdown(socket.SHUT_RDWR)
        except OSError:pass
        self._owner.close()


class CanvasProtectedLeaseReceiver:
    """Adopt one exact lease from the private, connected native owner channel."""

    _PROFILE = 'canvas-protected-lease-v1'

    def __init__(self, owner_socket, client, state):
        if (type(owner_socket) is not socket.socket or owner_socket.family != socket.AF_UNIX
                or owner_socket.getsockopt(socket.SOL_SOCKET, socket.SO_TYPE) != socket.SOCK_DGRAM):
            raise CanvasControlFault('protected-lease-configuration')
        owner_socket.getpeername()
        owner_socket.set_inheritable(False)
        owner_socket.setblocking(False)
        self._owner = owner_socket
        self._client = client
        self._state = state
        self._used_tickets = set()
        self._ticket_lock = threading.Lock()

    @contextmanager
    def __call__(self, locator, intent, generation, ticket):
        import array
        import os
        if type(ticket) is not str or re.fullmatch('[a-f0-9]{32}', ticket) is None:
            raise CanvasControlFault('protected-lease-unavailable')
        with self._ticket_lock:
            if ticket in self._used_tickets or len(self._used_tickets) >= 128:
                raise CanvasControlFault('protected-lease-unavailable')
            self._used_tickets.add(ticket)

        item_socket = None
        stop = threading.Event()
        try:
            deadline = time.monotonic() + 2
            # A canceled native sheet can leave a descriptor already queued.
            # Discard bounded, well-formed stale approvals; never reuse their FDs.
            for _ in range(9):
                remaining = deadline - time.monotonic()
                if remaining <= 0 or not select.select([self._owner], [], [], remaining)[0]:
                    raise ValueError()
                descriptors = array.array('i')
                try:
                    raw, ancillary, flags, _ = self._owner.recvmsg(1024, socket.CMSG_SPACE(descriptors.itemsize))
                    for level, kind, data in ancillary:
                        if level == socket.SOL_SOCKET and kind == socket.SCM_RIGHTS:
                            descriptors.frombytes(data[:len(data) - len(data) % descriptors.itemsize])
                    for fd in descriptors:
                        os.set_inheritable(fd, False)
                    if flags & (socket.MSG_TRUNC | socket.MSG_CTRUNC) or len(descriptors) != 1 or len(ancillary) != 1:
                        raise ValueError()
                    approval = json.loads(raw.decode('ascii'), object_pairs_hook=_control_unique)
                    if not self._valid_approval(approval):
                        raise ValueError()
                    if (approval['profile'] != self._PROFILE or approval['epoch'] != ticket
                            or approval['locator'] != locator or approval['intent'] != intent
                            or approval['generation'] != generation):
                        continue
                    item_socket = socket.socket(fileno=descriptors[0])
                    descriptors.pop()
                    items = self._item_channel(item_socket, ticket, locator, intent, stop)
                    break
                finally:
                    for fd in descriptors:
                        os.close(fd)
            else:
                raise ValueError()
        except Exception:
            if item_socket is not None:
                item_socket.close()
            raise CanvasControlFault('protected-lease-unavailable') from None

        try:
            yield self._exact_store(items)
        finally:
            stop.set()
            item_socket.close()

    @staticmethod
    def _valid_approval(value):
        if (type(value) is not dict or set(value) != {'profile', 'epoch', 'locator', 'intent', 'generation'}
                or type(value['epoch']) is not str or not re.fullmatch('[a-f0-9]{32}', value['epoch'])
                or type(value['generation']) is not int or not 0 <= value['generation'] < 2**63
                or type(value['locator']) is not str or type(value['intent']) is not str):
            return False
        if value['profile'] == 'canvas-protected-lease-v1':
            channel = CanvasProtectedItemChannel
        elif value['profile'] == 'gmail-protected-lease-v1':
            channel = GmailProtectedItemChannel
        else:
            return False
        return (re.fullmatch(channel._LOCATOR, value['locator']) is not None
                and value['intent'] in channel._PERMITTED)

    def _item_channel(self, sock, epoch, locator, intent, stop):
        return CanvasProtectedItemChannel(sock, epoch, self._client, locator, intent, stop)

    def _exact_store(self, items):
        from .canvas_connection_setup import CanvasExactItemStore
        return CanvasExactItemStore(self._state, items)


class GmailProtectedLeaseReceiver(CanvasProtectedLeaseReceiver):
    """Gmail-specific owner lease; Canvas frames and locators cannot cross."""
    _PROFILE = 'gmail-protected-lease-v1'

    def __init__(self, owner_socket, state):
        super().__init__(owner_socket, None, state)

    def _item_channel(self, sock, epoch, locator, intent, stop):
        return GmailProtectedItemChannel(sock, epoch, None, locator, intent, stop)

    def _exact_store(self, items):
        from .canvas_connection_setup import GmailExactItemStore
        return GmailExactItemStore(self._state, items)


class CanvasProtectedItemChannel:
    """One operation lease on an inherited socket, bound to one app-owned item."""

    _LOCATOR = 'canvas-refresh-v1:[a-f0-9]{64}'
    _PERMITTED = {'retain-refresh': 'create', 'rotate-refresh': 'update', 'forget-refresh': 'delete'}
    _REQUEST = 'canvas-protected-item-request-v1'
    _REPLY = 'canvas-protected-item-reply-v1'
    _GMAIL_ONLY = False

    def __init__(self, sock, epoch, client, locator, intent, stop):
        _control_socket(sock, epoch, client, gmail_only=self._GMAIL_ONLY)
        if (type(locator) is not str or not re.fullmatch(self._LOCATOR, locator)
                or intent not in self._PERMITTED):
            raise CanvasControlFault('protected-item-configuration')
        self._socket = sock
        self._epoch = epoch
        self._locator = locator
        self._intent = intent
        self._stop = stop
        self._sequence = 0
        self._lock = threading.Lock()

    def _request(self, operation, locator, data=None):
        import base64
        from .canvas_connection_setup import CanvasExactItemStore

        if locator != self._locator or operation not in ('read', self._PERMITTED[self._intent]):
            raise CanvasControlFault('protected-item-operation')
        if (operation in ('create', 'update')) != (data is not None):
            raise CanvasControlFault('protected-item-operation')
        CanvasExactItemStore._value(data)
        with self._lock:
            self._sequence += 1
            request = dict(profile=self._REQUEST, epoch=self._epoch, id=self._sequence,
                           locator=locator, intent=self._intent, op=operation,
                           data=base64.b64encode(data).decode('ascii') if data is not None else None)
            try:
                _control_send(self._socket, self._stop, request)
                reply = _control_receive(self._socket, self._stop, time.monotonic() + 2)
                if (type(reply) is not dict or set(reply) != {'profile', 'epoch', 'id', 'status', 'data'}
                        or reply['profile'] != self._REPLY or reply['epoch'] != self._epoch
                        or type(reply['id']) is not int or reply['id'] != self._sequence):
                    raise ValueError()
                status, payload = reply['status'], reply['data']
                if operation == 'read' and status == 'ok' and type(payload) is str:
                    raw = base64.b64decode(payload, validate=True)
                    if base64.b64encode(raw).decode('ascii') == payload:
                        return CanvasExactItemStore._value(raw)
                elif payload is None:
                    if operation == 'read' and status == 'absent':
                        return None
                    if operation != 'read' and status in ('ok', 'conflict'):
                        return status == 'ok'
                    if status == 'unavailable':
                        raise CanvasControlFault('protected-item-unavailable')
                raise ValueError()
            except CanvasControlFault:
                raise
            except Exception:
                self._socket.close()
                raise CanvasControlFault('protected-item-unavailable') from None

    def read(self, locator):
        return self._request('read', locator)

    def create(self, locator, data):
        return self._request('create', locator, data)

    def update(self, locator, data):
        return self._request('update', locator, data)

    def delete(self, locator):
        return self._request('delete', locator)


class GmailProtectedItemChannel(CanvasProtectedItemChannel):
    _LOCATOR = 'gmail-sender-v1:[a-f0-9]{64}'
    _PERMITTED = {'retain-sender': 'create', 'resume-sender': 'update', 'forget-sender': 'delete'}
    _REQUEST = 'gmail-protected-item-request-v1'
    _REPLY = 'gmail-protected-item-reply-v1'
    _GMAIL_ONLY = True


CANVAS_PROTECTED_OPERATIONS = frozenset(('retain-refresh', 'resume-refresh', 'forget-refresh'))
WORKSPACE_CALENDAR_READ = 'workspace-calendar-read'
WORKSPACE_INBOX_READ = 'workspace-inbox-read-headers'
WORKSPACE_READ_OPERATIONS = {WORKSPACE_CALENDAR_READ, WORKSPACE_INBOX_READ}
WORKSPACE_OPERATIONS = frozenset(('workspace-status', 'workspace-begin', 'workspace-disconnect', 'workspace-cancel-sign-in'))
CALENDAR_CONNECTION_OPERATIONS = frozenset(('calendar-status', 'calendar-begin', 'calendar-disconnect', 'calendar-cancel-sign-in'))
CALENDAR_DATE_EXCLUSION = 'calendar-plan-date-exclusion'
_CALENDAR_CHANGE_READS = frozenset(('calendar-change-begin', 'calendar-change-refresh'))
_CALENDAR_RETAINED_CONTROLS = frozenset(('calendar-change-retain', 'calendar-change-restore', 'calendar-change-delete-retained', 'calendar-change-retained-status', 'calendar-change-delete-saved'))
_CALENDAR_CHANGE_CONTROLS = _CALENDAR_RETAINED_CONTROLS | frozenset((
    'calendar-change-pause', 'calendar-change-resume', 'calendar-change-clear'))
_CALENDAR_CHANGES = _CALENDAR_CHANGE_READS | _CALENDAR_CHANGE_CONTROLS
WORKSPACE_CALENDAR_CHANGES = frozenset('workspace-' + op for op in _CALENDAR_CHANGES)
_ALL_CALENDAR_CHANGES = _CALENDAR_CHANGES | WORKSPACE_CALENDAR_CHANGES
_CALENDAR_AVAILABILITY = frozenset('calendar-availability-' + action for action in ('start', 'pause', 'status', 'suggest', 'fit'))
WORKSPACE_CALENDAR_AVAILABILITY = frozenset('workspace-' + op for op in _CALENDAR_AVAILABILITY)
_ALL_CALENDAR_AVAILABILITY = _CALENDAR_AVAILABILITY | WORKSPACE_CALENDAR_AVAILABILITY
CALENDAR_OPERATIONS = CALENDAR_CONNECTION_OPERATIONS | _CALENDAR_CHANGES | _CALENDAR_AVAILABILITY | {'calendar-read-primary', CALENDAR_DATE_EXCLUSION}
INBOX_CONNECTION_OPERATIONS = frozenset(('inbox-status', 'inbox-begin', 'inbox-disconnect', 'inbox-cancel-sign-in'))
INBOX_THREAD_READ = 'inbox-read-thread-headers'
WORKSPACE_THREAD_SAMPLE = 'workspace-inbox-thread-sample'
WORKSPACE_THREAD_READ = 'workspace-' + INBOX_THREAD_READ
WORKSPACE_THREAD_OPERATIONS = frozenset((WORKSPACE_THREAD_SAMPLE, WORKSPACE_THREAD_READ))
INBOX_FOLLOWUP_SOURCE = 'inbox-followup-source-check'
WORKSPACE_FOLLOWUP_SOURCE = 'workspace-' + INBOX_FOLLOWUP_SOURCE
GMAIL_FOLLOWUP_SOURCE_CHECKS = frozenset((INBOX_FOLLOWUP_SOURCE, WORKSPACE_FOLLOWUP_SOURCE))
GMAIL_FOLLOWUP_DRAFT_REVIEW = 'gmail-followup-draft-review'
GMAIL_FOLLOWUP_OPERATIONS = GMAIL_FOLLOWUP_SOURCE_CHECKS | {GMAIL_FOLLOWUP_DRAFT_REVIEW}
INBOX_READ_OPERATIONS = frozenset(('inbox-read-headers', 'inbox-list-labels', 'inbox-read-label', INBOX_THREAD_READ))
INBOX_LABEL_OPERATIONS = frozenset(('inbox-list-labels', 'inbox-read-label', 'inbox-cancel-label'))
INBOX_OPERATIONS = INBOX_CONNECTION_OPERATIONS | INBOX_READ_OPERATIONS | INBOX_LABEL_OPERATIONS
WORKSPACE_LABEL_OPERATIONS = frozenset('workspace-' + op for op in INBOX_LABEL_OPERATIONS)
GMAIL_CONNECTION_OPERATIONS = frozenset(('gmail-status', 'gmail-begin', 'gmail-disconnect', 'gmail-cancel-sign-in', 'gmail-activity'))
GMAIL_PROTECTED_OPERATIONS = frozenset(('gmail-retain-sender', 'gmail-resume-sender', 'gmail-forget-sender'))
GMAIL_STORAGE_STATUS = 'gmail-storage-status'
LEAD_REVIEW_OPERATIONS = frozenset(('lead-review-status', 'lead-review-confirm'))
MESSAGES_VOICE_OPERATIONS = frozenset(('messages-voice-status', 'messages-voice-review',
                                      'messages-voice-approve', 'messages-voice-revoke'))
MESSAGES_CALENDAR_REPLY_OPERATIONS = frozenset(('messages-calendar-draft', 'messages-calendar-confirm', 'messages-calendar-outcome'))
MESSAGES_ROUTE_OPERATIONS = frozenset(('messages-route-status', 'messages-route-resume', 'messages-route-pause', 'messages-calendar-request'))
GMAIL_REVIEW_OPERATIONS = frozenset(('gmail-review', 'gmail-send', 'gmail-cancel', 'gmail-recorded-outcome'))
GMAIL_CONTROL_OPERATIONS = (GMAIL_CONNECTION_OPERATIONS | GMAIL_REVIEW_OPERATIONS |
                           GMAIL_PROTECTED_OPERATIONS | {GMAIL_STORAGE_STATUS})


SMS_LINK_OPERATIONS = frozenset(("sms-link-begin", "sms-link-status", "sms-link-enable", "sms-link-disable"))
SMS_OPERATIONS = frozenset(("sms-review", "sms-send", "sms-cancel")) | SMS_LINK_OPERATIONS


def _sms_review_fields(value, *, reviewed):
    from .text_channel import _PHONE, _RECEIPT, _reply_body_valid

    fields = {"inbound", "body"}
    if reviewed:
        fields.update(("approval", "recipient", "sending_number", "status"))
    if (type(value) is not dict or set(value) != fields or not _reply_body_valid(value.get("body"))
            or type(value.get("inbound")) is not str or not _RECEIPT.fullmatch(value["inbound"])):
        raise ValueError()
    if reviewed and (value["status"] != "texting-review"
                     or type(value["approval"]) is not str or not re.fullmatch("[A-Za-z0-9_-]{32}", value["approval"])
                     or any(type(value[key]) is not str or not _PHONE.fullmatch(value[key])
                            for key in ("recipient", "sending_number"))
                     or value["recipient"] == value["sending_number"]):
        raise ValueError()


def _sms_result(value, op):
    from .text_channel import _RECEIPT

    status = value.get("status")
    if op in SMS_LINK_OPERATIONS:
        from .text_channel import _LINK, _PHONE

        fields = {"status"}
        if status == "texting-link-pending" and op == "sms-link-begin":
            fields.update(("message", "sender", "destination", "expires_in"))
            if (type(value.get("message")) is not str or not _LINK.fullmatch(value["message"])
                    or type(value.get("expires_in")) is not int or value["expires_in"] != 300):
                raise ValueError()
        elif status == "texting-link-proved" and op == "sms-link-status":
            fields.update(("sender", "destination", "proof"))
            if type(value.get("proof")) is not str or not re.fullmatch("[a-f0-9]{64}", value["proof"]):
                raise ValueError()
        elif status not in ("texting-refused", "texting-link-unavailable", "texting-link-wait",
                            "texting-link-pending", "texting-link-expired", "texting-enabled", "texting-disabled"):
            raise ValueError()
        if (set(value) != fields or ("sender" in fields and (
                any(type(value[key]) is not str or not _PHONE.fullmatch(value[key]) for key in ("sender", "destination"))
                or value["sender"] == value["destination"]))):
            raise ValueError()
        return value
    if op == "sms-review" and status == "texting-review":
        _sms_review_fields(value, reviewed=True)
    elif status in ("texting-provider-accepted", "texting-delivered", "texting-undelivered") and op != "sms-cancel":
        if (set(value) != {"status", "provider_receipt"} or type(value["provider_receipt"]) is not str
                or not _RECEIPT.fullmatch(value["provider_receipt"])):
            raise ValueError()
    elif (set(value) != {"status"} or status not in (
            ("texting-canceled", "texting-refused") if op == "sms-cancel" else
            ("texting-disabled", "texting-unavailable", "texting-refused", "texting-not-submitted",
             "texting-outcome-unknown"))):
        raise ValueError()
    return value


def _gmail_review_fields(value, *, reviewed):
    from .gmail_authorization import _review_text
    from .source_contacts import _address

    fields = {'recipient', 'subject', 'body'}
    if reviewed:
        fields.update(('sender', 'review_id'))
    if type(value) is not dict or set(value) != fields:
        raise ValueError()
    for key in ('recipient', 'sender') if reviewed else ('recipient',):
        if type(value[key]) is not str or not _address(value[key]):
            raise ValueError()
    if reviewed and (type(value['review_id']) is not str or not re.fullmatch('[a-f0-9]{32}', value['review_id'])):
        raise ValueError()
    _review_text(value['subject'], 120)
    _review_text(value['body'], 512, multiline=True)


_FOLLOWUP_SOURCE_FIELDS = frozenset(('generation', 'thread_review', 'message_id', 'source_receipt'))


def _followup_source_fields(value):
    from .gmail_inbox import MESSAGE_ID

    if (type(value) is not dict or set(value) != _FOLLOWUP_SOURCE_FIELDS
            or type(value['generation']) is not int or not 0 <= value['generation'] < 2**63
            or any(type(value[key]) is not str or not re.fullmatch('[a-f0-9]{32}', value[key])
                   for key in ('thread_review', 'source_receipt'))
            or type(value['message_id']) is not str or not MESSAGE_ID.fullmatch(value['message_id'])):
        raise ValueError()


def _followup_sender_fields(value):
    from .source_contacts import _address

    if (type(value) is not dict or set(value) != {'provider', 'generation', 'email'}
            or value['provider'] not in ('standalone', 'workspace')
            or type(value['generation']) is not int or not 0 <= value['generation'] < 2**63
            or type(value['email']) is not str or not _address(value['email'])):
        raise ValueError()


def _professor_origin_fields(value, fields):
    if 'sms_origin' in value:
        if 'messages_origin' in value:
            raise ValueError()
        fields.add('sms_origin')
        _sms_review_fields(value['sms_origin'], reviewed=False)
        if len(value['sms_origin']['body'].encode('utf-8')) > 1024:
            raise ValueError()
    elif 'messages_origin' in value:
        fields.add('messages_origin')
        origin = value['messages_origin']
        if type(origin) is not str or not re.fullmatch('[a-f0-9]{32}', origin):
            raise ValueError()


def _gmail_review_result(value, op):
    if op == 'gmail-review':
        if value != {'status': 'workspace-send-unavailable'}:
            _gmail_review_fields(value, reviewed=True)
    elif op == 'gmail-cancel':
        if value != {'status': 'review-cleared'}:
            raise ValueError()
    elif op == 'gmail-recorded-outcome':
        if value.get('status') == 'gmail-already-accepted':
            receipt = value.get('receipt')
            if (set(value) != {'status', 'receipt'} or type(receipt) is not str
                    or not re.fullmatch('[A-Za-z0-9_-]{1,128}', receipt)):
                raise ValueError()
        elif value not in ({'status': 'gmail-journal-missing'}, {'status': 'gmail-refused'},
                           {'status': 'outcome-unknown'}):
            raise ValueError()
    elif value.get('status') in ('gmail-accepted', 'gmail-already-accepted'):
        receipt = value.get('receipt')
        if (set(value) != {'status', 'receipt'} or type(receipt) is not str
                or not re.fullmatch('[A-Za-z0-9_-]{1,128}', receipt)):
            raise ValueError()
    elif value not in ({'status': 'outcome-unknown'}, {'status': 'gmail-refused'}, {'status': 'gmail-not-submitted'}):
        raise ValueError()
    return value


def _gmail_control_result(value, op):
    return _google_control_result(value, op, purpose='gmail')


def _google_control_result(value, op, *, purpose, workspace_scopes=None):
    from .gmail_authorization import ISSUER, SCOPES, _CLIENT_ID
    from .source_contacts import _address

    prefix = purpose
    callback = 'gmail-metadata' if purpose == 'inbox' else purpose
    retain_refresh = purpose == 'gmail'
    if op == prefix + '-begin' and purpose == 'calendar':
        from .google_calendar import GoogleCalendarAuthorization
        SCOPES = GoogleCalendarAuthorization._scopes
    if op == prefix + '-begin' and purpose == 'inbox':
        from .gmail_inbox import GmailInboxMetadataAuthorization
        SCOPES = GmailInboxMetadataAuthorization._scopes
    fields = {'profile', 'generation', 'phase', 'email'}
    if op == prefix + '-begin':
        fields.add('authorization_url')
    if (set(value) != fields or value['profile'] != prefix + '-desktop-control-v1'
            or type(value['generation']) is not int or not 0 <= value['generation'] < 2**63
            or value['phase'] not in ('unconfigured', 'disconnected', 'awaiting-consent',
                                      'exchanging', 'connected', 'expired', 'consent-declined')):
        raise ValueError()
    if op in (prefix + '-disconnect', prefix + '-cancel-sign-in') and value['phase'] != 'disconnected':
        raise ValueError()
    email = value['email']
    if value['phase'] in ('connected', 'expired'):
        if type(email) is not str or not _address(email):
            raise ValueError()
    elif email is not None:
        raise ValueError()
    if op == prefix + '-begin':
        url = value['authorization_url']
        if (type(url) is not str or not url.isascii() or len(url) > 4096
                or not url.startswith(ISSUER + '/o/oauth2/v2/auth?') or '#' in url
                or value['phase'] != 'awaiting-consent'):
            raise ValueError()
        query = _control_unique(parse_qsl(urlsplit(url).query, strict_parsing=True, max_num_fields=9))
        expected = {'client_id', 'redirect_uri', 'response_type', 'scope', 'state',
                    'code_challenge', 'code_challenge_method', 'prompt'}
        if retain_refresh:
            expected.add('access_type')
        if (set(query) != expected
                or not _CLIENT_ID.fullmatch(query['client_id'])
                or not re.fullmatch(rf'http://127[.]0[.]0[.]1:[0-9]{{4,5}}/{callback}/oauth/callback', query['redirect_uri'])
                or not 1024 <= urlsplit(query['redirect_uri']).port <= 65535
                or query['response_type'] != 'code' or query['scope'].split() != list(workspace_scopes or SCOPES)
                or query['code_challenge_method'] != 'S256' or (retain_refresh and query['access_type'] != 'offline')
                or query['prompt'] != 'select_account consent'
                or not re.fullmatch('[A-Za-z0-9_-]{43}', query['state'])
                or not re.fullmatch('[A-Za-z0-9_-]{43}', query['code_challenge'])):
            raise ValueError()
    return value


_ASSIGNMENT_RETENTION_OPERATIONS = frozenset(('assignment-retention-confirm', 'assignment-retention-receipt'))


def _assignment_retention_fields(value, op, fields):
    fields.update(('course_id', 'assignment_id', 'resource_sha256', 'generation',
                   'connection_id', 'user_id', 'ticket'))
    if (any(not _discovery_id(value.get(key)) for key in ('course_id','assignment_id','user_id'))
            or type(value.get('generation')) is not int or not 1 <= value['generation'] < 2**63):
        raise ValueError()
    patterns = {'resource_sha256':'[a-f0-9]{64}', 'connection_id':'[A-Za-z0-9_-]{32}',
                'ticket':'[a-f0-9]{32}'}
    if any(type(value.get(key)) is not str or not re.fullmatch(pattern, value[key])
           for key,pattern in patterns.items()):
        raise ValueError()
    if op == 'assignment-retention-confirm':
        fields.add('confirm_retention')
        if value.get('confirm_retention') is not True:
            raise ValueError()


_ASSIGNMENT_LOCAL_OPERATIONS = frozenset((
    'assignment-local-list', 'assignment-local-plan', 'assignment-local-withdraw', 'assignment-local-forget',
    'assignment-local-reminder',
    'assignment-local-propose', 'assignment-local-day',
))
_ASSIGNMENT_LOCAL_CONFIRMATIONS = {
    'assignment-local-plan': 'confirm_planning',
    'assignment-local-day': 'confirm_day_plan',
    'assignment-local-withdraw': 'confirm_withdrawal',
    'assignment-local-forget': 'confirm_forget',
}


def _assignment_local_fields(value, op, fields):
    fields.update(('generation', 'connection_id', 'user_id'))
    if (not _discovery_id(value.get('user_id'))
            or type(value.get('generation')) is not int or not 1 <= value['generation'] < 2**63
            or type(value.get('connection_id')) is not str
            or not re.fullmatch('[A-Za-z0-9_-]{32}', value['connection_id'])):
        raise ValueError()
    if op == 'assignment-local-list':
        fields.add('offset')
        if type(value.get('offset')) is not int or not 0 <= value['offset'] <= 1000:
            raise ValueError()
        if 'course_id' in value or 'assignment_id' in value:
            fields.update(('course_id', 'assignment_id'))
            if any(not _discovery_id(value.get(key)) for key in ('course_id', 'assignment_id')):
                raise ValueError()
        return
    confirm = _ASSIGNMENT_LOCAL_CONFIRMATIONS.get(op)
    fields.update(('ticket', 'resource_sha256', 'expected_revision'))
    if confirm:
        fields.add(confirm)
    if ((confirm and value.get(confirm) is not True)
            or type(value.get('ticket')) is not str or not re.fullmatch('[a-f0-9]{32}', value['ticket'])
            or type(value.get('resource_sha256')) is not str or not re.fullmatch('[a-f0-9]{64}', value['resource_sha256'])
            or type(value.get('expected_revision')) is not int or not 0 <= value['expected_revision'] < 2**63-1):
        raise ValueError()
    if op == 'assignment-local-reminder':
        from .planning_time import parse_date, _zone
        action = value.get('action')
        fields.add('action')
        if action not in ('read', 'save', 'remove'):
            raise ValueError()
        if action != 'read':
            fields.add('confirm_reminder')
            if value.get('confirm_reminder') is not True:
                raise ValueError()
        if action == 'save':
            fields.update(('day', 'zone'))
            parse_date(value.get('day'))
            _zone(value.get('zone'))
    if op == 'assignment-local-day' and 'work_exclusion' in value:
        from .day_plan import DayPlanError, parse_work_exclusion
        fields.add('work_exclusion')
        try:
            parse_work_exclusion(value['work_exclusion'])
        except DayPlanError:
            raise ValueError() from None
    if op == 'assignment-local-day' and 'window_ticket' in value:
        fields.add('window_ticket')
        if ('work_exclusion' not in value or type(value['window_ticket']) is not str
                or not re.fullmatch('[a-f0-9]{32}',value['window_ticket'])):
            raise ValueError()
    if op == 'assignment-local-day' and 'calendar_receipt' in value:
        fields.add('calendar_receipt')
        if ('work_exclusion' not in value or 'window_ticket' in value
                or type(value['calendar_receipt']) is not str
                or not re.fullmatch('[a-f0-9]{32}', value['calendar_receipt'])):
            raise ValueError()
    if op == 'assignment-local-propose':
        from .day_plan import DayPlanError, parse_work_exclusion
        fields.update(('start', 'end'))
        try:
            parse_work_exclusion({key:value.get(key) for key in ('start', 'end')})
        except DayPlanError:
            raise ValueError() from None
    if op == 'assignment-local-plan':
        from .reviewed_inputs import validate_human
        fields.update(('planning_review_id', 'human'))
        review_id = value.get('planning_review_id')
        human = value.get('human')
        if (type(review_id) is not str or not re.fullmatch('[a-f0-9]{32}', review_id)
                or type(human) is not dict or human.get('role') != 'assignment-due'
                or human.get('qualifier') is not None):
            raise ValueError()
        validate_human('Saved Canvas assignment', human)


def _canvas_day_result(plan):
    from datetime import timedelta
    from .planning_time import parse_instant

    from .day_plan import DayPlanError, parse_work_exclusion

    from .reviewed_inputs import _REASONS
    allowed_reasons = set(_REASONS) | {'blocked','unknown-duration','unknown-deadline','capacity',
                                       'different-human-times','different-human-dates','related-records-require-selection',
                                       'fixed-overlap','deadline-passed','starts-after-window'}
    required = {'start','end','blocks','omitted_blocks','assignment_minutes','remaining_minutes','needs_review',
                'notices','omitted_notices','unavailable_inputs','assignment_room','other_notice_counts'}
    if type(plan) is not dict or set(plan) - {'work_exclusion'} != required:
        raise ValueError()
    first, last = (parse_instant(plan[key], None) for key in ('start','end'))
    exclusion = None
    if 'work_exclusion' in plan:
        try:
            exclusion = parse_work_exclusion(plan['work_exclusion'], first, last)
        except DayPlanError:
            raise ValueError() from None
    if (last-first != timedelta(hours=24) or type(plan['needs_review']) is not bool
            or type(plan['assignment_minutes']) is not int or not 1 <= plan['assignment_minutes'] <= 2880
            or type(plan['remaining_minutes']) is not int or not 0 <= plan['remaining_minutes'] <= plan['assignment_minutes']
            or type(plan['assignment_room']) is not int
            or not plan['assignment_minutes']-plan['remaining_minutes'] <= plan['assignment_room'] <= plan['assignment_minutes']
            or type(plan['omitted_blocks']) is not int or not 0 <= plan['omitted_blocks'] <= 300
            or type(plan['blocks']) is not list or len(plan['blocks']) > 12):
        raise ValueError()
    notices = plan['notices']
    if (type(notices) is not list or len(notices)>6
            or type(plan['omitted_notices']) is not int or not 0 <= plan['omitted_notices'] <= 1000
            or type(plan['unavailable_inputs']) is not int or not 0 <= plan['unavailable_inputs'] <= 100
            or plan['needs_review'] != bool(notices or plan['omitted_notices'] or plan['unavailable_inputs'])):
        raise ValueError()
    counts = plan['other_notice_counts']
    if (type(counts) is not dict or any(reason not in allowed_reasons or type(count) is not int
                                       or not 1 <= count <= 1000 for reason, count in counts.items())
            or sum(counts.values()) != plan['omitted_notices']
            or (counts and len(notices) != 6)):
        raise ValueError()
    selected_notices = []
    for row in notices:
        if (type(row) is not dict or set(row) != {'title','reason','minutes','selected_canvas'}
                or type(row['title']) is not str or not 1 <= len(row['title'].encode('utf-8')) <= 96
                or type(row['reason']) is not str or row['reason'] not in allowed_reasons
                or type(row['selected_canvas']) is not bool
                or row['minutes'] is not None and (type(row['minutes']) is not int or not 1 <= row['minutes'] <= 2880)):
            raise ValueError()
        if row['selected_canvas']:
            selected_notices.append((row['reason'],row['minutes']))
    remaining = plan['remaining_minutes']
    if remaining:
        if (len(selected_notices)!=1 or selected_notices[0][1]!=remaining
                or selected_notices[0][0] not in ('capacity','deadline-passed','starts-after-window')):
            raise ValueError()
    elif selected_notices:
        raise ValueError()
    shown_minutes = 0
    for block in plan['blocks']:
        if (type(block) is not dict or set(block) != {'title','start','end','kind','selected_canvas'}
                or type(block['title']) is not str or not 1 <= len(block['title'].encode('utf-8')) <= 256
                or type(block['selected_canvas']) is not bool or block['kind'] not in ('work','fixed')):
            raise ValueError()
        left, right = (parse_instant(block[key], None) for key in ('start','end'))
        if not left < right or not (left < last and right > first):
            raise ValueError()
        if block['kind'] == 'work':
            if not first <= left < right <= last:
                raise ValueError()
            if exclusion and left < exclusion[1] and right > exclusion[0]:
                raise ValueError()
        if block['selected_canvas']:
            elapsed = (right-left).total_seconds()
            if block['kind'] != 'work' or elapsed % 60:
                raise ValueError()
            shown_minutes += int(elapsed)//60
    placed = plan['assignment_minutes']-plan['remaining_minutes']
    if shown_minutes > placed or not plan['omitted_blocks'] and shown_minutes != placed:
        raise ValueError()


def _assignment_local_result(value, op):
    common = {'profile', 'generation', 'connection_id', 'user_id'}
    if value.get('profile') != 'canvas-' + op + '-v1':
        raise ValueError()
    _assignment_local_fields(dict(value, offset=value.get('offset', 0)), 'assignment-local-list', set())
    if op == 'assignment-local-list':
        from .canvas_assignment import _field
        from .planning_time import parse_instant
        scope = {key: value[key] for key in ('course_id', 'assignment_id') if key in value}
        if (set(value) != common | {'items', 'truncated', 'offset'} | scope.keys() or type(value['truncated']) is not bool
                or type(value['items']) is not list or len(value['items']) > 8
                or value['truncated'] and (not value['items'] or value['offset'] + len(value['items']) >= 1000)):
            raise ValueError()
        seen = set()
        for row in value['items']:
            if (type(row) is not dict or set(row) != {'ticket','course_id','assignment_id','resource_sha256',
                                                      'title','due_state','due_at','planning_revision','planning_reviewed','planning_summary'}
                    or type(row['ticket']) is not str or not re.fullmatch('[a-f0-9]{32}', row['ticket'])
                    or row['ticket'] in seen
                    or any(not _discovery_id(row[k]) for k in ('course_id','assignment_id'))
                    or any(row[key] != item for key, item in scope.items())
                    or type(row['resource_sha256']) is not str or not re.fullmatch('[a-f0-9]{64}', row['resource_sha256'])
                    or type(row['planning_revision']) is not int or not 0 <= row['planning_revision'] < 2**63
                    or type(row['planning_reviewed']) is not bool
                    or row['planning_reviewed'] and row['planning_revision'] == 0
                    or row['due_state'] not in ('missing','null','value')
                    or _field({'name':row['title']}, 'name')['state'] != 'value'
                    or ((row['due_state'] == 'value') != (_field({'due_at':row['due_at']}, 'due_at')['state'] == 'value'))):
                raise ValueError()
            summary = row['planning_summary']
            if row['planning_reviewed']:
                if (type(summary) is not dict or set(summary) != {'earliest','deadline','minutes','schedule_eligible'}
                        or type(summary['schedule_eligible']) is not bool
                        or summary['minutes'] is not None and (type(summary['minutes']) is not int
                                                               or not 1 <= summary['minutes'] <= 2880)):
                    raise ValueError()
                for key in ('earliest','deadline'):
                    if summary[key] is not None:
                        parse_instant(summary[key], None)
            elif summary is not None:
                raise ValueError()
            seen.add(row['ticket'])
    else:
        extra = {'ticket','resource_sha256','revision'}
        if op == 'assignment-local-plan':
            extra |= {'planning_review_id','schedule_eligible'}
        if op == 'assignment-local-propose':
            extra |= {'start','end','block','remaining_minutes'}
        if op == 'assignment-local-day':
            extra.add('day_plan')
        if op == 'assignment-local-reminder':
            from .planning_time import parse_date, _zone
            extra.add('reminder')
            reminder = value.get('reminder')
            if reminder is not None:
                if type(reminder) is not dict or set(reminder) != {'day', 'zone'}:
                    raise ValueError()
                parse_date(reminder['day'])
                _zone(reminder['zone'])
        if (set(value) != common | extra
                or type(value['ticket']) is not str or not re.fullmatch('[a-f0-9]{32}', value['ticket'])
                or type(value['resource_sha256']) is not str or not re.fullmatch('[a-f0-9]{64}', value['resource_sha256'])
                or type(value['revision']) is not int or not 0 <= value['revision'] < 2**63):
            raise ValueError()
        if op == 'assignment-local-plan' and (
                type(value['planning_review_id']) is not str or not re.fullmatch('[a-f0-9]{32}', value['planning_review_id'])
                or type(value['schedule_eligible']) is not bool):
            raise ValueError()
        if op == 'assignment-local-day':
            _canvas_day_result(value['day_plan'])
        if op == 'assignment-local-propose':
            from .day_plan import DayPlanError, parse_work_exclusion
            from .planning_time import parse_instant
            if type(value['remaining_minutes']) is not int or not 0 <= value['remaining_minutes'] <= 2880:
                raise ValueError()
            try:
                first, last = parse_work_exclusion({key:value[key] for key in ('start', 'end')})
                if value['block'] is not None:
                    if type(value['block']) is not dict or set(value['block']) != {'start','end'}:
                        raise ValueError()
                    left, right = (parse_instant(value['block'][key], None) for key in ('start','end'))
                    if not first <= left < right <= last:
                        raise ValueError()
                elif not value['remaining_minutes']:
                    raise ValueError()
            except DayPlanError:
                raise ValueError() from None
    return value


def _messages_calendar_window(day, request):
    from datetime import datetime, timedelta, timezone
    from .google_calendar import _window
    from .planning_time import parse_date, resolve_local

    start, end = _window(request['start'], request['end'])
    zone = request.get('messages_calendar_zone')
    if day is None:
        now = datetime.now(timezone.utc)
        return (zone is None and end - start == timedelta(hours=24)
                and timedelta() <= now - start <= timedelta(minutes=2))
    if zone is None:
        return False
    tomorrow = (parse_date(day) + timedelta(days=1)).isoformat()
    return (start, end) == (resolve_local(day, '00:00:00', zone),
                            resolve_local(tomorrow, '00:00:00', zone))


def _calendar_date_selection(value):
    from .day_plan import DayPlanError, parse_work_exclusion
    from .planning_time import parse_date, _zone
    selected_day = value.get('day')
    zone = value.get('zone')
    if type(zone) is not str or not re.fullmatch(r'[A-Za-z0-9_+-]+(?:/[A-Za-z0-9_+-]+)*',zone):
        raise ValueError()
    parse_date(selected_day)
    _zone(zone)
    try:
        first, last = parse_work_exclusion(value.get('calendar_window'))
        start, end = parse_work_exclusion(value.get('work_exclusion'))
    except DayPlanError:
        raise ValueError() from None
    if not first <= start < end <= last:
        raise ValueError()
    return {key:value[key] for key in ('day','zone','calendar_window','work_exclusion')}


def _control_request(value, epoch, *, calendar_available=True):
    if (type(value) is not dict or value.get('profile') != 'canvas-auth-control-v2'
            or value.get('epoch') != epoch or type(value.get('id')) is not int
            or not 1 <= value['id'] <= 2147483647 or type(value.get('op')) is not str):
        raise ValueError()
    fields = {'profile','epoch','id','op'}
    op = value['op']
    if op == WORKSPACE_CALENDAR_READ:
        from .google_calendar import primary_events_route

        fields.update(('generation', 'human_confirmed', 'start', 'end'))
        if (type(value.get('generation')) is not int or not 0 <= value['generation'] < 2**63
                or value.get('human_confirmed') is not True):
            raise ValueError()
        primary_events_route(value.get('start'), value.get('end'))
    elif op in _ALL_CALENDAR_AVAILABILITY:
        if op in _CALENDAR_AVAILABILITY and not calendar_available:
            raise ValueError()
        if op.endswith('-start'):
            fields.update(('generation', 'email', 'human_confirmed'))
            email = value.get('email')
            if (type(value.get('generation')) is not int or not 0 <= value['generation'] < 2**63 or
                    type(email) is not str or not 1 <= len(email) <= 254 or
                    value.get('human_confirmed') is not True):
                raise ValueError()
        elif op.endswith('-fit'):
            try:
                from .google_calendar import availability_plan_windows
            except ModuleNotFoundError as error:
                if error.name != __package__ + '.google_calendar':
                    raise
                raise ValueError() from None
            fields.add('calendar_plan')
            availability_plan_windows(value.get('calendar_plan'))
    elif op in _ALL_CALENDAR_CHANGES:
        fields.add('generation')
        if ((op in _CALENDAR_CHANGES and not calendar_available) or type(value.get('generation')) is not int or
                not 0 <= value['generation'] < 2**63):
            raise ValueError()
        if not op.endswith('-retained-status'):
            fields.add('human_confirmed')
            if value.get('human_confirmed') is not True:
                raise ValueError()
        if op.endswith(('-begin', '-restore', '-delete-retained')):
            from .google_calendar import primary_events_route
            fields.update(('start', 'end'))
            primary_events_route(value.get('start'), value.get('end'))
        if op.endswith('-restore') and 'retained_version' in value:
            fields.add('retained_version')
            if type(value['retained_version']) is not str or not re.fullmatch('[a-f0-9]{64}', value['retained_version']):
                raise ValueError()
    elif op == WORKSPACE_INBOX_READ:
        fields.update(('generation', 'human_confirmed'))
        if (type(value.get('generation')) is not int or not 0 <= value['generation'] < 2**63
                or value.get('human_confirmed') is not True):
            raise ValueError()
    elif op in WORKSPACE_OPERATIONS:
        if op != 'workspace-status':
            fields.update(('generation', 'human_confirmed'))
            if (type(value.get('generation')) is not int or not 0 <= value['generation'] < 2**63 - 1
                    or value.get('human_confirmed') is not True):
                raise ValueError()
    elif op == 'lead-review-status':
        pass
    elif op == 'lead-review-confirm':
        fields.update(('review', 'human_confirmed'))
        if type(value.get('human_confirmed')) is not bool:
            raise ValueError()
        _lead_review(value.get('review'))
    elif op in MESSAGES_CALENDAR_REPLY_OPERATIONS:
        fields.add('token')
        if type(value.get('token')) is not str or not re.fullmatch('[a-f0-9]{32}', value['token']):
            raise ValueError()
        if op == 'messages-calendar-confirm':
            fields.add('human_confirmed')
            if type(value.get('human_confirmed')) is not bool:
                raise ValueError()
    elif op == 'messages-voice-review':
        fields.add('expires')
        if type(value.get('expires')) is not int or not 0 < value['expires'] < 253402300800:
            raise ValueError()
    elif op == 'messages-voice-approve':
        fields.update(('token', 'human_confirmed'))
        if (type(value.get('human_confirmed')) is not bool or type(value.get('token')) is not str
                or not re.fullmatch('[a-f0-9]{32}', value['token'])):
            raise ValueError()
    elif op == 'messages-voice-revoke':
        fields.add('human_confirmed')
        if value.get('human_confirmed') is not True:
            raise ValueError()
    elif op in ('messages-route-status', 'messages-calendar-request', 'messages-voice-status'):
        pass
    elif op == 'messages-route-pause':
        fields.add('human_confirmed')
        if value.get('human_confirmed') is not True:
            raise ValueError()
    elif op == 'messages-route-resume':
        fields.update(('resume_ticket', 'human_confirmed'))
        if (value.get('human_confirmed') is not True or type(value.get('resume_ticket')) is not str
                or not re.fullmatch('[a-f0-9]{64}', value['resume_ticket'])):
            raise ValueError()
    elif op == 'messages-professor-claim':
        fields.add('human_confirmed')
        if value.get('human_confirmed') is not True:
            raise ValueError()
    elif op in ('messages-professor-check', 'messages-professor-release'):
        if 'messages_origin' not in value:
            raise ValueError()
        _professor_origin_fields(value, fields)
    elif op in ('status','quiesce','gmail-status','gmail-activity','calendar-status','inbox-status',GMAIL_STORAGE_STATUS): pass
    elif op in _ASSIGNMENT_RETENTION_OPERATIONS:
        _assignment_retention_fields(value, op, fields)
    elif op in _ASSIGNMENT_LOCAL_OPERATIONS:
        _assignment_local_fields(value, op, fields)
    elif op in GMAIL_FOLLOWUP_SOURCE_CHECKS:
        fields.update(_FOLLOWUP_SOURCE_FIELDS)
        _followup_source_fields({key: value.get(key) for key in _FOLLOWUP_SOURCE_FIELDS})
    elif op == GMAIL_FOLLOWUP_DRAFT_REVIEW:
        fields.update(('reader', 'source', 'sender', 'draft'))
        if value.get('reader') not in ('standalone', 'workspace'):
            raise ValueError()
        _followup_source_fields(value.get('source'))
        _followup_sender_fields(value.get('sender'))
        _gmail_review_fields(value.get('draft'), reviewed=False)
    elif op in ('gmail-begin', 'gmail-disconnect', 'gmail-cancel-sign-in', 'calendar-begin', 'calendar-disconnect',
              'calendar-cancel-sign-in', 'calendar-read-primary', 'inbox-begin', 'inbox-disconnect',
              'inbox-cancel-sign-in', 'inbox-read-headers', INBOX_THREAD_READ) or op in WORKSPACE_THREAD_OPERATIONS:
        fields.update(('generation', 'human_confirmed'))
        if (type(value.get('generation')) is not int or not 0 <= value['generation'] < 2**63
                or value.get('human_confirmed') is not True):
            raise ValueError()
        if op in WORKSPACE_THREAD_OPERATIONS | {INBOX_THREAD_READ} or (op == 'inbox-read-headers' and 'thread_review' in value):
            fields.add('thread_review')
            if type(value.get('thread_review')) is not str or not re.fullmatch('[a-f0-9]{32}', value['thread_review']):
                raise ValueError()
        if 'thread_folder' in value and op in ('inbox-read-headers', WORKSPACE_THREAD_SAMPLE):
            if value['thread_folder'] != 'sent' or 'thread_review' not in value:
                raise ValueError()
            fields.add('thread_folder')
        if op in (INBOX_THREAD_READ, WORKSPACE_THREAD_READ):
            from .gmail_inbox import MESSAGE_ID

            fields.add('message_id')
            if type(value.get('message_id')) is not str or not MESSAGE_ID.fullmatch(value['message_id']):
                raise ValueError()
        if op == 'gmail-begin':
            _professor_origin_fields(value, fields)
        if op == 'calendar-read-primary':
            fields.update(('start', 'end'))
            if 'messages_calendar_token' in value:
                token = value['messages_calendar_token']
                if type(token) is not str or not re.fullmatch('[a-f0-9]{32}', token) or 'busy_only' in value:
                    raise ValueError()
                fields.add('messages_calendar_token')
                if 'messages_calendar_zone' in value:
                    from .planning_time import _zone
                    _zone(value['messages_calendar_zone'])
                    fields.add('messages_calendar_zone')
            if 'busy_only' in value:
                if value['busy_only'] is not True:
                    raise ValueError()
                fields.add('busy_only')
            if calendar_available:
                from .google_calendar import primary_events_route
                primary_events_route(value.get('start'), value.get('end'))
            elif any(type(value.get(key)) is not str or not 20 <= len(value[key]) <= 25
                     for key in ('start', 'end')):
                raise ValueError()
    elif op == CALENDAR_DATE_EXCLUSION:
        fields.update(('generation','human_confirmed','calendar_receipt','day','zone','calendar_window','work_exclusion'))
        if (type(value.get('generation')) is not int or not 0 <= value['generation'] < 2**63
                or value.get('human_confirmed') is not True or type(value.get('calendar_receipt')) is not str
                or not re.fullmatch('[a-f0-9]{32}', value['calendar_receipt'])):
            raise ValueError()
        _calendar_date_selection(value)
    elif op in INBOX_LABEL_OPERATIONS | WORKSPACE_LABEL_OPERATIONS:
        inbox_op = op.removeprefix('workspace-')
        fields.update(('generation', 'review'))
        if (type(value.get('generation')) is not int or not 0 <= value['generation'] < 2**63
                or type(value.get('review')) is not str or not re.fullmatch('[a-f0-9]{32}', value['review'])):
            raise ValueError()
        if inbox_op != 'inbox-cancel-label':
            fields.add('human_confirmed')
            if value.get('human_confirmed') is not True:
                raise ValueError()
        if inbox_op == 'inbox-read-label':
            fields.update(('ticket', 'index'))
            if (type(value.get('ticket')) is not str or not re.fullmatch('[a-f0-9]{32}', value['ticket'])
                    or type(value.get('index')) is not int or not 0 <= value['index'] < 20):
                raise ValueError()
    elif op in GMAIL_PROTECTED_OPERATIONS:
        from .gmail_authorization import _SUBJECT
        from .source_contacts import _address
        fields.update(('generation', 'subject', 'human_confirmed', 'lease_ticket'))
        if (type(value.get('generation')) is not int or not 0 <= value['generation'] < 2**63 - 1
                or type(value.get('subject')) is not str or not _SUBJECT.fullmatch(value['subject'])
                or value.get('human_confirmed') is not True
                or type(value.get('lease_ticket')) is not str
                or not re.fullmatch('[a-f0-9]{32}', value['lease_ticket'])):
            raise ValueError()
        if 'expected_email' in value:
            fields.add('expected_email')
            if type(value['expected_email']) is not str or not _address(value['expected_email']):
                raise ValueError()
    elif op in SMS_OPERATIONS:
        if op in SMS_LINK_OPERATIONS and op != "sms-link-status":
            fields.add("human_confirmed")
            if value.get("human_confirmed") is not True:
                raise ValueError()
            if op == "sms-link-enable":
                fields.add("proof")
                if type(value.get("proof")) is not str or not re.fullmatch("[a-f0-9]{64}", value["proof"]):
                    raise ValueError()
        elif op == "sms-review":
            fields.add("draft")
            _sms_review_fields(value.get("draft"), reviewed=False)
        elif op == "sms-send":
            fields.update(("review", "human_confirmed"))
            if value.get("human_confirmed") is not True:
                raise ValueError()
            _sms_review_fields(value.get("review"), reviewed=True)
    elif op in GMAIL_REVIEW_OPERATIONS:
        if op in ('gmail-review', 'gmail-recorded-outcome'):
            fields.update(('generation', 'connection_id', 'user_id', 'draft'))
            if (type(value.get('generation')) is not int or not 0 <= value['generation'] < 2**63
                    or not _discovery_id(value.get('user_id'))
                    or type(value.get('connection_id')) is not str
                    or not re.fullmatch('[A-Za-z0-9_-]{32}', value['connection_id'])):
                raise ValueError()
            _gmail_review_fields(value.get('draft'), reviewed=False)
            _professor_origin_fields(value, fields)
        elif op == 'gmail-send':
            fields.update(('review', 'human_confirmed'))
            if value.get('human_confirmed') is not True:
                raise ValueError()
            _gmail_review_fields(value.get('review'), reviewed=True)
        elif op == 'gmail-cancel':
            fields.add('review_id')
            if type(value.get('review_id')) is not str or not re.fullmatch('[a-f0-9]{32}', value['review_id']):
                raise ValueError()
    elif op in CANVAS_PROTECTED_OPERATIONS:
        fields.update(('generation', 'user_id', 'human_confirmed', 'lease_ticket'))
        if (type(value.get('generation')) is not int or not 0 <= value['generation'] < 2**63
                or not _discovery_id(value.get('user_id'))
                or value.get('human_confirmed') is not True
                or type(value.get('lease_ticket')) is not str
                or not re.fullmatch('[a-f0-9]{32}', value['lease_ticket'])):
            raise ValueError()
        if op == 'retain-refresh':
            fields.add('connection_id')
            if type(value.get('connection_id')) is not str or not re.fullmatch('[A-Za-z0-9_-]{32}', value['connection_id']):
                raise ValueError()
    elif op in ('begin','cancel','disconnect'):
        fields.add('generation')
        if type(value.get('generation')) is not int or not 0 <= value['generation'] < 2**63: raise ValueError()
        if op == 'begin':
            fields.add('human_confirmed')
            if value.get('human_confirmed') is not True: raise ValueError()
    elif op == 'read-syllabus-pdf':
        fields.update(('generation','ticket','sequence','course_id','file_id','connection_id','user_id','metadata_sha256','confirm_file_bytes'))
        if (type(value.get('generation')) is not int or not 0<=value['generation']<2**63 or
                type(value.get('sequence')) is not int or not 1<=value['sequence']<2**63 or
                any(type(value.get(k)) is not str or not re.fullmatch(pattern,value[k]) for k,pattern in
                    (('ticket','[a-f0-9]{32}'),('connection_id','[A-Za-z0-9_-]{32}'),('metadata_sha256','[a-f0-9]{64}'))) or
                any(not _discovery_id(value.get(k)) for k in ('course_id','file_id','user_id')) or
                value.get('confirm_file_bytes') is not True):raise ValueError()
    elif op in ('tutor', 'tutor-cancel', 'discover-courses', 'discover-syllabus', 'discover-assignments', 'discover-assignment-deadlines', 'discover-calendar', 'inspect-syllabus-file'):
        fields.update(('generation', 'ticket'))
        if (type(value.get('generation')) is not int or not 0 <= value['generation'] < 2**63
                or type(value.get('ticket')) is not str
                or not re.fullmatch('[a-f0-9]{32}', value['ticket'])):
            raise ValueError()
        if op in ('discover-courses', 'discover-syllabus', 'discover-calendar', 'inspect-syllabus-file'):
            _professor_origin_fields(value, fields)
        if op == 'tutor':
            purpose_flag = ('confirm_planning_preview' if 'confirm_planning_preview' in value
                            else 'confirm_local_tutoring')
            fields.update(('course_id', 'assignment_id', 'connection_id', 'user_id',
                           purpose_flag, 'confirm_admission_record'))
            for name in ('course_id', 'assignment_id', 'user_id'):
                identifier = value.get(name)
                if (type(identifier) is not str or not re.fullmatch('[1-9][0-9]{0,18}', identifier)
                        or int(identifier) >= 2**63):
                    raise ValueError()
            if 'confirm_local_model' in value:
                fields.add('confirm_local_model')
                if value['confirm_local_model'] is not True or purpose_flag == 'confirm_planning_preview':
                    raise ValueError()
            focus_keys = {'question_number', 'source_lines'} & value.keys()
            if focus_keys or 'expected_resource_sha256' in value:
                from .canvas_account_sources import canvas_valid_source_lines
                number = value.get('question_number')
                if (value.get('confirm_local_model') is not True or len(focus_keys) != 1
                        or ('question_number' in focus_keys and (type(number) is not str
                            or not re.fullmatch('[1-9][0-9]{0,2}', number)))
                        or ('source_lines' in focus_keys and not canvas_valid_source_lines(value['source_lines']))
                        or type(value.get('expected_resource_sha256')) is not str
                        or not re.fullmatch('[a-f0-9]{64}', value['expected_resource_sha256'])):
                    raise ValueError()
                fields.update(focus_keys | {'expected_resource_sha256'})
            connection = value.get('connection_id')
            if type(connection) is not str or not re.fullmatch('[A-Za-z0-9_-]{32}', connection):
                raise ValueError()
            if value.get(purpose_flag) is not True or value.get('confirm_admission_record') is not True:
                raise ValueError()
        if op == 'inspect-syllabus-file':
            fields.update(('course_id', 'file_id', 'connection_id', 'user_id', 'confirm_file_metadata'))
            if (not _discovery_id(value.get('course_id')) or not _discovery_id(value.get('file_id'))
                    or not _discovery_id(value.get('user_id')) or value.get('confirm_file_metadata') is not True
                    or type(value.get('connection_id')) is not str
                    or not re.fullmatch('[A-Za-z0-9_-]{32}', value['connection_id'])):
                raise ValueError()
        if op == 'discover-calendar':
            from .canvas_read import _path
            fields.update(('course_id', 'day', 'connection_id', 'user_id', 'confirm_class_date'))
            if (not _discovery_id(value.get('course_id')) or not _discovery_id(value.get('user_id'))
                    or type(value.get('connection_id')) is not str
                    or not re.fullmatch('[A-Za-z0-9_-]{32}', value['connection_id'])
                    or value.get('confirm_class_date') is not True):
                raise ValueError()
            if 'section_id' in value:
                fields.add('section_id')
                if not _discovery_id(value['section_id']):
                    raise ValueError()
            if 'course_time_zone' in value:
                fields.add('course_time_zone')
                from .canvas_instructors import canvas_course_time_zone
                if canvas_course_time_zone(value['course_time_zone']) is None:
                    raise ValueError()
            _path('course-calendar', value['course_id'], calendar_day=value.get('day'),
                  course_time_zone=value.get('course_time_zone'))
        if op in ('discover-assignments', 'discover-assignment-deadlines'):
            agenda = op == 'discover-assignment-deadlines'
            confirmation = 'confirm_assignment_deadlines' if agenda else 'confirm_assignment_list'
            fields.update(('connection_id', 'user_id', 'course_id', confirmation))
            if agenda:
                from .canvas_assignment import canvas_deadline_window
                window = value.get('deadline_window')
                if type(window) is not dict or set(window) != {'start_day', 'end_day', 'zone'}:
                    raise ValueError()
                canvas_deadline_window(**window)
                fields.add('deadline_window')
            if not agenda and 'assignment_search' in value:
                from .canvas_read import _assignment_search_text
                fields.add('assignment_search')
                if not _assignment_search_text(value['assignment_search']):
                    raise ValueError()
            if 'assignment_continuation' in value:
                fields.add('assignment_continuation')
                token = value['assignment_continuation']
                if type(token) is not str or re.fullmatch('[a-f0-9]{32}', token) is None:
                    raise ValueError()
            if (not _discovery_id(value.get('user_id')) or not _discovery_id(value.get('course_id'))
                    or type(value.get('connection_id')) is not str
                    or not re.fullmatch('[A-Za-z0-9_-]{32}', value['connection_id'])
                    or value.get(confirmation) is not True):
                raise ValueError()
        if op in ('discover-courses', 'discover-syllabus'):
            fields.update(('connection_id', 'user_id', 'confirm_instructor_discovery'))
            if (not _discovery_id(value.get('user_id'))
                    or type(value.get('connection_id')) is not str
                    or not re.fullmatch('[A-Za-z0-9_-]{32}', value['connection_id'])
                    or value.get('confirm_instructor_discovery') is not True):
                raise ValueError()
            if op == 'discover-courses':
                fields.add('course_clue')
                from .canvas_instructors import canvas_course_matcher
                canvas_course_matcher(value.get('course_clue'))
            else:
                fields.add('course_id')
                if not _discovery_id(value.get('course_id')):
                    raise ValueError()
                if 'confirm_teacher_records' in value:
                    fields.add('confirm_teacher_records')
                    if value['confirm_teacher_records'] is not True:
                        raise ValueError()
    elif op == 'callback':
        fields.add('callback_url')
        text = value.get('callback_url')
        if type(text) is not str or not 1 <= len(text) <= 8192 or not text.isascii() or any(ord(c)<=32 or ord(c)==127 for c in text): raise ValueError()
    else: raise ValueError()
    if set(value) != fields: raise ValueError()
    return value


def _discovery_id(value):
    return (type(value) is str and re.fullmatch('[1-9][0-9]{0,18}', value)
            and int(value) < 2**63)


def _course_date_pair(start, end):
    from .planning_time import TimeFault, parse_instant
    try:
        first, last = parse_instant(start, None), parse_instant(end, None)
    except TimeFault:
        return None
    if first >= last:
        return None
    return {key:value.isoformat().replace('+00:00','Z') for key,value in (('start',first),('end',last))}


def _course_choices(rows, envelope):
    from collections import Counter
    from unicodedata import normalize

    sources = rows[:20]
    matches = [dict(course_id=row['course_id'],
                    code=row['fields']['course_code'].get('value') or '',
                    name=row['fields']['name'].get('value') or '') for row in sources]
    for row, source in zip(matches,sources):
        fields = source['fields']
        dates = _course_date_pair(fields['start_at'].get('value'),fields['end_at'].get('value'))
        if dates is not None:
            row['course_dates'] = dates

    def over_limit():
        return len(json.dumps(dict(envelope, matches=matches), ensure_ascii=True)) > 7300

    if over_limit():
        titles = [' · '.join(value.strip() for value in (row['code'], row['name']) if value.strip())
                  for row in matches]
        identities = [normalize('NFC', ' '.join(title.split())).lower() for title in titles]
        counts = Counter(identities)
        for row, identity in zip(matches, identities):
            if counts[identity] == 1:
                row.pop('course_dates', None)
    if over_limit():
        # Optional labels should not displace course identities the user can select.
        for row in matches:
            row.pop('course_dates', None)
    while matches and over_limit():
        matches.pop()
    return matches


def _discovery_result(value, op, client):
    from .canvas_instructors import canvas_course_matcher
    from .source_contacts import _address

    base = {'profile', 'origin'}
    if value.get('origin') != client.origin or value.get('profile') != 'canvas-' + op + '-v1':
        raise ValueError()
    if op == 'discover-courses':
        if set(value) != base | {'course_clue', 'matches', 'coverage_complete'}:
            raise ValueError()
        matches = canvas_course_matcher(value['course_clue'])
        rows = value['matches']
        if type(rows) is not list or len(rows) > 20 or value['coverage_complete'] is not False:
            raise ValueError()
        seen = set()
        for row in rows:
            fields = {'course_id', 'code', 'name'}
            if (type(row) is not dict or set(row) not in (fields,fields|{'course_dates'})
                    or not _discovery_id(row['course_id']) or row['course_id'] in seen
                    or type(row['code']) is not str or len(row['code'].encode('utf-8')) > 256
                    or type(row['name']) is not str or len(row['name'].encode('utf-8')) > 256
                    or not matches(row['code'], row['name'])):
                raise ValueError()
            if 'course_dates' in row:
                dates = row['course_dates']
                if (type(dates) is not dict or set(dates) != {'start','end'}
                        or _course_date_pair(dates['start'],dates['end']) != dates):
                    raise ValueError()
            seen.add(row['course_id'])
    else:
        fields = base | {'course_id', 'resource_sha256', 'contacts', 'omitted_contacts'}
        if 'file_references' in value:
            fields.add('file_references')
            files = value['file_references']
            if (type(files) is not list or len(files) > 8 or len(set(files)) != len(files)
                    or any(not _discovery_id(file) for file in files)):
                raise ValueError()
        if 'course_time_zone' in value:
            from .canvas_instructors import canvas_course_time_zone
            fields.add('course_time_zone')
            if canvas_course_time_zone(value['course_time_zone']) is None:
                raise ValueError()
        if 'syllabus_unavailable' in value:
            fields.add('syllabus_unavailable')
            if (value['syllabus_unavailable'] is not True or value.get('contacts') != []
                    or value.get('omitted_contacts') != 0 or 'teachers' not in value):
                raise ValueError()
        if 'teachers' in value:
            fields.update(('teachers', 'student_sections'))
            sections = value.get('student_sections')
            if (type(sections) is not list or len(sections) > 128
                    or any(not _discovery_id(section) for section in sections)
                    or len(set(sections)) != len(sections)):
                raise ValueError()
            teachers = value['teachers']
            if type(teachers) is not list or len(teachers) > 16:
                raise ValueError()
            for row in teachers:
                if (type(row) is not dict or set(row) != {'name', 'section_id', 'address'}
                        or type(row['name']) is not str or not 1 <= len(row['name'].encode('utf-8')) <= 256
                        or (row['section_id'] is not None and not _discovery_id(row['section_id']))
                        or (row['address'] is not None and (type(row['address']) is not str or not _address(row['address'])))):
                    raise ValueError()
        if (set(value) != fields
                or not _discovery_id(value['course_id'])
                or type(value['resource_sha256']) is not str
                or not re.fullmatch('[a-f0-9]{64}', value['resource_sha256'])
                or type(value['omitted_contacts']) is not int or value['omitted_contacts'] < 0
                or type(value['contacts']) is not list or len(value['contacts']) > 16):
            raise ValueError()
        for row in value['contacts']:
            if (type(row) is not dict or set(row) != {'address', 'line', 'excerpt'}
                    or type(row['address']) is not str or not _address(row['address'])
                    or type(row['line']) is not int or not 1 <= row['line'] <= 16384
                    or (row['excerpt'] is not None and (type(row['excerpt']) is not str
                        or len(row['excerpt'].encode('utf-8')) > 256
                        or row['address'] not in row['excerpt'] or len(row['excerpt'].splitlines()) != 1))):
                raise ValueError()
    return value


def _pdf_contacts(value, metadata, digest):
    from .source_contacts import _address
    _pdf_text_result(value,digest)
    rows=[];omitted=0
    for page in value['pages']:
        for number,line in enumerate(page['text'].splitlines(),1):
            for word in line.split():
                address=word.strip('()<>[],.;:')
                if _address(address):
                    if len(rows)<16:rows.append(dict(address=address,page=page['page'],line=number))
                    else:omitted+=1
    return dict(profile='canvas-pdf-contact-candidates-v1',origin=metadata['origin'],course_id=metadata['course_id'],
                file_id=metadata['file_id'],metadata_sha256=metadata['source_sha256'],content_sha256=digest,contacts=rows,
                omitted_contacts=omitted,has_text_gaps=value['has_text_gaps'],recipient_verified=False)


def _pdf_contacts_result(value,client):
    from .source_contacts import _address
    if (client is None or set(value)!={'profile','origin','course_id','file_id','metadata_sha256','content_sha256',
            'contacts','omitted_contacts','has_text_gaps','recipient_verified'} or
            value['profile']!='canvas-pdf-contact-candidates-v1' or value['origin']!=client.origin or
            not _discovery_id(value['course_id']) or not _discovery_id(value['file_id']) or
            any(type(value[k]) is not str or not re.fullmatch('[a-f0-9]{64}',value[k]) for k in ('metadata_sha256','content_sha256')) or
            type(value['contacts']) is not list or len(value['contacts'])>16 or
            type(value['omitted_contacts']) is not int or not 0<=value['omitted_contacts']<=32768 or
            type(value['has_text_gaps']) is not bool or value['recipient_verified'] is not False):raise ValueError()
    for row in value['contacts']:
        if (type(row) is not dict or set(row)!={'address','page','line'} or type(row['address']) is not str or not _address(row['address']) or
                type(row['page']) is not int or not 1<=row['page']<=20 or
                type(row['line']) is not int or not 1<=row['line']<=16385):raise ValueError()
    return value


def _lead_review(value):
    if (type(value) is not dict or set(value) != {'ticket', 'change', 'reason'}
            or type(value['ticket']) is not str or not re.fullmatch('[a-f0-9]{32}', value['ticket'])
            or value['reason'] != 'This priority is outside the automatic grant.'):
        raise ValueError()
    change = value['change']
    fields = {'business', 'role', 'destination', 'lead', 'version', 'priority'}
    if (type(change) is not dict or set(change) != fields
            or not all(type(change[k]) is str and re.fullmatch('[A-Za-z0-9_.:-]{1,128}', change[k]) for k in fields)
            or change['priority'] not in ('normal', 'high', 'urgent')):
        raise ValueError()


def _control_result(value, op, client):
    if type(value) is not dict: raise ValueError()
    if op == GMAIL_FOLLOWUP_DRAFT_REVIEW:
        if set(value) != {'profile', 'sender', 'draft'} or value['profile'] != 'gmail-followup-draft-review-v1':
            raise ValueError()
        _followup_sender_fields(value['sender'])
        _gmail_review_fields(value['draft'], reviewed=False)
        return value
    if op in GMAIL_FOLLOWUP_SOURCE_CHECKS:
        if set(value) != {'current'} or type(value['current']) is not bool:
            raise ValueError()
        return value
    if op in WORKSPACE_OPERATIONS:
        from .gmail_authorization import GoogleWorkspaceAuthorization

        packet = dict(value)
        purposes = packet.pop('granted_purposes')
        requested = packet.pop('requested_purposes')
        supported = GoogleWorkspaceAuthorization.purpose_scopes()
        if (type(requested) is not list or not 1 <= len(requested) <= len(supported)
                or any(type(item) is not str or item not in supported for item in requested)
                or len(set(requested)) != len(requested)):
            raise ValueError()
        if (type(purposes) is not list or any(type(item) is not str for item in purposes)
                or len(set(purposes)) != len(purposes)
                or any(item not in requested for item in purposes)
                or bool(purposes) != (packet.get('phase') == 'connected')):
            raise ValueError()
        scopes = None
        if op == 'workspace-begin':
            scopes = packet.pop('requested_scopes')
            from .gmail_authorization import EMAIL_SCOPE
            if scopes != ['openid', EMAIL_SCOPE, *(supported[item] for item in requested)]:
                raise ValueError()
        _google_control_result(packet, op, purpose='workspace', workspace_scopes=scopes)
        return value
    if op == 'lead-review-status':
        if set(value) != {'review'}:
            raise ValueError()
        if value['review'] is not None:
            _lead_review(value['review'])
        return value
    if op == 'lead-review-confirm':
        if set(value) != {'status'} or value['status'] not in (
                'applied', 'duplicate-applied', 'refused', 'stale-record', 'not-dispatched',
                'outcome-unknown', 'duplicate-outcome-unknown', 'decision-conflict', 'receipt-unavailable'):
            raise ValueError()
        return value
    if op == 'messages-calendar-request':
        if value == {'status': 'unavailable'}:
            return value
        if (set(value) != {'status', 'day', 'token'} or value['status'] != 'review-available'
                or type(value['token']) is not str or not re.fullmatch('[a-f0-9]{32}', value['token'])):
            raise ValueError()
        if value['day'] is not None:
            from .planning_time import parse_date
            parse_date(value['day'])
        return value
    if op == 'messages-calendar-draft':
        if (set(value) != {'token', 'text', 'assistant', 'conversation', 'participant'}
                or type(value['token']) is not str or not re.fullmatch('[a-f0-9]{32}', value['token'])
                or type(value['text']) is not str or not 1 <= len(value['text'].encode('utf-8')) <= 1024
                or not all(type(value[key]) is str and re.fullmatch(r'[A-Za-z0-9_.:-]{1,160}', value[key])
                           for key in ('assistant', 'conversation', 'participant'))):
            raise ValueError()
        return value
    if op == 'messages-calendar-outcome':
        if value == {'status': 'unavailable'}:
            return value
        if (set(value) != {'submission', 'delivery'}
                or value['submission'] not in ('accepted', 'refused', 'outcome-unknown')
                or value['delivery'] not in ('unconfirmed', 'delivered', 'undelivered')
                or (value['submission'] == 'refused' and value['delivery'] != 'unconfirmed')):
            raise ValueError()
        return value
    if op == 'messages-calendar-confirm':
        if set(value) != {'status'} or value['status'] not in (
                'accepted', 'canceled', 'refused', 'duplicate', 'receipt-unavailable', 'outcome-unknown'):
            raise ValueError()
        return value
    if op == 'messages-voice-review':
        identity = {'assistant', 'conversation', 'participant', 'account', 'caller', 'profile'}
        if (set(value) != identity | {'business', 'token', 'expires'}
                or not all(type(value[key]) is str and re.fullmatch(
                    r'[A-Za-z0-9_.:-]{1,160}' if key in ('assistant', 'conversation', 'participant')
                    else r'[A-Za-z0-9_.:+-]{1,128}', value[key]) for key in identity)
                or (value['business'] is not None and
                    (type(value['business']) is not str or not re.fullmatch(r'[A-Za-z0-9_.:+-]{1,128}', value['business'])))
                or type(value['token']) is not str or not re.fullmatch('[a-f0-9]{32}', value['token'])
                or type(value['expires']) is not int or not 0 < value['expires'] < 253402300800):
            raise ValueError()
        return value
    if op == 'messages-voice-approve' and value == {'phase': 'canceled'}:
        return value
    if op in MESSAGES_VOICE_OPERATIONS:
        if value.get('phase') == 'enabled':
            if (set(value) != {'phase', 'expires'} or type(value['expires']) is not int
                    or not 0 < value['expires'] < 253402300800):
                raise ValueError()
        elif set(value) != {'phase'} or value['phase'] not in (
                'disabled', 'expired', 'review-required', 'unavailable'):
            raise ValueError()
        return value
    if op in MESSAGES_ROUTE_OPERATIONS:
        phase = value.get('phase')
        if phase not in ('enabled', 'opted-out', 'unavailable'):
            raise ValueError()
        if not set(value) <= {'phase', 'resume_ticket', 'latest_reply', 'latest_calendar_reply'}:
            raise ValueError()
        if 'resume_ticket' in value and (phase != 'opted-out' or type(value['resume_ticket']) is not str
                or not re.fullmatch('[a-f0-9]{64}', value['resume_ticket'])):
            raise ValueError()
        if 'latest_calendar_reply' in value:
            calendar = value['latest_calendar_reply']
            if phase != 'enabled' or type(calendar) is not dict or set(calendar) != {'submission', 'delivery'}:
                raise ValueError()
            _control_result(calendar, 'messages-calendar-outcome', client)
        if 'latest_reply' in value:
            reply = value['latest_reply']
            if (phase == 'unavailable' or type(reply) is not dict or set(reply) != {'submission', 'delivery'}
                    or reply['submission'] not in ('accepted', 'outcome-unknown')
                    or reply['delivery'] not in ('unconfirmed', 'delivered', 'undelivered')):
                raise ValueError()
        return value
    if op == 'messages-professor-claim':
        if value == {'status': 'canvas-connection-required'}:
            return value
        if (set(value) != {'profile', 'messages_origin', 'text'}
                or value['profile'] != 'messages-professor-review-v1'
                or type(value['messages_origin']) is not str
                or not re.fullmatch('[a-f0-9]{32}', value['messages_origin'])
                or type(value['text']) is not str or not value['text'].strip()
                or len(value['text'].encode('utf-8')) > 1024):
            raise ValueError()
        return value
    if op == 'messages-professor-release':
        if set(value) != {'released'} or type(value['released']) is not bool:
            raise ValueError()
        return value
    if op == 'messages-professor-check':
        if set(value) != {'current'} or type(value['current']) is not bool:
            raise ValueError()
        return value
    if op in _ASSIGNMENT_LOCAL_OPERATIONS:
        return _assignment_local_result(value, op)
    if op in _ASSIGNMENT_RETENTION_OPERATIONS:
        expected = {'profile', 'course_id', 'assignment_id', 'resource_sha256', 'ticket', 'generation'}
        if (set(value) != expected or value['profile'] != 'canvas-assignment-retained-v1'
                or any(not _discovery_id(value[key]) for key in ('course_id', 'assignment_id'))
                or type(value['generation']) is not int or not 1 <= value['generation'] < 2**63
                or type(value['ticket']) is not str or not re.fullmatch('[a-f0-9]{32}', value['ticket'])
                or type(value['resource_sha256']) is not str or not re.fullmatch('[a-f0-9]{64}', value['resource_sha256'])):
            raise ValueError()
        return value
    if op == 'read-syllabus-pdf':return _pdf_contacts_result(value,client)
    if op == 'forget-refresh':
        if (set(value) != {'profile', 'generation', 'user_id'}
                or value['profile'] != 'canvas-protected-forgotten-v1'
                or type(value['generation']) is not int or not 0 <= value['generation'] < 2**63
                or not _discovery_id(value['user_id'])):
            raise ValueError()
        return value
    if op in SMS_OPERATIONS:
        return _sms_result(value, op)
    if op in GMAIL_REVIEW_OPERATIONS:
        return _gmail_review_result(value, op)
    if op == GMAIL_STORAGE_STATUS:
        from .gmail_authorization import _CLIENT_ID, _SUBJECT
        if (set(value) != {'profile', 'generation', 'phase', 'email', 'subject', 'client_id'}
                or value['profile'] != 'gmail-storage-status-v1'
                or type(value['client_id']) is not str or not _CLIENT_ID.fullmatch(value['client_id'])):
            raise ValueError()
        identity = value['phase'] in ('connected', 'expired')
        subject = value['subject']
        if ((identity and (type(subject) is not str or not _SUBJECT.fullmatch(subject)))
                or (not identity and subject is not None)):
            raise ValueError()
        _gmail_control_result(dict(profile='gmail-desktop-control-v1', **{
            key:value[key] for key in ('generation', 'phase', 'email')}), 'gmail-status')
        if value['phase'] == 'unconfigured':
            raise ValueError()
        return value
    if op in GMAIL_PROTECTED_OPERATIONS:
        if op == 'gmail-resume-sender' and value.get('profile') != 'gmail-saved-reconnect-v1':
            if value.get('phase') != 'connected':
                raise ValueError()
            return _gmail_control_result(value, op)
        expected_profile = 'gmail-saved-reconnect-v1' if op == 'gmail-resume-sender' else op + '-v1'
        if (set(value) != {'profile', 'generation'}
                or value['profile'] != expected_profile or type(value['generation']) is not int
                or not 0 <= value['generation'] < 2**63):
            raise ValueError()
        return value
    if op in INBOX_CONNECTION_OPERATIONS:
        return _google_control_result(value, op, purpose='inbox')
    if op in INBOX_READ_OPERATIONS | WORKSPACE_LABEL_OPERATIONS | WORKSPACE_THREAD_OPERATIONS | {'inbox-cancel-label', WORKSPACE_INBOX_READ}:
        inbox_op = op.removeprefix('workspace-')
        from .gmail_inbox import LABEL_PREVIEW, check_label_choices, check_inbox_preview, check_thread_preview
        if type(value.get('generation')) is not int or not 0 <= value['generation'] < 2**63:
            raise ValueError()
        packet = {key: item for key, item in value.items() if key != 'generation'}
        if inbox_op == 'inbox-cancel-label':
            if packet != {'profile':'gmail-label-review-canceled-v1'}:
                raise ValueError()
        elif inbox_op == 'inbox-list-labels':
            check_label_choices(packet)
        elif inbox_op == INBOX_THREAD_READ:
            has_receipt = 'followup_source_receipt' in packet
            receipt = packet.pop('followup_source_receipt', None)
            check_thread_preview(packet)
            if has_receipt and (type(receipt) is not str or not re.fullmatch('[a-f0-9]{32}', receipt)
                                or not any(row['message_id'] == packet['selected_message_id'] and row['mailbox_state'] == 'sent'
                                           for row in packet['rows'])):
                raise ValueError()
        else:
            check_inbox_preview(packet)
            if (packet['profile'] == LABEL_PREVIEW) != (inbox_op == 'inbox-read-label'):
                raise ValueError()
        return value
    if op in _ALL_CALENDAR_AVAILABILITY:
        phase = value.get('phase')
        base = {'profile', 'phase'}
        if value.get('profile') != 'calendar-availability-v1':
            raise ValueError()
        if phase == 'ready':
            from .google_calendar import primary_events_route
            from .google_calendar import _instant
            suggestion = {'suggestion'} if op.endswith(('-suggest', '-fit')) else set()
            if (set(value) != base | {'start', 'end', 'count'} | suggestion or
                    type(value['count']) is not int or not 0 <= value['count'] <= 50):
                raise ValueError()
            primary_events_route(value['start'], value['end'])
            interval = value.get('suggestion')
            if interval is not None:
                from datetime import timedelta
                if type(interval) is not dict or set(interval) != {'start', 'end'}:
                    raise ValueError()
                start, end = _instant(interval['start']), _instant(interval['end'])
                if not (_instant(value['start']) <= start < end <= _instant(value['end'])
                        and end - start == timedelta(minutes=30)):
                    raise ValueError()
        elif phase not in ('paused', 'waiting', 'partial', 'read-unavailable') or set(value) != base:
            raise ValueError()
        return value
    if op in _ALL_CALENDAR_CHANGES:
        operation = op.split('calendar-change-', 1)[1]
        state = value.get('status')
        expected = {'begin': {'reviewed', 'incomplete'}, 'refresh': {'compared', 'incomplete', 'busy'},
                    'pause': {'paused'}, 'resume': {'resumed'}, 'clear': {'cleared'},
                    'retain': {'retained'}, 'restore': {'restored'}, 'delete-retained': {'deleted-retained'},
                    'retained-status': {'retained-status','not-retained'}, 'delete-saved': {'deleted-retained'}}[operation]
        if type(state) is not str or state not in expected:
            raise ValueError()
        counts = {'reviewed': {'count'}, 'compared': {'added', 'removed', 'changed'}}.get(state, set())
        details = {'retained': {'expires'}, 'restored': {'expires','start','end'},
                   'deleted-retained': {'existed'},
                   'retained-status': {'expires','start','end','retained_version'}}.get(state, set())
        if (set(value) != {'profile', 'generation', 'status', *counts, *details} or
                value['profile'] != 'calendar-change-review-v1' or type(value['generation']) is not int or
                not 0 <= value['generation'] < 2**63 or
                any(type(value[key]) is not int or not 0 <= value[key] <= 50 for key in counts)):
            raise ValueError()
        if 'expires' in details and (type(value['expires']) is not int or not 0 < value['expires'] < 2**53):
            raise ValueError()
        if state == 'retained-status' and (type(value['retained_version']) is not str or
                not re.fullmatch('[a-f0-9]{64}', value['retained_version'])):
            raise ValueError()
        if state in ('restored','retained-status'):
            from .google_calendar import primary_events_route
            primary_events_route(value['start'],value['end'])
        if state == 'deleted-retained' and type(value['existed']) is not bool:
            raise ValueError()
        if state == 'compared' and max(value['added'], value['removed']) + value['changed'] > 50:
            raise ValueError()
        return value
    if op in CALENDAR_CONNECTION_OPERATIONS:
        return _google_control_result(value, op, purpose='calendar')
    if op == CALENDAR_DATE_EXCLUSION:
        if set(value) != {'profile','generation','day','zone','calendar_window','work_exclusion','summary','work_windows','fixed_overlap_windows'}:
            raise ValueError()
        _calendar_date_selection(value)
        limits = {'planned_work_minutes':1560, 'unplaced_work_minutes':288000,
                  'fixed_overlap_count':100, 'work_block_count':1560, 'standard_work_minutes':1560,
                  'work_items_starting_later':100, 'work_items_without_a_block':100}
        summary = value['summary']
        if (value['profile'] != 'calendar-date-exclusion-v1' or type(value['generation']) is not int
                or not 0 <= value['generation'] < 2**63 or type(summary) is not dict or summary.keys() != limits.keys()
                or any(type(summary[key]) is not int or not 0 <= summary[key] <= bound for key,bound in limits.items())):
            raise ValueError()
        from .day_plan import DayPlanError, parse_work_exclusion
        from .planning_time import parse_instant
        from datetime import timedelta
        minute = timedelta(minutes=1)
        windows = value['work_windows']
        if type(windows) is not list or len(windows) != min(8, summary['work_block_count']):
            raise ValueError()
        lower, upper = parse_work_exclusion(value['calendar_window'])
        exclude_start, exclude_end = parse_work_exclusion(value['work_exclusion'])
        fixed_windows = value['fixed_overlap_windows']
        if type(fixed_windows) is not list or len(fixed_windows) != min(8, summary['fixed_overlap_count']):
            raise ValueError()
        previous = (exclude_start, exclude_start)
        for window in fixed_windows:
            try:
                first, last = parse_work_exclusion(window)
            except DayPlanError:
                raise ValueError() from None
            if not exclude_start <= first < last <= exclude_end or (first, last) < previous:
                raise ValueError()
            previous = (first, last)
        previous_end = lower
        placed = 0
        for window in windows:
            if type(window) is not dict or set(window) != {'start','end'}:
                raise ValueError()
            start, end = (parse_instant(window[key],None) for key in ('start','end'))
            if (any(window[key] != instant.isoformat().replace('+00:00','Z')
                    for key,instant in (('start',start),('end',end))) or
                    not previous_end <= start < end <= upper or (start < exclude_end and end > exclude_start)):
                raise ValueError()
            duration = end - start
            if duration % minute:
                raise ValueError()
            placed += duration // minute
            previous_end = end
        hidden = summary['work_block_count'] - len(windows)
        if (placed + hidden > summary['planned_work_minutes'] or
                (not hidden and placed != summary['planned_work_minutes'])):
            raise ValueError()
        return value
    if op in ('calendar-read-primary', WORKSPACE_CALENDAR_READ):
        from .google_calendar import check_control_result
        return check_control_result(value)
    if op == 'gmail-activity':
        counts = ('accepted', 'refused', 'unconfirmed')
        if (set(value) != {'profile', 'generation', *counts}
                or value['profile'] != 'gmail-sender-activity-v1'
                or any(type(value[key]) is not int or not 0 <= value[key] < 2**53
                       for key in ('generation', *counts))):
            raise ValueError()
        return value
    if op in GMAIL_CONNECTION_OPERATIONS:
        return _gmail_control_result(value, op)
    if op == 'discover-calendar':
        from .canvas_instructors import canvas_course_time_zone, canvas_event_instant
        from .planning_time import _zone, parse_date
        fields = {'profile', 'origin', 'course_id', 'day', 'candidates', 'omitted_count',
                  'resource_sha256', 'coverage_complete'}
        zone = None
        if 'section_id' in value:
            fields.add('section_id')
            if not _discovery_id(value['section_id']):
                raise ValueError()
        if 'course_time_zone' in value:
            fields.add('course_time_zone')
            if canvas_course_time_zone(value['course_time_zone']) is None:
                raise ValueError()
            zone = _zone(value['course_time_zone'])
        if (set(value) != fields
                or value['profile'] != 'canvas-course-calendar-candidates-v1'
                or value['origin'] != client.origin or not _discovery_id(value['course_id'])
                or value['coverage_complete'] is not False
                or type(value['omitted_count']) is not int or not 0 <= value['omitted_count'] <= 128
                or type(value['resource_sha256']) is not str
                or not re.fullmatch('[a-f0-9]{64}', value['resource_sha256'])
                or type(value['candidates']) is not list or len(value['candidates']) > 20):
            raise ValueError()
        parse_date(value['day'])
        ids, locators = set(), set()
        for row in value['candidates']:
            if (type(row) is not dict or set(row) != {'event_id','title','start_at','end_at','locator'}
                    or not _discovery_id(row['event_id']) or row['event_id'] in ids
                    or type(row['title']) is not str or not 1 <= len(row['title'].encode('utf-8')) <= 256
                    or type(row['locator']) is not str or not re.fullmatch('/(?:0|[1-9][0-9]{0,2})', row['locator'])
                    or int(row['locator'][1:]) >= 128 or row['locator'] in locators):
                raise ValueError()
            start = canvas_event_instant(row['start_at'])
            end = canvas_event_instant(row['end_at'])
            event_day = start.astimezone(zone).date().isoformat() if zone else row['start_at'][:10]
            if event_day != value['day'] or start >= end:
                raise ValueError()
            ids.add(row['event_id'])
            locators.add(row['locator'])
        return value
    if op == 'inspect-syllabus-file':
        from .canvas_syllabus_file import check_file_metadata
        return check_file_metadata(value, origin=client.origin)
    if op == 'discover-assignment-deadlines':
        from .canvas_assignment import validate_deadline_reply
        return validate_deadline_reply(value, client.origin)
    if op == 'discover-assignments':
        fields = {'profile','origin','course_id','matches','coverage_complete'}
        if 'assignment_continuation' in value:
            fields.add('assignment_continuation')
            token = value['assignment_continuation']
            if type(token) is not str or re.fullmatch('[a-f0-9]{32}', token) is None:
                raise ValueError()
        if (set(value) != fields
                or value['profile'] != 'canvas-discover-assignments-v1' or value['origin'] != client.origin
                or not _discovery_id(value['course_id']) or value['coverage_complete'] is not False
                or type(value['matches']) is not list or len(value['matches']) > 10):
            raise ValueError()
        seen = set()
        for row in value['matches']:
            if (type(row) is not dict or set(row) != {'assignment_id','title'}
                    or not _discovery_id(row['assignment_id']) or row['assignment_id'] in seen
                    or type(row['title']) is not str or not row['title'].strip()
                    or len(row['title'].encode('utf-8')) > 256):
                raise ValueError()
            seen.add(row['assignment_id'])
        return value
    if op in ('discover-courses', 'discover-syllabus'):
        return _discovery_result(value, op, client)
    if op == 'tutor':
        fields = {'profile', 'origin', 'course_id', 'assignment_id', 'resource_sha256',
                  'locator', 'text', 'omitted_link_destinations'}
        if 'planning_claims' in value:
            from .canvas_assignment import _Invalid, _field
            claims = value['planning_claims']
            if (type(claims) is not dict or set(claims) != {'title', 'due_state', 'due_at'}
                    or 'explanation' in value or claims['due_state'] not in ('missing', 'null', 'value')):
                raise ValueError()
            try:
                _field({'name': claims['title']}, 'name')
                due = _field({'due_at': claims['due_at']}, 'due_at')
            except _Invalid:
                raise ValueError('invalid Canvas planning claims') from None
            if (claims['due_state'] == 'value') != (due['state'] == 'value'):
                raise ValueError()
            fields.add('planning_claims')
        bounds = None
        focus_keys = {'question_number', 'source_lines'} & value.keys()
        if focus_keys:
            from .canvas_account_sources import canvas_focus_range, canvas_valid_source_lines
            number = value.get('question_number')
            if (len(focus_keys) != 1 or 'explanation' not in value or type(value.get('text')) is not str
                    or ('question_number' in focus_keys and (type(number) is not str
                        or not re.fullmatch('[1-9][0-9]{0,2}', number)))
                    or ('source_lines' in focus_keys and not canvas_valid_source_lines(value['source_lines']))):
                raise ValueError()
            bounds = canvas_focus_range(value['text'], number, value.get('source_lines'))
            fields.update(focus_keys)
        if 'explanation' in value:
            fields.add('explanation')
            explanation = value['explanation']
            if (type(explanation) is not dict or set(explanation) != {'answer','evidence_ids','limit_ids'}
                    or any(type(explanation[key]) is not list or len(explanation[key]) > 4
                           for key in ('evidence_ids','limit_ids'))):
                raise ValueError()
            ids = explanation['evidence_ids'] + explanation['limit_ids']
            lines = value['text'].splitlines() if type(value.get('text')) is str else []
            if any(type(key) is not str or not re.fullmatch('u(?:0|[1-9][0-9]?)', key)
                   or int(key[1:]) >= len(lines) or not lines[int(key[1:])].strip()
                   or (bounds is not None and not bounds[0] <= int(key[1:]) < bounds[1]) for key in ids):
                raise ValueError()
            answer = explanation['answer']
            if (len(ids) != len(set(ids)) or (answer is None and ids)
                    or (answer is not None and (type(answer) is not str or not answer.strip()
                        or len(answer.encode('utf-8')) > 1024 or not explanation['evidence_ids']))):
                raise ValueError()
        if (set(value) != fields
                or value['profile'] != 'canvas-tutoring-text-v1' or value['origin'] != client.origin
                or value['locator'] != '/description' or type(value['text']) is not str
                or not 1 <= len(value['text'].encode('utf-8')) <= 2048
                or type(value['omitted_link_destinations']) is not int
                or not 0 <= value['omitted_link_destinations'] <= 1024
                or type(value['resource_sha256']) is not str
                or not re.fullmatch('[a-f0-9]{64}', value['resource_sha256'])):
            raise ValueError()
        for name in ('course_id', 'assignment_id'):
            if (type(value[name]) is not str or not re.fullmatch('[1-9][0-9]{0,18}', value[name])
                    or int(value[name]) >= 2**63):
                raise ValueError()
        return value
    if op == 'tutor-cancel':
        if value != {'profile': 'canvas-tutoring-cancel-v1'}:
            raise ValueError()
        return value
    if op == 'quiesce':
        if (set(value)!={'profile','auth_closed','operation_finished','owned_child_cleanup_confirmed'}
                or value['profile']!='canvas-auth-quiesce-v1' or value['auth_closed'] is not True
                or type(value['operation_finished']) is not bool or type(value['owned_child_cleanup_confirmed']) is not bool): raise ValueError()
        return value
    generation = value.get('generation')
    if type(generation) is not int or not 0 <= generation < 2**63: raise ValueError()
    if op == 'begin':
        if set(value) != {'generation','authorization_url'}: raise ValueError()
        url = value['authorization_url']
        if type(url) is not str or len(url)>4096 or not url.isascii() or any(ord(c)<=32 or ord(c)==127 for c in url): raise ValueError()
        p = urlsplit(url)
        if '#' in url or p.scheme+'://'+p.netloc+p.path != client.origin+'/login/oauth2/auth': raise ValueError()
        pairs = parse_qsl(p.query,keep_blank_values=True,strict_parsing=True,max_num_fields=8)
        fields = _control_unique(pairs)
        if (set(fields) != {'client_id','response_type','redirect_uri','state','scope','code_challenge','code_challenge_method'}
                or fields['client_id'] != client.client_id or fields['response_type'] != 'code'
                or fields['redirect_uri'] != client.callback or fields['scope'] != ' '.join(client.scopes)
                or fields['code_challenge_method'] != 'S256'
                or re.fullmatch('[A-Za-z0-9_-]{43}',fields['state']) is None
                or re.fullmatch('[A-Za-z0-9_-]{43}',fields['code_challenge']) is None): raise ValueError()
    else:
        if (set(value)!=_STATE_KEYS or value['profile']!='canvas-public-auth-state-v1'
                or value['origin']!=client.origin or type(value['phase']) is not str or value['phase'] not in _PHASES
                or value['authority']!='technical OAuth lifecycle only; no local processing grant'
                or value['identity']!='provider token-response user ID; real-world person unverified'
                or value['credential_retention'] not in ('process memory only; no secure-erasure claim',
                    'access in process memory; protected refresh configured')
                or value['scope_evidence']!='requested scopes only; provider-effective scope unverified'
                or type(value['requested_scopes']) is not list or value['requested_scopes']!=list(client.scopes)
                or any(value[k] is not False for k in ('account_read','processing','learning','action_authority'))): raise ValueError()
        for key,pattern in (('connection_id','[A-Za-z0-9_-]{32}'),('user_id','[1-9][0-9]{0,18}')):
            if value[key] is not None and (type(value[key]) is not str or re.fullmatch(pattern,value[key]) is None): raise ValueError()
        if value['user_id'] is not None and int(value['user_id']) >= 2**63: raise ValueError()
        if value['phase'] in ('connected','refresh-required') and (value['connection_id'] is None or value['user_id'] is None): raise ValueError()
    return value


def owned_start_arguments(argv, publisher_enabled, *, protected_enabled=False, pdf_enabled=False, sms_enabled=False):
    """Exact generated-launcher tail; no arbitrary config or descriptor discovery."""
    if type(publisher_enabled) is not bool or type(protected_enabled) is not bool or type(pdf_enabled) is not bool or type(sms_enabled) is not bool or type(argv) is not list:
        raise ValueError()
    if len(argv) == 2:
        return []
    if len(argv) == 3 and argv[2:] == ['--owned-readiness']:
        return argv[2:]

    def valid_fd(value):
        return (type(value) is str and re.fullmatch('[1-9][0-9]{0,9}', value) is not None
                and 3 <= int(value) <= 2147483647)

    if publisher_enabled and len(argv)>=5 and argv[2:4]==['--owned-readiness','--owned-auth-fd'] and valid_fd(argv[4]):
        seen={argv[4]};tail=argv[5:]
        for flag,enabled in (('--owned-storage-fd',protected_enabled),('--owned-pdf-fd',pdf_enabled),('--owned-sms-fd',sms_enabled)):
            if tail[:1]==[flag]:
                if not enabled or len(tail)<2 or not valid_fd(tail[1]) or tail[1] in seen:raise ValueError()
                seen.add(tail[1]);tail=tail[2:]
        if not tail:return argv[2:]

    raise ValueError()


class _SmsRelayClient:
    """One inherited connection. Uncertain submissions are never replayed."""

    def __init__(self, sock, expected_sha256):
        from .text_channel import SmsPilotBinding

        self._socket = sock
        self._stop = threading.Event()
        self._lock = threading.Lock()
        _control_socket(sock, "0" * 32, None, gmail_only=True)
        packet = _control_receive(sock, self._stop, time.monotonic() + 3)
        if (type(packet) is not dict or set(packet) != {"profile", "binding"}
                or packet["profile"] != "imperium-sms-relay-v1" or type(packet["binding"]) is not str):
            raise ValueError("invalid SMS relay startup")
        raw = base64.b64decode(packet["binding"], validate=True)
        self._binding = SmsPilotBinding.read(raw, expected_sha256)

    def channel(self, state):
        return self._binding.connect_desktop(state, submit=self.submit)

    def submit(self, **fields):
        with self._lock:
            if self._stop.is_set():
                return None
            try:
                _control_send(self._socket, self._stop, dict(profile="imperium-sms-submit-v1", **fields))
                reply = _control_receive(self._socket, self._stop, time.monotonic() + 8)
                if (type(reply) is not dict or set(reply) != {"profile", "operation", "receipt"}
                        or reply["profile"] != "imperium-sms-submit-result-v1"
                        or reply["operation"] != fields["operation"]
                        or (reply["receipt"] is not None and (type(reply["receipt"]) is not str
                            or not re.fullmatch("SM[0-9a-fA-F]{32}", reply["receipt"])))):
                    raise ValueError()
                return reply["receipt"]
            except Exception:
                self._stop.set()
                self._socket.close()
                return None


def serve_sms_pilot_transport(sock, raw_binding, expected_sha256, *, create):
    """Serve one trusted desktop connection using an account-scoped SDK method."""
    from .text_channel import SmsPilotBinding, _unused_pilot_operation

    stop = threading.Event()
    seen = set()
    try:
        binding = SmsPilotBinding.read(raw_binding, expected_sha256)
        adapter = binding._adapter(validate=_unused_pilot_operation, create=create, fetch=_unused_pilot_operation)
        _control_socket(sock, "0" * 32, None, gmail_only=True)
        _control_send(sock, stop, {"profile": "imperium-sms-relay-v1",
                                  "binding": base64.b64encode(raw_binding).decode("ascii")})
        while True:
            request = _control_receive(sock, stop)
            if (type(request) is not dict
                    or set(request) != {"profile", "account", "sender", "recipient", "body", "operation"}
                    or request.pop("profile") != "imperium-sms-submit-v1"
                    or type(request["operation"]) is not str
                    or not re.fullmatch("[A-Za-z0-9_-]{32}", request["operation"])
                    or request["operation"] in seen or len(seen) >= 4096):
                return
            seen.add(request["operation"])
            try:
                receipt = adapter.submit(**request)
            except Exception:
                receipt = None
            _control_send(sock, stop, {"profile": "imperium-sms-submit-result-v1",
                                      "operation": request["operation"], "receipt": receipt})
    except (ValueError, OSError):
        pass
    finally:
        sock.close()


def serve_sms_pilot_mailbox_once(mailbox, raw_binding, expected_sha256, *, create):
    """Serve one bootstrap start on the launcher's inherited SMS mailbox."""
    import array
    from .text_channel import SmsPilotBinding

    if (not callable(create) or type(mailbox) is not socket.socket or mailbox.family != socket.AF_UNIX
            or mailbox.getsockopt(socket.SOL_SOCKET, socket.SO_TYPE) != socket.SOCK_DGRAM):
        raise ValueError("invalid SMS pilot mailbox")
    mailbox.getpeername()
    SmsPilotBinding.read(raw_binding, expected_sha256)
    descriptors = array.array("i")
    request, ancillary, flags, _ = mailbox.recvmsg(64, socket.CMSG_SPACE(4 * descriptors.itemsize))
    for level, kind, data in ancillary:
        if level == socket.SOL_SOCKET and kind == socket.SCM_RIGHTS:
            descriptors.frombytes(data[:len(data) - len(data) % descriptors.itemsize])
    for descriptor in descriptors:
        os.close(descriptor)
    prefix = b"imperium-owned-sms-v1:"
    if (len(request) != len(prefix) + 16 or not request.startswith(prefix)
            or ancillary or flags & (socket.MSG_TRUNC | socket.MSG_CTRUNC)):
        raise ValueError("invalid SMS relay mailbox request")
    relay, child = socket.socketpair(socket.AF_UNIX, socket.SOCK_STREAM)
    with relay, child:
        rights = (socket.SOL_SOCKET, socket.SCM_RIGHTS, array.array("i", [child.fileno()]))
        if mailbox.sendmsg([request], [rights]) != len(request):
            raise OSError("incomplete SMS relay mailbox reply")
        child.close()
        serve_sms_pilot_transport(relay, raw_binding, expected_sha256, create=create)


def _messages_calendar_only_workspace(publisher):
    return publisher['purposes'] == ['calendar-read']


def messages_auth_initialization(route, epoch, *, canvas_client=None, gmail_client_id=None,
                                 workspace_publisher=None, institution_key=None):
    """Build the private owner packet for an explicitly configured Messages route."""
    from .messages_conversation import messages_route_digest

    if type(epoch) is not str or not re.fullmatch('[0-9a-f]{32}', epoch):
        raise ValueError('Messages launch epoch')
    packet = dict(profile='messages-owned-channel-init-v1', epoch=epoch,
                  route_digest=messages_route_digest(route))
    if institution_key is not None:
        from .source_setup import review_workspace_publisher
        if (type(institution_key) is not str or not re.fullmatch(r'[a-z][a-z0-9-]{0,39}', institution_key)
                or canvas_client is not None or gmail_client_id is not None):
            raise ValueError('Messages catalog professor configuration')
        publisher = review_workspace_publisher(workspace_publisher)
        if 'gmail-send' not in publisher['purposes']:
            raise ValueError('Messages Workspace professor configuration')
        provider = dict(profile='canvas-catalog-channel-init-v1', epoch=epoch,
                        institution_key=institution_key, gmail_client_id=None,
                        calendar_client_id=None, inbox_client_id=None)
        return dict(packet, profile='messages-workspace-professor-owned-channel-init-v1',
                    publisher=publisher, provider_init=provider)
    if canvas_client is None and gmail_client_id is None:
        if workspace_publisher is None:
            return packet
        from .source_setup import review_workspace_publisher
        publisher = review_workspace_publisher(workspace_publisher)
        if not _messages_calendar_only_workspace(publisher):
            raise ValueError('Messages Workspace Calendar configuration')
        return dict(packet, profile='messages-workspace-calendar-owned-channel-init-v1',
                    publisher=publisher)
    if type(canvas_client) is not CanvasPublicClient:
        raise ValueError('Messages professor launch configuration')
    if not INSTRUCTOR_DISCOVERY_SCOPES.issubset(canvas_client.scopes):
        raise ValueError('Messages professor instructor scopes')
    client = dict(origin=canvas_client.origin, client_id=canvas_client.client_id,
                  callback=canvas_client.callback, scopes=list(canvas_client.scopes))
    provider = dict(profile='canvas-auth-channel-init-v1', epoch=epoch, client=client)
    if workspace_publisher is not None:
        from .source_setup import review_workspace_publisher
        publisher = review_workspace_publisher(workspace_publisher)
        if gmail_client_id is not None or 'gmail-send' not in publisher['purposes']:
            raise ValueError('Messages Workspace professor configuration')
        return dict(packet, profile='messages-workspace-professor-owned-channel-init-v1',
                    publisher=publisher, provider_init=provider)
    from .gmail_authorization import _CLIENT_ID

    if type(gmail_client_id) is not str or not _CLIENT_ID.fullmatch(gmail_client_id):
        raise ValueError('Messages professor Gmail client')
    return dict(packet, profile='messages-professor-owned-channel-init-v1',
                gmail_client_id=gmail_client_id, provider_init=provider)


def _read_auth_initialization(sock, *, gmail_only_client_id=None, calendar_client_id=None, inbox_client_id=None, catalog=None, sms_enabled=False, sms_pilot_sha256=None, messages_digest=None, messages_professor_client_id=None, workspace_publisher=None):
    """Bounded private launch metadata, never argv/env or a renderer setting."""
    try:
        if (type(sock) is not socket.socket or sock.family != socket.AF_UNIX
                or sock.getsockopt(socket.SOL_SOCKET,socket.SO_TYPE) != socket.SOCK_STREAM): raise ValueError()
        sock.getpeername();sock.set_inheritable(False);sock.setblocking(False)
        value = _control_receive(sock,threading.Event(),time.monotonic()+2)
        if workspace_publisher is not None and messages_digest is None:
            if (type(value) is not dict or value.get('publisher') != workspace_publisher):
                raise ValueError()
            epoch = value.get('epoch')
            if (set(value) == {'profile', 'epoch', 'publisher'}
                    and value['profile'] == 'workspace-owned-channel-init-v1' and catalog is None):
                _control_socket(sock, epoch, None, gmail_only=True)
                return epoch, None
            if (set(value) != {'profile', 'epoch', 'publisher', 'provider_init'}
                    or value['profile'] != 'workspace-canvas-owned-channel-init-v1'):
                raise ValueError()
            value = value['provider_init']
            if (type(value) is not dict or value.get('epoch') != epoch
                    or value.get('profile') != ('canvas-catalog-channel-init-v1' if catalog is not None
                                                else 'canvas-auth-channel-init-v1')):
                raise ValueError()
        if messages_digest is not None:
            fields = {'profile', 'epoch', 'route_digest'}
            profile = 'messages-owned-channel-init-v1'
            if workspace_publisher is not None:
                calendar_only = catalog is None and _messages_calendar_only_workspace(workspace_publisher)
                if calendar_only:
                    profile = 'messages-workspace-calendar-owned-channel-init-v1'
                    fields.add('publisher')
                else:
                    profile = 'messages-workspace-professor-owned-channel-init-v1'
                    fields.update(('publisher', 'provider_init'))
            elif messages_professor_client_id is not None:
                profile = 'messages-professor-owned-channel-init-v1'
                fields.update(('gmail_client_id', 'provider_init'))
            if (type(value) is not dict or set(value) != fields
                    or value['profile'] != profile
                    or value['route_digest'] != messages_digest):
                raise ValueError()
            epoch = value['epoch']
            if workspace_publisher is not None:
                if value['publisher'] != workspace_publisher:
                    raise ValueError()
                if calendar_only:
                    _control_socket(sock, epoch, None, gmail_only=True)
                    return epoch, None
            elif messages_professor_client_id is None:
                _control_socket(sock, epoch, None, gmail_only=True)
                return epoch, None
            elif value['gmail_client_id'] != messages_professor_client_id:
                raise ValueError()
            value = value['provider_init']
            if type(value) is not dict or value.get('epoch') != epoch:
                raise ValueError()
        if sms_enabled:
            fields = {'profile', 'epoch', 'provider_init'}
            if sms_pilot_sha256 is not None:
                fields.add('sms_pilot_sha256')
            if (type(value) is not dict or set(value) != fields
                    or value.get('sms_pilot_sha256') != sms_pilot_sha256
                    or value['profile'] != 'sms-owned-channel-init-v1'
                    or type(value['epoch']) is not str or not re.fullmatch('[0-9a-f]{32}', value['epoch'])):
                raise ValueError()
            epoch, value = value['epoch'], value['provider_init']
            if value is None:
                if any(item is not None for item in (catalog, gmail_only_client_id, calendar_client_id, inbox_client_id)):
                    raise ValueError()
                _control_socket(sock, epoch, None, gmail_only=True)
                return epoch, None
            if type(value) is not dict or value.get('epoch') != epoch:
                raise ValueError()
        if catalog is not None:
            if (type(value) is not dict or set(value) != {'profile', 'epoch', 'institution_key', 'gmail_client_id',
                                                           'calendar_client_id', 'inbox_client_id'}
                    or value['profile'] != 'canvas-catalog-channel-init-v1'
                    or value['gmail_client_id'] != gmail_only_client_id or value['calendar_client_id'] != calendar_client_id
                    or value['inbox_client_id'] != inbox_client_id):
                raise ValueError()
            key = value['institution_key']
            if messages_digest is not None and key is None:
                raise ValueError()
            client = None if key is None else catalog.select(key, confirmed=True).client
            _control_socket(sock, value['epoch'], client, gmail_only=sms_enabled or workspace_publisher is not None or any(
                identifier is not None for identifier in (gmail_only_client_id, calendar_client_id, inbox_client_id)))
            return value['epoch'], client
        if inbox_client_id is not None:
            if (type(value) is not dict or set(value) != {'profile', 'epoch', 'client', 'gmail_client_id',
                                                           'calendar_client_id', 'inbox_client_id'}
                    or value['profile'] != 'inbox-desktop-channel-init-v1'
                    or value['gmail_client_id'] != gmail_only_client_id
                    or value['calendar_client_id'] != calendar_client_id or value['inbox_client_id'] != inbox_client_id):
                raise ValueError()
            if value['client'] is None:
                _control_socket(sock, value['epoch'], None, gmail_only=True)
                return value['epoch'], None
            value = dict(profile='canvas-auth-channel-init-v1', epoch=value['epoch'], client=value['client'])
        elif calendar_client_id is not None:
            if (type(value) is not dict or set(value) != {'profile', 'epoch', 'gmail_client_id', 'calendar_client_id'}
                    or value['profile'] != 'google-desktop-channel-init-v1'
                    or value['gmail_client_id'] != gmail_only_client_id or value['calendar_client_id'] != calendar_client_id):
                raise ValueError()
            _control_socket(sock, value['epoch'], None, gmail_only=True)
            return value['epoch'], None
        if gmail_only_client_id is not None and inbox_client_id is None:
            if (type(value) is not dict or set(value) != {'profile', 'epoch', 'gmail_client_id'}
                    or value['profile'] != 'gmail-auth-channel-init-v1'
                    or value['gmail_client_id'] != gmail_only_client_id):
                raise ValueError()
            _control_socket(sock, value['epoch'], None, gmail_only=True)
            return value['epoch'], None
        if (type(value) is not dict or set(value)!={'profile','epoch','client'}
                or value['profile']!='canvas-auth-channel-init-v1' or type(value['client']) is not dict
                or set(value['client'])!={'origin','client_id','callback','scopes'}
                or type(value['client']['scopes']) is not list): raise ValueError()
        cfg = value['client']
        client = CanvasPublicClient(cfg['origin'],cfg['client_id'],cfg['callback'],tuple(cfg['scopes']))
        _control_socket(sock,value['epoch'],client)
        return value['epoch'],client
    except Exception: failed=True
    if failed: raise CanvasControlFault('auth-control-initialization')


@dataclass
class _CalendarPlanReview:
    receipt: str
    expires: float
    binding: tuple
    intervals: frozenset
    chat_guard: object
    window: tuple
    messages_token: Optional[str]


@dataclass(frozen=True)
class _CanvasAssignmentContinuation:
    token: str
    account_and_course: tuple
    page: str
    visited: frozenset
    expires: float


class CanvasAuthControlService:
    """Own one connected AF_UNIX endpoint and service-local OAuth core.

    No listener or launcher wiring. The inherited descriptor/epoch is a private
    capability for trusted native intent, not proof of an OS human gesture.
    Injected exchange callbacks may ignore cancellation; cleanup reports retain
    that uncertainty. No callback/code or credential is logged or reflected.
    """
    def __init__(self, sock, epoch, client, *, broker=None, runtime=None, gmail_client_id=None,
                 _auth_factory=CanvasPublicAuthorization, _gmail_factory=None, protected_lease=None,
                 gmail_protected_lease=None, calendar_client_id=None, _calendar_factory=None, inbox_client_id=None, _inbox_factory=None,
                 pdf_lease=None, planning_agent=None, texting_channel=None, messages_origin_current=None,
                 messages_professor_claim=None, messages_professor_outcome=None, messages_route_control=None, lead_review_control=None,
                 messages_professor_release=None, messages_calendar_request=None, messages_voice_consent=None, messages_calendar_worker=None, workspace_authorization=None):
        from .gmail_authorization import GoogleWorkspaceAuthorization
        if workspace_authorization is not None and type(workspace_authorization) is not GoogleWorkspaceAuthorization:
            raise ValueError()
        self._workspace = workspace_authorization
        self._workspace_listener = None
        _control_socket(sock,epoch,client, gmail_only=workspace_authorization is not None or gmail_client_id is not None or calendar_client_id is not None or inbox_client_id is not None or texting_channel is not None
                        or messages_route_control is not None or lead_review_control is not None)
        self._socket,self._epoch,self._client = sock,epoch,client
        self._pdf_lease=pdf_lease
        self._pdf_review=None
        self._auth = None
        failed = False
        try:
            if client is not None:
                self._auth = _auth_factory(client)
                if type(self._auth) is not CanvasPublicAuthorization or self._auth._client != client:
                    if type(self._auth) is CanvasPublicAuthorization: self._auth.close()
                    raise ValueError()
        except Exception: failed = True
        if failed:
            sock.close()
            raise CanvasControlFault('auth-control-configuration')
        from .gmail_authorization import GmailAuthorization, GmailReviewedSend
        factory = _gmail_factory or GmailAuthorization
        self._gmail = factory(gmail_client_id) if gmail_client_id is not None else None
        self._calendar = None
        self._calendar_plan_review = None
        self._calendar_plan_request = None
        self._calendar_changes = {}
        self._calendar_availability = {}
        self._calendar_change_revisions = {'calendar': 0, 'workspace': 0}
        if calendar_client_id is not None:
            from .google_calendar import CalendarAvailabilityRefresh, CalendarChangeReview, CalendarRetentionStore, GoogleCalendarAuthorization
            self._calendar = (_calendar_factory or GoogleCalendarAuthorization)(calendar_client_id)
            if isinstance(self._calendar, GoogleCalendarAuthorization):
                retention = CalendarRetentionStore(broker) if broker is not None else None
                self._calendar_changes['calendar'] = CalendarChangeReview(self._calendar, retention=retention)
                self._calendar_availability['calendar'] = CalendarAvailabilityRefresh(self._calendar)
        if self._workspace is not None and 'calendar-read' in self._workspace.requested_purposes:
            from .google_calendar import CalendarAvailabilityRefresh, CalendarChangeReview, CalendarRetentionStore
            retention = CalendarRetentionStore(broker) if broker is not None else None
            self._calendar_changes['workspace'] = CalendarChangeReview(self._workspace, retention=retention)
            self._calendar_availability['workspace'] = CalendarAvailabilityRefresh(self._workspace)
        self._inbox = None
        if inbox_client_id is not None:
            from .gmail_inbox import GmailInboxMetadataAuthorization
            self._inbox = (_inbox_factory or GmailInboxMetadataAuthorization)(inbox_client_id)
        self._inbox_listener = None
        self._inbox_canceled = {}
        self._calendar_listener = None
        self._gmail_client_id = gmail_client_id
        self._gmail_protected_lease = gmail_protected_lease
        self._protected_lease = protected_lease
        self._gmail_listener = None
        reviewed_sender = self._gmail
        if workspace_authorization is not None and 'gmail-send' in workspace_authorization.requested_purposes:
            reviewed_sender = workspace_authorization
        self._gmail_review = (GmailReviewedSend(reviewed_sender, broker.root / 'gmail-send.sqlite3')
                              if reviewed_sender is not None and broker is not None and self._auth is not None else None)
        self._stop,self._send_lock,self._lock = threading.Event(),threading.Lock(),threading.Lock()
        self._close_lock,self._closed_once,self._auth_quiesced = threading.Lock(),False,False
        from .canvas_account_sources import (CanvasAssignmentRetention, CanvasAssignmentRetentionReview,
                                             CanvasTutoringAdmissions)
        self._tutoring = CanvasTutoringAdmissions(broker, self._auth, runtime) if broker is not None and self._auth is not None else None
        self._assignment_store = CanvasAssignmentRetention(broker, self._auth) if self._tutoring is not None else None
        self._assignment_review = CanvasAssignmentRetentionReview(self._assignment_store) if self._assignment_store is not None else None
        self._assignment_candidate = None
        self._planning_agent = planning_agent
        self._texting_channel = texting_channel
        self._messages_origin_current = messages_origin_current
        self._messages_professor_claim = messages_professor_claim
        self._messages_professor_release = messages_professor_release
        self._messages_calendar_request = messages_calendar_request
        self._messages_calendar_worker = messages_calendar_worker
        self._messages_calendar_candidate = None
        self._messages_calendar_reply = None
        self._messages_professor_outcome = messages_professor_outcome
        self._messages_route_control = messages_route_control
        self._messages_voice_consent = messages_voice_consent
        self._lead_review_control = lead_review_control
        self._sms_review = None
        self._tutor_pending = None
        self._tutor_seen = set()
        self._assignment_continuation = None
        self._last,self._worker = 0,None
        self._reader = threading.Thread(target=self._run,daemon=True)
        self._reader.start()

    def _reply(self, request, result=None, reason=None):
        if reason is None: _control_result(result,request['op'],self._client)
        packet = dict(profile='canvas-auth-control-result-v2',epoch=self._epoch,id=request['id'],
            ok=reason is None,result=result,reason=reason)
        with self._send_lock: _control_send(self._socket,self._stop,packet)

    def _release_finished_worker(self):
        with self._lock:
            if self._worker is threading.current_thread():
                self._worker = None

    def _callback(self, request):
        try:
            try:
                result = self._auth.complete(request['callback_url'])
            except Exception:
                result = None
            self._release_finished_worker()
            self._reply(request, result, reason='operation-refused' if result is None else None)
        except Exception:
            self.close()

    def _protected_operation(self, request):
        from .canvas_connection_setup import CanvasProtectedRefresh

        op = request['op']
        admitted_operation = 'rotate-refresh' if op == 'resume-refresh' else op
        active = False

        def admitted(_binding, operation):
            return (active and not self._stop.is_set() and not self._auth_quiesced
                    and operation == admitted_operation)

        try:
            if self._stop.is_set() or self._auth_quiesced:
                raise ValueError()
            user_id = request['user_id']
            generation = request['generation']
            if self._protected_lease is None:
                raise ValueError()
            locator = CanvasProtectedRefresh.item_locator(self._client, user_id)
            with self._protected_lease(locator, admitted_operation, generation, request['lease_ticket']) as backend:
                active = True
                protected = CanvasProtectedRefresh(self._client, user_id, backend, admitted)
                if op == 'retain-refresh':
                    result = self._auth.retain_protected(protected, expected_generation=generation,
                                                         connection_id=request['connection_id'])
                elif op == 'resume-refresh':
                    result = self._auth.resume_protected(protected, expected_generation=generation)
                else:
                    self._auth.forget_protected(protected, expected_generation=generation)
                    result = dict(profile='canvas-protected-forgotten-v1',
                                  generation=generation, user_id=user_id)
        except Exception:
            result = None
        finally:
            active = False
        self._release_finished_worker()
        if result is None:
            self._reply(request, reason='operation-refused')
        else:
            self._reply(request, result)

    def _reply_completed_read(self, request, cancel, result, *, assignment_preview=None, assignment_continuation=None):
        # Retire the completed read before publishing its reply. A client may
        # submit the next authorized read as soon as those bytes arrive.
        with self._lock:
            if self._worker is threading.current_thread():
                self._worker = None
                self._tutor_pending = None
            if cancel.is_set() or self._stop.is_set() or self._auth_quiesced:
                result = None
            if result is not None and assignment_continuation is not None:
                self._assignment_continuation = assignment_continuation
            if result is not None and assignment_preview is not None:
                self._assignment_review.prepare(assignment_preview, review_id=request['ticket'])
                self._assignment_candidate = self._assignment_identity(request, result['resource_sha256'])
            if result is not None and request['op']=='inspect-syllabus-file' and self._pdf_lease is not None:
                self._pdf_review=(time.monotonic()+120,request['user_id'],request['connection_id'],
                                  request['generation'],dict(result,destination=dict(result['destination'])),
                                  {key: request[key] for key in ('sms_origin', 'messages_origin') if key in request})
        if result is None:
            self._reply(request, reason='operation-refused')
        else:
            self._reply(request, result)

    def _tutor(self, request, cancel):
        preview = None
        try:
            try:
                state = self._auth.snapshot()
                if cancel.is_set() or state['user_id'] != request['user_id']:
                    raise ValueError()
                grant = self._tutoring.issue(
                    request['course_id'], request['assignment_id'],
                    expected_connection=request['connection_id'], expected_generation=request['generation'],
                    confirm_local_tutoring=request.get('confirm_local_tutoring', False),
                    confirm_planning_preview=request.get('confirm_planning_preview', False),
                    confirm_admission_record=request['confirm_admission_record'],
                    confirm_local_model=request.get('confirm_local_model', False),
                    question=request.get('question_number'), source_lines=request.get('source_lines'))
                result = self._tutoring.read(grant['grant_id'], cancel=cancel,
                    question=request.get('question_number'), source_lines=request.get('source_lines'),
                    expected_digest=request.get('expected_resource_sha256'))
                value = {key: result[key] for key in ('course_id', 'assignment_id', 'resource_sha256',
                         'locator', 'text', 'omitted_link_destinations')}
                value.update(profile='canvas-tutoring-text-v1', origin=state['origin'])
                if 'explanation' in result:
                    value['explanation'] = result['explanation']
                for key in ('question_number', 'source_lines'):
                    if key in result:
                        value[key] = result[key]
                if 'planning_claims' in result:
                    value['planning_claims'] = result['planning_claims']
                if len(json.dumps(value, ensure_ascii=True).encode('ascii')) > 7300:
                    raise ValueError()
                if cancel.is_set():
                    raise ValueError()
                _control_result(value, 'tutor', self._client)
                if 'planning_claims' in result:
                    preview = result
            except Exception:
                value = None
            self._reply_completed_read(request, cancel, value, assignment_preview=preview)
        except Exception:
            self.close()

    @staticmethod
    def _assignment_identity(request, digest):
        return (request['generation'], request['connection_id'], request['user_id'], request['ticket'],
                request['course_id'], request['assignment_id'], digest)

    def _retire_assignment(self):
        self._assignment_candidate = None
        if self._assignment_review is not None:
            self._assignment_review.cancel()

    def _assignment_retention(self, request, cancel):
        try:
            state = self._auth.snapshot()
            if cancel.is_set() or state['user_id'] != request['user_id']:
                raise ValueError()
            if request['op'] == 'assignment-retention-confirm':
                saved = self._assignment_review.confirm(request['ticket'], confirmed=True)
            else:
                saved = self._assignment_store.read(request['ticket'],
                    expected_connection=request['connection_id'], expected_generation=request['generation'])
            keys = ('course_id', 'assignment_id', 'resource_sha256')
            if any(saved[key] != request[key] for key in keys):
                raise ValueError()
            value = dict(profile='canvas-assignment-retained-v1', ticket=request['ticket'],
                         generation=request['generation'], **{key:saved[key] for key in keys})
        except Exception:
            value = None
        self._reply_completed_read(request, cancel, value)

    def _assignment_local(self, request, cancel):
        try:
            op = request['op']
            account = dict(expected_connection=request['connection_id'], expected_generation=request['generation'])
            binding = {key: request[key] for key in ('generation','connection_id','user_id')}
            if cancel.is_set() or self._auth.snapshot()['user_id'] != request['user_id']:
                raise ValueError()
            value = dict(profile='canvas-' + op + '-v1', **binding)
            store = self._assignment_store
            if op == 'assignment-local-list':
                import unicodedata
                same_account = store.assignment_view_guard()
                scope = {key: request[key] for key in ('course_id', 'assignment_id') if key in request}
                listing = store.list_retained(limit=8, offset=request['offset'], include_planning=True, **account, **scope)
                items = [dict(item, ticket=item['id'].split(':', 1)[1]) for item in listing['items']]
                for item in items:
                    del item['id']
                    item['title'] = ''.join(
                        ' ' if unicodedata.category(char) in ('Cc','Cf','Zl','Zp') else char
                        for char in item['title']).strip() or 'Untitled Canvas assignment'
                value.update(items=items, truncated=listing['truncated'], offset=request['offset'], **scope)
                # Keep enough space for the reply envelope even for wide Unicode titles.
                while len(json.dumps(value, ensure_ascii=True).encode('ascii')) > 7000:
                    items.pop()
                    value['truncated'] = True
            else:
                ticket = request['ticket']
                target = dict(expected_revision=request['expected_revision'],
                              resource_sha256=request['resource_sha256'], **account)
                value.update(ticket=ticket, resource_sha256=target['resource_sha256'])
                if op == 'assignment-local-plan':
                    review = request['planning_review_id']
                    saved = store.admit_planning(ticket, review, request['human'],
                                                 confirm_planning=True, **target)
                    value.update(revision=saved['revision'], planning_review_id=review,
                                 schedule_eligible=saved['schedule_eligible'])
                elif op == 'assignment-local-reminder':
                    reminder = store.assignment_reminder(ticket, **target, action=request['action'],
                        day=request.get('day'), zone=request.get('zone'),
                        human_confirmed=request.get('confirm_reminder', False))
                    value.update(revision=target['expected_revision'], reminder=reminder['reminder'])
                elif op == 'assignment-local-withdraw':
                    value['revision'] = store.withdraw_planning(ticket, **target)['revision']
                elif op == 'assignment-local-day':
                    if self._planning_agent is None:
                        raise ValueError()

                    receipt = request.get('calendar_receipt')
                    exclusion = request.get('work_exclusion')
                    calendar_guard = self._claim_calendar_plan_interval(receipt, exclusion) if receipt else None

                    def load_assignment():
                        if calendar_guard is not None:
                            calendar_guard()
                        if cancel.is_set() or self._auth.snapshot()['user_id'] != request['user_id']:
                            raise ValueError()
                        return store.planning_input(ticket, **target)

                    if 'window_ticket' in request:
                        from .agent_session import canvas_work_binding
                        saved = dict(window_ticket=request['window_ticket'],
                                     canvas_binding=canvas_work_binding(self._auth.snapshot()))
                    else:
                        saved = {}
                    value.update(revision=target['expected_revision'],
                                 day_plan=self._planning_agent.canvas_day_proposal(
                                     load_assignment, work_exclusion=request.get('work_exclusion'), **saved))
                elif op == 'assignment-local-propose':
                    from .day_plan import parse_work_exclusion, propose_day
                    horizon = {key:request[key] for key in ('start', 'end')}
                    first, last = parse_work_exclusion(horizon)
                    work = store.planning_input(ticket, **target)['work']
                    if len(work) != 1 or work[0]['state'] != 'open':
                        raise ValueError()
                    proposal = propose_day(first, last, [], work)
                    blocks = proposal['blocks']
                    block = {key:blocks[0][key] for key in ('start', 'end')} if blocks else None
                    unmet = proposal['unmet']
                    value.update(**horizon, revision=target['expected_revision'], block=block,
                                 remaining_minutes=unmet[0]['remaining_minutes'] if unmet else 0)
                else:
                    store.forget(ticket, **target)
                    value['revision'] = target['expected_revision']
            _assignment_local_result(value, op)
            if op == 'assignment-local-list':
                same_account()
        except Exception:
            value = None
        self._reply_completed_read(request, cancel, value)

    def _read_pdf(self,request,cancel):
        import hashlib
        result=None
        try:
            from .canvas_file_download import DOWNLOAD_SCOPE,download_path
            with self._lock:
                review=self._pdf_review
                self._pdf_review=None
            if self._pdf_lease is None or review is None:raise ValueError()
            expiry,user,connection,generation,metadata,review_origin=review
            if ((user,connection,generation,metadata['course_id'],metadata['file_id'],metadata['source_sha256']) !=
                    tuple(request[k] for k in ('user_id','connection_id','generation','course_id','file_id','metadata_sha256'))):
                raise ValueError()
            approval={k:request[k] for k in ('ticket','sequence','user_id','connection_id','generation','course_id','file_id','metadata_sha256')}
            approval.update(profile='canvas-native-pdf-lease-v1',epoch=self._epoch,origin=self._client.origin,purpose='local-syllabus-pdf-text')
            digest=None

            def current(binding,observed):
                if (binding!=approval or (observed is not None and observed!=digest) or cancel.is_set() or
                        self._stop.is_set() or self._auth_quiesced or time.monotonic()>=expiry):return False
                state=self._auth.snapshot()
                return (state['phase']=='connected' and state['origin']==approval['origin'] and
                        (state['user_id'],state['connection_id'],state['generation'])==(user,connection,generation)
                        and self._professor_origin_current(review_origin))

            source=(approval['origin'],user,connection,generation,DOWNLOAD_SCOPE,download_path(approval['course_id'],approval['file_id']),
                    'local-syllabus-file-bytes',approval['metadata_sha256'],metadata['declared_size'])
            with self._pdf_lease.acquire(approval,current) as channel:
                body=self._auth.read_course_file_bytes(approval['course_id'],approval['file_id'],metadata=metadata,
                    metadata_sha256=approval['metadata_sha256'],connection_id=connection,generation=generation,user_id=user,
                    admitted=lambda *actual:actual==source and current(approval,None),cancel=cancel)
                digest=hashlib.sha256(body).hexdigest()
                document=channel.extract(body)
                if not current(approval,digest):raise ValueError()
                projected=_pdf_contacts(document,metadata,digest)
                if len(json.dumps(projected,ensure_ascii=True).encode('ascii'))>7300:raise ValueError()
                _control_result(projected,request['op'],self._client)
                if current(approval,digest):result=projected
        except Exception:pass
        self._reply_completed_read(request,cancel,result)

    def _discover(self, request, cancel):
        operation = request['op']
        origin = self._client.origin
        user = request['user_id']
        connection = request['connection_id']
        generation = request['generation']
        from .canvas_read import _path
        purpose = 'local-instructor-discovery'
        continuation = None
        agenda = operation == 'discover-assignment-deadlines'
        window = request.get('deadline_window')
        listing = operation in ('discover-assignments','discover-assignment-deadlines')
        if listing:
            course = request['course_id']
            search = request.get('assignment_search')
            window_key = (window['start_day'], window['end_day'], window['zone']) if agenda else None
            account = (origin, user, connection, generation, course, search, window_key)
            token = request.get('assignment_continuation')
            page, seen, expires = None, frozenset(), time.monotonic() + 120
            with self._lock:
                prior = self._assignment_continuation
                if prior is not None and time.monotonic() >= prior.expires:
                    prior = self._assignment_continuation = None
                eligible = prior is not None and prior.token == token and prior.account_and_course == account
                if token is None or eligible:
                    self._assignment_continuation = None
            if token is not None:
                if not eligible:
                    self._reply_completed_read(request, cancel, None)
                    return
                page, seen, expires = prior.page, prior.visited, prior.expires
            expected_scope = 'url:GET|/api/v1/courses/:course_id/assignments'
            expected_path = _path('course-assignments', course, assignment_page=page, assignment_search=search)
            purpose = 'local-assignment-deadline-agenda' if agenda else 'local-assignment-discovery'
        elif operation == 'inspect-syllabus-file':
            expected_scope = 'url:GET|/api/v1/courses/:course_id/files/:id'
            expected_path = _path('course-file-metadata', request['course_id'], file_id=request['file_id'])
            purpose = 'local-syllabus-file-metadata'
        elif operation == 'discover-calendar':
            expected_scope = 'url:GET|/api/v1/calendar_events'
            expected_path = _path('course-calendar', request['course_id'], calendar_day=request['day'],
                                  course_time_zone=request.get('course_time_zone'))
            purpose = 'local-class-date-evidence'
        elif operation == 'discover-courses':
            expected_scope = 'url:GET|/api/v1/courses'
            expected_path = _path('courses', None)
        else:
            expected_scope = 'url:GET|/api/v1/courses/:id'
            expected_path = _path('course-syllabus', request['course_id'])

        approved = {(expected_scope, expected_path)}
        if request.get('confirm_teacher_records'):
            course = request['course_id']
            approved.update({
                ('url:GET|/api/v1/courses/:id', _path('course', course)),
                ('url:GET|/api/v1/courses/:course_id/enrollments', _path('teacher-enrollments', course)),
                ('url:GET|/api/v1/courses/:course_id/enrollments', _path('student-enrollments', course, user_id=user)),
                ('url:GET|/api/v1/courses/:course_id/users', _path('teacher-users', course)),
            })

        def admitted(actual_origin, actual_user, actual_connection, actual_generation, scope, path, actual_purpose):
            return (not cancel.is_set() and not self._stop.is_set()
                    and (scope, path) in approved
                    and (actual_origin, actual_user, actual_connection, actual_generation, actual_purpose)
                    == (origin, user, connection, generation, purpose)
                    and self._professor_origin_current(request))

        try:
            try:
                if any(scope not in self._client.scopes for scope, _ in approved):
                    raise ValueError()
                binding = dict(user_id=user, connection_id=connection, generation=generation,
                               admitted=admitted, cancel=cancel)
                value = dict(profile='canvas-' + operation + '-v1', origin=origin)
                if listing:
                    if agenda:
                        def approve_window(*request):
                            return request[-1] == window_key and admitted(*request[:-1])
                        agenda_binding = {**binding, 'admitted': approve_window}
                        view = self._auth.read_course_assignment_deadlines(
                            course, assignment_page=page, **window, **agenda_binding)
                        next_page = view.pop('next_page')
                        view.pop('acquisition')
                        value.update(course_id=course, deadline_window=window, **view)
                    else:
                        matches, next_page = self._auth.read_course_assignments(
                            course, assignment_page=page, assignment_search=search, **binding)
                        value.update(course_id=course, matches=matches, coverage_complete=False)
                    seen = seen | {page}
                    if next_page is not None and next_page not in seen and len(seen) < 5:
                        token = secrets.token_hex(16)
                        value['assignment_continuation'] = token
                        continuation = _CanvasAssignmentContinuation(token, account, next_page, seen, expires)
                    while not agenda and matches and len(json.dumps(value,ensure_ascii=True).encode('ascii')) > 7300:
                        matches.pop()
                elif operation == 'inspect-syllabus-file':
                    value = self._auth.read_course_file_metadata(request['course_id'], request['file_id'], **binding)
                    value.pop('acquisition', None)
                    value['origin'] = origin
                elif operation == 'discover-calendar':
                    result = self._auth.read_course_calendar(request['course_id'], request['day'],
                        course_time_zone=request.get('course_time_zone'), section_id=request.get('section_id'), **binding)
                    value = {key: result[key] for key in ('profile', 'course_id', 'day', 'candidates',
                             'omitted_count', 'resource_sha256', 'coverage_complete')}
                    value['origin'] = origin
                    for key in ('course_time_zone', 'section_id'):
                        if key in request:
                            value[key] = request[key]
                    while value['candidates'] and len(json.dumps(value, ensure_ascii=True).encode('ascii')) > 7300:
                        value['candidates'].pop()
                        value['omitted_count'] += 1
                elif operation == 'discover-courses':
                    clue = request['course_clue']
                    result = self._auth.read_enrolled_courses(course_clue=clue, **binding)
                    value.update(course_clue=clue, coverage_complete=False)
                    value['matches'] = _course_choices(result['courses'], value)
                else:
                    result = self._auth.read_course_syllabus(request['course_id'],
                        allow_missing=request.get('confirm_teacher_records', False), **binding)
                    contacts = result['contact_candidates'][:16]
                    value.update(course_id=result['course_id'], resource_sha256=result['resource_sha256'],
                                 contacts=contacts, omitted_contacts=result['omitted_contact_candidates']
                                 + len(result['contact_candidates']) - len(contacts))
                    if 'file_references' in result:
                        value['file_references'] = result['file_references']
                    if 'course_time_zone' in result:
                        value['course_time_zone'] = result['course_time_zone']
                    if result['status'] == 'syllabus-unavailable':
                        value['syllabus_unavailable'] = True
                    if request.get('confirm_teacher_records'):
                        sections = self._auth.read_student_sections(request['course_id'], **binding)
                        value['student_sections'] = sections['section_ids']
                        roster = self._auth.read_course_instructors(request['course_id'], **binding)
                        teachers = []
                        for row in roster['teacher_enrollments']:
                            person = row['person']
                            if person['state'] == 'supplied-user':
                                teachers.append(dict(name=person['name'],
                                    section_id=row['fields']['course_section_id'].get('value'),
                                    address=person['email'].get('value')))
                        value['teachers'] = teachers[:16]
                        while value['teachers'] and len(json.dumps(value, ensure_ascii=True).encode('ascii')) > 7300:
                            value['teachers'].pop()
                    while contacts and len(json.dumps(value, ensure_ascii=True).encode('ascii')) > 7300:
                        contacts.pop()
                        value['omitted_contacts'] += 1
                current = self._auth.snapshot()
                if (not admitted(current['origin'], current['user_id'], current['connection_id'],
                                 current['generation'], expected_scope, expected_path, purpose)
                        or current['phase'] != 'connected'
                        or len(json.dumps(value, ensure_ascii=True).encode('ascii')) > 7300):
                    raise ValueError()
                _control_result(value, operation, self._client)
            except Exception:
                value = None
            self._reply_completed_read(request, cancel, value, assignment_continuation=continuation)
        except Exception:
            self.close()

    def _cancel_gmail_review(self, *, sender_changed=False):
        if self._gmail_review is not None:
            self._gmail_review.cancel(sender_changed=sender_changed)

    def _gmail_protected_operation(self, request):
        from .gmail_authorization import GmailProtectedSender, GmailSavedReconnectRequired

        op = request['op']
        intent = op.removeprefix('gmail-')
        subject = request['subject']
        generation = request['generation']
        active = False

        def admitted(binding, actual_intent):
            return (active and not self._stop.is_set() and not self._auth_quiesced
                    and binding == GmailProtectedSender._binding_for(self._gmail_client_id, subject)
                    and actual_intent == intent)

        try:
            if (self._gmail is None or self._gmail_protected_lease is None
                    or self._stop.is_set() or self._auth_quiesced):
                raise ValueError()
            status = self._gmail.status()
            if (status['generation'] != generation
                    or (status['subject'] is not None and status['subject'] != subject)
                    or (status['email'] is not None and 'expected_email' in request
                        and status['email'] != request['expected_email'])
                    or (intent == 'retain-sender' and status['phase'] != 'connected')
                    or (intent == 'resume-sender' and status['phase'] not in
                        ('disconnected', 'expired', 'consent-declined'))):
                raise ValueError()
            locator = GmailProtectedSender.item_locator(self._gmail_client_id, subject)
            with self._gmail_protected_lease(locator, intent, generation, request['lease_ticket']) as backend:
                active = True
                storage = GmailProtectedSender(self._gmail_client_id, subject, backend, admitted)
                if intent == 'resume-sender':
                    self._cancel_gmail_review(sender_changed=True)
                    status = self._gmail.resume_sender(storage, generation=generation, subject=subject,
                                                       expected_email=request.get('expected_email'))
                    result = dict(profile='gmail-desktop-control-v1',
                                  **{key:status[key] for key in ('generation', 'phase', 'email')})
                else:
                    action = self._gmail.retain_sender if intent == 'retain-sender' else self._gmail.forget_sender
                    action(storage, generation=generation, subject=subject, expected_email=request.get('expected_email'))
                    result = dict(profile=op + '-v1', generation=generation)
        except GmailSavedReconnectRequired:
            result = dict(profile='gmail-saved-reconnect-v1', generation=generation)
        except Exception:
            result = None
        finally:
            active = False
        with self._lock:
            if self._worker is threading.current_thread():
                self._worker = None
        try:
            if result is None:
                self._reply(request, reason='operation-refused')
            else:
                self._reply(request, result)
        except Exception:
            self.close()

    def _sms_operation(self, request):
        channel = self._texting_channel
        op = request["op"]
        if channel is None or self._stop.is_set() or self._auth_quiesced:
            return {"status": "texting-refused"}
        if op == "sms-link-begin":
            return channel.begin_phone_link()
        if op == "sms-link-status":
            return channel.phone_link_review()
        if op in ("sms-link-enable", "sms-link-disable"):
            enable = op == "sms-link-enable"
            try:
                channel.set_consent(enable, proof=request["proof"] if enable else None)
            except ValueError:
                return {"status": "texting-refused"}
            return {"status": "texting-enabled" if enable else "texting-disabled"}
        with self._lock:
            if self._stop.is_set() or self._auth_quiesced:
                return {"status": "texting-refused"}
            previous = self._sms_review
            if op == "sms-send" and previous != request["review"]:
                return {"status": "texting-refused"}
            self._sms_review = None
        if op == "sms-send":
            try:
                return channel.approve_reply(previous["inbound"], previous["approval"], previous["body"])
            except (OSError, sqlite3.Error):
                return {"status": "texting-outcome-unknown"}
        if previous is not None:
            channel.cancel_reply(previous["inbound"], previous["approval"])
        if op == "sms-cancel":
            return {"status": "texting-canceled"}
        draft = request["draft"]
        result = channel.review_reply(**draft)
        if result.get("status") != "texting-review":
            return result
        review = dict(result, inbound=draft["inbound"])
        with self._lock:
            if not self._stop.is_set() and not self._auth_quiesced:
                self._sms_review = review
                return review
        channel.cancel_reply(review["inbound"], review["approval"])
        return {"status": "texting-refused"}


    def _gmail_followup_draft_review(self, request):
        reader = self._workspace if request['reader'] == 'workspace' else self._inbox
        binding = request['sender']
        sender = self._workspace if binding['provider'] == 'workspace' else self._gmail
        if reader is None or sender is None:
            raise ValueError()
        status = sender.send_status()
        if (status['phase'] != 'connected'
                or status['email'] != binding['email'] or status['generation'] != binding['generation']
                or not reader.followup_source_current(**request['source'])
                or sender.send_status() != status):
            raise ValueError()
        return dict(profile='gmail-followup-draft-review-v1', sender=binding, draft=request['draft'])

    def _gmail_review_operation(self, request):
        service = self._gmail_review
        if service is None or self._stop.is_set() or self._auth_quiesced:
            raise ValueError()
        if request['op'] == 'gmail-cancel':
            service.cancel(review_id=request['review_id'])
            return {'status': 'review-cleared'}
        if request['op'] == 'gmail-send':
            from .gmail_authorization import GmailReviewPreDispatchFault
            try:
                result = service.submit(request['review'], human_confirmed=True)
            except GmailReviewPreDispatchFault:
                return {'status': 'gmail-not-submitted'}
            receipt = result.receipt.message_id if result.receipt else None
            if (result.status in ('gmail-accepted', 'gmail-already-accepted')
                    and type(receipt) is str and re.fullmatch('[A-Za-z0-9_-]{1,128}', receipt)):
                return {'status': result.status, 'receipt': receipt}
            if result.status == 'gmail-refused' and result.receipt is None:
                return {'status': 'gmail-refused'}
            return {'status': 'outcome-unknown'}
        binding = {key: request[key] for key in ('generation', 'connection_id', 'user_id')}
        def source_current():
            state = self._auth.snapshot()
            if (self._stop.is_set() or self._auth_quiesced or state['phase'] != 'connected'
                    or any(state[key] != value for key, value in binding.items())):
                return False
            return self._professor_origin_current(request)

        if request['op'] == 'gmail-recorded-outcome':
            result = service.recorded_outcome(source_current=source_current, **request['draft'])
            packet = {'status': result.status}
            if result.receipt is not None:
                packet['receipt'] = result.receipt.message_id
            return packet

        if (self._workspace is not None and 'gmail-send' in self._workspace.requested_purposes
                and source_current() and self._workspace.send_status()['phase'] != 'connected'):
            return {'status': 'workspace-send-unavailable'}

        outcome = None
        if 'messages_origin' in request and self._messages_professor_outcome is not None:
            def outcome(status):
                if not self._stop.is_set() and not self._auth_quiesced and self._professor_origin_current(request):
                    self._messages_professor_outcome(request['messages_origin'], status)
        return service.prepare(source_current=source_current, on_outcome=outcome, **request['draft'])

    def _professor_origin_current(self, request):
        if 'messages_origin' in request:
            if 'sms_origin' in request or self._messages_origin_current is None:
                return False
            try:
                return self._messages_origin_current(request['messages_origin']) is True
            except Exception:
                return False
        return self._sms_origin_current(request.get('sms_origin'))

    def _sms_origin_current(self, sms_origin):
        if sms_origin is None:
            return True
        channel = self._texting_channel
        if channel is None:
            return False
        try:
            receipt = channel.request_draft(sms_origin['inbound'])
        except (OSError, sqlite3.Error):
            return False
        return (receipt['status'] == 'texting-chat-draft'
                and receipt.get('inbound') == sms_origin['inbound']
                and receipt.get('body') == sms_origin['body'])

    def _message_worker(self, request, calendar_review=None):
        result = reason = None
        try:
            if request['op'] == 'messages-calendar-confirm':
                result = {'status': self._messages_calendar_worker.confirm_calendar_reply(
                    calendar_review, human_confirmed=request['human_confirmed'])}
            elif request['op'] in SMS_OPERATIONS:
                result = self._sms_operation(request)
            else:
                result = self._gmail_review_operation(request)
        except Exception:
            reason = 'operation-refused'
        with self._lock:
            if self._worker is threading.current_thread():
                self._worker = None
        try:
            self._reply(request, result, reason)
        except Exception:
            self.close()

    def _close_gmail_listener(self):
        listener, self._gmail_listener = self._gmail_listener, None
        if listener is not None:
            listener.close()

    def _gmail_operation(self, request):
        from .gmail_authorization import GmailLoopback

        op = request['op']
        with self._close_lock:
            if self._closed_once or self._auth_quiesced:
                raise ValueError()
            if self._gmail is None and self._workspace is not None and self._gmail_review is not None:
                status = self._workspace.send_status()
                if op == 'gmail-status':
                    if status['phase'] == 'send-not-granted':
                        return dict(profile='gmail-desktop-control-v1', generation=status['generation'],
                                    phase='disconnected', email=None)
                    return dict(profile='gmail-desktop-control-v1',
                                **{key: status[key] for key in ('generation', 'phase', 'email')})
                if op == 'gmail-activity' and status['phase'] == 'connected':
                    counts = self._gmail_review.sender_activity()
                    if self._workspace.send_status() != status:
                        raise ValueError()
                    return dict(profile='gmail-sender-activity-v1', generation=status['generation'], **counts)
                raise ValueError()
            if self._gmail is None:
                if op != 'gmail-status':
                    raise ValueError()
                return dict(profile='gmail-desktop-control-v1', generation=0, phase='unconfigured', email=None)
            if op == 'gmail-begin' and not self._professor_origin_current(request):
                raise ValueError()
            status = self._gmail.status()
            if op == 'gmail-activity':
                if self._gmail_review is None or status['phase'] != 'connected':
                    raise ValueError()
                counts = self._gmail_review.sender_activity()
                if self._gmail.status() != status:
                    raise ValueError()
                return dict(profile='gmail-sender-activity-v1', generation=status['generation'], **counts)
            if status['phase'] not in ('awaiting-consent', 'exchanging'):
                self._close_gmail_listener()
            result = {}
            if op != 'gmail-status':
                if request['generation'] != status['generation']:
                    raise ValueError()
                if op == 'gmail-begin':
                    if status['phase'] not in ('disconnected', 'consent-declined'):
                        raise ValueError()
                    bound_origin = 'sms_origin' in request or 'messages_origin' in request
                    self._gmail_listener = GmailLoopback(
                        self._gmail, human_confirmed=True,
                        source_current=(lambda: self._professor_origin_current(request)) if bound_origin else None)
                    result['authorization_url'] = self._gmail_listener.request['authorization_url']
                elif op == 'gmail-cancel-sign-in':
                    if not self._gmail.cancel(generation=request['generation']):
                        raise ValueError()
                    self._close_gmail_listener()
                else:
                    self._cancel_gmail_review(sender_changed=True)
                    self._gmail.disconnect()
                    self._close_gmail_listener()
            status = self._gmail.status()
            return dict(profile='gmail-desktop-control-v1', **result,
                        **{key:status[key] for key in ('generation','phase','email')})

    def _close_reader(self, purpose):
        attribute = '_' + purpose + '_listener'
        listener = getattr(self, attribute)
        setattr(self, attribute, None)
        if listener is not None:
            listener.close()

    def _workspace_operation(self, request):
        from .gmail_authorization import GoogleWorkspaceLoopback

        with self._close_lock:
            authorization = self._workspace
            if self._closed_once or self._auth_quiesced or authorization is None:
                raise ValueError()
            status = authorization.status()
            op = request['op']
            extra = {}
            if op != 'workspace-status':
                if request['generation'] != status['generation']:
                    raise ValueError()
                if op == 'workspace-begin':
                    if status['phase'] not in ('disconnected', 'consent-declined', 'expired'):
                        raise ValueError()
                    self._close_reader('workspace')
                    self._workspace_listener = GoogleWorkspaceLoopback(authorization, human_confirmed=True)
                    extra = dict(authorization_url=self._workspace_listener.request['authorization_url'],
                                 requested_scopes=list(authorization._scopes))
                elif op == 'workspace-cancel-sign-in':
                    if not authorization.cancel(generation=request['generation']):
                        raise ValueError()
                else:
                    authorization.disconnect()
                self._retire_calendar_reads('workspace')
            status = authorization.status()
            if status['phase'] not in ('awaiting-consent', 'exchanging'):
                self._close_reader('workspace')
            return dict(profile='workspace-desktop-control-v1', **extra,
                        generation=status['generation'], phase=status['phase'], email=status['email'],
                        granted_purposes=list(status['granted_purposes']),
                        requested_purposes=list(authorization.requested_purposes))

    def _messages_workspace_calendar(self):
        workspace = self._workspace
        if (self._messages_calendar_worker is not None and workspace is not None
                and 'calendar-read' in workspace.requested_purposes):
            return workspace
        return None

    def _reader_operation(self, request, purpose):
        op = request['op']
        authorization = self._calendar if purpose == 'calendar' else self._inbox
        with self._close_lock:
            if self._closed_once or self._auth_quiesced:
                raise ValueError()
            if authorization is None:
                workspace = self._messages_workspace_calendar() if purpose == 'calendar' else None
                if op == 'calendar-status' and workspace is not None:
                    status = workspace.status()
                    granted = 'calendar-read' in status['granted_purposes']
                    return dict(profile='calendar-desktop-control-v1',
                                phase='connected' if granted else 'disconnected',
                                generation=status['generation'], email=status['email'] if granted else None)
                if op != purpose + '-status':
                    raise ValueError()
                return dict(profile=purpose+'-desktop-control-v1', generation=0, phase='unconfigured', email=None)
            status = authorization.status()
            if status['phase'] not in ('awaiting-consent', 'exchanging'):
                self._close_reader(purpose)
            result = {}
            if op != purpose + '-status':
                if request['generation'] != status['generation']:
                    raise ValueError()
                if op == purpose + '-begin':
                    if status['phase'] not in ('disconnected', 'consent-declined', 'expired'):
                        raise ValueError()
                    if purpose == 'calendar':
                        from .google_calendar import GoogleCalendarLoopback as Loopback
                    else:
                        from .gmail_inbox import GmailInboxMetadataLoopback as Loopback
                    listener = Loopback(authorization, human_confirmed=True)
                    setattr(self, '_'+purpose+'_listener', listener)
                    result['authorization_url'] = listener.request['authorization_url']
                elif op == purpose + '-cancel-sign-in':
                    if not authorization.cancel(generation=request['generation']):
                        raise ValueError()
                    self._close_reader(purpose)
                else:
                    authorization.disconnect()
                    self._close_reader(purpose)
                if purpose == 'calendar':
                    self._retire_calendar_reads('calendar')
                    with self._lock:
                        self._advance_calendar_review(request['id'])
            status = authorization.status()
            return dict(profile=purpose+'-desktop-control-v1', **result,
                        **{key: status[key] for key in ('generation', 'phase', 'email')})

    def _inbox_review_current(self, workspace, generation, review):
        with self._lock:
            saved_generation, canceled = self._inbox_canceled.get(workspace, (None, ()))
            return (review is None or saved_generation != generation
                    or (len(canceled) < 128 and review not in canceled))

    def _inbox_cancel_label(self, request):
        workspace = request['op'] in WORKSPACE_LABEL_OPERATIONS
        authorization = self._workspace if workspace else self._inbox
        generation, review = request['generation'], request['review']
        if authorization is None or authorization.status()['generation'] != generation:
            raise ValueError()
        with self._lock:
            saved_generation, canceled = self._inbox_canceled.get(workspace, (None, None))
            if saved_generation != generation:
                canceled = set()
                self._inbox_canceled[workspace] = (generation, canceled)
            if len(canceled) < 128:
                canceled.add(review)
        authorization.retire_label_choice(review)
        return dict(profile='gmail-label-review-canceled-v1', generation=generation)

    def _inbox_read(self, request):
        result = None
        generation, review, op = request['generation'], request.get('review'), request['op']
        workspace = op in WORKSPACE_LABEL_OPERATIONS | WORKSPACE_THREAD_OPERATIONS
        authorization = self._workspace if workspace else self._inbox
        op = 'inbox-read-headers' if op == WORKSPACE_THREAD_SAMPLE else op.removeprefix('workspace-')
        try:
            status = authorization.status()
            purpose = {'inbox-read-headers':'inbox-header-preview', 'inbox-list-labels':'label-discovery',
                       'inbox-read-label':'selected-label-header-preview', INBOX_THREAD_READ:'selected-thread-headers'}[op]
            if request.get('thread_folder') == 'sent':
                from .gmail_inbox import SENT_SCOPE
                purpose = SENT_SCOPE
            def admitted(actual, subject, scope):
                return (not self._stop.is_set() and not self._auth_quiesced
                        and actual == generation and subject == status['subject'] and scope == purpose
                        and self._inbox_review_current(workspace, generation, review))
            context = dict(generation=generation, subject=status['subject'], admitted=admitted)
            if op == 'inbox-list-labels':
                payload = authorization.list_label_choices(review=review, **context)
            elif op == 'inbox-read-label':
                payload = authorization.read_label_sample(review=review, ticket=request['ticket'],
                                                        index=request['index'], **context)
            elif op == INBOX_THREAD_READ:
                payload = authorization.read_thread_headers(thread_review=request['thread_review'],
                                                            message_id=request['message_id'], **context)
            else:
                thread_context = {'thread_review':request['thread_review']} if 'thread_review' in request else {}
                if 'thread_folder' in request:
                    thread_context['thread_folder'] = request['thread_folder']
                payload = authorization.read_inbox_sample(**context, **thread_context)
            result = dict(generation=generation, **payload)
            while len(json.dumps(result, ensure_ascii=True)) > 7300 and result.get('rows'):
                if request.get('thread_review') is not None:
                    raise ValueError('thread header preview exceeds wire bound')
                result['rows'].pop()
                result['omitted_count'] += 1
                result['usable_complete'] = False
        except Exception:
            result = None
        try:
            with self._close_lock:
                self._release_finished_worker()
                if self._stop.is_set() or self._auth_quiesced:
                    return
                status = authorization.status()
                current = self._inbox_review_current(workspace, generation, review)
                if (result is None or status['generation'] != generation or status['phase'] != 'connected'
                        or not current):
                    if review is not None and not current:
                        authorization.retire_label_choice(review)
                    if 'thread_review' in request:
                        authorization.retire_thread_choices(request['thread_review'])
                    self._reply(request, reason='operation-refused')
                else:
                    self._reply(request, result)
        except Exception:
            self.close()

    def _advance_calendar_review(self, request_id):
        # Call with _lock held, after the operation has been admitted.
        self._calendar_plan_review = None
        self._messages_calendar_candidate = self._messages_calendar_reply = None
        self._calendar_plan_request = request_id

    def _claim_calendar_plan_interval(self, receipt, exclusion, *, window=None, generation=None):
        with self._lock:
            review = self._calendar_plan_review
            if review is None or review.receipt != receipt:
                raise ValueError()
            self._calendar_plan_review = None
            request_id = self._calendar_plan_request
        interval = (exclusion['start'], exclusion['end'])

        def current():
            review.chat_guard()
            if not self._messages_calendar_current(review.messages_token):
                raise ValueError()
            status = self._calendar.status()
            with self._lock:
                if (self._calendar_plan_request != request_id or self._stop.is_set()
                        or time.monotonic() >= review.expires
                        or (status['generation'], status['subject'], status['phase']) != review.binding
                        or (generation is not None and generation != status['generation'])
                        or (window is not None and (window['start'],window['end']) != review.window)
                        or interval not in review.intervals):
                    raise ValueError()

        current()
        return current

    def _calendar_plan_date_exclusion(self, request):
        if self._planning_agent is None or self._calendar is None or self._auth_quiesced:
            raise ValueError()
        fields = _calendar_date_selection(request)
        exclusion = fields['work_exclusion']
        window = fields['calendar_window']
        current = self._claim_calendar_plan_interval(request['calendar_receipt'], exclusion,
                                                     window=window,generation=request['generation'])
        result = self._planning_agent.reviewed_plan(
            selected_day={key:fields[key] for key in ('day','zone')},
            work_exclusion=exclusion,calendar_window=window)
        data = result['data']
        proposal = data['proposal']
        if (result['effects'] or data['effects'] or proposal['work_exclusion'] != exclusion
                or proposal['authority'] != 'proposal-only'):
            raise ValueError()
        from datetime import datetime, timedelta
        def instant(value):
            return datetime.fromisoformat(value.replace('Z','+00:00'))
        def stamp(value):
            return value.isoformat().replace('+00:00','Z')
        start,end = (instant(exclusion[key]) for key in ('start','end'))
        work = [block for block in proposal['blocks'] if block['kind'] == 'work']
        fixed_overlaps = []
        for block in proposal['blocks']:
            if block['kind'] != 'fixed':
                continue
            first, last = max(start, instant(block['start'])), min(end, instant(block['end']))
            if first < last:
                # Show the overlapping portion only, rounded outward to whole minutes.
                rounded_end = last.replace(second=0,microsecond=0)
                if rounded_end < last:
                    rounded_end += timedelta(minutes=1)
                fixed_overlaps.append((first.replace(second=0,microsecond=0),rounded_end))
        fixed_overlaps.sort()
        fixed_windows = [dict(start=stamp(first),end=stamp(last)) for first,last in fixed_overlaps[:8]]
        impact = proposal['exclusion_impact']
        summary = dict(planned_work_minutes=impact['buffered_work_minutes'],
            standard_work_minutes=impact['standard_work_minutes'],
            work_items_starting_later=impact['work_items_starting_later'],
            work_items_without_a_block=impact['work_items_without_a_block'],
            unplaced_work_minutes=sum(item['remaining_minutes'] or 0 for item in proposal['unmet']),
            fixed_overlap_count=len(fixed_overlaps),
            work_block_count=len(work))
        work_windows = [{key:block[key] for key in ('start','end')} for block in work[:8]]
        payload = dict(profile='calendar-date-exclusion-v1',generation=request['generation'],summary=summary,
                       work_windows=work_windows,fixed_overlap_windows=fixed_windows,**fields)
        _control_result(payload,CALENDAR_DATE_EXCLUSION,None)
        current()
        return payload

    def _messages_calendar_current(self, token, request=None):
        if token is None:
            return True
        if self._messages_calendar_request is None:
            return False
        try:
            pending = self._messages_calendar_request()
            if pending.get('status') != 'review-available' or pending.get('token') != token:
                return False
            if request is None:
                return True
            return _messages_calendar_window(pending['day'], request)
        except Exception:
            return False

    def _record_messages_calendar_candidate(self, request, status, result, intervals, authorization):
        token = request.get('messages_calendar_token')
        if (token is None or self._messages_calendar_worker is None or not result['usable_complete']
                or self._calendar_plan_request != request['id']):
            return
        from .google_calendar import _instant, reviewed_busy_intervals
        start, end = (_instant(result[key]).strftime('%Y-%m-%d %H:%M:%S') for key in ('start', 'end'))
        text = f"Google Calendar primary calendar, {start} to {end} UTC."
        coverage_note = "\nSome busy events are outside this summary. Check the local review before scheduling."
        incomplete = any(row['blocks_time'] and not reviewed_busy_intervals(dict(result, candidates=[row]))
                         for row in result['candidates'])
        if intervals:
            text += "\nConfirmed timed busy windows (UTC):"
            for first, last in sorted(intervals):
                left, right = (_instant(value).strftime('%Y-%m-%d %H:%M') for value in (first, last))
                line = f"\n{left} to {right}"
                if len((text + line + coverage_note).encode('utf-8')) > 1024:
                    incomplete = True
                    break
                text += line
        else:
            text += "\nNo confirmed timed busy windows in this review."
        if incomplete:
            text += coverage_note
        expires = time.monotonic() + 120
        binding = status['generation'], status['subject']

        def current():
            live = authorization.status()
            return (not self._stop.is_set() and not self._auth_quiesced and time.monotonic() < expires
                    and self._calendar_plan_request == request['id'] and live.get('phase') == 'connected'
                    and (live.get('generation'), live.get('subject')) == binding)

        self._messages_calendar_candidate = token, text, current
        result['messages_reply_available'] = True

    def _messages_calendar_draft(self, token):
        worker = self._messages_calendar_worker
        candidate = self._messages_calendar_candidate
        if (worker is None or self._auth_quiesced or candidate is None or candidate[0] != token):
            raise ValueError()
        review = worker.prepare_calendar_reply(*candidate)
        if review is None:
            raise ValueError()
        self._messages_calendar_reply = review
        return dict(token=review.token, text=review.text, assistant=review.route.assistant,
                    conversation=review.route.conversation, participant=review.route.participant)

    def _workspace_read(self, request):
        result = None
        try:
            workspace = self._workspace
            status = workspace.status()
            generation = request['generation']

            def admitted(*_):
                return not self._stop.is_set() and not self._auth_quiesced

            context = dict(generation=generation, subject=status['subject'], admitted=admitted)
            if request['op'] == WORKSPACE_INBOX_READ:
                result = dict(generation=generation, **workspace.read_inbox_sample(**context))
                rows = result['rows']
            else:
                start, end = request['start'], request['end']
                projected = workspace.read_calendar(start, end, **context)
                result = dict(profile='calendar-primary-window-v1', generation=generation,
                              start=start, end=end, **projected)
                rows = result['candidates']
            while len(json.dumps(result, ensure_ascii=True)) > 7300 and rows:
                rows.pop()
                result['omitted_count'] += 1
                result['usable_complete'] = False
        except Exception:
            result = None
        with self._lock:
            if self._worker is threading.current_thread():
                self._worker = None
        try:
            with self._close_lock:
                if self._stop.is_set() or self._auth_quiesced:
                    return
                if result is None or workspace.status() != status:
                    self._reply(request, reason='operation-refused')
                else:
                    self._reply(request, result)
        except Exception:
            self.close()

    def _retire_calendar_reads(self, purpose):
        if purpose in self._calendar_availability:
            self._calendar_availability[purpose].pause()
        if purpose in self._calendar_changes:
            self._calendar_changes[purpose].clear()
            self._calendar_change_revisions[purpose] += 1

    def _calendar_availability_control(self, request, purpose):
        refresh = self._calendar_availability.get(purpose)
        if refresh is None or self._auth_quiesced or self._stop.is_set():
            raise ValueError()
        op = request['op']
        if op.endswith('-start'):
            authorization = self._workspace if purpose == 'workspace' else self._calendar
            status = authorization.status()
            if (request['email'], request['generation']) != (status['email'], status['generation']):
                raise ValueError()
            refresh.authorize(approved=request['human_confirmed'], generation=status['generation'],
                              subject=status['subject'], horizon=86400, cadence=900, duration=3600,
                              schedule=True)
        elif op.endswith('-pause'):
            refresh.pause()
        if op.endswith(('-suggest', '-fit')):
            from datetime import datetime, timezone
            return dict(profile='calendar-availability-v1', **refresh.view(
                suggest_at=datetime.now(timezone.utc), plan=request.get('calendar_plan')))
        return dict(profile='calendar-availability-v1', **refresh.view())

    def _calendar_change_read(self, request, purpose, revision):
        try:
            review = self._calendar_changes[purpose]
            generation = request['generation']
            kwargs = dict(confirmed=True, expected_generation=generation)
            if request['op'].endswith('-begin'):
                result = review.begin(request['start'], request['end'], **kwargs)
            else:
                result = review.refresh(**kwargs)
        except ValueError:
            result = None
        try:
            with self._close_lock:
                if self._stop.is_set() or self._auth_quiesced:
                    return
                status = (self._workspace if purpose == 'workspace' else self._calendar).status()
                self._release_finished_worker()
                if (result is None or revision != self._calendar_change_revisions[purpose] or
                        not review.connected(status) or status['generation'] != request['generation']):
                    self._reply(request, reason='operation-refused')
                else:
                    self._reply(request, dict(profile='calendar-change-review-v1', generation=generation, **result))
        except Exception:
            self.close()
        finally:
            self._release_finished_worker()

    def _calendar_change_control(self, request, purpose):
        status = (self._workspace if purpose == 'workspace' else self._calendar).status()
        if status['generation'] != request['generation'] or self._auth_quiesced:
            raise ValueError()
        review = self._calendar_changes[purpose]
        operation = request['op'].split('calendar-change-', 1)[1]
        if operation not in ('clear','delete-retained','delete-saved') and not review.connected(status):
            raise ValueError()
        if request['op'].removeprefix('workspace-') in _CALENDAR_RETAINED_CONTROLS:
            window = (request['start'], request['end']) if 'start' in request else None
            retained = review.retained_operation(operation, confirmed=request.get('human_confirmed'),
                                                 expected_generation=request['generation'],
                                                 window=window, version=request.get('retained_version'))
            if operation != 'retained-status':
                self._calendar_change_revisions[purpose] += 1
            return dict(profile='calendar-change-review-v1', generation=request['generation'], **retained)
        if operation == 'resume':
            review.resume(confirmed=True)
            phase = 'resumed'
        elif operation == 'pause':
            review.pause()
            phase = 'paused'
        else:
            review.clear()
            phase = 'cleared'
        self._calendar_change_revisions[purpose] += 1
        return dict(profile='calendar-change-review-v1', generation=request['generation'], status=phase)

    def _calendar_read(self, request, planning_guard):
        messages_token = request.get('messages_calendar_token')
        result = None
        authorization = self._calendar
        read_primary = authorization.read_primary if authorization is not None else None
        if authorization is None and messages_token is not None:
            authorization = self._messages_workspace_calendar()
            if authorization is not None:
                read_primary = authorization.read_calendar
        try:
            if read_primary is not None:
                status = authorization.status()
                start, end = request['start'], request['end']
                def admitted(generation, subject, first, last):
                    return (not self._stop.is_set() and not self._auth_quiesced
                            and generation == request['generation'] and subject == status['subject']
                            and (first, last) == (start, end) and self._messages_calendar_current(messages_token, request))
                options = {'busy_only': True} if request.get('busy_only') else {}
                projected = read_primary(start, end, generation=request['generation'],
                                                        subject=status['subject'], admitted=admitted, **options)
                result = dict(profile='calendar-primary-window-v1', generation=request['generation'],
                              start=start, end=end, **projected)
                while len(json.dumps(result, ensure_ascii=True)) > 7300 and result['candidates']:
                    result['candidates'].pop()
                    result['omitted_count'] += 1
                    result['usable_complete'] = False
        except Exception:
            result = None
        try:
            with self._close_lock:
                if self._stop.is_set() or self._auth_quiesced:
                    return
                status = authorization.status() if authorization is not None else {}
                if (result is None or status.get('generation') != request['generation']
                        or status.get('phase') != 'connected' or not self._messages_calendar_current(messages_token, request)):
                    self._release_finished_worker()
                    self._reply(request, reason='operation-refused')
                else:
                    from .google_calendar import reviewed_busy_intervals
                    intervals = () if request.get('busy_only') else reviewed_busy_intervals(result)
                    if intervals and planning_guard is not None:
                        try:
                            planning_guard()
                        except RuntimeFault:
                            planning_guard = None
                    with self._lock:
                        if intervals and planning_guard is not None and self._calendar_plan_request == request['id']:
                            receipt = secrets.token_hex(16)
                            binding = (status['generation'], status['subject'], status['phase'])
                            self._calendar_plan_review = _CalendarPlanReview(
                                receipt, time.monotonic()+120, binding, intervals, planning_guard,
                                (start, end), messages_token)
                            result['calendar_receipt'] = receipt
                    self._record_messages_calendar_candidate(request, status, result, intervals, authorization)
                    if (not self._messages_calendar_current(messages_token, request)
                            or authorization.status() != status):
                        with self._lock:
                            if self._calendar_plan_request == request['id']:
                                self._calendar_plan_review = self._messages_calendar_candidate = None
                        self._release_finished_worker()
                        self._reply(request, reason='operation-refused')
                    else:
                        self._release_finished_worker()
                        self._reply(request, result)
        except Exception:
            self.close()
        finally:
            self._release_finished_worker()

    def _run(self):
        try:
            while not self._stop.is_set():
                request = _control_request(_control_receive(self._socket,self._stop), self._epoch,
                                           calendar_available=(self._calendar is not None or self._messages_workspace_calendar() is not None))
                if request['id'] <= self._last: raise ValueError()
                self._last = request['id']
                op = request['op']
                with self._lock:
                    if op == 'quiesce':
                        self._advance_calendar_review(request['id'])
                    if op in ('begin','callback','cancel','disconnect','resume-refresh','quiesce'):self._pdf_review=None
                    if op in ('begin','callback','cancel','disconnect','resume-refresh','quiesce'):
                        self._retire_assignment()
                        self._assignment_continuation = None
                    busy = self._worker is not None and self._worker.is_alive()
                if self._auth is None and op not in (GMAIL_CONTROL_OPERATIONS - GMAIL_REVIEW_OPERATIONS) | WORKSPACE_OPERATIONS | WORKSPACE_READ_OPERATIONS | WORKSPACE_LABEL_OPERATIONS | WORKSPACE_THREAD_OPERATIONS | GMAIL_FOLLOWUP_OPERATIONS | WORKSPACE_CALENDAR_CHANGES | WORKSPACE_CALENDAR_AVAILABILITY | CALENDAR_OPERATIONS | INBOX_OPERATIONS | SMS_OPERATIONS | MESSAGES_ROUTE_OPERATIONS | MESSAGES_VOICE_OPERATIONS | MESSAGES_CALENDAR_REPLY_OPERATIONS | LEAD_REVIEW_OPERATIONS and op != 'quiesce':
                    self._reply(request, reason='operation-refused')
                    continue
                transport = self._auth.cleanup_status()['transport'] if self._auth is not None else None
                unavailable = transport is not None and (transport['closed'] or transport['in_flight'] or transport['cleanup_uncertain'])
                if (op in ('begin','callback') or op in CANVAS_PROTECTED_OPERATIONS) and (busy or unavailable):
                    self._reply(request,reason='busy');continue
                if op in ('gmail-review', 'gmail-send', 'gmail-recorded-outcome') or op in SMS_OPERATIONS:
                    with self._lock:
                        if not busy and not self._stop.is_set():
                            self._worker = threading.Thread(target=self._message_worker,
                                                            args=(request,), daemon=True)
                            self._worker.start()
                    if busy:
                        self._reply(request, reason='busy')
                    continue
                if op in LEAD_REVIEW_OPERATIONS:
                    try:
                        if busy or self._auth_quiesced or self._lead_review_control is None:
                            raise ValueError()
                        from dataclasses import asdict
                        pending, confirm = self._lead_review_control
                        review = pending()
                        exact = asdict(review) if review is not None else None
                        if op == 'lead-review-status':
                            result = {'review': exact}
                        elif exact is None or exact != request['review']:
                            result = {'status': 'refused'}
                        else:
                            result = {'status': confirm(review, human_confirmed=request['human_confirmed'])}
                        _control_result(result, op, self._client)
                    except Exception:
                        self._reply(request, reason='operation-refused')
                    else:
                        self._reply(request, result)
                    continue
                if op == 'messages-calendar-request':
                    try:
                        if busy or self._auth_quiesced or self._messages_calendar_request is None:
                            raise ValueError()
                        result = _control_result(self._messages_calendar_request(), op, self._client)
                    except Exception:
                        self._reply(request, reason='operation-refused')
                    else:
                        self._reply(request, result)
                    continue
                if op == 'messages-calendar-confirm':
                    with self._lock:
                        if self._stop.is_set():
                            break
                        review = self._messages_calendar_reply
                        if not busy and not self._auth_quiesced and review is not None and review.token == request['token']:
                            self._messages_calendar_reply = None
                            self._worker = threading.Thread(target=self._message_worker, args=(request, review), daemon=True)
                            self._worker.start()
                            continue
                    if busy:
                        self._reply(request, reason='busy')
                    else:
                        self._reply(request, {'status': 'refused'})
                    continue
                if op == 'messages-calendar-outcome':
                    worker = self._messages_calendar_worker
                    result = (worker.calendar_reply_outcome(request['token'])
                              if worker is not None and not self._auth_quiesced else {'status': 'unavailable'})
                    self._reply(request, result)
                    continue
                if op == 'messages-calendar-draft':
                    try:
                        if busy:
                            raise ValueError()
                        result = self._messages_calendar_draft(request['token'])
                        _control_result(result, op, self._client)
                    except Exception:
                        self._reply(request, reason='operation-refused')
                    else:
                        self._reply(request, result)
                    continue
                if op in MESSAGES_VOICE_OPERATIONS:
                    try:
                        consent = self._messages_voice_consent
                        if self._auth_quiesced or consent is None:
                            raise ValueError()
                        if op == 'messages-voice-review':
                            result = consent.wire_review(request['expires'])
                        else:
                            if op == 'messages-voice-approve' and not consent.approve_token(
                                    request['token'], human_confirmed=request['human_confirmed']):
                                raise ValueError()
                            if op == 'messages-voice-revoke' and not consent.revoke(human_confirmed=True):
                                raise ValueError()
                            result = ({'phase': 'canceled'} if op == 'messages-voice-approve'
                                      and request['human_confirmed'] is False else consent.status())
                        _control_result(result, op, self._client)
                    except Exception:
                        self._reply(request, reason='operation-refused')
                    else:
                        self._reply(request, result)
                    continue
                if op in MESSAGES_ROUTE_OPERATIONS:
                    try:
                        if (busy and op != 'messages-route-pause') or self._auth_quiesced or self._messages_route_control is None:
                            raise ValueError()
                        status, resume, pause = self._messages_route_control
                        if op == 'messages-route-resume':
                            resume(human_confirmed=True, resume_ticket=request['resume_ticket'])
                        elif op == 'messages-route-pause':
                            pause(human_confirmed=True)
                        result = _control_result(status(), op, self._client)
                    except Exception:
                        self._reply(request, reason='operation-refused')
                    else:
                        self._reply(request, result)
                    continue
                if op == 'messages-professor-release':
                    try:
                        released = (not self._auth_quiesced and self._messages_professor_release is not None
                                    and self._messages_professor_release(request['messages_origin']) is True)
                    except Exception:
                        released = False
                    self._reply(request, {'released': released})
                    continue
                if op == 'messages-professor-check':
                    self._reply(request, {'current': not self._auth_quiesced
                                          and self._professor_origin_current(request)})
                    continue
                if op == 'messages-professor-claim':
                    try:
                        if busy or self._auth_quiesced or self._messages_professor_claim is None:
                            raise ValueError()
                        if self._auth is None or self._auth.snapshot()['phase'] not in ('connected', 'refresh-required'):
                            self._reply(request, {'status': 'canvas-connection-required'})
                            continue
                        claim = self._messages_professor_claim()
                        result = dict(profile='messages-professor-review-v1',
                                      messages_origin=claim.token, text=claim.event.text)
                        _control_result(result, op, self._client)
                        if not self._professor_origin_current(result):
                            raise ValueError()
                    except Exception:
                        self._reply(request, reason='operation-refused')
                    else:
                        self._reply(request, result)
                    continue
                if op == 'gmail-cancel':
                    try: result = self._gmail_review_operation(request)
                    except Exception: self._reply(request, reason='operation-refused')
                    else: self._reply(request, result)
                    continue
                if op in WORKSPACE_OPERATIONS:
                    try: result = self._workspace_operation(request)
                    except Exception: self._reply(request, reason='operation-refused')
                    else: self._reply(request, result)
                    continue
                if op in CALENDAR_CONNECTION_OPERATIONS | INBOX_CONNECTION_OPERATIONS:
                    purpose = 'calendar' if op in CALENDAR_CONNECTION_OPERATIONS else 'inbox'
                    try: result = self._reader_operation(request, purpose)
                    except Exception: self._reply(request, reason='operation-refused')
                    else: self._reply(request, result)
                    continue
                if op in ('inbox-cancel-label', 'workspace-inbox-cancel-label'):
                    try:
                        with self._close_lock:
                            result = self._inbox_cancel_label(request)
                    except Exception: self._reply(request, reason='operation-refused')
                    else: self._reply(request, result)
                    continue
                if op == GMAIL_FOLLOWUP_DRAFT_REVIEW:
                    with self._close_lock:
                        try:
                            if busy or self._stop.is_set() or self._auth_quiesced:
                                raise ValueError()
                            result = self._gmail_followup_draft_review(request)
                        except ValueError:
                            self._reply(request, reason='operation-refused')
                        else:
                            self._reply(request, result)
                    continue
                if op in GMAIL_FOLLOWUP_SOURCE_CHECKS:
                    workspace = op == WORKSPACE_FOLLOWUP_SOURCE
                    authorization = self._workspace if workspace else self._inbox
                    binding = {key: request[key] for key in ('generation', 'thread_review', 'message_id', 'source_receipt')}
                    with self._close_lock:
                        current = (not busy and not self._stop.is_set() and not self._auth_quiesced
                                   and authorization is not None
                                   and authorization.followup_source_current(**binding))
                        self._reply(request, {'current': current})
                    continue
                if op in INBOX_READ_OPERATIONS | WORKSPACE_LABEL_OPERATIONS | WORKSPACE_THREAD_OPERATIONS:
                    authorization = self._workspace if op in WORKSPACE_LABEL_OPERATIONS | WORKSPACE_THREAD_OPERATIONS else self._inbox
                    if authorization is None:
                        self._reply(request, reason='operation-refused')
                        continue
                    with self._lock:
                        if self._stop.is_set(): break
                        if not busy:
                            self._worker = threading.Thread(target=self._inbox_read, args=(request,), daemon=True)
                            self._worker.start()
                    if busy:
                        self._reply(request, reason='busy')
                    continue
                if op in _ALL_CALENDAR_AVAILABILITY:
                    purpose = 'workspace' if op in WORKSPACE_CALENDAR_AVAILABILITY else 'calendar'
                    try:
                        with self._close_lock:
                            result = self._calendar_availability_control(request, purpose)
                    except ValueError:
                        self._reply(request, reason='operation-refused')
                    else:
                        self._reply(request, result)
                    continue
                if op in _ALL_CALENDAR_CHANGES:
                    purpose = 'workspace' if op in WORKSPACE_CALENDAR_CHANGES else 'calendar'
                    if purpose not in self._calendar_changes:
                        self._reply(request, reason='operation-refused')
                        continue
                    if op.removeprefix('workspace-') in _CALENDAR_CHANGE_CONTROLS:
                        with self._close_lock:
                            try:
                                result = self._calendar_change_control(request, purpose)
                            except ValueError:
                                self._reply(request, reason='operation-refused')
                            else:
                                self._reply(request, result)
                    else:
                        with self._lock:
                            if self._stop.is_set():
                                break
                            if not busy:
                                self._worker = threading.Thread(target=self._calendar_change_read,
                                    args=(request, purpose, self._calendar_change_revisions[purpose]), daemon=True)
                                self._worker.start()
                        if busy:
                            self._reply(request, reason='busy')
                    continue
                if op == CALENDAR_DATE_EXCLUSION:
                    if busy:
                        self._reply(request, reason='busy')
                        continue
                    try:
                        result = self._calendar_plan_date_exclusion(request)
                    except Exception:
                        self._reply(request, reason='operation-refused')
                    else:
                        self._reply(request, result)
                    continue
                if op in WORKSPACE_READ_OPERATIONS:
                    with self._lock:
                        if self._stop.is_set():
                            break
                        if self._workspace is not None and not busy:
                            self._worker = threading.Thread(target=self._workspace_read,
                                                            args=(request,), daemon=True)
                            self._worker.start()
                    if self._workspace is None or busy:
                        self._reply(request, reason='busy' if busy else 'operation-refused')
                    continue
                if op == 'calendar-read-primary':
                    if self._calendar is None and (
                            not request.get('messages_calendar_token') or self._messages_workspace_calendar() is None):
                        self._reply(request, reason='operation-refused')
                        continue
                    with self._lock:
                        if self._stop.is_set(): break
                        if not busy:
                            self._advance_calendar_review(request['id'])
                            guard = None
                            if self._calendar is not None and self._planning_agent is not None:
                                guard = self._planning_agent.planning_guard()
                            self._worker = threading.Thread(target=self._calendar_read, args=(request, guard), daemon=True)
                            self._worker.start()
                    if busy:
                        self._reply(request, reason='busy')
                    continue
                if op in GMAIL_CONNECTION_OPERATIONS:
                    try: result = self._gmail_operation(request)
                    except Exception: self._reply(request, reason='operation-refused')
                    else: self._reply(request, result)
                    continue
                if op == GMAIL_STORAGE_STATUS:
                    if self._gmail is None or self._gmail_protected_lease is None or self._auth_quiesced:
                        self._reply(request, reason='operation-refused')
                    else:
                        status = self._gmail.status()
                        self._reply(request, dict(profile='gmail-storage-status-v1', client_id=self._gmail_client_id,
                            **{key:status[key] for key in ('generation', 'phase', 'email', 'subject')}))
                    continue
                if op in GMAIL_PROTECTED_OPERATIONS:
                    with self._lock:
                        if self._stop.is_set(): break
                        if not busy:
                            self._worker = threading.Thread(target=self._gmail_protected_operation,
                                                            args=(request,), daemon=True)
                            self._worker.start()
                    if busy:
                        self._reply(request, reason='busy')
                    continue
                if op == 'quiesce':
                    self._reply(request,self._quiesce())
                    break
                if op == 'tutor-cancel':
                    with self._lock:
                        self._pdf_review=None
                        self._assignment_continuation = None
                        pending = self._tutor_pending
                        identity = (request['generation'], request['ticket'])
                        if len(self._tutor_seen) < 128:
                            self._tutor_seen.add(identity)
                        if pending and pending[:2] == identity:
                            pending[2].set()
                            if pending[3] in _ASSIGNMENT_RETENTION_OPERATIONS:
                                self._retire_assignment()
                        candidate = self._assignment_candidate
                        if candidate is not None and (candidate[0], candidate[3]) == identity:
                            self._retire_assignment()
                    self._reply(request, {'profile': 'canvas-tutoring-cancel-v1'})
                    continue
                if op in _ASSIGNMENT_LOCAL_OPERATIONS:
                    with self._lock:
                        if self._stop.is_set():
                            break
                        refused = self._assignment_store is None or self._auth_quiesced
                        if not refused and not busy:
                            cancel = threading.Event()
                            self._worker = threading.Thread(target=self._assignment_local,
                                                            args=(request, cancel), daemon=True)
                            self._worker.start()
                    if refused or busy:
                        self._reply(request, reason='operation-refused' if refused else 'busy')
                    continue
                if op in _ASSIGNMENT_RETENTION_OPERATIONS:
                    with self._lock:
                        if self._stop.is_set():
                            break
                        refused = self._assignment_store is None
                        if op == 'assignment-retention-confirm':
                            refused = refused or self._assignment_candidate != self._assignment_identity(
                                request, request['resource_sha256'])
                            if not refused and not busy:
                                self._assignment_candidate = None
                        if not refused and not busy:
                            cancel = threading.Event()
                            self._tutor_pending = (request['generation'], request['ticket'], cancel, op)
                            self._worker = threading.Thread(target=self._assignment_retention,
                                                            args=(request, cancel), daemon=True)
                            self._worker.start()
                    if refused or busy:
                        self._reply(request, reason='operation-refused' if refused else 'busy')
                    continue
                if op in ('tutor', 'discover-courses', 'discover-syllabus', 'discover-assignments', 'discover-assignment-deadlines', 'discover-calendar', 'inspect-syllabus-file', 'read-syllabus-pdf'):
                    identity = (request['generation'], request['ticket'])
                    with self._lock:
                        if self._stop.is_set():
                            break
                        refused = ((op == 'tutor' and self._tutoring is None) or identity in self._tutor_seen
                                   or len(self._tutor_seen) >= 128)
                        if not refused:
                            self._tutor_seen.add(identity)
                        if not refused and not busy:
                            if op!='read-syllabus-pdf':self._pdf_review=None
                            if op not in ('discover-assignments','discover-assignment-deadlines'):
                                self._assignment_continuation = None
                            if op=='tutor':self._retire_assignment()
                            cancel = threading.Event()
                            self._tutor_pending = (*identity, cancel, op)
                            worker = self._tutor if op == 'tutor' else self._read_pdf if op == 'read-syllabus-pdf' else self._discover
                            self._worker = threading.Thread(target=worker, args=(request, cancel), daemon=True)
                            self._worker.start()
                    if refused or busy:
                        self._reply(request, reason='operation-refused' if refused else 'busy')
                    continue
                if op in CANVAS_PROTECTED_OPERATIONS:
                    with self._lock:
                        if self._stop.is_set(): break
                        self._worker = threading.Thread(target=self._protected_operation, args=(request,), daemon=True)
                        self._worker.start()
                    continue
                if op == 'callback':
                    with self._lock:
                        if self._stop.is_set(): break
                        self._worker = threading.Thread(target=self._callback,args=(request,),daemon=True)
                        self._worker.start()
                    request = None  # callback URL remains only with its active worker
                    continue
                try:
                    if op == 'status': result = self._auth.snapshot()
                    elif op == 'begin': result = self._auth.begin(expected_generation=request['generation'],human_confirmed=request['human_confirmed'])
                    elif op == 'cancel':
                        state = self._auth.snapshot()
                        if request['generation'] != state['generation']: raise ValueError()
                        result = self._auth.disconnect(expected_generation=request['generation']) if state['phase'] in ('authorizing','exchanging') else state
                    else: result = self._auth.disconnect(expected_generation=request['generation'])
                except Exception: self._reply(request,reason='operation-refused')
                else: self._reply(request,result)
        except Exception: pass
        finally: self.close()

    def _quiesce(self):
        with self._close_lock:
            if not self._auth_quiesced:
                for purpose in self._calendar_changes:
                    self._retire_calendar_reads(purpose)
                self._auth_quiesced = True
                with self._lock:
                    self._retire_assignment()
                    self._sms_review = None
                self._pdf_review=None
                if self._pdf_lease is not None:self._pdf_lease.close()
                if self._auth is not None:
                    self._auth.close()
                if self._inbox is not None:
                    self._inbox.disconnect()
                    self._close_reader('inbox')
                if self._workspace is not None:
                    self._workspace.disconnect()
                    self._close_reader('workspace')
                if self._calendar is not None:
                    self._calendar.disconnect()
                    self._close_reader('calendar')
                if self._gmail is not None:
                    self._cancel_gmail_review()
                    self._gmail.disconnect()
                    self._close_gmail_listener()
        with self._lock: worker = self._worker
        if worker is not None and worker is not threading.current_thread(): worker.join(.6)
        return dict(profile='canvas-auth-quiesce-v1',auth_closed=True,
            operation_finished=(worker is None or not worker.is_alive()) and
                all(refresh.operation_finished() for refresh in self._calendar_availability.values()),
            owned_child_cleanup_confirmed=self._owned_transport_clean())

    def close(self):
        with self._close_lock:
            if not self._closed_once:
                for purpose in self._calendar_changes:
                    self._retire_calendar_reads(purpose)
                self._closed_once = True
                self._stop.set()
                if not self._auth_quiesced:
                    self._auth_quiesced = True
                    with self._lock:
                        self._retire_assignment()
                        self._sms_review = None
                        self._calendar_plan_review = None
                        self._messages_calendar_candidate = self._messages_calendar_reply = None
                        self._assignment_continuation = None
                    self._pdf_review=None
                    if self._pdf_lease is not None:self._pdf_lease.close()
                    if self._auth is not None:
                        self._auth.close()
                    if self._inbox is not None:
                        self._inbox.disconnect()
                        self._close_reader('inbox')
                    if self._workspace is not None:
                        self._workspace.disconnect()
                        self._close_reader('workspace')
                    if self._calendar is not None:
                        self._calendar.disconnect()
                        self._close_reader('calendar')
                    if self._gmail is not None:
                        self._cancel_gmail_review()
                        self._gmail.disconnect()
                        self._close_gmail_listener()
                try: self._socket.shutdown(socket.SHUT_RDWR)
                except OSError: pass
                self._socket.close()
        current = threading.current_thread()
        with self._lock: worker = self._worker
        if current is not self._reader and current is not worker:
            self._reader.join(.6)
            if worker is not None: worker.join(.6)
        return dict(profile='canvas-auth-channel-close-v1',channel_closed=True,
            operation_finished=worker is None or not worker.is_alive(),
            owned_child_cleanup_confirmed=self._owned_transport_clean())

    def _owned_transport_clean(self):
        if self._auth is None:
            return True  # No Canvas transport was provisioned.
        transport = self._auth.cleanup_status()['transport']
        return (transport is not None and transport['closed']
                and not transport['in_flight'] and not transport['cleanup_uncertain']
                and self._auth.file_cleanup_confirmed())


class CanvasAuthControlClient:
    """Bounded duplex controller endpoint; cancel/status can overtake an exchange.

    Four ordinary calls plus one reserved quiesce acknowledgment are bounded.
    Timeout/protocol failure closes the channel rather than replaying a possibly
    consumed code. Responses never export tokens/verifiers or processing grants.
    No model/renderer or arbitrary configuration command is supported.
    """
    def __init__(self, sock, epoch, client, *, gmail_only=False, inbox_client_id=None):
        _control_socket(sock,epoch,client,gmail_only=gmail_only)
        self._socket,self._epoch,self._client = sock,epoch,client
        self._stop,self._send_lock,self._lock = threading.Event(),threading.Lock(),threading.RLock()
        self._sequence,self._generation,self._pending = 0,0,{}
        self._gmail_generation = 0
        self._calendar_generation = 0
        self._workspace_generation = 0
        self._inbox_generation = 0
        self._inbox_client_id = inbox_client_id
        self._quiescing,self._draining = False,set()
        self._reader = threading.Thread(target=self._run,daemon=True)
        self._reader.start()

    def _run(self):
        try:
            while not self._stop.is_set():
                packet = _control_receive(self._socket,self._stop)
                if (type(packet) is not dict or set(packet)!={'profile','epoch','id','ok','result','reason'}
                        or packet['profile']!='canvas-auth-control-result-v2' or packet['epoch']!=self._epoch
                        or type(packet['id']) is not int or type(packet['ok']) is not bool): raise ValueError()
                with self._lock:
                    if packet['id'] in self._draining:
                        self._draining.remove(packet['id'])
                        packet = None
                        continue
                    pending = self._pending.get(packet['id'])
                    if pending is None or pending['event'].is_set(): raise ValueError()
                    if packet['ok']:
                        if packet['reason'] is not None: raise ValueError()
                        result = _control_result(packet['result'],pending['op'],self._client)
                        if 'expected_profile' in pending and result['profile'] != pending['expected_profile']:
                            pending['fault'] = 'auth-control-stale-result'
                        elif pending['op'] in INBOX_OPERATIONS:
                            if pending['op'] == 'inbox-begin' and self._inbox_client_id is not None:
                                query = dict(parse_qsl(urlsplit(result['authorization_url']).query))
                                if query['client_id'] != self._inbox_client_id:
                                    raise ValueError()
                            if (result['generation'] < self._inbox_generation
                                    or ('generation' in pending and result['generation'] != pending['generation'])
                                    or (pending['op'] == INBOX_THREAD_READ
                                        and result['selected_message_id'] != pending['message_id'])):
                                pending['fault'] = 'auth-control-stale-result'
                            else:
                                self._inbox_generation = result['generation']
                                pending['result'] = result
                        elif pending['op'] in WORKSPACE_OPERATIONS | WORKSPACE_READ_OPERATIONS | WORKSPACE_LABEL_OPERATIONS | WORKSPACE_THREAD_OPERATIONS:
                            if (result['generation'] < self._workspace_generation
                                    or ('generation' in pending and result['generation'] != pending['generation'])
                                    or (pending['op'] == WORKSPACE_CALENDAR_READ
                                        and any(result[key] != pending[key] for key in ('start', 'end')))
                                    or (pending['op'] == WORKSPACE_THREAD_READ
                                        and result['selected_message_id'] != pending['message_id'])):
                                pending['fault'] = 'auth-control-stale-result'
                            else:
                                self._workspace_generation = result['generation']
                                pending['result'] = result
                        elif pending['op'] in _ALL_CALENDAR_AVAILABILITY:
                            pending['result'] = result
                        elif pending['op'] in WORKSPACE_CALENDAR_CHANGES:
                            if (result['generation'] < self._workspace_generation or
                                    result['generation'] != pending['generation'] or
                                    ('start' in pending and 'start' in result and any(result[key]!=pending[key] for key in ('start','end')))):
                                pending['fault'] = 'auth-control-stale-result'
                            else:
                                self._workspace_generation = result['generation']
                                pending['result'] = result
                        elif pending['op'] in CALENDAR_OPERATIONS:
                            if (result['generation'] < self._calendar_generation or
                                    (pending['op'] == 'calendar-cancel-sign-in' and
                                     result['generation'] != pending['generation']) or
                                    (pending['op'] == 'calendar-read-primary' and
                                     any(result[key] != pending[key] for key in ('generation', 'start', 'end'))) or
                                    (pending['op'] in _CALENDAR_CHANGES and (result['generation'] != pending['generation'] or
                                     ('start' in pending and 'start' in result and any(result[key]!=pending[key] for key in ('start','end'))))) or
                                    (pending['op'] == CALENDAR_DATE_EXCLUSION and
                                     any(result[key] != pending[key] for key in ('generation','day','zone',
                                                                                'calendar_window','work_exclusion'))) or
                                    (pending.get('busy_only') and ('calendar_receipt' in result or
                                     any(row['title'] is not None for row in result['candidates'])))):
                                pending['fault'] = 'auth-control-stale-result'
                            else:
                                self._calendar_generation = result['generation']
                                pending['result'] = result
                        elif pending['op'] in GMAIL_PROTECTED_OPERATIONS:
                            reconnect = result['profile'] == 'gmail-saved-reconnect-v1'
                            if (result['generation'] != pending['generation'] - reconnect
                                    or (not reconnect and pending['op'] == 'gmail-resume-sender' and pending.get('expected_email') is not None
                                        and result['email'] != pending['expected_email'])
                                    or result['generation'] < self._gmail_generation):
                                pending['fault'] = 'auth-control-stale-result'
                            else:
                                self._gmail_generation = result['generation']
                                pending['result'] = result
                        elif pending['op'] in GMAIL_CONNECTION_OPERATIONS or pending['op'] == GMAIL_STORAGE_STATUS:
                            if (result['generation'] < self._gmail_generation
                                    or ('generation' in pending and result['generation'] != pending['generation'])):
                                pending['fault'] = 'auth-control-stale-result'
                            else:
                                self._gmail_generation = result['generation']
                                pending['result'] = result
                        elif pending['op'] == GMAIL_FOLLOWUP_DRAFT_REVIEW:
                            if any(result[key] != pending[key] for key in ('sender', 'draft')):
                                pending['fault'] = 'auth-control-stale-result'
                            else:
                                pending['result'] = result
                        elif pending['op'] == 'gmail-review':
                            if (result != {'status': 'workspace-send-unavailable'}
                                    and any(result[key] != value for key, value in pending['draft'].items())):
                                pending['fault'] = 'auth-control-stale-result'
                            else:
                                pending['result'] = result
                        elif pending['op'] == "sms-review" and result.get("status") == "texting-review":
                            if any(result[key] != value for key, value in pending["draft"].items()):
                                pending["fault"] = "auth-control-stale-result"
                            else:
                                pending["result"] = result
                        elif pending['op'] in GMAIL_REVIEW_OPERATIONS | GMAIL_FOLLOWUP_SOURCE_CHECKS | SMS_OPERATIONS | MESSAGES_ROUTE_OPERATIONS | MESSAGES_VOICE_OPERATIONS | MESSAGES_CALENDAR_REPLY_OPERATIONS | LEAD_REVIEW_OPERATIONS or pending['op'] in ('quiesce', 'tutor-cancel', 'messages-professor-claim', 'messages-professor-check', 'messages-professor-release'):
                            pending['result'] = result
                        elif pending['op'] in CANVAS_PROTECTED_OPERATIONS:
                            if (result['generation'] != pending['generation']
                                    or result['generation'] < self._generation
                                    or result['user_id'] != pending['user_id']
                                    or (pending['op'] != 'forget-refresh' and result['phase'] != 'connected')
                                    or (pending['connection_id'] is not None
                                        and result['connection_id'] != pending['connection_id'])):
                                pending['fault'] = 'auth-control-stale-result'
                            else:
                                self._generation = result['generation']
                                pending['result'] = result
                        elif pending['op'] in _ASSIGNMENT_LOCAL_OPERATIONS:
                            if (result['generation'] < self._generation
                                    or any(result.get(k) != v for k,v in pending['expected'].items())
                                    or (pending['op']=='assignment-local-list' and
                                        ('course_id' in result) != ('course_id' in pending['expected']))
                                    or (pending['op']=='assignment-local-day' and
                                        result['day_plan'].get('work_exclusion') != pending['work_exclusion'])):
                                pending['fault'] = 'auth-control-stale-result'
                            else:
                                pending['result'] = result
                        elif pending['op'] in _ASSIGNMENT_RETENTION_OPERATIONS:
                            if (pending['generation'] < self._generation or any(result[key] != pending[key]
                                    for key in ('generation', 'ticket', 'course_id', 'assignment_id', 'resource_sha256'))):
                                pending['fault'] = 'auth-control-stale-result'
                            else:
                                pending['result'] = result
                        elif pending['op'] == 'tutor':
                            if (('explanation' in result) != pending['model']
                                    or ('planning_claims' in result) != pending['planning_preview']
                                    or result.get('question_number') != pending['question_number']
                                    or result.get('source_lines') != pending['source_lines']
                                    or (pending['expected_resource_sha256'] is not None and
                                        result['resource_sha256'] != pending['expected_resource_sha256'])
                                    or pending['generation'] < self._generation) or any(
                                    result[key] != pending[key] for key in ('course_id', 'assignment_id')):
                                pending['fault'] = 'auth-control-stale-result'
                            else:
                                pending['result'] = result
                        elif pending['op'] == 'read-syllabus-pdf':
                            if pending['generation']<self._generation or any(result[k]!=pending[k] for k in ('course_id','file_id','metadata_sha256')):
                                pending['fault']='auth-control-stale-result'
                            else:pending['result']=result
                        elif pending['op'] == 'inspect-syllabus-file':
                            if (pending['generation'] < self._generation or any(
                                    result[key] != pending[key] for key in ('course_id', 'file_id'))):
                                pending['fault'] = 'auth-control-stale-result'
                            else:
                                pending['result'] = result
                        elif pending['op'] == 'discover-calendar':
                            if (pending['generation'] < self._generation or
                                    any(result.get(key) != pending.get(key) for key in ('course_id', 'day', 'course_time_zone', 'section_id'))):
                                pending['fault'] = 'auth-control-stale-result'
                            else:
                                pending['result'] = result
                        elif pending['op'] == 'discover-assignment-deadlines':
                            if (pending['generation'] < self._generation or
                                    any(result[key] != pending[key] for key in ('course_id', 'deadline_window'))):
                                pending['fault'] = 'auth-control-stale-result'
                            else:
                                pending['result'] = result
                        elif pending['op'] in ('discover-courses', 'discover-syllabus', 'discover-assignments'):
                            key = 'course_clue' if pending['op'] == 'discover-courses' else 'course_id'
                            if (pending['generation'] < self._generation or result[key] != pending[key]
                                    or ('teachers' in result) != pending['teacher_records']):
                                pending['fault'] = 'auth-control-stale-result'
                            else:
                                pending['result'] = result
                        elif result['generation'] < self._generation:
                            pending['fault'] = 'auth-control-stale-result'
                        else:
                            self._generation = result['generation'];pending['result'] = result
                    else:
                        if packet['result'] is not None or packet['reason'] not in ('busy','operation-refused'): raise ValueError()
                        pending['fault'] = 'auth-control-operation-refused'
                    pending['event'].set()
        except Exception: pass
        finally: self.close()

    def request(self, op, *, timeout=35, **fields):
        import math
        if type(timeout) not in (int,float) or not 0<timeout<=35 or not math.isfinite(timeout):
            raise CanvasControlFault('auth-control-request')
        failed,pending = False,None
        try:
            with self._send_lock:
                with self._lock:
                    if (self._stop.is_set() or self._quiescing or len(self._pending)>=(5 if op=='quiesce' else 4)
                            or self._sequence>=2147483647): raise ValueError()
                    number = self._sequence+1
                    request = dict(profile='canvas-auth-control-v2',epoch=self._epoch,id=number,op=op,**fields)
                    _control_request(request,self._epoch)
                    if op == 'quiesce':
                        self._quiescing = True
                        for old_id,old in self._pending.items():
                            self._draining.add(old_id)
                            old['fault']='auth-control-quiesced';old['event'].set()
                    pending = dict(event=threading.Event(),op=op,result=None,fault=None)
                    if op in ('inbox-read-headers', WORKSPACE_THREAD_SAMPLE, WORKSPACE_INBOX_READ):
                        from .gmail_inbox import SENT_PREVIEW
                        pending['expected_profile'] = (SENT_PREVIEW if fields.get('thread_folder') == 'sent'
                                                       else 'gmail-inbox-header-preview-v1')
                    if op in INBOX_OPERATIONS and op != 'inbox-status':
                        pending['generation'] = fields['generation'] + (op in INBOX_CONNECTION_OPERATIONS)
                        if op == INBOX_THREAD_READ:
                            pending['message_id'] = fields['message_id']
                    if op == WORKSPACE_INBOX_READ or op in WORKSPACE_LABEL_OPERATIONS | WORKSPACE_THREAD_OPERATIONS:
                        pending['generation'] = fields['generation']
                        if op == WORKSPACE_THREAD_READ:
                            pending['message_id'] = fields['message_id']
                    if op in WORKSPACE_OPERATIONS and op != 'workspace-status':
                        pending['generation'] = fields['generation'] + 1
                    if op == 'calendar-cancel-sign-in':
                        pending['generation'] = fields['generation'] + 1
                    if op in ('calendar-read-primary', WORKSPACE_CALENDAR_READ):
                        pending.update({key: fields[key] for key in ('generation', 'start', 'end')})
                        pending['busy_only'] = fields.get('busy_only') is True
                    if op in _ALL_CALENDAR_CHANGES:
                        pending.update({key: fields[key] for key in ('generation','start','end') if key in fields})
                    if op == CALENDAR_DATE_EXCLUSION:
                        pending.update({key:fields[key] for key in ('generation','day','zone','calendar_window','work_exclusion')})
                    if op == 'gmail-cancel-sign-in':
                        pending['generation'] = fields['generation'] + 1
                    if op in GMAIL_PROTECTED_OPERATIONS:
                        pending['generation'] = fields['generation'] + (op == 'gmail-resume-sender')
                        pending['expected_email'] = fields.get('expected_email')
                    if op in CANVAS_PROTECTED_OPERATIONS:
                        pending.update(generation=fields['generation'] + (op == 'resume-refresh'),
                                       user_id=fields['user_id'], connection_id=fields.get('connection_id'))
                    if op in ('gmail-review', 'sms-review', GMAIL_FOLLOWUP_DRAFT_REVIEW):
                        pending['draft'] = dict(fields['draft'])
                    if op == GMAIL_FOLLOWUP_DRAFT_REVIEW:
                        pending['sender'] = dict(fields['sender'])
                    if op in _ASSIGNMENT_LOCAL_OPERATIONS:
                        expected = {key:fields[key] for key in ('generation','connection_id','user_id')}
                        if op == 'assignment-local-list':
                            expected['offset'] = fields['offset']
                            expected.update({key: fields[key] for key in ('course_id', 'assignment_id') if key in fields})
                        else:
                            expected.update({key:fields[key] for key in ('ticket','resource_sha256')})
                            expected['revision'] = fields['expected_revision'] + (op in ('assignment-local-plan','assignment-local-withdraw'))
                        if op == 'assignment-local-propose':
                            expected.update({key:fields[key] for key in ('start','end')})
                        if op == 'assignment-local-plan':
                            expected['planning_review_id'] = fields['planning_review_id']
                        pending['expected'] = expected
                        if op == 'assignment-local-day':
                            pending['work_exclusion'] = fields.get('work_exclusion')
                    if op in _ASSIGNMENT_RETENTION_OPERATIONS:
                        pending.update({key: fields[key] for key in
                                        ('generation','ticket','course_id','assignment_id','resource_sha256')})
                    if op == 'tutor':
                        pending.update({key: fields[key] for key in ('generation', 'course_id', 'assignment_id')})
                        pending['model'] = fields.get('confirm_local_model', False)
                        pending['question_number'] = fields.get('question_number')
                        pending['source_lines'] = fields.get('source_lines')
                        pending['expected_resource_sha256'] = fields.get('expected_resource_sha256')
                        pending['planning_preview'] = fields.get('confirm_planning_preview', False)
                    if op == 'read-syllabus-pdf':
                        pending.update({k:fields[k] for k in ('generation','course_id','file_id','metadata_sha256')})
                    if op == 'inspect-syllabus-file':
                        pending.update({key: fields[key] for key in ('generation', 'course_id', 'file_id')})
                    if op == 'discover-calendar':
                        pending.update({key: fields.get(key) for key in ('generation', 'course_id', 'day', 'course_time_zone', 'section_id')})
                    if op == 'discover-assignment-deadlines':
                        pending.update({key:fields[key] for key in ('generation','course_id','deadline_window')})
                    if op in ('discover-courses', 'discover-syllabus', 'discover-assignments'):
                        key = 'course_clue' if op == 'discover-courses' else 'course_id'
                        pending.update(generation=fields['generation'], teacher_records=fields.get('confirm_teacher_records', False),
                                       **{key: fields[key]})
                    self._pending[number]=pending;self._sequence=number
                _control_send(self._socket,self._stop,request)
            if not pending['event'].wait(timeout):
                self.close();raise ValueError()
        except Exception:
            failed=True
            if pending is not None: self.close()
        if pending is not None:
            with self._lock: self._pending.pop(number,None)
        if failed: raise CanvasControlFault('auth-control-unavailable')
        if pending['fault'] is not None: raise CanvasControlFault(pending['fault'])
        return pending['result']

    def close(self):
        self._stop.set()
        try: self._socket.shutdown(socket.SHUT_RDWR)
        except OSError: pass
        self._socket.close()
        with self._lock:
            for pending in self._pending.values():
                if not pending['event'].is_set():
                    pending['fault']='auth-control-unavailable';pending['event'].set()
        if self._reader is not threading.current_thread(): self._reader.join(.6)


if __name__ == '__main__':
    raise SystemExit(main())
