"""One acknowledged supplied Assignment JSON; no school account or path I/O."""
import hashlib
import unicodedata

from .selected_text import SelectedText, SelectedTextFault, _content
from .runtime import RuntimeFault
from .canvas_assignment import decode_canvas_assignment


def canvas_filename(filename):
    if (type(filename) is not str or '/' in filename or '\\' in filename
            or any(unicodedata.category(char) == 'Cc' for char in filename)):
        raise SelectedTextFault('filename')
    try:
        raw = filename.encode('utf-8')
    except UnicodeEncodeError:
        raise SelectedTextFault('encoding') from None
    if len(raw) > 120:
        raise SelectedTextFault('filename-bound')
    if not filename.lower().endswith('.json') or not filename[:-5].strip():
        raise SelectedTextFault('filename')
    return filename


def validate_canvas_upload(filename, chunks, human_selected):
    if human_selected is not True:
        raise SelectedTextFault('consent')
    name = canvas_filename(filename)
    content = _content(chunks)  # Existing16x1024UTF8B transfer profile, no truncation.
    result = decode_canvas_assignment(content)
    if result['status'] != 'canvas-assignment-snapshot':
        raise RuntimeFault('canvas-' + result['reason'])
    return SelectedText(name, content, hashlib.sha256(content).hexdigest(),
                        'caller-supplied Canvas Assignment JSON; requester and student applicability unverified, no school connection')


def validate_canvas_courses_upload(filename, chunks, human_selected):
    return _validate_resource_upload(filename, chunks, human_selected, 'canvas-courses')


def validate_canvas_roster_upload(filename, chunks, human_selected):
    return _validate_resource_upload(filename, chunks, human_selected, 'canvas-roster')


def _validate_resource_upload(filename, chunks, human_selected, kind):
    from .canvas_instructors import canvas_course_claims, canvas_roster_claims
    if human_selected is not True:
        raise SelectedTextFault('consent')
    name=canvas_filename(filename);content=_content(chunks)
    parser=canvas_course_claims if kind=='canvas-courses' else canvas_roster_claims
    result=parser(content)
    expected='canvas-course-claims' if kind=='canvas-courses' else 'canvas-roster-claims'
    if result['status'] != expected:raise RuntimeFault(kind+'-'+result['reason'])
    return SelectedText(name,content,hashlib.sha256(content).hexdigest(),
                        'caller-supplied '+kind+' JSON; identity, enrollment, applicability and deliverability unverified; no school connection')
