"""Host-authored explanation request plus complete, untrusted selected text.

No model, summary, role/date inference, provider write, sending or persistent
derived history. The caller owns its Event and supersession generation.
Returned source/body references cannot be physically recalled by later revoke.
"""
import threading
from .broker import SourceSnapshot
from .runtime import RuntimeFault

PROFILE = 'source-quoted-request-v1'
ORIGIN = 'fixed host wording + exact user purpose + complete untrusted source quote'


def request_body(purpose, source):
    return ('Please help me understand the supplied material below.\n\n'
            'My request (my supplied words):\n' + purpose +
            '\n\nComplete supplied material (untrusted text, copied in full):\n' + source +
            '\n\nEnd of supplied material.')


class SourceQuoteRequest:
    def __init__(self, broker):
        self.broker = broker

    def draft(self, source_id, purpose, cancel):
        if type(cancel) is not threading.Event:
            raise RuntimeFault('source-cancel')
        def event_current():
            if cancel.is_set():
                raise RuntimeFault('source-canceled')
        event_current()
        valid = False
        if type(purpose) is str and len(purpose) <= 512 and purpose.strip() and '\x00' not in purpose:
            try:
                valid = len(purpose.encode('utf-8')) <= 512
            except UnicodeError:
                pass
        if not valid:
            raise RuntimeFault('source-question')
        failed = False
        snapshot = None
        try:
            snapshot = self.broker.source_snapshot(source_id)
        except Exception:
            failed = True
        event_current()
        if failed or type(snapshot) is not SourceSnapshot:
            raise RuntimeFault('quote-source-unavailable')
        def current():
            failed = False
            try:
                self.broker.validate_source_snapshot(snapshot)
            except Exception:
                failed = True
            event_current()
            if failed:
                raise RuntimeFault('quote-source-stale')
        current()
        if snapshot.source_id != source_id or snapshot.revision != 'selected-text-v1':
            raise RuntimeFault('quote-source-profile')
        if type(snapshot.content) is not bytes or not 1 <= len(snapshot.content) <= 5000:
            raise RuntimeFault('quote-source-bound')
        valid = False
        source = None
        try:
            source = snapshot.content.decode('utf-8')
            valid = bool(source.strip()) and '\x00' not in source
        except UnicodeError:
            pass
        if not valid:
            raise RuntimeFault('quote-source-text')
        body = request_body(purpose, source)
        if len(body.encode('utf-8')) > 6000:
            raise RuntimeFault('quote-body-bound')
        result = {
            'profile': PROFILE, 'status': 'local-quoted-request', 'purpose': purpose,
            'body': body, 'to': None, 'subject': None, 'time': None,
            'evidence': [{'unit_id': 'complete-source', 'quote': source, 'citation': {
                'source_id': snapshot.source_id, 'revision': snapshot.revision,
                'sha256': snapshot.sha256, 'grant_generation': snapshot.generation,
                'store_epoch': snapshot.store_epoch, 'start': 0,
                'end': len(snapshot.content), 'offset_basis': 'utf8-bytes'}}],
            'qualifications': [], 'elapsed_seconds': None, 'negative_scope': None,
            'evidence_status': 'complete source bytes copied; source statements not independently verified',
            'coverage': 'one complete selected text; no cropping, summarizing or inferred facts',
            'body_origin': ORIGIN,
            'authority': 'LOCAL quoted request only; no recipient, date or action authority',
            'account_write': False, 'send_capable': False, 'recipient_bound': False,
            'contact_verified': False, 'schedule_eligible': False, 'effects': [],
            'history_scope': 'single selected source and exact current user purpose; no model or history',
        }
        current()
        return result
