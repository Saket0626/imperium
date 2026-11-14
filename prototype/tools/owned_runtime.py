"""Operator-only lifecycle for one independently reviewed source release.

No CLI/default paths, login item, registration, browser connection, auto restart,
private account read or model start. A hash is an external review assertion, not
OS identity. This owns only its returned Popen handle, never a PID file/group.
Filesystem/Popen/kill/scheduling calls are not hard real time. No containment or
physical erasure; returned URLs are child reports, not health/account proof.
"""
import hashlib
import hmac
import errno
import json
import os
from pathlib import Path
import re
import select
import secrets
import socket
import stat
import subprocess
import threading
import time
from itertools import islice
from imperium.source_release import _read
from imperium.runtime import RuntimeFault


def _unique(pairs):
    result={}
    for key,value in pairs:
        if key in result:raise ValueError()
        result[key]=value
    return result


def _canonical_directory(path):
    if not path.is_absolute() or path.resolve(strict=True)!=path:raise ValueError()
    for directory in (path,*path.parents):
        info=directory.lstat()
        if (not stat.S_ISDIR(info.st_mode) or
                (stat.S_IMODE(info.st_mode)&0o022 and not info.st_mode&stat.S_ISVTX)):raise ValueError()


def _prove_ready(port,key,event,deadline):
    """Bounded point-in-time endpoint/launch correlation, never account health."""
    nonce=secrets.token_hex(32)
    request=('GET /_imperium/ready HTTP/1.1\r\nHost: 127.0.0.1:'+str(port)+
        '\r\nX-Imperium-Launch-Nonce: '+nonce+'\r\nConnection: close\r\n\r\n').encode('ascii')
    def wait(sock,writing=False):
        while not event.is_set() and time.monotonic()<deadline:
            readable,writable,_=select.select([] if writing else [sock],[sock] if writing else [],[],
                min(.025,max(0,deadline-time.monotonic())))
            if readable or writable:return
        raise ValueError()
    with socket.socket(socket.AF_INET,socket.SOCK_STREAM) as sock:
        sock.setblocking(False)
        code=sock.connect_ex(('127.0.0.1',port))
        if code not in (0,errno.EINPROGRESS,errno.EWOULDBLOCK,errno.EALREADY):raise ValueError()
        wait(sock,True)
        if sock.getsockopt(socket.SOL_SOCKET,socket.SO_ERROR):raise ValueError()
        while request:
            wait(sock,True)
            try:sent=sock.send(request)
            except BlockingIOError:continue
            if sent<=0:raise ValueError()
            request=request[sent:]
        raw=b''
        while True:
            wait(sock)
            try:chunk=sock.recv(4097-len(raw))
            except BlockingIOError:continue
            if not chunk:break
            raw+=chunk
            if len(raw)>4096:raise ValueError()
    header,body=raw.split(b'\r\n\r\n',1)
    if len(body)>512:raise ValueError()
    lines=header.decode('ascii').split('\r\n')
    if lines.pop(0)!='HTTP/1.1 200 OK':raise ValueError()
    fields={}
    for line in lines:
        name,value=line.split(':',1);name=name.lower()
        if re.fullmatch('[a-z0-9-]+',name) is None or name in fields:raise ValueError()
        fields[name]=value.strip()
    if ('transfer-encoding' in fields or fields.get('content-length')!=str(len(body))
            or fields.get('content-type')!='application/json; charset=utf-8'):raise ValueError()
    result=json.loads(body.decode('ascii'),object_pairs_hook=_unique)
    message=b'imperium-owned-ready-v1\0'+str(port).encode('ascii')+b'\0'+nonce.encode('ascii')
    expected=hmac.new(key,message,hashlib.sha256).hexdigest()
    if (type(result) is not dict or set(result)!={'profile','nonce','port','proof'}
            or result['profile']!='imperium-owned-ready-v1' or result['nonce']!=nonce
            or type(result['port']) is not int or result['port']!=port
            or type(result['proof']) is not str or not hmac.compare_digest(result['proof'],expected)):raise ValueError()


def _verified_launcher(root, record_sha, required_payload=None, *, optional_payload=None):
    """Full bounded regular-file set/bytes check before executing fixed wrapper."""
    root=Path(root)
    _canonical_directory(root)
    if type(record_sha) is not str or re.fullmatch('[0-9a-f]{64}',record_sha) is None:raise ValueError()
    # Structure BEFORE hashing: no FIFO/device/symlink reads.
    entries=list(islice(root.rglob('*'),513))
    if len(entries)>512:raise ValueError()
    total=0
    for p in [root]+entries:
        info=p.lstat()
        if info.st_uid!=os.getuid() or stat.S_IMODE(info.st_mode)&0o077:raise ValueError()
        if stat.S_ISDIR(info.st_mode):continue
        if not stat.S_ISREG(info.st_mode) or info.st_nlink!=1:raise ValueError()
        total+=info.st_size
    if total>16*1024*1024:raise ValueError()
    raw=_read(root/'release.json')
    if len(raw)>262144 or hashlib.sha256(raw).hexdigest()!=record_sha:raise ValueError()
    record=json.loads(raw.decode('utf-8'),object_pairs_hook=_unique)
    if (type(record) is not dict or set(record)!={'status','extension_id','source_origin','payload_sha256','files_sha256','bundle_checksums_sha256','installation_performed','permission_issued','effects'}
            or record['status']!='UNINSTALLED independent selected-text release' or record['installation_performed'] is not False
            or record['permission_issued'] is not False or type(record['effects']) is not list or record['effects']):raise ValueError()
    files=record['files_sha256'];payload=record['payload_sha256']
    if type(files) is not dict or not 1<=len(files)<=256 or type(payload) is not dict or not payload:raise ValueError()
    for name,digest in files.items():
        p=Path(name)
        if (type(name) is not str or p.is_absolute() or str(p)!=name or '..' in p.parts or name=='release.json'
                or type(digest) is not str or re.fullmatch('[0-9a-f]{64}',digest) is None):raise ValueError()
    expected=set(files)|{'release.json'}
    if {str(p.relative_to(root)) for p in entries if p.is_file()}!=expected:raise ValueError()
    directories={str(parent) for n in expected for parent in Path(n).parents if str(parent)!='.'}
    if {str(p.relative_to(root)) for p in entries if p.is_dir()}!=directories:raise ValueError()
    for name,digest in files.items():
        if hashlib.sha256(_read(root/name)).hexdigest()!=digest:raise ValueError()
    if ({n[8:]:v for n,v in files.items() if n.startswith('payload/')}!=payload
            or files.get('bundle/CHECKSUMS.json')!=record['bundle_checksums_sha256']):raise ValueError()
    if required_payload is not None:
        optional = optional_payload or {}
        extra = set(payload) - set(required_payload)
        if not extra <= optional.keys() or payload != dict(required_payload, **{key: optional[key] for key in extra}):
            raise ValueError()
    launcher=root/'bundle/start-imperium'
    if 'bundle/start-imperium' not in files or not launcher.stat().st_mode&stat.S_IXUSR:raise ValueError()
    return launcher


def verified_launcher(root, record_sha):
    """Ordinary independently reviewed release; no current-payload requirement."""
    return _verified_launcher(root,record_sha)


def verified_retained_launcher(root, record_sha):
    """Future retained launch prerequisite; no state access, spawn or authority.

    Fixed independently reviewed full payload bytes, not capability strings or
    expected hashes learned from the candidate release. Not wired to adoption.
    Full release/wrapper verification still applies. Same-user check/use races,
    semantic row policy, current consent and actual child ownership remain duties.
    """
    from .state_preflight import PAYLOAD_POLICY_FILE, PAYLOAD_POLICY_SHA
    raw=_read(Path(__file__).resolve().parents[1]/PAYLOAD_POLICY_FILE)
    if len(raw)>32768 or hashlib.sha256(raw).hexdigest()!=PAYLOAD_POLICY_SHA:raise ValueError()
    policy=json.loads(raw.decode('utf-8'),object_pairs_hook=_unique)
    if (type(policy) is not dict or set(policy)!={'profile','payload_sha256'}
            or policy['profile']!='imperium-retained-payload-policy-v1'):raise ValueError()
    pins=policy['payload_sha256']
    if type(pins) is not dict or not 1<=len(pins)<=256:raise ValueError()
    for name,digest in pins.items():
        path=Path(name)
        if (type(name) is not str or path.is_absolute() or str(path)!=name or '..' in path.parts
                or len(path.parts)!=2 or path.parts[0] not in ('imperium','ui','fixtures','chrome_extension')
                or type(digest) is not str or re.fullmatch('[0-9a-f]{64}',digest) is None):raise ValueError()
    return _verified_launcher(root,record_sha,pins)


def verified_canvas_retention_launcher(root, record_sha):
    """Verify the exact local Canvas retention payload independently of saved state."""
    policy_file = 'evidence/canvas-assignment-native-retention-payload-policy.json'
    policy_sha = '694919c49f09ff976011b42d2ae79e999a7e75f51ca0f4510033e812c303f89b'
    raw = _read(Path(__file__).resolve().parents[1] / policy_file)
    if len(raw) > 32768 or hashlib.sha256(raw).hexdigest() != policy_sha:
        raise ValueError()
    policy = json.loads(raw.decode('utf-8'), object_pairs_hook=_unique)
    if (set(policy) != {'profile', 'payload_sha256', 'optional_payload_sha256'}
            or policy['profile'] != 'imperium-native-canvas-retention-payload-v1'):
        raise ValueError()
    return _verified_launcher(root, record_sha, policy['payload_sha256'],
                              optional_payload=policy['optional_payload_sha256'])


def _release_pdf_channel(root, record_sha):
    raw=_read(root/'release.json')
    if hashlib.sha256(raw).hexdigest()!=record_sha:raise ValueError()
    record=json.loads(raw,object_pairs_hook=_unique);name='bundle/pdf-channel.json';path=root/name
    if name not in record['files_sha256']:
        if path.exists() or path.is_symlink():raise ValueError()
        return False
    data=_read(path)
    if len(data)>1024 or hashlib.sha256(data).hexdigest()!=record['files_sha256'][name]:raise ValueError()
    value=json.loads(data,object_pairs_hook=_unique)
    if type(value) is not dict or set(value)!={'profile','enabled'} or value['profile']!='canvas-native-pdf-channel-v1' or value['enabled'] is not True:raise ValueError()
    return True


def _release_canvas_client(root, record_sha):
    """Fixed public publisher metadata, re-bound to the reviewed release record."""
    from imperium.canvas_connection_setup import CanvasPublicClient
    raw = _read(root/'release.json')
    if hashlib.sha256(raw).hexdigest() != record_sha: raise ValueError()
    record = json.loads(raw.decode('utf-8'),object_pairs_hook=_unique)
    name = 'bundle/canvas-public-client.json'
    path = root/name
    if name not in record['files_sha256']:
        if path.exists() or path.is_symlink(): raise ValueError()
        return None
    value = _read(path)
    if len(value)>8192 or hashlib.sha256(value).hexdigest()!=record['files_sha256'][name]: raise ValueError()
    cfg = json.loads(value.decode('utf-8'),object_pairs_hook=_unique)
    if (type(cfg) is not dict or set(cfg)!={'profile','origin','client_id','callback','scopes'}
            or cfg['profile']!='canvas-public-client-release-v1' or type(cfg['scopes']) is not list): raise ValueError()
    return CanvasPublicClient(cfg['origin'],cfg['client_id'],cfg['callback'],tuple(cfg['scopes']))


def _release_reviewed_planning_catalog(root, record_sha):
    from imperium.source_release import REVIEWED_PLANNING_CATALOG, reviewed_planning_inputs
    from .state_compatibility import MAX_CATALOG_BYTES

    record_bytes = _read(root / 'release.json')
    if hashlib.sha256(record_bytes).hexdigest() != record_sha:
        raise ValueError()
    record = json.loads(record_bytes.decode('utf-8'), object_pairs_hook=_unique)
    expected = record['files_sha256'][REVIEWED_PLANNING_CATALOG]
    catalog = _read(root / REVIEWED_PLANNING_CATALOG)
    if not 1 <= len(catalog) <= MAX_CATALOG_BYTES or hashlib.sha256(catalog).hexdigest() != expected:
        raise ValueError()
    return catalog, expected, reviewed_planning_inputs(record['payload_sha256'])


def _release_canvas_catalog(root, record_sha):
    """Read only the optional catalog bound to the approved release marker."""
    raw = _read(root/'release.json')
    if hashlib.sha256(raw).hexdigest() != record_sha:
        raise ValueError()
    record = json.loads(raw.decode('utf-8'), object_pairs_hook=_unique)
    name = 'bundle/canvas-institution-catalog.json'
    path = root/name
    files = record['files_sha256']
    if name not in files:
        if path.exists() or path.is_symlink():
            raise ValueError()
        return None
    legacy = root/'bundle/canvas-public-client.json'
    if 'bundle/canvas-public-client.json' in files or legacy.exists() or legacy.is_symlink():
        raise ValueError()
    _canonical_directory(path.parent)
    from imperium.canvas_institution_catalog import InstitutionCatalog
    return InstitutionCatalog.from_pinned_bytes(_read(path), files[name])


def _release_bundle_metadata(root, record_sha):
    raw = _read(root/'release.json')
    if hashlib.sha256(raw).hexdigest() != record_sha:
        raise ValueError()
    record = json.loads(raw.decode('utf-8'), object_pairs_hook=_unique)
    name = 'bundle/bundle.json'
    path = root/name
    expected = record['files_sha256'].get(name)
    if expected is None:
        if path.exists() or path.is_symlink():
            raise ValueError()
        return None
    bundle = _read(path)
    if len(bundle) > 32768 or hashlib.sha256(bundle).hexdigest() != expected:
        raise ValueError()
    return json.loads(bundle.decode('utf-8'), object_pairs_hook=_unique)


def _release_discord_install_url(root, record_sha):
    metadata = _release_bundle_metadata(root, record_sha) or {}
    application_id = _discord_application_id(metadata)
    if application_id is None:
        return None
    from imperium.discord_install import user_install_url

    return user_install_url(application_id)


def _discord_application_id(metadata):
    if 'discord_publisher' not in metadata:
        return None

    publisher = metadata['discord_publisher']
    if (type(publisher) is not dict or set(publisher) != {'profile', 'application_id'}
            or publisher['profile'] != 'discord-user-install-v1'):
        raise ValueError('Discord publisher configuration')
    return publisher['application_id']


def _release_discord_oauth_publisher(root, record_sha):
    metadata = _release_bundle_metadata(root, record_sha) or {}
    if 'discord_oauth_publisher' not in metadata:
        return None
    from imperium.discord_install import review_discord_publisher

    application_id = _discord_application_id(metadata)
    return dict(application_id=application_id, **review_discord_publisher(
        metadata['discord_oauth_publisher'], application_id))


def _release_google_client(root, record_sha, purpose):
    from imperium.gmail_authorization import _CLIENT_ID

    metadata = _release_bundle_metadata(root, record_sha) or {}
    key = purpose + '_publisher'
    if key not in metadata:
        return None
    publisher = metadata[key]
    if purpose == 'workspace':
        from imperium.source_setup import review_workspace_publisher
        return review_workspace_publisher(publisher)
    if (type(publisher) is not dict or set(publisher) != {'profile', 'client_id'}
            or publisher['profile'] != purpose + '-desktop-publisher-v1'
            or type(publisher['client_id']) is not str or not _CLIENT_ID.fullmatch(publisher['client_id'])):
        raise ValueError()
    return publisher['client_id']


def _release_sms_pilot(root, record_sha):
    raw = _read(root/'release.json')
    if hashlib.sha256(raw).hexdigest() != record_sha:
        raise ValueError()
    files = json.loads(raw.decode('utf-8'), object_pairs_hook=_unique)['files_sha256']
    name = 'bundle/sms-pilot.json'
    path = root/name
    if name not in files:
        if path.exists() or path.is_symlink():
            raise ValueError()
        return None
    raw = _read(path)
    if len(raw) > 512 or hashlib.sha256(raw).hexdigest() != files[name]:
        raise ValueError()
    descriptor = json.loads(raw.decode('utf-8'), object_pairs_hook=_unique)
    if (type(descriptor) is not dict or set(descriptor) != {'profile', 'binding_sha256'}
            or descriptor['profile'] != 'imperium-sms-pilot-release-v1'
            or type(descriptor['binding_sha256']) is not str
            or not re.fullmatch('[a-f0-9]{64}', descriptor['binding_sha256'])):
        raise ValueError()
    return descriptor['binding_sha256']


def _release_gmail_client(root, record_sha):
    return _release_google_client(root, record_sha, 'gmail')


class OwnedRuntime:
    def __init__(self, release, record_sha, state, *, storage_socket=None, pdf_socket=None, sms_enabled=False, sms_pilot_sha256=None, sms_socket_factory=None):
        if (type(sms_enabled) is not bool or (sms_pilot_sha256 is not None and (
                not sms_enabled or type(sms_pilot_sha256) is not str or not re.fullmatch('[a-f0-9]{64}', sms_pilot_sha256)))):
            raise ValueError('SMS launch configuration')
        if sms_socket_factory is not None and (not callable(sms_socket_factory) or sms_pilot_sha256 is None):
            raise ValueError('SMS relay configuration')
        self._sms_enabled = sms_enabled
        self._sms_pilot_sha256 = sms_pilot_sha256
        self._sms_socket_factory = sms_socket_factory
        self.release,self.record_sha,self.state=Path(release),record_sha,Path(state)
        self._op=threading.Lock();self._lock=threading.RLock()
        self._child=None;self._cancel=None;self._generation=0;self._url=None
        self._phase='stopped';self._closed=False;self._poisoned=False;self._state_identity=None
        self._local_planning_only=False
        self._lease=None;self._journal_active=False
        self._canvas_channel=None;self._auth_cleanup=None
        self._discord_lock = threading.Lock()
        self._discord_attempt = None
        self._institution_key = None
        self._institution_reviewed = False
        self._pdf_socket = pdf_socket
        self._storage_socket = storage_socket  # Borrowed for the lifetime of the native owner.

    def status(self):
        with self._lock:
            code=self._child.poll() if self._child is not None else None
            if code is not None and not self._poisoned:self._phase='exited';self._url=None
            return dict(profile='owned-reviewed-runtime-v1',phase=self._phase,url=self._url,
                owned_handle=self._child is not None,child_alive=self._child is not None and code is None,
                exit_code=code,closed=self._closed,automatic_restart=False,
                browser_connection='not-observed',read_permission='not-observed')

    def _cleanup(self):
        with self._lock:child=self._child
        if child is None:return
        auth_ok=True
        with self._lock:channel=self._canvas_channel;ack=self._auth_cleanup
        if channel is not None:
            try:
                if ack is None:ack=channel.request('quiesce',timeout=2)
                auth_ok=ack['auth_closed'] and ack['operation_finished'] and ack['owned_child_cleanup_confirmed']
            except Exception:auth_ok=False
            finally:
                channel.close()
                with self._lock:self._canvas_channel=None;self._auth_cleanup=ack
        try:
            if child.poll() is None:
                try:child.terminate()
                except ProcessLookupError:pass
                try:child.wait(timeout=.75)
                except subprocess.TimeoutExpired:child.kill();child.wait(timeout=.5)
            else:child.wait(timeout=0)
            if child.stdout is not None:child.stdout.close()
            if child.stdin is not None:child.stdin.close()
            # Only this returned handle's completed wait permits a clean journal.
            with self._lock:self._child=None;self._url=None
            if not auth_ok:raise RuntimeFault('owned-runtime-auth-cleanup-uncertain')
            if self._journal_active:
                self._lease.mark_clean(owned_child_reaped=True)
                self._journal_active=False
        except BaseException:
            with self._lock:self._poisoned=True;self._phase='cleanup-uncertain';self._url=None
            raise
        with self._lock:self._child=None;self._url=None;self._phase='stopped'

    def start(self, cancel_event=None):
        with self._lock:generation=self._generation
        if not self._op.acquire(blocking=False):raise RuntimeFault('owned-runtime-busy')
        cleanup_on_error=False
        failure='owned-runtime-start-unavailable'
        try:
            with self._lock:
                if (self._closed or self._poisoned or generation!=self._generation
                        or cancel_event is not None and (type(cancel_event) is not threading.Event or cancel_event.is_set())):raise ValueError()
                if self._child is not None and self._child.poll() is None:return self.status()
            self._cleanup()
            cleanup_on_error=True
            event=cancel_event if cancel_event is not None else threading.Event();deadline=time.monotonic()+5
            with self._lock:
                if generation!=self._generation:raise ValueError()
                self._cancel=event;self._phase='starting'
            launcher=verified_launcher(self.release,self.record_sha)
            if self._sms_enabled and not self._local_planning_only:
                if _release_sms_pilot(self.release, self.record_sha) != self._sms_pilot_sha256:
                    failure = 'owned-sms-pilot-release-pin'
                    raise ValueError()
                if self._sms_pilot_sha256 is not None and self._sms_socket_factory is None:
                    failure = 'owned-sms-pilot-relay-missing'
                    raise ValueError()
            if (not self.state.is_absolute() or self.state==self.release or self.release in self.state.parents
                    or self.state.parent.resolve(strict=True)!=self.state.parent):raise ValueError()
            _canonical_directory(self.state.parent)
            if self._state_identity is None:
                # Lazy import avoids the shared directory-check helper's cycle.
                from .owned_state import StateLease
                self._lease=StateLease(self.state,self.record_sha)
                try:self._lease.create()
                except BaseException:
                    with self._lock:self._poisoned=True;self._phase='cleanup-uncertain';self._url=None
                    raise
                info=self.state.stat();self._state_identity=(info.st_dev,info.st_ino)
            info=self.state.lstat()
            if (not stat.S_ISDIR(info.st_mode) or info.st_uid!=os.getuid() or stat.S_IMODE(info.st_mode)!=0o700
                    or (info.st_dev,info.st_ino)!=self._state_identity):raise ValueError()
            if event.is_set() or time.monotonic()>=deadline:raise ValueError()
            # Set before the transition: even a post-write interrupt is uncertain.
            self._journal_active=True
            self._lease.mark_active()
            with self._lock:
                if event.is_set() or generation!=self._generation or time.monotonic()>=deadline:raise ValueError()
            child,proof_key=(self._spawn(launcher, local_planning_only=True) if self._local_planning_only
                             else self._spawn(launcher))
            return self._finish_start(child,proof_key,event,generation,deadline)
        except BaseException as error:
            if cleanup_on_error:
                try:self._cleanup()
                except BaseException:pass
            with self._lock:
                if self._journal_active and self._child is None:
                    self._poisoned=True;self._phase='cleanup-uncertain';self._url=None
                if not self._poisoned and self._child is None:self._phase='stopped'
            if not isinstance(error,Exception):raise
        finally:self._op.release()
        raise RuntimeFault(failure) from None

    def _spawn(self, launcher, *, local_planning_only=False):
        if local_planning_only:
            proof_key = secrets.token_bytes(32)
            child = subprocess.Popen([str(launcher), str(self.state), '--owned-readiness'],
                                     cwd='/', env={}, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     stderr=subprocess.DEVNULL, close_fds=True)
            with self._lock:
                self._child = child
            return child, proof_key
        from imperium.native_web import CanvasAuthControlClient,_control_send,_control_socket
        from imperium.canvas_connection_setup import CanvasPublicClient
        client = _release_canvas_client(self.release,self.record_sha)
        catalog = _release_canvas_catalog(self.release, self.record_sha)
        key = self._institution_key
        if catalog is not None and key is not None:
            client = catalog.select(key, confirmed=True).client
        workspace_publisher = _release_google_client(self.release, self.record_sha, 'workspace')
        inbox_id = _release_google_client(self.release, self.record_sha, 'inbox')
        google_init = client is None or inbox_id is not None or catalog is not None or workspace_publisher is not None
        gmail_id = _release_gmail_client(self.release,self.record_sha) if google_init else None
        calendar_id = _release_google_client(self.release, self.record_sha, 'calendar') if google_init else None
        if workspace_publisher is not None and (self._sms_enabled or any(
                value is not None for value in (gmail_id, calendar_id, inbox_id))):
            raise RuntimeFault('workspace-publisher-conflicting-account-channel')
        google_only = client is None and any(
            value is not None for value in (gmail_id, calendar_id, inbox_id, workspace_publisher))
        if self._sms_enabled and _release_sms_pilot(self.release, self.record_sha) != self._sms_pilot_sha256:
            raise RuntimeFault('owned-sms-pilot-release-pin')
        proof_key=secrets.token_bytes(32)
        left=right=relay_socket=None
        try:
            command=[str(launcher),str(self.state),'--owned-readiness']
            options=dict(cwd='/',env={},stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,close_fds=True)
            if client is not None or google_only or self._sms_enabled:
                left,right=socket.socketpair()
                epoch=secrets.token_hex(16)
                _control_socket(left,epoch,client,gmail_only=google_only or self._sms_enabled)
                command+=['--owned-auth-fd',str(right.fileno())]
                options['pass_fds']=(right.fileno(),)
            if self._storage_socket is not None and (catalog is None or client is not None or gmail_id is not None):
                storage = self._storage_socket
                if ((client is None and gmail_id is None) or type(storage) is not socket.socket or storage.family != socket.AF_UNIX
                        or storage.getsockopt(socket.SOL_SOCKET, socket.SO_TYPE) != socket.SOCK_DGRAM
                        or storage.fileno() < 3 or storage.get_inheritable()):
                    raise RuntimeFault('owned-storage-configuration')
                storage.getpeername()
                command.extend(('--owned-storage-fd', str(storage.fileno())))
                options['pass_fds'] += (storage.fileno(),)
            if self._pdf_socket is not None:
                pdf=self._pdf_socket
                if (not _release_pdf_channel(self.release,self.record_sha) or type(client) is not CanvasPublicClient or
                        type(pdf) is not socket.socket or pdf.family!=socket.AF_UNIX or
                        pdf.getsockopt(socket.SOL_SOCKET,socket.SO_TYPE)!=socket.SOCK_DGRAM or pdf.fileno()<3 or pdf.get_inheritable() or
                        pdf.fileno() in options.get('pass_fds',())):raise RuntimeFault('owned-pdf-configuration')
                pdf.getpeername();command.extend(('--owned-pdf-fd',str(pdf.fileno())))
                options['pass_fds']=options.get('pass_fds',())+(pdf.fileno(),)
            if self._sms_socket_factory is not None:
                relay_socket = self._sms_socket_factory(self.state)
                _control_socket(relay_socket, "0" * 32, None, gmail_only=True)
                if relay_socket.fileno() < 3 or relay_socket.fileno() in options.get('pass_fds', ()):
                    raise ValueError('SMS relay descriptor')
                command.extend(('--owned-sms-fd', str(relay_socket.fileno())))
                options['pass_fds'] = options.get('pass_fds', ()) + (relay_socket.fileno(),)
            child=subprocess.Popen(command,**options)
            with self._lock:self._child=child
            if right is not None:right.close();right=None
            if relay_socket is not None:relay_socket.close();relay_socket=None
            if left is not None:
                event=self._cancel if self._cancel is not None else threading.Event()
                if catalog is not None:
                    initial = dict(profile='canvas-catalog-channel-init-v1', epoch=epoch, institution_key=key,
                                   gmail_client_id=gmail_id, calendar_client_id=calendar_id, inbox_client_id=inbox_id)
                elif inbox_id is not None:
                    canvas = None if client is None else dict(origin=client.origin, client_id=client.client_id,
                                                              callback=client.callback, scopes=list(client.scopes))
                    initial = dict(profile='inbox-desktop-channel-init-v1', epoch=epoch, client=canvas,
                                   gmail_client_id=gmail_id, calendar_client_id=calendar_id, inbox_client_id=inbox_id)
                elif client is None and calendar_id is not None:
                    initial = dict(profile='google-desktop-channel-init-v1', epoch=epoch,
                                   gmail_client_id=gmail_id, calendar_client_id=calendar_id)
                elif client is None:
                    initial = (dict(profile='gmail-auth-channel-init-v1', epoch=epoch, gmail_client_id=gmail_id)
                               if gmail_id is not None else None)
                else:
                    initial = dict(profile='canvas-auth-channel-init-v1', epoch=epoch,
                        client=dict(origin=client.origin, client_id=client.client_id,
                                    callback=client.callback, scopes=list(client.scopes)))
                if workspace_publisher is not None:
                    if initial is None:
                        initial = dict(profile='workspace-owned-channel-init-v1', epoch=epoch,
                                       publisher=workspace_publisher)
                    else:
                        initial = dict(profile='workspace-canvas-owned-channel-init-v1', epoch=epoch,
                                       publisher=workspace_publisher, provider_init=initial)
                if self._sms_enabled:
                    initial = dict(profile='sms-owned-channel-init-v1', epoch=epoch, provider_init=initial)
                    if self._sms_pilot_sha256 is not None:
                        initial['sms_pilot_sha256'] = self._sms_pilot_sha256
                _control_send(left, event, initial)
                channel=CanvasAuthControlClient(left,epoch,client,gmail_only=google_only or self._sms_enabled,inbox_client_id=inbox_id)
                with self._lock:self._canvas_channel=channel;self._auth_cleanup=None
                left=None
            return child,proof_key
        finally:
            if right is not None:right.close()
            if left is not None:left.close()
            if type(relay_socket) is socket.socket:relay_socket.close()

    def canvas_institutions(self):
        with self._lock:
            generation = self._generation
            if self._closed or self._poisoned or self._phase not in ('stopped', 'running-reported'):
                raise ValueError()
        catalog = _release_canvas_catalog(self.release, self.record_sha)
        choices = [] if catalog is None else catalog.choices()
        with self._lock:
            if generation != self._generation or self._closed or self._poisoned:
                raise ValueError()
        return dict(profile='owned-canvas-institutions-v1', owner_generation=generation, institutions=choices)

    def choose_canvas_institution(self, key, *, owner_generation):
        if not self._op.acquire(blocking=False):
            raise ValueError()
        try:
            catalog = _release_canvas_catalog(self.release, self.record_sha)
            if catalog is None:
                raise ValueError()
            if key is not None:
                catalog.select(key, confirmed=True)
            with self._lock:
                if (self._phase != 'stopped' or self._child is not None or self._closed or self._poisoned
                        or type(owner_generation) is not int or owner_generation != self._generation):
                    raise ValueError()
                self._institution_key = key
                self._institution_reviewed = True
            return dict(profile='owned-canvas-institution-choice-v1', institution_key=key)
        finally:
            self._op.release()

    def discord_setup_request(self, operation):
        """Keep the publisher receipt inside the trusted desktop controller."""
        with self._discord_lock:
            with self._lock:
                generation = self._generation
                self._require_discord_owner(generation)
            publisher = _release_discord_oauth_publisher(self.release, self.record_sha)
            if publisher is None:
                raise ValueError('Discord publisher is unconfigured')
            from imperium.discord_install import begin_publisher_setup, cancel_publisher_setup, retrieve_setup_receipt

            if operation in ('discord-cancel', 'discord-begin'):
                with self._lock:
                    self._require_discord_owner(generation)
                    attempt, self._discord_attempt = self._discord_attempt, None
                if attempt is not None and attempt[0] == generation and time.monotonic() < attempt[1]:
                    try:
                        self._cancel_discord_attempt(publisher['origin'], attempt)
                    except ValueError:
                        pass  # Local cancellation remains effective if the publisher is unavailable.
                if operation == 'discord-cancel':
                    with self._lock:
                        self._require_discord_owner(generation)
                    return {'phase': 'canceled'}
            origin, app = publisher['origin'], publisher['application_id']
            if operation == 'discord-begin':
                with self._lock:
                    self._require_discord_owner(generation)
                started = begin_publisher_setup(origin, app, callback_path=publisher['callback_path'])
                try:
                    with self._lock:
                        self._require_discord_owner(generation)
                        self._discord_attempt = (generation, time.monotonic() + 300, started['receipt'])
                except ValueError:
                    try:
                        cancel_publisher_setup(origin, started['receipt'])
                    except ValueError:
                        pass  # The publisher expires an unreachable attempt.
                    raise
                return {'phase': 'awaiting-consent', 'authorization_url': started['authorization_url']}
            if operation in ('discord-install-begin', 'discord-install-check'):
                if publisher.get('signed_installation') is not True:
                    raise ValueError('Discord installation verification is unconfigured')
                return self._discord_install_request(operation, generation, origin, app)
            if operation != 'discord-check':
                raise ValueError('Discord setup operation')
            attempt = self._discord_attempt
            if attempt is None or attempt[0] != generation or len(attempt) != 3:
                return {'phase': 'disconnected'}
            if time.monotonic() >= attempt[1]:
                self._discord_attempt = None
                return {'phase': 'expired'}
            try:
                evidence = retrieve_setup_receipt(origin, app, attempt[2])
            except ValueError:
                with self._lock:
                    self._require_discord_owner(generation)
                    if time.monotonic() >= attempt[1]:
                        self._discord_attempt = None
                        return {'phase': 'expired'}
                    return {'phase': 'check-unavailable'}
            with self._lock:
                self._require_discord_owner(generation)
                if time.monotonic() >= attempt[1]:
                    self._discord_attempt = None
                    return {'phase': 'expired'}
                if evidence is None:
                    return {'phase': 'awaiting-consent'}
                self._discord_attempt = None
                if evidence in ({'phase': 'declined'}, {'phase': 'failed'}, {'phase': 'receipt-unavailable'}):
                    return evidence
                return {'phase': 'authorized', 'user_id': evidence['user_id']}

    @staticmethod
    def _cancel_discord_attempt(origin, attempt):
        from imperium.discord_install import cancel_installation_challenge, cancel_publisher_setup

        cancel = cancel_installation_challenge if len(attempt) == 4 else cancel_publisher_setup
        cancel(origin, attempt[2])

    def _discord_install_request(self, operation, generation, origin, application):
        from imperium.discord_install import begin_installation_challenge, retrieve_installation_receipt

        begin = operation == 'discord-install-begin'
        with self._lock:
            self._require_discord_owner(generation)
            attempt = self._discord_attempt
            if attempt is None or attempt[0] != generation:
                return {'phase': 'disconnected'}
            if time.monotonic() >= attempt[1]:
                self._discord_attempt = None
                return {'phase': 'expired'}
            if begin and len(attempt) == 4:
                return {'phase': 'awaiting-installation'}
            if not begin and len(attempt) != 4:
                return {'phase': 'awaiting-consent'}
        try:
            result = (begin_installation_challenge(origin, application, attempt[2]) if begin else
                      retrieve_installation_receipt(origin, application, attempt[3], attempt[2]))
        except ValueError:
            with self._lock:
                self._require_discord_owner(generation)
                if time.monotonic() >= attempt[1]:
                    self._discord_attempt = None
                    return {'phase': 'expired'}
            return {'phase': 'check-unavailable'}
        if begin and result and 'receipt' in result:
            issued = (generation, attempt[1], result['receipt'], result['user_id'])
            try:
                with self._lock:
                    self._require_discord_owner(generation)
                    if time.monotonic() < attempt[1]:
                        self._discord_attempt = issued
                        return {'phase': 'awaiting-installation', 'setup_code': result['setup_code']}
                    self._discord_attempt = None
            finally:
                if self._discord_attempt is not issued:
                    try:
                        self._cancel_discord_attempt(origin, issued)
                    except ValueError:
                        pass
            return {'phase': 'expired'}
        with self._lock:
            self._require_discord_owner(generation)
            if time.monotonic() >= attempt[1]:
                self._discord_attempt = None
                return {'phase': 'expired'}
            if result is None or result == {'phase': 'pending'}:
                return {'phase': 'awaiting-consent' if begin else 'awaiting-installation'}
            if result in ({'phase': 'receipt-unavailable'}, {'phase': 'declined'}, {'phase': 'failed'}):
                self._discord_attempt = None
                return result
            self._discord_attempt = None
            return {'phase': 'installation-verified'}

    def _require_discord_owner(self, generation):
        if (generation != self._generation or self._closed or self._poisoned
                or self._phase != 'running-reported' or self._child is None or self._child.poll() is not None):
            raise ValueError('Discord setup owner is unavailable')

    def canvas_auth_context(self):
        """Public publisher metadata for this live owned child, never a grant."""
        try:
            with self._lock:
                channel=self._canvas_channel
                if (channel is None or self._closed or self._poisoned or self._phase!='running-reported'
                        or self._child is None or self._child.poll() is not None):raise ValueError()
                client=channel._client
                if client is None:
                    return dict(profile='owned-gmail-auth-context-v1', owner_generation=self._generation)
                result=dict(profile='owned-canvas-auth-context-v1',owner_generation=self._generation,
                    publisher=dict(origin=client.origin,client_id=client.client_id,
                        callback=client.callback,scopes=list(client.scopes)))
                if self._pdf_socket is not None:
                    result['pdf_epoch']=channel._epoch  # Inherited native control pipe only.
                return result
        except Exception:pass
        raise RuntimeFault('owned-runtime-auth-unavailable') from None

    def canvas_retention_available(self, owner_generation):
        """Offer retention only for the current owner and a restartable payload."""
        try:
            with self._lock:
                if (type(owner_generation) is not int or owner_generation != self._generation
                        or self._closed or self._poisoned or self._phase != 'running-reported'
                        or self._child is None or self._child.poll() is not None):
                    return False
                child = self._child
            verified_canvas_retention_launcher(self.release, self.record_sha)
            with self._lock:
                return (owner_generation == self._generation and child is self._child
                        and not self._closed and not self._poisoned and child.poll() is None)
        except Exception:
            return False

    def canvas_auth_request(self, op, *, timeout=35, owner_generation=None, **fields):
        """Private controller operation; no renderer/config/token API."""
        failed,result=False,None
        try:
            with self._lock:
                channel=self._canvas_channel;generation=self._generation
                if (owner_generation is not None and (type(owner_generation) is not int or owner_generation!=generation)
                        or channel is None or self._closed or self._poisoned or self._phase!='running-reported'
                        or self._child is None or self._child.poll() is not None):raise ValueError()
            if op in ('assignment-retention-confirm', 'assignment-local-plan') and not self.canvas_retention_available(generation):
                raise ValueError()
            result=channel.request(op,timeout=timeout,**fields)
            with self._lock:
                if (generation!=self._generation or channel is not self._canvas_channel
                        or self._closed or self._poisoned or self._phase!='running-reported'):raise ValueError()
                if op=='quiesce':self._auth_cleanup=dict(result)
        except Exception:failed=True
        if failed:raise RuntimeFault('owned-runtime-auth-unavailable')
        return result

    def _finish_start(self, child, proof_key, event, generation, deadline):
        if os.write(child.stdin.fileno(),proof_key)!=32:raise ValueError()
        child.stdin.close()
        os.set_blocking(child.stdout.fileno(),False);data=b''
        while not event.is_set() and time.monotonic()<deadline:
            if child.poll() is not None:raise ValueError()
            if not select.select([child.stdout],[],[],min(.025,max(0,deadline-time.monotonic())))[0]:continue
            chunk=os.read(child.stdout.fileno(),257-len(data))
            if not chunk:raise ValueError()
            data+=chunk
            if len(data)>256:raise ValueError()
            if b'\n' in data:
                match=re.fullmatch(rb'http://127\.0\.0\.1:([0-9]{1,5})/\n',data)
                if not match or not 1<=int(match[1])<=65535 or str(int(match[1])).encode()!=match[1]:raise ValueError()
                child.stdout.close()
                _prove_ready(int(match[1]),proof_key,event,deadline)
                with self._lock:
                    if event.is_set() or generation!=self._generation or time.monotonic()>=deadline or child.poll() is not None:raise ValueError()
                    self._url=data[:-1].decode('ascii');self._phase='running-reported'
                    return self.status()
        raise ValueError()

    def adopt_empty(self, acknowledgement, cancel_event=None):
        """Existing empty-only reopen. Populated rows always refuse."""
        return self._adopt_retained(acknowledgement,cancel_event,memory_only=False)

    def adopt_memory(self, acknowledgement, cancel_event=None):
        """Backend-only note/window reopen; no transport or visible UI route.

        Stored notes/windows remain caller statements requiring explicit current
        selection. Every other non-meta row and recovery-required state refuses.
        """
        return self._adopt_retained(acknowledgement,cancel_event,memory_only=True)

    def adopt_canvas_retention(self, acknowledgement, cancel_event=None):
        """Restart one reviewed retention store while leaving account access closed."""
        return self._adopt_retained(acknowledgement, cancel_event, memory_only=False, canvas_retention=True)

    def adopt_reviewed_planning(self, acknowledgement, cancel_event=None):
        """Reopen reviewed planning without attaching provider channels."""
        return self._adopt_retained(acknowledgement, cancel_event, memory_only=False, reviewed_planning=True)

    def _adopt_retained(self, acknowledgement, cancel_event, *, memory_only, canvas_retention=False,
                        reviewed_planning=False):
        with self._lock:generation=self._generation
        if not self._op.acquire(blocking=False):raise RuntimeFault('owned-runtime-busy')
        temporary=None;cleanup_on_error=False
        try:
            event=cancel_event if cancel_event is not None else threading.Event()
            with self._lock:
                if (self._closed or self._poisoned or self._child is not None or self._lease is not None
                        or self._state_identity is not None or self._journal_active
                        or generation!=self._generation or type(event) is not threading.Event or event.is_set()):raise ValueError()
                self._cancel=event
            if reviewed_planning:
                flag, profile = 'acknowledge_reviewed_planning_reopen', 'owned-reviewed-planning-adoption-v1'
            elif canvas_retention:
                flag, profile = 'acknowledge_canvas_retention_reopen', 'owned-canvas-retention-adoption-v1'
            elif memory_only:
                flag, profile = 'acknowledge_memory_reopen', 'owned-memory-state-adoption-v1'
            else:
                flag, profile = 'acknowledge_empty_reopen', 'owned-empty-state-adoption-v1'
            if (type(acknowledgement) is not dict or set(acknowledgement)!=
                    {'profile','inspection',flag,'acknowledge_no_consent'}
                    or acknowledgement['profile']!=profile
                    or acknowledgement[flag] is not True
                    or acknowledgement['acknowledge_no_consent'] is not True):raise ValueError()
            verify = verified_canvas_retention_launcher if canvas_retention else verified_retained_launcher
            if reviewed_planning:
                launcher = verified_launcher(self.release, self.record_sha)
                catalog, catalog_sha, inputs_sha = _release_reviewed_planning_catalog(self.release, self.record_sha)
            else:
                launcher = verify(self.release, self.record_sha)
            if canvas_retention and _release_canvas_catalog(self.release,self.record_sha) is not None:
                with self._lock:
                    if not self._institution_reviewed:
                        raise ValueError()
            if (not self.state.is_absolute() or self.state==self.release or self.release in self.state.parents
                    or self.state.parent.resolve(strict=True)!=self.state.parent):raise ValueError()
            _canonical_directory(self.state.parent)
            from .owned_state import StateLease, inspect_state
            from .state_preflight import (CATALOG_FILE, hold_canvas_retention_pair, hold_closed_pair,
                                          hold_memory_pair, hold_reviewed_planning_pair)
            if not reviewed_planning:
                catalog=_read(Path(__file__).resolve().parents[1]/CATALOG_FILE)
            temporary=StateLease(self.state,self.record_sha);temporary.adopt(inspect_state(self.state,self.record_sha))
            if reviewed_planning:
                inspection = hold_reviewed_planning_pair(temporary, catalog, catalog_sha, inputs_sha)
            elif canvas_retention:
                hold = hold_canvas_retention_pair
            else:
                hold = hold_memory_pair if memory_only else hold_closed_pair
            if not reviewed_planning:
                inspection = hold(temporary, catalog)
            with inspection as result:
                visible={k:v for k,v in result.items() if k not in ('compatibility','memory_only_policy')}
                inspection_profile = ('owned-canvas-retention-inspection-v1' if canvas_retention
                                      else 'owned-state-inspection-v1')
                if reviewed_planning:
                    inspection_profile = 'owned-reviewed-planning-inspection-v1'
                visible.update(profile=inspection_profile,semantic_rows_validated=False,consent_renewed=False)
                offered=acknowledgement['inspection']
                if (type(offered) is not dict or set(offered)!=set(visible)
                        or any(type(offered[k]) is not type(v) or offered[k]!=v for k,v in visible.items())
                        or result['recovery_required']):raise ValueError()
                if (canvas_retention or reviewed_planning) and json.dumps(offered, sort_keys=True, allow_nan=False) != json.dumps(
                        visible, sort_keys=True, allow_nan=False):
                    raise ValueError()
                if not (memory_only or canvas_retention or reviewed_planning):
                    for kind in ('tasks','provider'):
                        counts=result['compatibility'][kind]['shape']['counts']
                        if any(value for table,value in counts.items() if table!='meta'):raise ValueError()
                with self._lock:
                    if event.is_set() or generation!=self._generation or self._closed:raise ValueError()
                    self._lease=temporary;temporary=None
                    info=self.state.stat();self._state_identity=(info.st_dev,info.st_ino)
                    self._phase='starting';self._journal_active=True;cleanup_on_error=True
                    self._local_planning_only=reviewed_planning
                self._lease.mark_active()  # BEFORE any child can mutate state.
                with self._lock:
                    if event.is_set() or generation!=self._generation or self._closed:raise ValueError()
                deadline=time.monotonic()+5
                child,proof_key=(self._spawn(launcher, local_planning_only=True) if reviewed_planning
                                 else self._spawn(launcher))
                # Hold state+broker ownership through Popen. The verified native_web
                # blocks on closed stdin framing BEFORE constructing Broker.
            # Broker flock is released BEFORE sending/closing the launch key.
            return self._finish_start(child,proof_key,event,generation,deadline)
        except BaseException as error:
            if cleanup_on_error:
                try:self._cleanup()
                except BaseException:pass
            with self._lock:
                if self._journal_active and self._child is None:
                    self._poisoned=True;self._phase='cleanup-uncertain';self._url=None
            if not isinstance(error,Exception):raise
            if reviewed_planning:
                raise RuntimeFault('owned-runtime-reviewed-planning-adoption-unavailable') from None
            if canvas_retention:
                raise RuntimeFault('owned-runtime-canvas-retention-adoption-unavailable') from None
            raise RuntimeFault('owned-runtime-memory-adoption-unavailable' if memory_only else 'owned-runtime-empty-adoption-unavailable') from None
        finally:
            try:
                if temporary is not None:
                    closing=temporary;temporary=None
                    try:closing.close()
                    except BaseException:
                        with self._lock:self._poisoned=True;self._phase='cleanup-uncertain';self._url=None
                        raise
            finally:self._op.release()

    def inspect_existing(self, cancel_event=None):
        """Explicit read-only pipe request; never adoption or a start permission.

        Only fixed configured state/catalog paths are used. UI consent must precede
        dispatch; this method does not infer consent from bytes or a prior ticket.
        Cancellation checks are point-in-time; filesystem/SQLite calls are not
        hard-real-time cancellable and a returned response cannot be recalled.
        """
        return self._inspect_existing(cancel_event, canvas_retention=False)

    def inspect_canvas_retention(self, cancel_event=None):
        """Inspect the exact retained assignment policy without adopting it."""
        return self._inspect_existing(cancel_event, canvas_retention=True)

    def inspect_reviewed_planning(self, cancel_event=None):
        """Inspect reviewed planning using the catalog in the configured release."""
        return self._inspect_existing(cancel_event, canvas_retention=False, reviewed_planning=True)

    def _inspect_existing(self, cancel_event, *, canvas_retention, reviewed_planning=False):
        with self._lock:generation=self._generation
        if not self._op.acquire(blocking=False):raise RuntimeFault('owned-runtime-busy')
        temporary=None
        def close_temporary():
            nonlocal temporary
            closing=temporary;temporary=None
            if closing is not None:
                try:closing.close()
                except BaseException:
                    with self._lock:self._poisoned=True;self._phase='cleanup-uncertain';self._url=None
                    raise
        try:
            from .owned_state import StateLease, inspect_state
            from .state_preflight import (CATALOG_FILE, MAX_CATALOG_BYTES, hold_canvas_retention_pair,
                                          hold_reviewed_planning_pair, inspect_closed_pair)
            event=cancel_event if cancel_event is not None else threading.Event()
            with self._lock:
                if (self._closed or self._poisoned or self._child is not None or self._journal_active
                        or generation!=self._generation or type(event) is not threading.Event or event.is_set()):raise ValueError()
                self._cancel=event
            verified_launcher(self.release,self.record_sha)
            if (not self.state.is_absolute() or self.state==self.release or self.release in self.state.parents
                    or self.state.parent.resolve(strict=True)!=self.state.parent):raise ValueError()
            _canonical_directory(self.state.parent)
            if reviewed_planning:
                catalog, catalog_sha, inputs_sha = _release_reviewed_planning_catalog(self.release, self.record_sha)
            else:
                catalog=_read(Path(__file__).resolve().parents[1]/CATALOG_FILE)
            if len(catalog)>MAX_CATALOG_BYTES or event.is_set():raise ValueError()
            lease=self._lease
            if lease is not None and (type(lease) is not StateLease or lease.path!=self.state or lease.release_sha!=self.record_sha):raise ValueError()
            if lease is None:
                ticket=inspect_state(self.state,self.record_sha)
                temporary=StateLease(self.state,self.record_sha)
                temporary.adopt(ticket)  # Acquire exact marker lease for this read only.
                lease=temporary
            if reviewed_planning:
                with hold_reviewed_planning_pair(lease, catalog, catalog_sha, inputs_sha) as inspected:
                    result = dict(inspected)
            elif canvas_retention:
                with hold_canvas_retention_pair(lease, catalog) as inspected:
                    result = dict(inspected)
            else:
                result = inspect_closed_pair(lease, catalog)
            # Close our temporary lease BEFORE the final cancellation check.
            close_temporary()
            result={k:v for k,v in result.items() if k!='compatibility'}
            profile = 'owned-canvas-retention-inspection-v1' if canvas_retention else 'owned-state-inspection-v1'
            if reviewed_planning:
                profile = 'owned-reviewed-planning-inspection-v1'
            result.update(profile=profile, semantic_rows_validated=False, consent_renewed=False)
            if len(json.dumps(result,ensure_ascii=False,separators=(',',':')).encode('utf-8'))>7000:raise ValueError()
            with self._lock:
                if (self._closed or self._poisoned or self._child is not None or self._journal_active
                        or generation!=self._generation or event.is_set()):raise ValueError()
                return result
        except Exception:
            raise RuntimeFault('owned-runtime-inspection-unavailable') from None
        finally:
            try:close_temporary()
            finally:self._op.release()

    def _maintenance_admission(self, cancel_event):
        event=threading.Event() if cancel_event is None else cancel_event
        with self._lock:
            generation=self._generation
            if (self._closed or self._poisoned or self._child is not None or self._lease is not None
                    or self._state_identity is not None or self._journal_active
                    or type(event) is not threading.Event or event.is_set()):raise ValueError()
            self._cancel=event
        verified_retained_launcher(self.release,self.record_sha)  # BEFORE state access.
        if (not self.state.is_absolute() or self.state==self.release or self.release in self.state.parents
                or self.state.parent.resolve(strict=True)!=self.state.parent):raise ValueError()
        _canonical_directory(self.state.parent)
        from .state_preflight import CATALOG_FILE
        catalog=_read(Path(__file__).resolve().parents[1]/CATALOG_FILE)
        with self._lock:
            if event.is_set() or generation!=self._generation or self._closed:raise ValueError()
        return generation,event,catalog

    def inspect_maintenance(self, cancel_event=None):
        """Separate explicit bounded read of ACTIVE/quarantined state, no adoption."""
        if not self._op.acquire(blocking=False):raise RuntimeFault('owned-runtime-busy')
        temporary=None
        try:
            generation,event,catalog=self._maintenance_admission(cancel_event)
            from .owned_state import StateLease,inspect_state
            from .state_preflight import _hold_maintenance_pair
            temporary=StateLease(self.state,self.record_sha)
            temporary.adopt_for_maintenance(inspect_state(self.state,self.record_sha))
            with _hold_maintenance_pair(temporary,catalog) as inspected:
                result={k:v for k,v in inspected.items() if k!='compatibility'}
            closing=temporary;temporary=None;closing.close()  # No locks across modal.
            with self._lock:
                if event.is_set() or generation!=self._generation or self._closed:raise ValueError()
            if len(json.dumps(result,ensure_ascii=False,separators=(',',':')).encode('utf-8'))>7000:raise ValueError()
            return result
        except Exception:
            raise RuntimeFault('owned-runtime-maintenance-inspection-unavailable') from None
        finally:
            try:
                if temporary is not None:temporary.close()
            finally:self._op.release()

    def maintain_existing(self, acknowledgement, cancel_event=None):
        """Confirmed authority quarantine only. Never claim child reaping or start."""
        if not self._op.acquire(blocking=False):raise RuntimeFault('owned-runtime-busy')
        try:
            try:
                if (type(acknowledgement) is not dict or set(acknowledgement)!=
                        {'profile','inspection','acknowledge_quarantine','acknowledge_no_consent','acknowledge_child_unknown'}
                        or acknowledgement['profile']!='owned-state-maintenance-v1'
                        or any(acknowledgement[k] is not True for k in
                               ('acknowledge_quarantine','acknowledge_no_consent','acknowledge_child_unknown'))):raise ValueError()
                from .state_preflight import _validate_maintenance_inspection,CATALOG_SHA,COMPONENT_INPUTS_SHA
                offered=acknowledgement['inspection'];_validate_maintenance_inspection(offered)
                if offered['state_path']!=str(self.state) or offered['release_record_sha256']!=self.record_sha:raise ValueError()
                generation,event,catalog=self._maintenance_admission(cancel_event)
                from .owned_state import inspect_state
                ticket=inspect_state(self.state,self.record_sha)
                with self._lock:
                    if event.is_set() or generation!=self._generation or self._closed:raise ValueError()
            except Exception:
                # This admission block cannot mutate state or call the write helper.
                raise RuntimeFault('owned-runtime-maintenance-unavailable') from None
            from .state_quarantine_closed import maintain_quarantine_pair
            try:
                result=maintain_quarantine_pair(self.state,self.record_sha,ticket,catalog,
                    CATALOG_SHA,COMPONENT_INPUTS_SHA,human_confirmed=True,
                    expected_inspection=offered,cancel_event=event)
            except Exception as error:
                before=isinstance(error,RuntimeFault) and str(error) in ('state-quarantine-unavailable','state-maintenance-unavailable')
                raise RuntimeFault('owned-runtime-maintenance-unavailable' if before else
                                   'owned-runtime-maintenance-outcome-unknown') from None
            with self._lock:
                if event.is_set() or generation!=self._generation or self._closed:
                    raise RuntimeFault('owned-runtime-maintenance-outcome-unknown')
            if (result.get('journal_phase')!='quarantined' or result.get('recovery_required') is not True
                    or result.get('history_reconciled') is not False or result.get('consent_renewed') is not False
                    or result.get('ready_to_start') is not False):
                raise RuntimeFault('owned-runtime-maintenance-outcome-unknown')
            return dict(journal_phase='quarantined',recovery_required=True,
                history_reconciled=False,consent_renewed=False,ready_to_start=False,child_absence_known=False)
        finally:self._op.release()

    def stop(self):
        with self._lock:
            self._generation+=1
            attempt, self._discord_attempt = self._discord_attempt, None
            self._institution_key = None
            self._institution_reviewed = False
            if self._cancel is not None:self._cancel.set()
        try:
            with self._op:self._cleanup()
            if attempt is not None and time.monotonic() < attempt[1]:

                try:
                    publisher = _release_discord_oauth_publisher(self.release, self.record_sha)
                    if publisher is not None:
                        self._cancel_discord_attempt(publisher['origin'], attempt)
                except (OSError, ValueError, RuntimeFault):
                    pass  # Local shutdown does not depend on the publisher.
            return self.status()
        except Exception:pass
        raise RuntimeFault('owned-runtime-cleanup-uncertain') from None

    def close(self):
        with self._lock:self._closed=True
        try:return self.stop()
        finally:
            # Explicit close releases the lease; any uncertain marker stays so.
            lease,self._lease=self._lease,None
            if lease is not None:
                try:lease.close()
                except BaseException:
                    self._poisoned=True;self._phase='cleanup-uncertain';self._url=None
                    raise
