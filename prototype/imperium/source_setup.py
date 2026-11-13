"""Stage an expanded UNINSTALLED profile, never load/register/request access.

Only the chosen HTTPS origin is configuration; no runtime consent is issued.
Reuses reviewed public-identity and isolated-wrapper machinery. Target Chrome155
is a prototype choice, not an assertion of tested installation or API minimum.
"""
import argparse
import hashlib
import json
import re
import os
from pathlib import Path
from urllib.parse import urlsplit

from . import native_setup
from .browser_read_consent import BrowserReadConsent
from .runtime import RuntimeFault, verify_inference_assets, RUNTIME_MANIFEST_SHA, MODEL_NAME, MODEL_DIGEST

FILES = ('selected_text.mjs', 'selection_capture.mjs', 'selection_lifecycle.mjs',
         'selection_sender.mjs', 'selection_delivery.mjs', 'selection_port.mjs',
         'selection_gesture.mjs', 'selection_worker.mjs', 'source_entry.mjs')
PERMISSIONS = ('nativeMessaging', 'activeTab', 'scripting', 'contextMenus')
INCOMPLETE = '# INCOMPLETE — do not install or run this partial stage\n\nSelected-text package transformation did not finish. No valid CHECKSUMS.json exists.\n'


def _origin(value):
    valid = False
    try:
        consent = BrowserReadConsent(value)
        consent.close()
        valid = urlsplit(value).port is None
    except Exception:
        pass
    if not valid:
        raise RuntimeFault('source-setup-origin')
    return value


def _replace(path, data, mode=0o600):
    # Files are inside the newly exclusive stage. Replace the entry itself,
    # never follow a final-component symlink when updating our own stage.
    temporary = path.with_name('.' + path.name + '-source-stage')
    descriptor = os.open(str(temporary), os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, mode)
    try:
        with os.fdopen(descriptor, 'wb') as output:
            output.write(data if type(data) is bytes else data.encode('utf-8'))
            output.flush()
            os.fsync(output.fileno())
        os.replace(str(temporary), str(path))
    finally:
        try:
            temporary.unlink()
        except FileNotFoundError:
            pass


def review_workspace_publisher(value):
    from .gmail_authorization import GoogleWorkspaceAuthorization

    if (type(value) is not dict or set(value) != {'profile', 'client_id', 'purposes'}
            or value['profile'] != 'workspace-desktop-publisher-v1'
            or type(value['purposes']) is not list):
        raise ValueError('Workspace publisher configuration')
    authorization = GoogleWorkspaceAuthorization(value['client_id'], purposes=tuple(value['purposes']))
    return dict(profile=value['profile'], client_id=value['client_id'],
                purposes=list(authorization.requested_purposes))


def build_source_bundle(destination, config_directory, source_origin, public_der=None, *, prototype=None, payload_hashes=None,
                        inference_assets=None, inference_manifest=None, canvas_client=None,gmail_client_id=None,protected_canvas=False,calendar_client_id=None,inbox_client_id=None,canvas_catalog=None,pdf_channel=False,sms_pilot_sha256=None, workspace_publisher=None, discord_application_id=None, discord_oauth_publisher=None):
    if sms_pilot_sha256 is not None and (type(sms_pilot_sha256) is not str
                                         or not re.fullmatch('[a-f0-9]{64}', sms_pilot_sha256)):
        raise RuntimeFault('sms-pilot-release-pin')
    from .canvas_connection_setup import CanvasPublicClient
    if canvas_client is not None and type(canvas_client) is not CanvasPublicClient:
        raise RuntimeFault('canvas-publisher-configuration')
    download_scope='url:GET|/courses/:course_id/files/:file_id/download'
    download_scope_enabled=canvas_client is not None and download_scope in canvas_client.scopes
    if canvas_catalog is not None:
        if canvas_client is not None:
            raise RuntimeFault('ambiguous-canvas-publisher-configuration')
        from .canvas_institution_catalog import InstitutionCatalog
        download_scope_enabled=InstitutionCatalog.from_publisher_bytes(canvas_catalog).supports_scope(download_scope)
    if (type(pdf_channel) is not bool or (pdf_channel and canvas_client is None and canvas_catalog is None)
            or (download_scope_enabled and not pdf_channel)):
        raise RuntimeFault('canvas-pdf-configuration')
    if type(protected_canvas) is not bool or (protected_canvas and canvas_client is None and gmail_client_id is None and canvas_catalog is None):
        raise RuntimeFault('canvas-protected-configuration')
    if calendar_client_id is not None:
        from .google_calendar import GoogleCalendarAuthorization
        GoogleCalendarAuthorization(calendar_client_id)
    if discord_oauth_publisher is not None:
        from .discord_install import review_discord_publisher
        discord_oauth_publisher = review_discord_publisher(discord_oauth_publisher, discord_application_id)
    if discord_application_id is not None:
        from .discord_install import user_install_url
        user_install_url(discord_application_id)
    if workspace_publisher is not None:
        workspace_publisher = review_workspace_publisher(workspace_publisher)
        if any(value is not None for value in (gmail_client_id,
                                               calendar_client_id, inbox_client_id, sms_pilot_sha256)):
            raise ValueError('Workspace publisher conflicts with another account channel')
    if inbox_client_id is not None:
        from .gmail_inbox import GmailInboxMetadataAuthorization
        GmailInboxMetadataAuthorization(inbox_client_id)
        if inbox_client_id in (gmail_client_id, calendar_client_id):
            raise RuntimeFault('inbox-publisher-must-be-independent')
    if gmail_client_id is not None:
        from .gmail_authorization import GmailAuthorization
        GmailAuthorization(gmail_client_id)
    source = native_setup.PROTOTYPE if prototype is None else Path(prototype)
    origin = _origin(source_origin)
    inference=None
    if inference_assets is not None or inference_manifest is not None:
        # Explicit local packaging input, never a browser/API-selected path.
        if inference_assets is None or inference_manifest is None:raise RuntimeFault('inference-configuration')
        binary,model=verify_inference_assets(inference_assets,inference_manifest)
        inference=dict(profile='imperium-pinned-local-inference-v1',asset_root=str(Path(inference_assets)),
            manifest_sha256=RUNTIME_MANIFEST_SHA,model=MODEL_NAME,model_sha256=MODEL_DIGEST,
            automatic_start=False,destination='127.0.0.1 only; no provider or cloud fallback')
    # Read every required source before creating a stage; an unavailable source
    # worker must not leave an apparently reviewable navigation package behind.
    assets = None
    try:
        assets = {name:(source / 'chrome_extension' / name).read_bytes() for name in FILES}
    except OSError:
        pass
    if assets is None:
        raise RuntimeFault('source-setup-assets')
    metadata = native_setup.build_bundle(destination, config_directory, public_der, prototype=source, payload_hashes=payload_hashes)
    destination = Path(destination)
    checksums = destination / 'CHECKSUMS.json'
    checksums.unlink()  # No completed-review marker during transformation.
    failure = False
    try:
        _replace(destination / 'README.md', INCOMPLETE)
        extension = destination / 'extension'
        manifest = json.loads((extension / 'manifest.json').read_text())
        manifest.update(name='Imperium Companion (selected-text development build)', version='0.0.2',
            description='UNINSTALLED review profile: paired navigation and explicit selected-text previews. No continuous capture or account connection.',
            minimum_chrome_version='155', permissions=list(PERMISSIONS),
            background={'service_worker':'source_entry.mjs','type':'module'})
        _replace(extension / 'manifest.json', json.dumps(manifest, indent=2) + '\n')
        for name, data in assets.items():
            _replace(extension / name, data)
        _replace(extension / 'source_config.mjs', '// Public fixed-origin configuration, not a grant.\nexport const SOURCE_ORIGIN = ' + json.dumps(origin) + ';\n')
        host_path = destination / 'com.imperium.companion.json'
        host_manifest = json.loads(host_path.read_text())
        host_manifest['description'] = 'Imperium navigation and selected-text development bridge'
        _replace(host_path, json.dumps(host_manifest, indent=2) + '\n')
        inference_args=[]
        if inference is not None:
            _replace(destination/'inference-files.json',inference_manifest)
            _replace(destination/'inference.json',json.dumps(inference,indent=2)+'\n')
            inference_args=['--inference-assets',inference['asset_root'],'--inference-manifest',str(destination/'inference-files.json')]
            metadata['local_inference']=inference
        publisher='None'
        if canvas_client is not None:
            descriptor=dict(profile='canvas-public-client-release-v1',origin=canvas_client.origin,
                client_id=canvas_client.client_id,callback=canvas_client.callback,scopes=list(canvas_client.scopes))
            _replace(destination/'canvas-public-client.json',json.dumps(descriptor,sort_keys=True,indent=2)+'\n')
            publisher='CanvasPublicClient('+','.join(repr(v) for v in (canvas_client.origin,canvas_client.client_id,canvas_client.callback,canvas_client.scopes))+')'
            metadata['canvas_publisher']=descriptor
        catalog_arg = 'None'
        if canvas_catalog is not None:
            from .canvas_institution_catalog import CATALOG_FILENAME
            catalog_path = destination/CATALOG_FILENAME
            _replace(catalog_path, canvas_catalog)
            catalog_arg = repr((str(catalog_path), hashlib.sha256(canvas_catalog).hexdigest()))
        if pdf_channel:
            _replace(destination/'pdf-channel.json',json.dumps(dict(profile='canvas-native-pdf-channel-v1',enabled=True),sort_keys=True)+'\n')
        if sms_pilot_sha256 is not None:
            descriptor = dict(profile='imperium-sms-pilot-release-v1', binding_sha256=sms_pilot_sha256)
            _replace(destination/'sms-pilot.json', json.dumps(descriptor, sort_keys=True)+'\n')
        account_control = canvas_catalog is not None or canvas_client is not None or gmail_client_id is not None or calendar_client_id is not None or inbox_client_id is not None
        account_control = account_control or workspace_publisher is not None
        sms_enabled = sms_pilot_sha256 is not None
        sms_launch = (',sms_pilot_sha256=' + repr(sms_pilot_sha256) +
                      ' if "--owned-sms-fd" in sys.argv else None') if sms_enabled else ''
        workspace_launch = (',workspace_publisher=' + repr(workspace_publisher)
                            if workspace_publisher is not None else '')
        discord_launch = (',discord_application_id=' + repr(discord_application_id)
                          if discord_application_id is not None else '')
        if discord_oauth_publisher is not None:
            discord_launch += ',discord_oauth_enabled=True'
            if discord_oauth_publisher.get('signed_installation'):
                discord_launch += ',discord_signed_installation=True'
        server_code = native_setup._boot(metadata['source_sha256'],
            ' from imperium.native_web import main,owned_start_arguments\n from imperium.canvas_connection_setup import CanvasPublicClient\n publisher='+publisher+'\n'+
            ' result=main(["--state",sys.argv[1],"--extension-id",' +
            repr(metadata['extension_id']) + ',"--config-directory",' + repr(str(Path(config_directory))) +
            ',"--source-origin",' + repr(origin) + ']+'+repr(inference_args)+'+owned_start_arguments(sys.argv,'+repr(account_control or sms_enabled)+',protected_enabled='+repr(protected_canvas)+',pdf_enabled='+repr(pdf_channel)+',sms_enabled='+repr(sms_enabled)+'),publisher_client=publisher,gmail_client_id='+repr(gmail_client_id)+',protected_enabled='+repr(protected_canvas)+',calendar_client_id='+repr(calendar_client_id)+',inbox_client_id='+repr(inbox_client_id)+',canvas_catalog='+catalog_arg+',pdf_enabled='+repr(pdf_channel)+sms_launch+workspace_launch+discord_launch+')', source, payload_hashes)
        wrapper=native_setup._wrapper(server_code)
        modes='[ "$#" -eq 1 ] || { [ "$#" -eq 2 ] && [ "$2" = "--owned-readiness" ]; }'
        if account_control:
            modes+=' || { [ "$#" -eq 4 ] && [ "$2" = "--owned-readiness" ] && [ "$3" = "--owned-auth-fd" ]; }'
        if protected_canvas:
            modes+=' || { [ "$#" -eq 6 ] && [ "$2" = "--owned-readiness" ] && [ "$3" = "--owned-auth-fd" ] && [ "$5" = "--owned-storage-fd" ]; }'
        if pdf_channel:
            modes+=' || { [ "$#" -eq 6 ] && [ "$2" = "--owned-readiness" ] && [ "$3" = "--owned-auth-fd" ] && [ "$5" = "--owned-pdf-fd" ]; }'
            if protected_canvas:
                modes+=' || { [ "$#" -eq 8 ] && [ "$2" = "--owned-readiness" ] && [ "$3" = "--owned-auth-fd" ] && [ "$5" = "--owned-storage-fd" ] && [ "$7" = "--owned-pdf-fd" ]; }'
        if sms_enabled:
            # Python validates exact descriptor order and distinct numeric FDs.
            modes+=' || { [ "$#" -ge 6 ] && [ "$#" -le 10 ] && [ "$2" = "--owned-readiness" ] && [ "$3" = "--owned-auth-fd" ]; }'
        wrapper=wrapper.replace('[ "$#" -eq 1 ] || exit 2',modes+' || exit 2')
        wrapper=wrapper.replace(' "$1"\n',' "$@"\n')
        _replace(destination / 'start-imperium', wrapper, 0o700)
        if gmail_client_id is not None:
            metadata['gmail_publisher'] = dict(profile='gmail-desktop-publisher-v1', client_id=gmail_client_id)
        if calendar_client_id is not None:
            metadata['calendar_publisher'] = dict(profile='calendar-desktop-publisher-v1', client_id=calendar_client_id)
        if inbox_client_id is not None:
            metadata['inbox_publisher'] = dict(profile='inbox-desktop-publisher-v1', client_id=inbox_client_id)
        if workspace_publisher is not None:
            metadata['workspace_publisher'] = workspace_publisher
        if discord_application_id is not None:
            metadata['discord_publisher'] = dict(profile='discord-user-install-v1', application_id=discord_application_id)
        if discord_oauth_publisher is not None:
            metadata['discord_oauth_publisher'] = discord_oauth_publisher
        metadata.update(status='UNINSTALLED selected-text profile; actual Chrome behavior unverified',
            source_origin=origin, local_consent='disabled at every startup; host chat explicit enable required',
            browser_permissions=list(PERMISSIONS), target_chrome='155 (prototype target, installation unverified)')
        _replace(destination / 'bundle.json', json.dumps(metadata, indent=2) + '\n')
        instructions = '''# Imperium selected-text setup — UNINSTALLED review bundle

Review bundle.json, CHECKSUMS.json, exact extension id and every requested
permission before any installation. This generator stores only a fresh public
SPKI; the new private development key remains in subprocess pipes/memory, with
no physical erasure guarantee. This is an unpacked development identity, not a
Web Store entitlement or signed distribution. Isolated launchers pin the Python
source tree; changes or extra entries require a newly reviewed stage. The bundle
must remain at its reviewed path. No same-user containment is provided.

Separate installation and read-permission review is required for THIS stage.

Any approval or completed test of a navigation-only bundle DOES NOT authorize
this expanded profile. This stage needs its own review of installation and page
access. No extension was loaded, host registered, browser permission accepted,
account connected, data read or DoorDash opened by this generator.

activeTab + scripting permit temporary injection/page access when the toolbar OR
a context-menu action is invoked. The code restricts source capture to the exact
selected-text context action on the configured site, main frame, non-editable,
non-incognito tab. The toolbar remains navigation-only in code, but clicking it
also obtains temporary browser access under activeTab. Browser permission is
broader than this selected-text code path. No all_urls, host permissions, tabs,
content scripts, storage, cookies, external messaging or screen recording.

Only after specific approval: use canonical private Application Support config
parents; run start-imperium with a fresh absolute synthetic STATE_DIR, review its
loopback UI, load this extension through Developer mode, compare its exact id,
and separately register this exact fixed-host manifest. Refuse an existing
different host manifest. No setup is automatic. No private account or page access
is authorized merely by preparing this stage.

The host starts with local preview consent disabled. In the ONE chat, ask to show
browser text permission and review the site/scope before explicit enable. Select
text on that site, use Preview selected text in Imperium from the context menu,
then ask the chat to review browser selection. Inspect the exact text and Use it
only if you want to persist that source. A native receipt is a volatile preview,
never proof of stored text, a verified professor contact or fulfillment.

A validated host preflight precedes injection; later host-only revoke can still
allow the already dispatched read AND transmission to the LOCAL host, whose
current intake/admission refuses it. These adapters cannot abort a dispatched
injection. No RAM erasure/OS containment/document freshness guarantee. Stop/New
chat revoke local preview consent; saved sources remain until forgotten. Local
consent, Chrome activeTab and account permissions are separate. The 64-attempt
sets live only as long as their objects; restarting is not a persistent dedupe.

Chrome155 is a deliberate prototype target matching observed public app metadata,
NOT a claim of installed/tested MV3 behavior or a universal API minimum. Confirm
actual menu, permission and worker behavior only after specific human approval.
The extension must use this stage's exact id/config/host. Never install a test
fixture as host. Rollback: disconnect navigation, unload this extension, remove
only its exact registered host manifest if installed, then stop this server.
Ctrl-C/SIGTERM normally removes config/socket; hard kills may leave stale files.
The nonsecret lock persists, and explicit startup rotates the private token.
No reservations, sends, payment, screen recording, learning gains, always-alive
service or complete personal-agent acceptance is claimed.
'''
        if inference is not None:
            instructions+='\n## Explicit local inference assets\n\nThis bundle references ONLY the already reviewed canonical local asset root:\n'+inference['asset_root']+'\n\nThe launcher pins that root and the local manifest path; release checksums bind these generated files. The fixed42-file manifest and fixed model size/digest are rechecked at every explicit AI start. No model bytes are copied, downloaded or uploaded. AI remains stopped until explicitly started. Missing/changed assets refuse; there is no provider fallback. Same-user later substitution is outside the containment contract. No account, browser or source grant follows.\n'
        _replace(destination / 'README.md', instructions)
        values = {str(p.relative_to(destination)):hashlib.sha256(p.read_bytes()).hexdigest()
                  for p in sorted(destination.rglob('*')) if p.is_file()}
        _replace(checksums, json.dumps(values, indent=2) + '\n')
    except Exception:
        failure = True
    if failure:
        # Preserve the inspectable partial stage, but never a success marker.
        try:
            checksums.unlink()
        except FileNotFoundError:
            pass
        try:
            _replace(destination / 'README.md', INCOMPLETE)
        except Exception:
            pass  # Disk failure can also prevent this best-effort warning.
        raise RuntimeFault('source-setup-incomplete')
    return metadata


def main(argv=None):
    parser = argparse.ArgumentParser(description='Stage an UNINSTALLED selected-text profile; no grants or installation')
    parser.add_argument('--output', required=True)
    parser.add_argument('--config-directory', required=True)
    parser.add_argument('--source-origin', required=True)
    args = parser.parse_args(argv)
    metadata = build_source_bundle(args.output, args.config_directory, args.source_origin)
    print('UNINSTALLED extension id: ' + metadata['extension_id'])
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
