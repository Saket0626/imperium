"""Build a publisher-bound UNSIGNED, UNINSTALLED PDF XPC service.

No signing identity lookup, installation, registration, model, account or runtime
activation. A reviewed owner must verify signed nested code before using it.
"""
import hashlib,json,os,plistlib,re,subprocess
from pathlib import Path
from .build_native_shell import _source,_write
from .owned_runtime import _canonical_directory

ROOT=Path(__file__).resolve().parents[1]
SOURCE_FILES=tuple('native_app/'+name for name in (
 'PDFTextCore.h','PDFTextCore.m','PDFTextXPC.h','PDFTextService.m','PDFTextClient.h','PDFTextClient.m',
 'PDFTextPackage.h','PDFTextPackage.m','PDFTextWorker.m','PDFTextWorkerIdentity.h','PDFTextSupervisor.h','PDFTextSupervisor.m'))+('tools/build_pdf_service.py',)
ENTITLEMENTS={'com.apple.security.app-sandbox':True}
WORKER_ENTITLEMENTS={'com.apple.security.app-sandbox':True,'com.apple.security.inherit':True}


def publisher_requirement(identifier,team):
    if (type(identifier) is not str or not 1<=len(identifier)<=160
            or not re.fullmatch('[A-Za-z0-9-]+(?:[.][A-Za-z0-9-]+)+',identifier)
            or type(team) is not str or not re.fullmatch('[A-Z0-9]{10}',team)):
        raise ValueError('pdf publisher identity')
    return f'anchor apple generic and identifier "{identifier}" and certificate leaf[subject.OU] = "{team}"'


def helper_requirement(identifier,team,cdhash):
    publisher_requirement(identifier,team)
    if len(identifier)>128:raise ValueError('pdf publisher identity')
    service=identifier+'.pdf-text'
    rule=publisher_requirement(service,team)
    if type(cdhash) is not str or not re.fullmatch('[a-f0-9]{40}',cdhash):
        raise ValueError('pdf helper identity')
    return rule+f' and cdhash H"{cdhash}" and entitlement["com.apple.security.app-sandbox"] exists'


def build(destination,identifier,team,source_pins):
    rule=publisher_requirement(identifier,team)
    if len(identifier)>128:raise ValueError('pdf publisher identity')
    service=identifier+'.pdf-text'
    if (type(source_pins) is not dict or set(source_pins)!=set(SOURCE_FILES)
            or any(type(value) is not str or not re.fullmatch('[a-f0-9]{64}',value) for value in source_pins.values())):
        raise ValueError('pdf source pins')
    sources={}
    for name in SOURCE_FILES:
        raw=_source(ROOT/name)
        if hashlib.sha256(raw).hexdigest()!=source_pins[name]:raise ValueError('pdf source changed')
        sources[name]=raw
    destination=Path(destination)
    _canonical_directory(destination.parent)
    if (not destination.is_absolute() or destination.suffix!='.xpc' or destination.exists()
            or destination.is_symlink() or '..' in destination.parts):raise ValueError('pdf destination')
    destination.mkdir(mode=0o700)
    contents=destination/'Contents';mac=contents/'MacOS';resources=contents/'Resources';native=resources/'source';helpers=contents/'Helpers'
    for folder in (contents,mac,resources,native,helpers):folder.mkdir(mode=0o700)
    _write(resources/'INCOMPLETE.txt',b'UNSIGNED UNINSTALLED partial build; never use as a runtime.\n')
    for name,raw in sources.items():_write(native/Path(name).name,raw)
    _write(contents/'Info.plist',plistlib.dumps(dict(CFBundleExecutable='PDFTextService',CFBundleIdentifier=service,
        CFBundlePackageType='XPC!',CFBundleVersion='1',XPCService=dict(ServiceType='Application'),ImperiumClientRequirement=rule,ImperiumWorkerRequirement=worker_requirement(identifier,team,'0'*40))))
    _write(resources/'entitlements.plist',plistlib.dumps(ENTITLEMENTS))
    _write(resources/'worker-entitlements.plist',plistlib.dumps(WORKER_ENTITLEMENTS))
    subprocess.run(['/usr/bin/xcrun','clang','-fobjc-arc','-fblocks','-Wall','-Wextra','-Werror',
        '-Wno-unused-parameter','-Wno-deprecated-declarations','-framework','Foundation',
        '-framework','Security',str(native/'PDFTextSupervisor.m'),str(native/'PDFTextService.m'),'-o',str(mac/'PDFTextService')],
        check=True,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE,timeout=30,
        env={'PATH':'/usr/bin:/bin'})
    (mac/'PDFTextService').chmod(0o700)
    subprocess.run(['/usr/bin/xcrun','clang','-fobjc-arc','-fblocks','-Wall','-Wextra','-Werror',
        '-Wno-unused-parameter','-Wno-deprecated-declarations','-framework','Foundation','-framework','PDFKit',
        '-framework','Security',str(native/'PDFTextCore.m'),str(native/'PDFTextWorker.m'),'-o',str(helpers/'PDFTextWorker')],
        check=True,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE,timeout=30,
        env={'PATH':'/usr/bin:/bin'})
    (helpers/'PDFTextWorker').chmod(0o700)
    (resources/'INCOMPLETE.txt').unlink()
    files={str(path.relative_to(destination)):hashlib.sha256(_source(path)).hexdigest()
           for path in destination.rglob('*') if path.is_file()}
    record=dict(profile='uninstalled-pdf-xpc-service-v1',publisher_identifier=identifier,publisher_team=team,
        service_identifier=service,client_requirement=rule,source_sha256=dict(source_pins),files_sha256=files,
        entitlements=ENTITLEMENTS,signing_performed=False,installation_performed=False,registration_performed=False,
        runtime_activation=False,limitations=['unsigned; verify actual publisher and helper signature before activation',
            'not adopted in the normal chat/runtime','sampling budgets allow overshoot; not a kernel hard-memory or whole-descendant limit',
            'hard memory limit and signed-distribution acceptance remain open'])
    # Last write is the build completion record; it is not a signature or consent.
    _write(resources/'complete.json',(json.dumps(record,sort_keys=True,indent=2)+'\n').encode())
    return record


def worker_requirement(identifier,team,cdhash):
    publisher_requirement(identifier,team)
    if len(identifier)>128 or type(cdhash) is not str or not re.fullmatch('[a-f0-9]{40}',cdhash):
        raise ValueError('pdf worker identity')
    return publisher_requirement(identifier+'.pdf-text.worker',team)+f' and cdhash H"{cdhash}"'


def _signed_worker(worker,identifier,team):
    """Read-only verification; never selects keys, signs, registers or launches."""
    rule=publisher_requirement(identifier+'.pdf-text.worker',team)
    common=dict(check=True,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.PIPE,
                timeout=5,env={'PATH':'/usr/bin:/bin'})
    subprocess.run(['/usr/bin/codesign','--verify','--strict','-R='+rule,str(worker)],**common)
    display=subprocess.run(['/usr/bin/codesign','-d','--verbose=4',str(worker)],**common)
    hashes=re.findall(rb'^CDHash=([a-f0-9]{40})$',display.stderr,re.M)
    if len(hashes)!=1:raise ValueError('pdf worker code directory')
    entitlements=subprocess.run(['/usr/bin/codesign','-d','--entitlements','-', '--xml',str(worker)],**common)
    try:value=plistlib.loads(entitlements.stdout)
    except Exception as error:raise ValueError('pdf worker entitlements') from error
    allowed=set(WORKER_ENTITLEMENTS)|{'com.apple.application-identifier','com.apple.developer.team-identifier'}
    if (type(value) is not dict or set(value)-allowed or
            any(value.get(key) is not True for key in WORKER_ENTITLEMENTS) or
            ('com.apple.developer.team-identifier' in value and value['com.apple.developer.team-identifier']!=team) or
            ('com.apple.application-identifier' in value and value['com.apple.application-identifier']!=team+'.'+identifier+'.pdf-text.worker')):
        raise ValueError('pdf worker entitlements')
    return hashes[0].decode('ascii')


def seal_worker(destination,identifier,team,expected_build_sha256,expected_worker_sha256):
    """Seal a reviewed, already publisher-signed worker into an UNSIGNED service.

    The distribution owner signs the worker outside this tool. Explicit hashes
    bind that input and the prior unsigned receipt; no signing action is implied.
    No service/app signature is created. A signed enclosing bundle is refused.
    """
    publisher_requirement(identifier,team)
    if len(identifier)>128:raise ValueError('pdf publisher identity')
    for value in (expected_build_sha256,expected_worker_sha256):
        if type(value) is not str or not re.fullmatch('[a-f0-9]{64}',value):raise ValueError('pdf seal review')
    destination=Path(destination)
    if not destination.is_absolute() or destination.suffix!='.xpc' or '..' in destination.parts:raise ValueError('pdf seal destination')
    _canonical_directory(destination)
    contents=destination/'Contents';resources=contents/'Resources';receipt=resources/'complete.json';seal=resources/'worker-seal.json'
    for path in destination.rglob('*'):
        if path.is_symlink() or (not path.is_dir() and not path.is_file()):raise ValueError('pdf seal tree')
    if (contents/'_CodeSignature').exists() or seal.exists() or (resources/'SEAL-INCOMPLETE.txt').exists() or (resources/'INCOMPLETE.txt').exists():raise ValueError('pdf seal state')
    raw=_source(receipt)
    if hashlib.sha256(raw).hexdigest()!=expected_build_sha256:raise ValueError('pdf build review changed')
    try:record=json.loads(raw)
    except Exception as error:raise ValueError('pdf build receipt') from error
    if (type(record) is not dict or record.get('profile')!='uninstalled-pdf-xpc-service-v1' or
            record.get('publisher_identifier')!=identifier or record.get('publisher_team')!=team or
            record.get('signing_performed') is not False or record.get('runtime_activation') is not False or
            type(record.get('files_sha256')) is not dict):raise ValueError('pdf build identity')
    files=record['files_sha256'];worker_name='Contents/Helpers/PDFTextWorker';info_name='Contents/Info.plist'
    actual={str(p.relative_to(destination)) for p in destination.rglob('*') if p.is_file()}
    if actual!=set(files)|{'Contents/Resources/complete.json'} or worker_name not in files or info_name not in files:raise ValueError('pdf seal inventory')
    for name,digest in files.items():
        if type(name) is not str or type(digest) is not str or not re.fullmatch('[a-f0-9]{64}',digest):raise ValueError('pdf seal inventory')
        if name!=worker_name and hashlib.sha256(_source(destination/name)).hexdigest()!=digest:raise ValueError('pdf build changed')
    worker=destination/worker_name;before=_source(worker)
    if hashlib.sha256(before).hexdigest()!=expected_worker_sha256:raise ValueError('pdf worker review changed')
    cdhash=_signed_worker(worker,identifier,team)
    if _source(worker)!=before:raise ValueError('pdf worker changed during verification')
    if {str(p.relative_to(destination)) for p in destination.rglob('*') if p.is_file()}!=actual:raise ValueError('pdf seal tree changed')
    for name,digest in files.items():
        expected=expected_worker_sha256 if name==worker_name else digest
        if hashlib.sha256(_source(destination/name)).hexdigest()!=expected:raise ValueError('pdf seal tree changed')
    info=plistlib.loads(_source(destination/info_name));rule=worker_requirement(identifier,team,cdhash)
    if info.get('CFBundleIdentifier')!=identifier+'.pdf-text' or info.get('ImperiumClientRequirement')!=publisher_requirement(identifier,team):raise ValueError('pdf service identity')
    info['ImperiumWorkerRequirement']=rule
    # All refusal checks precede mutation; seal receipt is last, not launch consent.
    marker=resources/'SEAL-INCOMPLETE.txt';_write(marker,b'Unfinished worker seal; never activate.\n')
    temporary=contents/'WorkerSealInfo.plist';_write(temporary,plistlib.dumps(info))
    os.replace(temporary,destination/info_name)
    after={str(p.relative_to(destination)):hashlib.sha256(_source(p)).hexdigest()
           for p in destination.rglob('*') if p.is_file() and p!=marker}
    result=dict(profile='uninstalled-pdf-worker-seal-v1',publisher_identifier=identifier,publisher_team=team,
        reviewed_build_sha256=expected_build_sha256,reviewed_worker_sha256=expected_worker_sha256,
        worker_cdhash=cdhash,worker_requirement=rule,files_sha256=after,
        signing_performed=False,installation_performed=False,registration_performed=False,runtime_activation=False,
        limitations=['outer service and owner signing/verification remain separate','no retention or live-source acceptance'])
    _write(seal,(json.dumps(result,sort_keys=True,indent=2)+'\n').encode())
    marker.unlink()
    return result
