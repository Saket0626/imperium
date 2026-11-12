"""One explicitly supplied Gmail Message JSON snapshot; no account or path I/O."""
import hashlib
import unicodedata
from .selected_text import SelectedText, SelectedTextFault, _content
from .runtime import RuntimeFault


def message_filename(filename):
    if (type(filename) is not str or '/' in filename or '\\' in filename
            or any(unicodedata.category(c)=='Cc' for c in filename)):
        raise SelectedTextFault('filename')
    try: raw=filename.encode('utf-8')
    except UnicodeEncodeError: raise SelectedTextFault('encoding') from None
    if len(raw)>120: raise SelectedTextFault('filename-bound')
    if not filename.lower().endswith('.json') or not filename[:-5].strip():
        raise SelectedTextFault('filename')
    return filename


def validate_message_upload(filename,chunks,human_selected):
    if human_selected is not True:raise SelectedTextFault('consent')
    name=message_filename(filename)
    content=_content(chunks)  # Same 16 x 1024 UTF-8 byte transfer profile.
    from .gmail_message import decode_gmail_message
    result=decode_gmail_message(content)
    if result['status']!='gmail-message':raise RuntimeFault('message-'+result['reason'])
    return SelectedText(name,content,hashlib.sha256(content).hexdigest(),
        'caller-supplied Gmail Message resource JSON; unverified API claims, not an inbox connection')
