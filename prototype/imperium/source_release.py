"""Create an UNINSTALLED independent source snapshot; no runtime or grant starts.

Only the explicit reviewed code/UI/synthetic fixture assets below are copied.
Same-user mutation/path replacement is not prevented. The entire release must
stay at its reviewed absolute path; this is not a portable installer or sandbox.
"""
import hashlib
import json
import re
import os
from pathlib import Path
import stat

from . import native_setup, source_setup
from .runtime import RuntimeFault

PYTHON_FILES = ('__init__.py', 'agent_session.py', 'asr_session.py', 'broker.py', 'browser_bridge.py', 'browser_bridge_wire.py', 'browser_navigation.py', 'browser_read_consent.py', 'browser_selection.py', 'browser_selection_inbox.py', 'calendar_candidates.py', 'calendar_projection.py', 'calendar_projection_worker.py', 'canvas_account_sources.py', 'canvas_assignment.py', 'canvas_citation.py', 'canvas_connection_setup.py', 'canvas_instructor_sources.py', 'canvas_instructors.py', 'canvas_read.py', 'canvas_read_process.py', 'canvas_review.py', 'canvas_review_evidence.py', 'chat_intent_selector.py', 'chat_intents.py', 'checker.py', 'cli.py', 'companion.py', 'contact_drafts.py', 'conversation_export.py', 'day_plan.py', 'extension_navigation.py', 'file_asr.py', 'gmail_authorization.py', 'gmail_citation.py', 'gmail_message.py', 'local_model.py', 'local_user_memory.py', 'message_answers.py', 'message_evidence_selection.py', 'message_obligations.py', 'native_bridge_host.py', 'native_bridge_service.py', 'native_configuration.py', 'native_setup.py', 'native_web.py', 'personal_context.py', 'planner.py', 'planning_preferences.py', 'planning_time.py', 'profile_answers.py', 'projection_candidates.py', 'projection_review.py', 'registration_evidence.py', 'review_conversation.py', 'review_text.py', 'reviewed_inputs.py', 'reviewed_obligations.py', 'runtime.py', 'scoped_browser_selection.py', 'selected_calendar.py', 'selected_canvas.py', 'selected_file.py', 'selected_gmail.py', 'selected_text.py', 'selected_uploads.py', 'selection_wire.py', 'simulated_email.py', 'sitting_evidence.py', 'source_answers.py', 'source_contacts.py', 'source_day.py', 'source_draft.py', 'source_links.py', 'source_obligations.py', 'source_quote_request.py', 'source_release.py', 'source_setup.py', 'source_tutor.py', 'speech_output.py', 'speech_session.py', 'text_channel.py', 'tutor_followup.py', 'web.py')
CALENDAR_PYTHON_FILE = 'google_calendar.py'
INBOX_PYTHON_FILE = 'gmail_inbox.py'
CATALOG_PYTHON_FILE = 'canvas_institution_catalog.py'
MESSAGES_WORKER_FILE = 'messages_conversation.py'
LEAD_CALLS_FILE = 'lead_calls.py'
LEAD_DECISIONS_FILE = 'lead_decisions.py'
VOICE_CALLS_FILE = 'voice_calls.py'
SYLLABUS_FILE_PYTHON = 'canvas_syllabus_file.py'
# Included only for explicitly reviewed PDF-channel releases with both file scopes.
DOWNLOAD_PYTHON_FILE = 'canvas_file_download.py'
DOWNLOAD_SCOPE = 'url:GET|/courses/:course_id/files/:file_id/download'
SYLLABUS_FILE_SCOPE = 'url:GET|/api/v1/courses/:course_id/files/:id'
UI_FILES = ('app.js','index.html','style.css','pcm-capture.js','microphone.js','reviewed.js','selected-text.js','capture-worklet.js')
FIXTURE_FILES = ('syllabus.txt','day.json','obligations.txt')
EXTENSION_FILES = ('manifest.json','worker.mjs','controller.mjs') + source_setup.FILES
INCOMPLETE = '# INCOMPLETE — uninstalled release preparation failed\nNo release.json success marker. Do not install or run.\n'


def _read(path):
    descriptor = os.open(str(path), os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(descriptor,'rb') as stream:
        before=os.fstat(stream.fileno())
        if not stat.S_ISREG(before.st_mode) or not 0 <= before.st_size <= 2*1024*1024:
            raise ValueError()
        data=stream.read(2*1024*1024+1);after=os.fstat(stream.fileno())
    if len(data)!=before.st_size or (before.st_dev,before.st_ino,before.st_size,before.st_mtime_ns)!=(after.st_dev,after.st_ino,after.st_size,after.st_mtime_ns):
        raise ValueError()
    return data


def _write(path,data):
    if type(data) is str:data=data.encode('utf-8')
    descriptor=os.open(str(path),os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
    with os.fdopen(descriptor,'wb') as stream:stream.write(data)


REVIEWED_PLANNING_CATALOG = 'reviewed-planning-catalog.json'


def reviewed_planning_inputs(payload):
    """Bind the catalog to the exact release payload manifest."""
    return hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(',', ':')).encode('ascii')).hexdigest()


def build_source_release(destination,config_directory,source_origin,public_der=None,*,inference_assets=None,canvas_client=None,gmail_client_id=None,protected_canvas=False,calendar_client_id=None,inbox_client_id=None,canvas_catalog=None,pdf_channel=False,sms_pilot_sha256=None,reviewed_planning_catalog=None, workspace_publisher=None, discord_application_id=None, discord_oauth_publisher=None):
    if sms_pilot_sha256 is not None and (type(sms_pilot_sha256) is not str
                                         or not re.fullmatch('[a-f0-9]{64}', sms_pilot_sha256)):
        raise RuntimeFault('sms-pilot-release-pin')
    from .canvas_connection_setup import CanvasPublicClient
    if canvas_client is not None and type(canvas_client) is not CanvasPublicClient:
        raise RuntimeFault('canvas-publisher-configuration')
    file_scope_enabled = canvas_client is not None and SYLLABUS_FILE_SCOPE in canvas_client.scopes
    download_scope_enabled = canvas_client is not None and DOWNLOAD_SCOPE in canvas_client.scopes
    if canvas_catalog is not None:
        if canvas_client is not None:
            raise RuntimeFault('ambiguous-canvas-publisher-configuration')
        from .canvas_institution_catalog import InstitutionCatalog
        catalog = InstitutionCatalog.from_publisher_bytes(canvas_catalog)
        file_scope_enabled = catalog.supports_scope(SYLLABUS_FILE_SCOPE)
        download_scope_enabled = catalog.supports_scope(DOWNLOAD_SCOPE)
    if (type(pdf_channel) is not bool or (pdf_channel and canvas_client is None and canvas_catalog is None)
            or (download_scope_enabled and not pdf_channel)):
        raise RuntimeFault('canvas-pdf-configuration')
    if type(protected_canvas) is not bool or (protected_canvas and canvas_client is None and gmail_client_id is None and canvas_catalog is None):
        raise RuntimeFault('canvas-protected-configuration')
    if calendar_client_id is not None:
        from .google_calendar import GoogleCalendarAuthorization
        GoogleCalendarAuthorization(calendar_client_id)
    if inbox_client_id is not None:
        from .gmail_inbox import GmailInboxMetadataAuthorization
        GmailInboxMetadataAuthorization(inbox_client_id)
        if inbox_client_id in (gmail_client_id, calendar_client_id):
            raise RuntimeFault('inbox-publisher-must-be-independent')
    if gmail_client_id is not None:
        from .gmail_authorization import GmailAuthorization
        GmailAuthorization(gmail_client_id)
    if discord_oauth_publisher is not None:
        from .discord_install import review_discord_publisher
        discord_oauth_publisher = review_discord_publisher(discord_oauth_publisher, discord_application_id)
    if discord_application_id is not None:
        from .discord_install import user_install_url
        user_install_url(discord_application_id)
    if workspace_publisher is not None:
        workspace_publisher = source_setup.review_workspace_publisher(workspace_publisher)
        if any(value is not None for value in (gmail_client_id,
                                               calendar_client_id, inbox_client_id, sms_pilot_sha256)):
            raise RuntimeFault('workspace-publisher-conflicting-account-channel')
    root=Path(destination);config=Path(config_directory);source=Path(native_setup.PROTOTYPE)
    source_setup._origin(source_origin)
    inference_manifest=None
    if inference_assets is not None:
        from .runtime import verify_inference_assets
        inference_manifest=_read(source/'evidence/runtime-files.json')
        verify_inference_assets(inference_assets,inference_manifest)
    if (not root.is_absolute() or '..' in root.parts or root.parent.resolve(strict=True)!=root.parent
            or not config.is_absolute() or config==Path('/') or '..' in config.parts
            or config==root or root in config.parents or config==source.parent or source.parent in config.parents
            or any(source/d==root or source/d in root.parents for d in ('imperium','ui','fixtures','chrome_extension'))):
        raise RuntimeFault('source-release-path')
    assets=None
    try:
        python_files = PYTHON_FILES + ((CALENDAR_PYTHON_FILE,) if calendar_client_id is not None or workspace_publisher is not None else ())
        if inbox_client_id is not None or workspace_publisher is not None:
            python_files += (INBOX_PYTHON_FILE,)
        if canvas_catalog is not None:
            python_files += (CATALOG_PYTHON_FILE,)
        if file_scope_enabled:
            python_files += (SYLLABUS_FILE_PYTHON,)
        if pdf_channel and file_scope_enabled and download_scope_enabled:
            python_files += (DOWNLOAD_PYTHON_FILE,)
        if discord_application_id is not None:
            python_files += ('discord_install.py',)
        present = {path.name for path in (source/'imperium').glob('*.py')}
        if not set(python_files) <= present <= set(PYTHON_FILES) | {CALENDAR_PYTHON_FILE, INBOX_PYTHON_FILE, CATALOG_PYTHON_FILE, SYLLABUS_FILE_PYTHON, DOWNLOAD_PYTHON_FILE, MESSAGES_WORKER_FILE, LEAD_CALLS_FILE, LEAD_DECISIONS_FILE, VOICE_CALLS_FILE, 'discord_install.py'}:
            raise ValueError()
        groups={'imperium':python_files,'ui':UI_FILES,'fixtures':FIXTURE_FILES,'chrome_extension':EXTENSION_FILES}
        values={}
        for directory,names in groups.items():
            parent=source/directory
            if parent.is_symlink() or parent.resolve(strict=True)!=parent:raise ValueError()
            for name in names:values[directory+'/'+name]=_read(parent/name)
        if sum(map(len,values.values()))>16*1024*1024:raise ValueError()
        assets=values
    except Exception:
        pass
    if assets is None:raise RuntimeFault('source-release-assets')
    pins={n:hashlib.sha256(data).hexdigest() for n,data in assets.items()}
    if reviewed_planning_catalog is not None:
        try:
            if type(reviewed_planning_catalog) is not bytes or not 1 <= len(reviewed_planning_catalog) <= 65536:
                raise ValueError()
            if json.loads(reviewed_planning_catalog)['inputs_sha256'] != reviewed_planning_inputs(pins):
                raise ValueError()
        except (ValueError, TypeError, KeyError, RecursionError):
            raise RuntimeFault('reviewed-planning-release-catalog') from None
    # Exclusive root: never overwrite or clean an unrelated destination.
    root.mkdir(mode=0o700)
    complete=False
    try:
        _write(root/'README.md',INCOMPLETE)
        payload=root/'payload';payload.mkdir(mode=0o700)
        for directory in groups:(payload/directory).mkdir(mode=0o700)
        for name,data in assets.items():_write(payload/name,data)
        if reviewed_planning_catalog is not None:
            _write(root/REVIEWED_PLANNING_CATALOG,reviewed_planning_catalog)
        metadata=source_setup.build_source_bundle(root/'bundle',config,source_origin,public_der,
            prototype=payload,payload_hashes=pins,inference_assets=inference_assets,inference_manifest=inference_manifest,canvas_client=canvas_client,gmail_client_id=gmail_client_id,protected_canvas=protected_canvas,calendar_client_id=calendar_client_id,inbox_client_id=inbox_client_id,canvas_catalog=canvas_catalog,pdf_channel=pdf_channel,sms_pilot_sha256=sms_pilot_sha256,workspace_publisher=workspace_publisher,discord_application_id=discord_application_id,discord_oauth_publisher=discord_oauth_publisher)
        text='# Independent selected-text release — UNINSTALLED\n\npayload/ contains only explicit Python, UI, synthetic fixtures and extension\nassets. bundle/ contains the generated fixed-origin extension/host launchers.\nThe launchers validate the complete payload file/directory set and byte hashes\nbefore importing code, and require the bounded closed release.json completion\nrecord to match the pinned payload. Later development-tree edits do not update this snapshot.\nChanges to the payload require a fresh reviewed release. Keep this absolute path;\nthis release is not relocatable. Same-user path/content changes remain possible;\nhashes are checks, not OS containment or immutable storage. No physical erasure.\n\nNo runtime, account, permission, registration or Chrome installation was started.\nReview release.json and bundle/CHECKSUMS.json independently. Read bundle/README.md\nfor the broader activeTab permission, explicit local consent/Use and limits.\nShared native host registration requires deliberate separately approved reversible\nreplacement of the known original, not silent overwrite or coexistence.\n'
        source_setup._replace(root/'README.md',text)
        files={str(p.relative_to(root)):hashlib.sha256(p.read_bytes()).hexdigest()
               for p in sorted(root.rglob('*')) if p.is_file()}
        result=dict(status='UNINSTALLED independent selected-text release',extension_id=metadata['extension_id'],
            source_origin=source_origin,payload_sha256=pins,files_sha256=files,
            bundle_checksums_sha256=hashlib.sha256((root/'bundle/CHECKSUMS.json').read_bytes()).hexdigest(),
            installation_performed=False,permission_issued=False,effects=[])
        _write(root/'release.json',json.dumps(result,indent=2)+'\n')
        complete=True
    except Exception:
        pass
    if not complete:
        try:(root/'release.json').unlink()
        except FileNotFoundError:pass
        try:source_setup._replace(root/'README.md',INCOMPLETE)
        except Exception:pass
        raise RuntimeFault('source-release-incomplete')
    return result
