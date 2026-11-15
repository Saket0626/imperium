"""Purpose-scoped mailbox header reader."""
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from email.header import decode_header
import json
import re
import unicodedata
from urllib.parse import urlencode

from .gmail_authorization import (EMAIL_SCOPE, _GoogleDesktopAuthorization, _GoogleHttpUnauthorized,
                                  _GoogleLoopback, _GmailLabelReviews, _json_request)

METADATA_SCOPE = 'https://www.googleapis.com/auth/gmail.metadata'
HOST = 'gmail.googleapis.com'
MESSAGES = '/gmail/v1/users/me/messages'
THREADS = '/gmail/v1/users/me/threads'
THREAD_LIMIT = 8
MESSAGE_ID = re.compile('[A-Za-z0-9_-]{1,128}')
PAGE_SIZE = 5
HEADERS = ('From', 'Subject')
LABELS = '/gmail/v1/users/me/labels'
LABEL_ID = re.compile(r'[A-Za-z0-9_-]{1,128}')
LABEL_LIMIT = 20
LABEL_CHOICES = 'gmail-label-choices-v1'
LABEL_PREVIEW = 'gmail-label-header-preview-v1'
SENT_PREVIEW = 'gmail-sent-header-preview-v1'
SENT_SCOPE = 'sent-thread-header-preview'


def _label_name(value):
    return (type(value) is str and value == value.strip() and
            1 <= len(value.encode('utf-8')) <= 120 and
            not any(unicodedata.category(char).startswith('C') for char in value))


def _user_labels(payload):
    rows = payload.get('labels')
    if set(payload) != {'labels'} or type(rows) is not list or len(rows) > 200:
        raise ValueError('label list')
    labels, seen, omitted = [], set(), False
    for row in rows:
        if (type(row) is not dict or type(row.get('id')) is not str
                or not LABEL_ID.fullmatch(row['id']) or row['id'] in seen
                or row.get('type') not in ('system', 'user')):
            raise ValueError('label item')
        seen.add(row['id'])
        if row['type'] == 'user':
            if row['id'] != 'INBOX' and _label_name(row.get('name')):
                labels.append((row['id'], row['name']))
            else:
                omitted = True
    counts = {}
    for _, name in labels:
        key = unicodedata.normalize('NFKC', name).casefold()
        counts[key] = counts.get(key, 0) + 1
    eligible = tuple((i, name) for i, name in labels
                     if counts[unicodedata.normalize('NFKC', name).casefold()] == 1)
    return eligible[:LABEL_LIMIT], omitted or len(eligible) != len(labels) or len(eligible) > LABEL_LIMIT


def check_label_choices(value):
    if (type(value) is not dict or set(value) != {'profile', 'ticket', 'names', 'limited'}
            or value['profile'] != LABEL_CHOICES or type(value['ticket']) is not str
            or not re.fullmatch('[a-f0-9]{32}', value['ticket'])
            or type(value['names']) is not list or len(value['names']) > LABEL_LIMIT
            or not all(_label_name(name) for name in value['names']) or type(value['limited']) is not bool):
        raise ValueError('label choices')
    return value



def inbox_page_route(label='INBOX'):
    if type(label) is not str or not LABEL_ID.fullmatch(label):
        raise ValueError('mail label identity')
    query = urlencode(dict(maxResults=PAGE_SIZE, labelIds=label, includeSpamTrash='false',
                           fields='messages(id),nextPageToken,resultSizeEstimate'))
    return MESSAGES + '?' + query


def inbox_header_route(identity):
    if type(identity) is not str or not MESSAGE_ID.fullmatch(identity):
        raise ValueError('mail item identity')
    query = urlencode(dict(format='metadata', metadataHeaders=HEADERS,
                           fields='id,internalDate,labelIds,payload(headers(name,value))'), doseq=True)
    return f'{MESSAGES}/{identity}?{query}'


def thread_header_route(identity, *, anchor=False):
    if type(identity) is not str or not MESSAGE_ID.fullmatch(identity):
        raise ValueError('mail item identity')
    fields = 'id,threadId,internalDate,labelIds,payload(headers(name,value))'
    if not anchor:
        fields = f'id,messages({fields})'
    query = urlencode(dict(format='metadata', metadataHeaders=HEADERS, fields=fields), doseq=True)
    return f'{MESSAGES if anchor else THREADS}/{identity}?{query}'


def thread_header(payload, identity, thread, *, label=None):
    if (type(payload) is not dict or set(payload) != {'id','threadId','internalDate','labelIds','payload'}
            or payload['threadId'] != thread or type(payload['payload']) is not dict
            or set(payload['payload']) != {'headers'}):
        raise ValueError('thread header envelope')
    fields = payload['payload']['headers']
    if type(fields) is not list or any(type(item) is not dict or set(item) != {'name','value'}
                                       or type(item['name']) is not str
                                       or item['name'].casefold() not in ('from','subject') for item in fields):
        raise ValueError('thread header fields')
    return inbox_header(payload, identity, label=label)


def _thread_mailbox_state(labels):
    membership = set(labels) & {'DRAFT', 'INBOX', 'SENT'}
    if 'DRAFT' in membership:
        if membership != {'DRAFT'}:
            raise ValueError('conflicting draft labels')
        return 'draft'
    if membership == {'INBOX', 'SENT'}:
        return 'sent-and-inbox'
    return {'SENT': 'sent', 'INBOX': 'inbox'}.get(next(iter(membership), None), 'other')


def thread_headers(payload, identity, anchor, *, anchor_label="INBOX"):
    if (type(payload) is not dict or set(payload) != {'id','messages'} or payload['id'] != identity
            or type(payload['messages']) is not list or not 1 <= len(payload['messages']) <= THREAD_LIMIT):
        raise ValueError('mail thread envelope')
    rows = {}
    for item in payload['messages']:
        item_id = item.get('id') if type(item) is dict else None
        if type(item_id) is not str or not MESSAGE_ID.fullmatch(item_id) or item_id in rows:
            raise ValueError('mail thread item')
        rows[item_id] = thread_header(item, item_id, identity, label=anchor_label if item_id == anchor['message_id'] else None)
    if rows.get(anchor['message_id']) != anchor:
        raise ValueError('mail thread anchor changed')
    for item in payload['messages']:
        rows[item['id']]['mailbox_state'] = _thread_mailbox_state(item['labelIds'])
    ordered = sorted(rows.values(), key=lambda row: (datetime.fromisoformat(row['internal_date']), row['message_id']))
    return dict(profile='gmail-thread-header-preview-v1', selected_message_id=anchor['message_id'],
                rows=ordered, scope='selected-thread-headers')


def inbox_page_ids(payload):
    if type(payload) is not dict:
        raise ValueError('mail page')
    token = payload.get('nextPageToken')
    if 'messages' in payload:
        rows = payload['messages']
    elif type(payload.get('resultSizeEstimate')) is int and payload['resultSizeEstimate'] == 0 and token is None:
        rows = []
    else:
        raise ValueError('mail page missing rows')
    if (type(rows) is not list or len(rows) > PAGE_SIZE or
            ('nextPageToken' in payload and (type(token) is not str or not 1 <= len(token) <= 2048))):
        raise ValueError('mail page')
    result = []
    for row in rows:
        identity = row.get('id') if type(row) is dict else None
        if type(identity) is not str or not MESSAGE_ID.fullmatch(identity) or identity in result:
            raise ValueError('mail page item')
        result.append(identity)
    return result, token is None


def display_header(value):
    """Decode bounded display text without treating headers as authority."""
    if type(value) is not str or not 1 <= len(value.encode('utf-8')) <= 1200:
        return None
    value = re.sub(r'\r\n[ \t]+', ' ', value)
    if any(unicodedata.category(char).startswith('C') for char in value):
        return None
    try:
        text = ''.join(part if isinstance(part, str) else part.decode(encoding or 'ascii', errors='strict')
                       for part, encoding in decode_header(value)).strip()
    except (ValueError, LookupError, TypeError):
        return None
    if not text or len(text.encode('utf-8')) > 400 or any(
            unicodedata.category(char).startswith('C') for char in text):
        return None
    return text


def inbox_header(payload, identity, label='INBOX'):
    if type(payload) is not dict or payload.get('id') != identity:
        raise ValueError('mail item identity')
    labels = payload.get('labelIds')
    if type(labels) is not list or any(type(label) is not str for label in labels):
        raise ValueError('mail labels')
    if (label is not None and label not in labels) or 'SPAM' in labels or 'TRASH' in labels:
        raise ValueError('mail item moved')
    stamp = payload.get('internalDate')
    if type(stamp) is not str or not re.fullmatch('[0-9]{1,14}', stamp):
        raise ValueError('mail internal date')
    received = datetime(1970, 1, 1, tzinfo=timezone.utc) + timedelta(milliseconds=int(stamp))
    content = payload.get('payload')
    fields = content.get('headers', []) if type(content) is dict else None
    if type(fields) is not list or len(fields) > 40:
        raise ValueError('mail headers')
    values = {name.casefold(): [] for name in HEADERS}
    for field in fields:
        if type(field) is not dict or type(field.get('name')) is not str:
            raise ValueError('mail header')
        name = field['name'].casefold()
        if name in values:
            values[name].append(field.get('value'))
    def present(name):
        return display_header(values[name][0]) if len(values[name]) == 1 else None
    return dict(message_id=identity, internal_date=received.isoformat(), from_header=present('from'),
                subject_header=present('subject'))


def check_thread_preview(value):
    if (type(value) is not dict or set(value) != {'profile','selected_message_id','rows','scope'}
            or value['profile'] != 'gmail-thread-header-preview-v1'
            or value['scope'] != 'selected-thread-headers'
            or type(value['rows']) is not list or not 1 <= len(value['rows']) <= THREAD_LIMIT):
        raise ValueError('thread preview')
    seen = set()
    previous = None
    for row in value['rows']:
        if type(row) is not dict or row.get('mailbox_state') not in ('sent', 'inbox', 'sent-and-inbox', 'draft', 'other'):
            raise ValueError('mail thread mailbox state')
        headers = {key: item for key, item in row.items() if key != 'mailbox_state'}
        instant = _check_header_row(headers, seen)
        key = (instant, row['message_id'])
        if previous is not None and key < previous:
            raise ValueError('thread preview order')
        previous = key
    if type(value['selected_message_id']) is not str or value['selected_message_id'] not in seen:
        raise ValueError('thread preview anchor')
    return value


def _check_header_row(row, seen):
    if (type(row) is not dict or set(row) != {'message_id','internal_date','from_header','subject_header'}
            or type(row['message_id']) is not str or not MESSAGE_ID.fullmatch(row['message_id'])
            or row['message_id'] in seen):
        raise ValueError('mail sample item')
    stamp = row['internal_date']
    if type(stamp) is not str or not stamp.endswith('+00:00'):
        raise ValueError('mail sample date')
    instant = datetime.fromisoformat(stamp)
    if instant.isoformat() != stamp or instant.utcoffset() != timedelta():
        raise ValueError('mail sample date')
    for field in ('from_header','subject_header'):
        text = row[field]
        if text is not None and (type(text) is not str or not 1 <= len(text.encode('utf-8')) <= 400
                or text != text.strip() or any(unicodedata.category(char).startswith('C') for char in text)):
            raise ValueError('mail sample header')
    seen.add(row['message_id'])
    return instant


def check_inbox_preview(value):
    selected = type(value) is dict and value.get('profile') == LABEL_PREVIEW
    fields = {'profile', 'rows', 'listed_count', 'omitted_count', 'page_complete', 'usable_complete', 'scope'}
    if selected:
        fields |= {'label_name'}
        if not _label_name(value.get('label_name')):
            raise ValueError('mail sample label')
    sent = type(value) is dict and value.get('profile') == SENT_PREVIEW
    profile = LABEL_PREVIEW if selected else SENT_PREVIEW if sent else 'gmail-inbox-header-preview-v1'
    scope = 'selected-label-header-preview' if selected else SENT_SCOPE if sent else 'inbox-header-preview'
    if (type(value) is not dict or set(value) != fields or value['profile'] != profile
            or value['scope'] != scope or type(value['listed_count']) is not int
            or type(value['omitted_count']) is not int or type(value['page_complete']) is not bool
            or type(value['rows']) is not list or not 0 <= value['omitted_count'] <= value['listed_count'] <= PAGE_SIZE
            or len(value['rows']) + value['omitted_count'] != value['listed_count']
            or value['usable_complete'] is not (value['page_complete'] and value['omitted_count'] == 0)):
        raise ValueError('mail sample envelope')
    seen = set()
    previous = None
    for row in value['rows']:
        instant = _check_header_row(row, seen)
        if previous is not None and instant > previous:
            raise ValueError('mail sample order')
        previous = instant
    return value


@contextmanager
def _mail_read(self, generation, subject, admitted, purpose, *, clear_label_choice=False):
    if not self._read_slot.acquire(blocking=False):
        raise ValueError('mail sample busy')
    try:
        deadline = self._clock() + 15
        with self._lock:
            account = self._account
        def require_current():
            if admitted(generation, subject, purpose) is not True:
                raise ValueError()
            with self._lock:
                if (type(generation) is not int or generation != self._generation or account is None
                        or account is not self._account or METADATA_SCOPE not in account.granted_scopes
                        or subject != account.subject
                        or self._clock() >= min(account.expires_at, deadline)):
                    raise ValueError()
        def get(route):
            require_current()
            try:
                return _json_request(self._connect, HOST, 'GET', route,
                                     headers={'Authorization': 'Bearer ' + account.access_token},
                                     before_request=require_current)
            except _GoogleHttpUnauthorized:
                with self._lock:
                    if self._generation == generation and self._account is account:
                        self._generation += 1
                        self._account = None
                        if clear_label_choice:
                            self._label_choice = None
                raise
        require_current()
        yield get, require_current, account
    except Exception:
        raise ValueError('mail sample unavailable') from None
    finally:
        self._read_slot.release()


def _sample(get, require_current, label, name=None):
    identities, page_complete = inbox_page_ids(get(inbox_page_route(label)))
    headers = []
    for identity in identities:
        require_current()
        try:
            headers.append(inbox_header(get(inbox_header_route(identity)), identity, label))
        except (ValueError, OSError):
            require_current()
    require_current()
    headers.sort(key=lambda row: datetime.fromisoformat(row['internal_date']), reverse=True)
    if name is not None:
        profile, scope = LABEL_PREVIEW, 'selected-label-header-preview'
    elif label == 'SENT':
        profile, scope = SENT_PREVIEW, SENT_SCOPE
    else:
        profile, scope = 'gmail-inbox-header-preview-v1', 'inbox-header-preview'
    result = dict(profile=profile, rows=headers, listed_count=len(identities),
                  omitted_count=len(identities)-len(headers), page_complete=page_complete,
                  usable_complete=page_complete and len(identities)==len(headers), scope=scope)
    if name is not None:
        result['label_name'] = name
    return check_inbox_preview(result)


class GmailInboxMetadataAuthorization(_GmailLabelReviews, _GoogleDesktopAuthorization):
    _scopes = ('openid', EMAIL_SCOPE, METADATA_SCOPE)
    _callback_path = '/gmail-metadata/oauth/callback'
    _allow_expired_reconnect = True
    _label = 'Gmail inbox metadata'

class GmailInboxMetadataLoopback(_GoogleLoopback):
    _authorization_type = GmailInboxMetadataAuthorization

