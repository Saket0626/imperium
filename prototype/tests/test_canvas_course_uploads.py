"""Supplied resource bytes and selected-upload authority stay separate."""
import hashlib,json,sqlite3,tempfile,unittest,uuid
from pathlib import Path
from imperium.broker import Broker,database
from imperium.canvas_instructors import canvas_roster_claims
from imperium.selected_canvas import validate_canvas_courses_upload,validate_canvas_roster_upload
from imperium.selected_uploads import SelectedUploads
from imperium.runtime import RuntimeFault
from imperium.selected_text import SelectedTextFault
from tools.state_schema import schema_digest
from tools.state_selected_history import require_selected_history


def resources():
    return [' { "id": 71, "name": "Accounting é" } ',
            '[ {"id":1,"course_id":"71","user_id":2,"type":"TeacherEnrollment"} ]',
            '[{"id":2,"name":"Synthetic teacher","email":"teacher@example.test"}]']

def wrapper(parts=None):
    return json.dumps(dict(profile='supplied-canvas-roster-v1',**dict(zip(
        ('course_json','enrollments_json','users_json'),resources() if parts is None else parts))),ensure_ascii=False).encode()

def chunks(raw):
    # Fixtures below are short, and the product's own chunk guard stays active.
    text=raw.decode();return [text[i:i+400] for i in range(0,len(text),400)]

class SuppliedCanvasUploadTests(unittest.TestCase):
    def test_roster_citations_bind_exact_raw_resource_strings_and_wrapper(self):
        raw=wrapper();r=canvas_roster_claims(raw);self.assertEqual(r['status'],'canvas-roster-claims')
        self.assertEqual(r['wrapper_sha256'],hashlib.sha256(raw).hexdigest());self.assertFalse(r['course_selected']);self.assertFalse(r['send_capable'])
        expected={name:hashlib.sha256(part.encode()).hexdigest() for name,part in zip(('course','enrollments','users'),resources())}
        self.assertEqual(r['resource_sha256'],expected)
        claim=r['claims']['teacher_enrollments'][0];self.assertEqual(claim['person']['email']['value'],'teacher@example.test')
        self.assertEqual(claim['person']['citations']['email']['resource_sha256'],expected['users'])
        self.assertIn('date-applicability',r['claims']['unresolved']);self.assertIn('contact-deliverability',r['claims']['unresolved'])
    def test_closed_wrapper_no_object_substitution_duplicate_or_private_echo(self):
        d=json.loads(wrapper());cases=[dict(d,extra='PRIVATE'),dict(d,course_json={'id':71}),dict(d,profile='other'),dict(d,users_json='PRIVATE')]
        for value in cases:
            with self.subTest(value=value):
                r=canvas_roster_claims(json.dumps(value).encode());self.assertEqual(r['status'],'refused');self.assertNotIn('PRIVATE',str(r))
        self.assertEqual(canvas_roster_claims(wrapper().replace(b'{',b'{"profile":"duplicate",',1))['status'],'refused')
    def test_foreign_enrollment_and_missing_email_do_not_borrow_contacts(self):
        parts=resources();parts[1]=parts[1].replace('"71"','"72"');self.assertEqual(canvas_roster_claims(wrapper(parts))['reason'],'course-mismatch')
        parts=resources();parts[2]='[{"id":2,"name":"Synthetic teacher"},{"id":3,"name":"Other","email":"other@example.test"}]'
        r=canvas_roster_claims(wrapper(parts));self.assertEqual(r['claims']['teacher_enrollments'][0]['person']['email'],{'state':'missing'})
    def test_upload_requires_explicit_selection_json_name_and_existing_whole_byte_bound(self):
        for parser,raw in ((validate_canvas_courses_upload,b'[{"id":71}]'),(validate_canvas_roster_upload,wrapper())):
            self.assertEqual(parser('chosen.json',chunks(raw),True).content,raw)
            for name,parts,selected in [('chosen.json',chunks(raw),False),('path/file.json',chunks(raw),True),('x.txt',chunks(raw),True),('x.json',['x'*1024]*17,True)]:
                with self.assertRaises((RuntimeFault,SelectedTextFault)):parser(name,parts,selected)
    def test_separate_kind_grants_history_and_forget_without_deleting_bytes(self):
        with tempfile.TemporaryDirectory(prefix='imperium-course-upload-') as folder:
            b=Broker(Path(folder)/'state')
            for kind,raw in [('canvas-courses',b'[{"id":71}]'),('canvas-roster',wrapper())]:
                store=SelectedUploads(b,kind);identity=str(uuid.uuid4());r=store.admit(identity,'chosen.json',chunks(raw),True,True)
                self.assertTrue(r['eligible']);self.assertEqual(r['kind'],kind)
                snapshot=b.source_snapshot(r['source_id']);self.assertEqual(snapshot.content,raw);self.assertEqual(snapshot.revision,'selected-'+kind+'-v1')
                with b.ownership():
                    db=sqlite3.connect(b.task_path.as_uri()+'?mode=ro',uri=True)
                    try:
                        db.execute('PRAGMA query_only=ON');db.execute('BEGIN')
                        self.assertGreaterEqual(require_selected_history(db,schema_digest(db))['selected_count'],1)
                    finally:db.rollback();db.close()
                store.forget(identity);self.assertFalse(store.receipt(identity)['eligible'])
                with b.ownership(),database(b.task_path) as db:
                    self.assertEqual(db.execute('SELECT content FROM sources WHERE id=?',(r['source_id'],)).fetchone()[0],raw)
    def test_replay_kind_identity_conflicts_and_acknowledgement_refuse(self):
        with tempfile.TemporaryDirectory(prefix='imperium-course-upload-') as folder:
            b=Broker(Path(folder)/'state');store=SelectedUploads(b,'canvas-courses');identity=str(uuid.uuid4());raw=b'[{"id":71}]'
            with self.assertRaises(RuntimeFault):store.admit(identity,'chosen.json',chunks(raw),True,False)
            first=store.admit(identity,'chosen.json',chunks(raw),True,True);again=store.admit(identity,'chosen.json',chunks(raw),True,True);self.assertTrue(again['idempotent']);self.assertEqual(first['sha256'],again['sha256'])
            with self.assertRaises(RuntimeFault):store.admit(identity,'chosen.json',chunks(b'[{"id":72}]'),True,True)

if __name__=='__main__':unittest.main()
