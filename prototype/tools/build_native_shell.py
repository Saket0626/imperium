"""Build a private UNINSTALLED app from mandatory externally reviewed input pins.

Output hashes/completion are not input review, signing, installation or provenance.
Same-user post-check substitution remains outside this cooperating-host contract.
"""
import hashlib,json,os,plistlib,re,stat,subprocess
from pathlib import Path
from imperium.source_release import CALENDAR_PYTHON_FILE, CATALOG_PYTHON_FILE, INBOX_PYTHON_FILE, SYLLABUS_FILE_PYTHON, PYTHON_FILES
from .owned_runtime import verified_launcher,_canonical_directory,_release_pdf_channel,_release_reviewed_planning_catalog,_release_discord_install_url,_release_discord_oauth_publisher

ROOT=Path(__file__).resolve().parents[1]
CONTROLLER_FILES=tuple('imperium/'+name for name in PYTHON_FILES + (CALENDAR_PYTHON_FILE, INBOX_PYTHON_FILE, CATALOG_PYTHON_FILE, SYLLABUS_FILE_PYTHON))+('tools/owned_runtime.py', 'tools/runtime_control.py', 'tools/owned_state.py', 'tools/state_acquisition_profiles.py', 'tools/state_authority.py', 'tools/state_canvas_history.py', 'tools/state_compatibility.py', 'tools/state_fixture_acquisitions.py', 'tools/state_history_pair.py', 'tools/state_local_notes.py', 'tools/state_memory_only.py', 'tools/state_obligation_contexts.py', 'tools/state_obligation_rows.py', 'tools/state_obligation_sources.py', 'tools/state_population.py', 'tools/state_preferences.py', 'tools/state_profile_history.py', 'tools/state_provider_receipts.py', 'tools/state_quarantine_closed.py', 'tools/state_quarantine_pair.py', 'tools/state_retained_content.py', 'tools/state_rows.py', 'tools/state_schema.py', 'tools/state_selected_history.py', 'tools/state_task_history.py', 'tools/state_preflight.py', 'evidence/state-schema-catalog-canvas-auth-v639.json', 'evidence/canvas-auth-v6-payload-policy.json', 'evidence/canvas-assignment-native-retention-payload-policy.json')
REVIEWED_PLANNING_FILES = ('tools/state_reviewed_planning.py', 'tools/state_reviewed_decisions.py',
                           'tools/state_reviewed_followups.py')
KEYCHAIN_FILES=('CanvasKeychainItems.h', 'CanvasKeychainItems.m')
SOURCE_FILES=CONTROLLER_FILES+('native_app/bootstrap.py','native_app/ImperiumShell.m')+tuple('native_app/'+name for name in KEYCHAIN_FILES)
PDF_OWNER_FILES=('PDFTextTransfer.h','PDFTextTransfer.m','PDFTextPackage.h','PDFTextPackage.m',
                 'PDFTextClient.h','PDFTextClient.m','PDFTextXPC.h','PDFTextWorkerIdentity.h')



def _source(path, *, max_bytes=1048576):
    """Bounded no-final-symlink/nonblocking read of one owned, stable regular file."""
    _canonical_directory(path.parent)
    fd=os.open(str(path),os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    with os.fdopen(fd,'rb') as stream:
        before=os.fstat(stream.fileno())
        if (not stat.S_ISREG(before.st_mode) or before.st_nlink!=1 or before.st_uid!=os.getuid()
                or stat.S_IMODE(before.st_mode)&0o022 or not 0<=before.st_size<=max_bytes):raise ValueError()
        raw=stream.read(max_bytes+1);after=os.fstat(stream.fileno())
        fields=('st_dev','st_ino','st_size','st_mtime_ns','st_ctime_ns','st_mode','st_uid','st_nlink')
        if len(raw)!=before.st_size or any(getattr(before,k)!=getattr(after,k) for k in fields):raise ValueError()
        return raw


def _write(path,raw,mode=0o600):
    fd=os.open(str(path),os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,mode)
    with os.fdopen(fd,'wb') as stream:stream.write(raw)


def build(destination,release,record_sha,state,source_pins, *, canvas_signing=None, pdf_signing=None, reviewed_planning=False):
    signing_flags = []
    bundle_identifier = 'local.imperium.lifecycle.preview'
    if canvas_signing is not None:
        if (type(canvas_signing) is not tuple or len(canvas_signing) != 2
                or any(type(value) is not str for value in canvas_signing)):
            raise ValueError('canvas signing identity')
        identifier, team = canvas_signing
        if (len(identifier) > 128 or not re.fullmatch(r'[A-Za-z0-9-]+(?:[.][A-Za-z0-9-]+)+', identifier)
                or not re.fullmatch(r'[A-Z0-9]{10}', team)):
            raise ValueError('canvas signing identity')
        bundle_identifier = identifier
        signing_flags = [f'-DCANVAS_SIGNING_IDENTIFIER="{identifier}"', f'-DCANVAS_SIGNING_TEAM="{team}"']
    pdf_files=()
    if pdf_signing is not None:
        if (type(pdf_signing) is not tuple or len(pdf_signing)!=4 or
                any(type(v) is not str for v in pdf_signing)):raise ValueError('PDF signing review')
        identifier,team,helper,worker=pdf_signing
        if (len(identifier)>128 or not re.fullmatch(r'[A-Za-z0-9-]+(?:[.][A-Za-z0-9-]+)+',identifier) or
                not re.fullmatch(r'[A-Z0-9]{10}',team) or
                any(not re.fullmatch('[a-f0-9]{40}',v) or v=='0'*40 for v in (helper,worker)) or
                (canvas_signing is not None and canvas_signing!=(identifier,team))):raise ValueError('PDF signing review')
        bundle_identifier=identifier
        signing_flags.extend(f'-DCANVAS_PDF_{key}="{value}"' for key,value in
            zip(('IDENTIFIER','TEAM','HELPER_HASH','WORKER_HASH'),pdf_signing))
        pdf_files=PDF_OWNER_FILES
    if type(reviewed_planning) is not bool:
        raise ValueError('reviewed planning packaging')
    planning_files = REVIEWED_PLANNING_FILES if reviewed_planning else ()
    if reviewed_planning:
        signing_flags.append("-DIMPERIUM_REVIEWED_PLANNING")
    destination,release,state=map(Path,(destination,release,state))
    verified_launcher(release,record_sha)
    discord_oauth = _release_discord_oauth_publisher(release, record_sha)
    discord_files = ('imperium/discord_install.py',) if discord_oauth else ()
    if discord_oauth:
        signing_flags.append('-DIMPERIUM_DISCORD_OAUTH')
    sources=SOURCE_FILES+discord_files+planning_files+tuple('native_app/'+name for name in pdf_files)
    # The caller supplies independently reviewed pins; there is no current-tree/default pin generator.
    if (type(source_pins) is not dict or set(source_pins)!=set(sources)
            or any(type(v) is not str or re.fullmatch('[0-9a-f]{64}',v) is None for v in source_pins.values())):raise ValueError()
    pins=dict(source_pins);data={};total=0
    mismatched = []
    for name in sources:
        raw=_source(ROOT/name);total+=len(raw)
        if total>16*1048576:
            raise ValueError("Native package inputs exceed the combined size limit")
        if hashlib.sha256(raw).hexdigest()!=pins[name]:
            mismatched.append(name)
        data[name]=raw
    if len(mismatched) == 1:
        raise ValueError(f"Native package input differs from its reviewed pin: {mismatched[0]}")
    if mismatched:
        names = ", ".join(sorted(mismatched))
        raise ValueError(f"{len(mismatched)} native package inputs differ from their reviewed pins: {names}")
    discord_url = _release_discord_install_url(release, record_sha)
    if discord_url is not None:
        signing_flags.append(f'-DIMPERIUM_DISCORD_INSTALL_URL="{discord_url}"')
    if reviewed_planning:
        _release_reviewed_planning_catalog(release, record_sha)
    if pdf_files and not _release_pdf_channel(release,record_sha):raise ValueError("PDF channel review required")
    _canonical_directory(destination.parent);_canonical_directory(state.parent)
    if (not destination.is_absolute() or destination.suffix!='.app' or destination.exists() or destination.is_symlink() or state.exists() or state.is_symlink()
            or not state.is_absolute() or state==destination or state==release or release in state.parents or destination==release
            or destination in release.parents or release in destination.parents or destination in state.parents):raise ValueError()
    destination.mkdir(mode=0o700)
    resources=destination/'Contents/Resources';mac=destination/'Contents/MacOS'
    for directory in [destination/'Contents',resources,mac,resources/'controller',resources/'controller/imperium',resources/'controller/tools',resources/'controller/evidence']:directory.mkdir(mode=0o700)
    hashes={}
    for name in CONTROLLER_FILES + discord_files + planning_files:
        _write(resources/'controller'/name,data[name]);hashes[name]=pins[name]
    bootstrap=data['native_app/bootstrap.py'];_write(resources/'bootstrap.py',bootstrap)
    native=resources/'build-source.m';_write(native,data['native_app/ImperiumShell.m'])
    for name in KEYCHAIN_FILES+pdf_files:
        _write(resources/name,data['native_app/'+name])
    _write(resources/'input-pins.json',json.dumps(pins,sort_keys=True,indent=2).encode())
    review=json.dumps(dict(profile='uninstalled-native-shell-v1',release=str(release),record_sha256=record_sha,state=str(state),controller_sha256=hashes),sort_keys=True,indent=2).encode()
    _write(resources/'review.json',review)
    review_sha=hashlib.sha256(review).hexdigest();boot_sha=hashlib.sha256(bootstrap).hexdigest()
    complete=json.dumps(dict(profile='native-build-complete-v1',review_sha256=review_sha,bootstrap_sha256=boot_sha),sort_keys=True).encode()
    complete_sha=hashlib.sha256(complete).hexdigest()
    subprocess.run(['/usr/bin/xcrun','clang','-fobjc-arc','-fblocks','-Wall','-Wextra','-Werror','-Wno-unused-parameter',
        '-DREVIEW_SHA="'+review_sha+'"','-DBOOT_SHA="'+boot_sha+'"','-DCOMPLETE_SHA="'+complete_sha+'"','-framework','Cocoa','-framework','WebKit','-framework','AuthenticationServices',
        '-framework','Security','-framework','LocalAuthentication',*signing_flags,str(resources/'CanvasKeychainItems.m'),
        *(str(resources/name) for name in pdf_files if name.endswith('.m')),
        str(native),'-o',str(mac/'ImperiumShell')],check=True,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE,timeout=60,env={'PATH':'/usr/bin:/bin'})
    (mac/'ImperiumShell').chmod(0o700)
    info=dict(CFBundleExecutable='ImperiumShell',CFBundleIdentifier=bundle_identifier,CFBundleName='Imperium Lifecycle Preview',CFBundlePackageType='APPL',CFBundleVersion='0.0.1',NSHighResolutionCapable=True)
    _write(destination/'Contents/Info.plist',plistlib.dumps(info))
    executable = mac / 'ImperiumShell'
    result = {}
    for path in destination.rglob('*'):
        if path.is_file():
            # Compiled shells can exceed the individual source file limit.
            raw = _source(path, max_bytes=16 * 1048576) if path == executable else _source(path)
            result[str(path.relative_to(destination))] = hashlib.sha256(raw).hexdigest()
    # Last write: partial output is preserved for inspection but cannot pass the launch gates.
    _write(resources/'complete.json',complete);result['Contents/Resources/complete.json']=complete_sha
    return dict(status='UNINSTALLED development shell',review_sha256=review_sha,completion_sha256=complete_sha,files_sha256=result,installation_performed=False,login_registration=False,effects=[])
