"""Private inherited-pipe controller; no listener, path commands or auto start."""
from pathlib import Path
import json
import re
import sys
import threading
from .owned_runtime import OwnedRuntime


_INSPECTION_COMMANDS = {
    'inspect': ('inspect_existing', 'owned-state-inspection-response-v1'),
    'inspect-canvas-retention': ('inspect_canvas_retention', 'owned-canvas-retention-inspection-response-v1'),
    'inspect-reviewed-planning': ('inspect_reviewed_planning', 'owned-reviewed-planning-inspection-response-v1'),
}


def unique(pairs):
    result={}
    for k,v in pairs:
        if k in result:raise ValueError()
        result[k]=v
    return result


def canvas_request(request):
    """Closed private native envelope. No generic URL/config/token operation."""
    from imperium.native_web import (WORKSPACE_OPERATIONS, WORKSPACE_READ_OPERATIONS, WORKSPACE_LABEL_OPERATIONS, WORKSPACE_THREAD_OPERATIONS, GMAIL_FOLLOWUP_SOURCE_CHECKS, WORKSPACE_CALENDAR_CHANGES, WORKSPACE_CALENDAR_AVAILABILITY, CALENDAR_OPERATIONS, CANVAS_PROTECTED_OPERATIONS, GMAIL_CONTROL_OPERATIONS,
                                     INBOX_OPERATIONS, SMS_OPERATIONS, MESSAGES_ROUTE_OPERATIONS, MESSAGES_VOICE_OPERATIONS, MESSAGES_CALENDAR_REPLY_OPERATIONS, LEAD_REVIEW_OPERATIONS, _ASSIGNMENT_LOCAL_OPERATIONS,
                                     _ASSIGNMENT_RETENTION_OPERATIONS, _control_request)
    if request.get('profile')!='owned-canvas-auth-request-v1':raise ValueError()
    op=request.get('op')
    base={'profile','id','command','op'}
    if op in ('context', 'institutions', 'discord-begin', 'discord-check', 'discord-cancel',
              'discord-install-begin', 'discord-install-check'):
        if set(request)!=base:raise ValueError()
        return
    if op == 'choose-institution':
        key, owner = request.get('institution_key'), request.get('owner_generation')
        if (set(request) != base | {'institution_key', 'owner_generation'} or type(owner) is not int
                or not 0 <= owner < 2**63 or (key is not None and
                    (type(key) is not str or not re.fullmatch('[a-z][a-z0-9-]{0,39}', key)))):
            raise ValueError()
        return
    if op not in (WORKSPACE_OPERATIONS | WORKSPACE_READ_OPERATIONS | WORKSPACE_LABEL_OPERATIONS | WORKSPACE_THREAD_OPERATIONS | GMAIL_FOLLOWUP_SOURCE_CHECKS | WORKSPACE_CALENDAR_CHANGES | WORKSPACE_CALENDAR_AVAILABILITY | CALENDAR_OPERATIONS | CANVAS_PROTECTED_OPERATIONS | GMAIL_CONTROL_OPERATIONS |
                  INBOX_OPERATIONS | SMS_OPERATIONS | MESSAGES_ROUTE_OPERATIONS | MESSAGES_VOICE_OPERATIONS | MESSAGES_CALENDAR_REPLY_OPERATIONS | LEAD_REVIEW_OPERATIONS | _ASSIGNMENT_RETENTION_OPERATIONS | _ASSIGNMENT_LOCAL_OPERATIONS) and op not in ('messages-professor-claim','messages-professor-check','messages-professor-release','status','begin','callback','cancel','disconnect','tutor','tutor-cancel','discover-courses','discover-syllabus','discover-assignments','discover-assignment-deadlines','discover-calendar','inspect-syllabus-file','read-syllabus-pdf'):raise ValueError()
    owner=request.get('owner_generation')
    if type(owner) is not int or not 0<=owner<2**63:raise ValueError()
    fields={k:v for k,v in request.items() if k not in base|{'owner_generation'}}
    _control_request(dict(profile='canvas-auth-control-v2',epoch='0'*32,
        id=request['id'],op=op,**fields),'0'*32)


def canvas_context(value):
    from imperium.canvas_connection_setup import CanvasPublicClient
    if (type(value) is dict and set(value) == {'profile', 'owner_generation'}
            and value['profile'] == 'owned-gmail-auth-context-v1'
            and type(value['owner_generation']) is int and 0 <= value['owner_generation'] < 2**63):
        return None
    context_fields={'profile','owner_generation','publisher'}
    if type(value) is dict and 'pdf_epoch' in value:
        if type(value['pdf_epoch']) is not str or not re.fullmatch('[a-f0-9]{32}',value['pdf_epoch']):raise ValueError()
        context_fields.add('pdf_epoch')
    if (type(value) is not dict or set(value)!=context_fields
            or value['profile']!='owned-canvas-auth-context-v1'
            or type(value['owner_generation']) is not int or not 0<=value['owner_generation']<2**63):raise ValueError()
    publisher=value['publisher']
    if (type(publisher) is not dict or set(publisher)!={'origin','client_id','callback','scopes'}
            or type(publisher['scopes']) is not list):raise ValueError()
    return CanvasPublicClient(publisher['origin'],publisher['client_id'],publisher['callback'],tuple(publisher['scopes']))


_REOPEN_COMMANDS = {
    'adopt-empty': ('adopt_empty', 'empty'),
    'adopt-reviewed-planning': ('adopt_reviewed_planning', 'reviewed-planning'),
    'adopt-memory': ('adopt_memory', 'memory'),
    'adopt-canvas-retention': ('adopt_canvas_retention', 'canvas-retention'),
}


def serve(runtime, source, sink):
    output=threading.Lock(); active=threading.Lock(); worker=None; pending=None; last=0
    auth_lock=threading.Lock();auth_workers=set()
    def auth_reply(request, result=None, reason=None):
        packet=dict(profile='owned-canvas-auth-response-v1',id=request['id'],op=request['op'],
            owner_generation=request.get('owner_generation'),ok=reason is None,result=result,reason=reason)
        raw=json.dumps(packet,ensure_ascii=True,allow_nan=False,separators=(',',':')).encode('ascii')+b'\n'
        if len(raw)>16384:raise ValueError()
        with output:sink.write(raw);sink.flush()
    def auth(request):
        try:
            try:
                if request['op'] in ('discord-begin', 'discord-check', 'discord-cancel',
                                     'discord-install-begin', 'discord-install-check'):
                    result = runtime.discord_setup_request(request['op'])
                elif request['op'] == 'institutions':
                    result = runtime.canvas_institutions()
                    if len(json.dumps(result, ensure_ascii=True, allow_nan=False)) > 7400:
                        raise ValueError()
                elif request['op'] == 'choose-institution':
                    result = runtime.choose_canvas_institution(request['institution_key'],
                                                               owner_generation=request['owner_generation'])
                else:
                    context=runtime.canvas_auth_context();client=canvas_context(context)
                    if request['op']=='context':result=context
                    else:
                        if request['owner_generation']!=context['owner_generation']:raise ValueError()
                        fields={k:v for k,v in request.items() if k not in {'profile','id','command','op'}}
                        result=runtime.canvas_auth_request(request['op'],**fields)
                        from imperium.native_web import _control_result
                        _control_result(result,request['op'],client)
                        retention_available = getattr(runtime, 'canvas_retention_available', None)
                        if (request['op'] == 'tutor' and 'planning_claims' in result
                                and retention_available is not None
                                and retention_available(request['owner_generation']) is True):
                            result = dict(result, retention_available=True)
            except Exception:auth_reply(request,reason='auth-unavailable')
            else:auth_reply(request,result)
        except Exception:pass  # Broken native pipe: final owned cleanup still runs.
        finally:
            with auth_lock:auth_workers.discard(threading.current_thread())
    def reply(number, ok, reason=None):
        packet=dict(id=number,ok=ok,status=runtime.status(),reason=reason)
        with output:
            sink.write(json.dumps(packet,separators=(',',':')).encode('ascii')+b'\n');sink.flush()
    def inspection_reply(number, ok, command, value=None, reason=None):
        profile = _INSPECTION_COMMANDS[command][1]
        packet=dict(profile=profile,id=number,ok=ok,inspection=value,reason=reason)
        raw=json.dumps(packet,ensure_ascii=False,separators=(',',':')).encode('utf-8')+b'\n'
        if len(raw)>8192:raise ValueError()
        with output:sink.write(raw);sink.flush()
    def maintenance_reply(number, ok, value=None, reason=None, *, inspection=False):
        packet=dict(profile='owned-state-maintenance-inspection-response-v1' if inspection else 'owned-state-maintenance-response-v1',
                    id=number,ok=ok,reason=reason)
        packet['inspection' if inspection else 'result']=value
        raw=json.dumps(packet,ensure_ascii=False,separators=(',',':')).encode('utf-8')+b'\n'
        if len(raw)>8192:raise ValueError()
        with output:sink.write(raw);sink.flush()
    def reopen_reply(number, ok, reason=None, command='adopt-empty'):
        profile = 'owned-' + _REOPEN_COMMANDS[command][1] + '-reopen-response-v1'
        packet=dict(profile=profile,id=number,ok=ok,status=runtime.status(),reason=reason)
        raw=json.dumps(packet,separators=(',',':')).encode('ascii')+b'\n'
        if len(raw)>8192:raise ValueError()
        with output:sink.write(raw);sink.flush()
    def start(number, cancel, command, acknowledgement=None):
        try:
            if command in _REOPEN_COMMANDS:
                method = getattr(runtime, _REOPEN_COMMANDS[command][0])
                method(acknowledgement,cancel);reopen_reply(number,True,command=command)
            elif command=='inspect-maintenance':maintenance_reply(number,True,runtime.inspect_maintenance(cancel),inspection=True)
            elif command=='maintain':maintenance_reply(number,True,runtime.maintain_existing(acknowledgement,cancel))
            elif command in _INSPECTION_COMMANDS:
                method = getattr(runtime, _INSPECTION_COMMANDS[command][0])
                inspection_reply(number, True, command, method(cancel))
            else:runtime.start(cancel);reply(number,True)
        except Exception as error:
            if command in _REOPEN_COMMANDS:
                reopen_reply(number, False, _REOPEN_COMMANDS[command][1] + '-reopen-unavailable', command)
            elif command=='inspect-maintenance':maintenance_reply(number,False,reason='maintenance-inspection-unavailable',inspection=True)
            elif command=='maintain':
                from imperium.runtime import RuntimeFault
                reason={'owned-runtime-busy':'busy','owned-runtime-maintenance-unavailable':'maintenance-unavailable'}.get(str(error)) if isinstance(error,RuntimeFault) else None
                maintenance_reply(number,False,reason=reason or 'maintenance-outcome-unknown')
            elif command in _INSPECTION_COMMANDS:
                inspection_reply(number, False, command, reason='inspection-unavailable')
            else:reply(number,False,'start-unavailable')
        finally:active.release()
    try:
        reply(0,True)
        while True:
            first=source.read(1)
            if not first:break
            extended=first==b'@'
            if extended:
                prefix=first+source.read(7)
                if prefix not in (b'@reopen ',b'@memory ',b'@retain ',b'@planrw ',b'@quaran ',b'@cvauth '):break
                canvas=prefix==b'@cvauth '
                memory=prefix==b'@memory '; maintenance=prefix==b'@quaran '; retention=prefix==b'@retain '; planning=prefix==b'@planrw '
                cap=16384 if canvas else 8192
                line=source.readline(cap-7)
                if len(line)+8>cap or not line.endswith(b'\n'):break
            else:
                line=first+source.readline(256)
                if len(line)>256 or not line.endswith(b'\n'):break
            try:
                request=json.loads(line.decode('utf-8'),object_pairs_hook=unique,
                    parse_constant=lambda value:(_ for _ in ()).throw(ValueError()))
                if (type(request) is not dict or type(request.get('id')) is not int
                        or not last<request['id']<=2147483647 or type(request.get('command')) is not str
                        or request['command'] not in ('start','status','stop','close',*_INSPECTION_COMMANDS,*_REOPEN_COMMANDS,'inspect-maintenance','maintain','canvas-auth')):raise ValueError()
                acknowledgement=None
                if extended:
                    if canvas:
                        if request['command']!='canvas-auth':raise ValueError()
                        canvas_request(request)
                    elif maintenance:
                        if (request['command']!='maintain' or set(request)!={'id','command','acknowledgement'}):raise ValueError()
                        acknowledgement=request['acknowledgement']
                        if (type(acknowledgement) is not dict or set(acknowledgement)!=
                                {'profile','inspection','acknowledge_quarantine','acknowledge_no_consent','acknowledge_child_unknown'}
                                or acknowledgement['profile']!='owned-state-maintenance-v1'
                                or any(acknowledgement[k] is not True for k in
                                       ('acknowledge_quarantine','acknowledge_no_consent','acknowledge_child_unknown'))):raise ValueError()
                        from .state_preflight import _validate_maintenance_inspection
                        _validate_maintenance_inspection(acknowledgement['inspection'])
                    else:
                        mode = 'reviewed-planning' if planning else 'canvas-retention' if retention else 'memory' if memory else 'empty'
                        if request['command'] != 'adopt-' + mode:raise ValueError()
                        if set(request)!={'id','command','acknowledgement'}:raise ValueError()
                        flag = 'acknowledge_' + mode.replace('-', '_') + '_reopen'
                        profile = 'owned-' + mode + '-state-adoption-v1' if not (retention or planning) else 'owned-' + mode + '-adoption-v1'
                        acknowledgement=request['acknowledgement']
                        if (type(acknowledgement) is not dict or set(acknowledgement)!=
                                {'profile','inspection',flag,'acknowledge_no_consent'}
                                or acknowledgement['profile']!=profile
                                or acknowledgement[flag] is not True
                                or acknowledgement['acknowledge_no_consent'] is not True
                                or type(acknowledgement['inspection']) is not dict):raise ValueError()
                        inspection=acknowledgement['inspection']
                        text=('profile','state_path','release_record_sha256','state_id','revision_id','phase','marker_sha256','inspection_sha256')
                        flags=('recovery_required','ready_to_start','semantic_rows_validated','consent_renewed')
                        inspection_profile = 'owned-canvas-retention-inspection-v1' if retention else 'owned-state-inspection-v1'
                        extra = ('canvas_retention_policy',) if retention else ()
                        if planning:
                            inspection_profile = 'owned-reviewed-planning-inspection-v1'
                            extra = ('reviewed_planning_policy',)
                        if (set(inspection)!=set(text+flags+extra) or any(type(inspection[k]) is not str for k in text)
                                or any(type(inspection[k]) is not bool for k in flags)
                                or inspection['profile']!=inspection_profile or inspection['phase']!='clean'
                                or any(inspection[k] for k in flags if k!='recovery_required')):raise ValueError()
                        if retention:
                            policy = inspection['canvas_retention_policy']
                            counts = ('retained_count','local_note_count','preference_count','selected_source_count')
                            false_flags = ('account_verified','consent_renewed','ready_to_start')
                            if (type(policy) is not dict or set(policy) != set(counts+false_flags+('profile',))
                                    or policy['profile'] != 'imperium-canvas-retention-reopen-prerequisite-v1'
                                    or any(type(policy[k]) is not int or not 0 <= policy[k] <= 1000 for k in counts)
                                    or any(policy[k] is not False for k in false_flags)):
                                raise ValueError()
                        if planning:
                            policy = inspection['reviewed_planning_policy']
                            counts = ('reviewed_count','selected_source_count','preference_count',
                                      'decision_count','resolution_count','reminder_count')
                            false_flags = ('consent_renewed','ready_to_start')
                            if (type(policy) is not dict or set(policy) != set(counts+false_flags+('profile',))
                                    or policy['profile'] != 'imperium-reviewed-planning-retained-policy-v1'
                                    or any(type(policy[k]) is not int or not 0 <= policy[k] <= 1000 for k in counts)
                                    or any(policy[k] is not False for k in false_flags)
                                    or inspection['recovery_required']):
                                raise ValueError()
                else:
                    if request['command'] in (*_REOPEN_COMMANDS,'maintain','canvas-auth') or len(line)>256 or set(request)!={'id','command'}:raise ValueError()
                    line.decode('ascii')  # Preserve the legacy ASCII framing contract.
                number=request['id'];last=number;command=request['command']
            except Exception:break
            if command=='canvas-auth':
                with auth_lock:
                    busy=len(auth_workers)>=4
                    if not busy:
                        task=threading.Thread(target=auth,args=(request,),daemon=True)
                        auth_workers.add(task);task.start()
                if busy:auth_reply(request,reason='busy')
                request=line=None  # Callback bytes stay only with the active worker.
            elif command in ('start',*_INSPECTION_COMMANDS,*_REOPEN_COMMANDS,'inspect-maintenance','maintain'):
                if not active.acquire(blocking=False):
                    if command in _REOPEN_COMMANDS:reopen_reply(number,False,'busy',command)
                    elif command in ('inspect-maintenance','maintain'):maintenance_reply(number,False,reason='busy',inspection=command=='inspect-maintenance')
                    elif command in _INSPECTION_COMMANDS:
                        inspection_reply(number, False, command, reason='busy')
                    else:reply(number,False,'busy')
                    continue
                pending=threading.Event()
                worker=threading.Thread(target=start,args=(number,pending,command,acknowledgement));worker.start()
            elif command=='status':reply(number,True)
            else:
                if pending is not None:pending.set()
                try:
                    if command=='close':runtime.close()
                    else:runtime.stop()
                    if worker is not None:worker.join()
                    reply(number,True)
                except Exception:reply(number,False,'cleanup-uncertain')
                if command=='close':break
    finally:
        if pending is not None:pending.set()
        try:runtime.close()
        finally:
            if worker is not None:worker.join()
            with auth_lock:remaining=list(auth_workers)
            for task in remaining:task.join(.75)


def make_runtime(config, *, storage_socket=None, pdf_socket=None, sms_socket_factory=None):
    endpoints = {"storage_socket": storage_socket}
    if pdf_socket is not None:
        endpoints["pdf_socket"] = pdf_socket
    if sms_socket_factory is not None:
        from .owned_runtime import _release_sms_pilot

        pin = _release_sms_pilot(Path(config["release"]), config["record_sha256"])
        if pin is None:
            raise ValueError("SMS pilot release binding is missing")
        endpoints.update(sms_enabled=True, sms_pilot_sha256=pin, sms_socket_factory=sms_socket_factory)
    return OwnedRuntime(config["release"], config["record_sha256"], config["state"], **endpoints)


def run(config, *, storage_socket=None, pdf_socket=None, sms_socket_factory=None):
    runtime = make_runtime(config, storage_socket=storage_socket, pdf_socket=pdf_socket,
                           sms_socket_factory=sms_socket_factory)
    serve(runtime, sys.stdin.buffer, sys.stdout.buffer)
