"""Inert URL evidence from a complete bounded selected text/plain source.

No DNS, fetch, browser, classifier, registration inference or action authority.
This deliberately narrow display profile is not a general URL validator.
"""
import hashlib
import re
from urllib.parse import urlsplit

from .broker import SourceSnapshot
from .runtime import RuntimeFault

_TOKEN = re.compile(r'\bhttps?://[^\s<>"\']+', re.IGNORECASE)
_URL = re.compile(r'https://[A-Za-z0-9.:-]+(?:/[A-Za-z0-9/_~.-]*)?\Z', re.IGNORECASE)
_LABEL = re.compile(r'[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?\Z')
CAP = 16384


def _host(url):
    if len(url.encode('utf-8')) > 768 or not _URL.fullmatch(url):return None
    try:
        parts=urlsplit(url)
        host=parts.hostname
        if (parts.scheme!='https' or parts.username is not None or parts.password is not None
                or parts.port not in (None,443) or parts.query or parts.fragment or not host
                or len(host)>253 or host.endswith(('.local','.localhost','.internal'))):return None
        labels=host.split('.')
        if (len(labels)<2 or not labels[-1].isalpha() or len(labels[-1])<2
                or not all(_LABEL.fullmatch(label) for label in labels)):return None
        return host
    except ValueError:return None


def source_links(snapshot):
    if type(snapshot) is not SourceSnapshot or type(snapshot.content) is not bytes:
        raise RuntimeFault('links-source')
    if not 1<=len(snapshot.content)<=CAP:raise RuntimeFault('links-bounds')
    if type(snapshot.source_id) is not str or type(snapshot.revision) is not str:
        raise RuntimeFault('links-source-profile')
    if hashlib.sha256(snapshot.content).hexdigest()!=snapshot.sha256:raise RuntimeFault('links-hash')
    message=snapshot.revision=='selected-gmail-message-v1' and snapshot.source_id.startswith('message:')
    text=snapshot.revision=='selected-text-v1' and snapshot.source_id.startswith('selected:')
    if not (message or text):raise RuntimeFault('links-source-profile')
    if message:
        from .gmail_message import decode_gmail_message
        decoded=decode_gmail_message(snapshot.content)
        if decoded.get('status')!='gmail-message' or decoded.get('coverage')!='complete':
            raise RuntimeFault('links-message-coverage')
        units=decoded['texts']
    else:
        try:content=snapshot.content.decode('utf-8')
        except UnicodeError:raise RuntimeFault('links-encoding') from None
        units=[{'text':content,'path':None}]
    rows=[];omitted=0;seen=0
    for unit in units:
        content=unit['text']
        tokens=list(_TOKEN.finditer(content))
        context_ok=(len(content.encode('utf-8'))<=768 and all(
            _host(token.group()) is not None and not token.group().endswith(('.',',',';',':')) for token in tokens))
        for match in tokens:
            seen+=1
            if seen>10:raise RuntimeFault('links-count-bound')
            url=match.group();host=_host(url)
            # Punctuation can be part of a path. Never silently rewrite a URL.
            if host is None or url.endswith(('.',',',';',':')):
                omitted+=1;continue
            start=len(content[:match.start()].encode('utf-8'));end=start+len(url.encode('utf-8'))
            if message:
                from .gmail_citation import validate_gmail_citation
                citation=dict(basis='gmail-decoded-part-v1',source_id=snapshot.source_id,
                    revision=snapshot.revision,grant_generation=snapshot.generation,store_epoch=snapshot.store_epoch,
                    resource_sha256=snapshot.sha256,part_path=unit['path'],decoded_sha256=unit['decoded_sha256'],
                    quote_start=start,quote_end=end,offset_basis='decoded-utf8-bytes')
                if validate_gmail_citation(snapshot,citation,url)['status']!='gmail-citation':
                    raise RuntimeFault('links-citation')
            else:
                from .reviewed_obligations import validate_citation
                citation=dict(source_id=snapshot.source_id,revision=snapshot.revision,sha256=snapshot.sha256,
                    grant_generation=snapshot.generation,start=start,end=end,offset_basis='utf8-bytes')
                validate_citation(snapshot,citation,url)
            rows.append({'url':url,'host_claim':host,'quote':url,'citation':citation,
                'complete_plain_context':content if context_ok else None,
                'context_coverage':'complete plain unit' if context_ok else 'not displayed; long unit or unsupported URL token; read selected source',
                'purpose':'unclassified; registration purpose and ownership unverified'})
    return {'status':'source-link-evidence','profile':'inert-https-source-links-v1','links':rows,
        'omitted_tokens':omitted,'coverage':'only literal http(s) tokens in supplied plain text; not all links or obligations',
        'authority':'read-only supplied source; no destination validation, navigation or signup evidence',
        'source':dict(source_id=snapshot.source_id,revision=snapshot.revision,sha256=snapshot.sha256,
            grant_generation=snapshot.generation,store_epoch=snapshot.store_epoch),'effects':[]}
