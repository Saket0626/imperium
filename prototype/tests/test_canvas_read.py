import dataclasses
import os
from pathlib import Path
import ssl
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch

from imperium.canvas_read import CanvasReadClient, CanvasReadFault, CanvasReadPage, _assignment_next_page, _assignment_search_text, _https_get

ORIGIN = 'https://school.example.edu'
TOKEN = 'SYNTHETIC_TOKEN_86~abc'


class CanvasReadTests(unittest.TestCase):
    def setUp(self):
        self.events = []
        self.allowed = True
        self.now = 1.0
        self.cancel = threading.Event()
        self.response = (200, 'application/json; charset=utf-8', None, b'{"id":71}')
        def current(origin, operation, path):
            self.events.append(('consent', origin, operation, path))
            return self.allowed
        def credential(origin):
            self.events.append(('credential', origin))
            return TOKEN
        def transport(origin, path, token, timeout):
            self.events.append(('GET', origin, path, token, timeout))
            return self.response
        self.current, self.credential, self.transport = current, credential, transport

    def client(self, **kw):
        args = dict(_transport=self.transport, _clock=lambda:self.now)
        args.update(kw)
        return CanvasReadClient(ORIGIN, self.current, self.credential, **args)

    def read(self, client=None, operation='course', course_id=71):
        return (client or self.client()).read(operation, course_id, cancel=self.cancel)

    def test_closed_get_paths_one_response_no_cookie_redirect_pagination_or_model(self):
        expected = {
            ('courses', None): '/api/v1/courses?enrollment_type=student&per_page=100',
            ('course', '71'): '/api/v1/courses/71',
            ('teacher-enrollments', 71): '/api/v1/courses/71/enrollments?type%5B%5D=TeacherEnrollment&per_page=100',
            ('teacher-users', 71): '/api/v1/courses/71/users?enrollment_type%5B%5D=teacher&per_page=100'}
        for (operation, identity), path in expected.items():
            self.events.clear()
            page = self.read(operation=operation, course_id=identity)
            self.assertIs(type(page), CanvasReadPage)
            self.assertEqual(page.request_path, path)
            self.assertEqual(page.content, self.response[3])
            self.assertIn('pagination', page.coverage)
            gets = [e for e in self.events if e[0]=='GET']
            self.assertEqual(gets, [('GET', ORIGIN, path, TOKEN, 5.0)])
            self.assertEqual(self.events[0], ('consent', ORIGIN, operation, path))
            self.assertNotIn(TOKEN, repr(page))
            with self.assertRaises(dataclasses.FrozenInstanceError):
                page.content = b'changed'

    def test_origin_configuration_refuses_unsafe_or_noncanonical_destinations(self):
        for origin in ['http://school.example.edu', ORIGIN+'/', ORIGIN+':443',
                       'https://user@school.example.edu', 'https://school.example.edu?x=1',
                       'https://School.example.edu', 'https://school.example.edu\n',
                       'https://127.0.0.1', 'https://localhost', 'https://[bad',
                       'https://éxample.edu', 'https://-bad.example.edu']:
            with self.subTest(origin=origin), self.assertRaises(CanvasReadFault):
                CanvasReadClient(origin, self.current, self.credential, _transport=self.transport)
        self.assertEqual(self.events, [])
        client = self.client()
        with self.assertRaises(AttributeError): client.origin = 'https://other.example.edu'
        self.assertEqual(client.origin, ORIGIN)

    def test_no_credential_or_io_without_exact_current_consent_and_event(self):
        for allowed in [False, 1, 'yes', None]:
            self.allowed = allowed
            self.events.clear()
            with self.assertRaisesRegex(CanvasReadFault, '^canvas-read-unavailable$'):
                self.read()
            self.assertFalse(any(e[0] in ('credential','GET') for e in self.events))
        for event in [None, True, object()]:
            with self.assertRaises(CanvasReadFault):
                self.client().read('course', 71, cancel=event)
        self.cancel.set()
        self.events.clear()
        with self.assertRaises(CanvasReadFault):
            self.read()
        self.assertEqual(self.events, [])

    def test_predicate_can_restrict_exact_course_path_before_credential(self):
        client = self.client()
        client._current = lambda origin,op,path: origin==ORIGIN and op=='course' and path=='/api/v1/courses/71'
        self.assertEqual(self.read(client).request_path,'/api/v1/courses/71')
        self.events.clear()
        with self.assertRaises(CanvasReadFault): self.read(client,course_id=72)
        self.assertEqual(self.events,[])

    def test_no_arbitrary_url_method_query_or_id_coercion(self):
        for op, identity in [('send',71),('/api/v1/users',71),('course',True),
                             ('course','71/../users'),('course','071'),
                             ('course',0),('course',2**63),('courses',71)]:
            with self.subTest(op=op,identity=identity), self.assertRaises(CanvasReadFault):
                self.read(operation=op,course_id=identity)
        self.assertEqual(self.events, [])

    def test_cancel_or_revoke_during_credential_prevents_transport(self):
        for stop in [lambda:self.cancel.set(),lambda:setattr(self,'allowed',False)]:
            self.cancel.clear(); self.allowed=True; self.events.clear()
            def credential(origin):
                stop()
                return TOKEN
            client = CanvasReadClient(ORIGIN,self.current,credential,_transport=self.transport)
            with self.assertRaises(CanvasReadFault):
                self.read(client)
            self.assertFalse(any(e[0]=='GET' for e in self.events))

    def test_after_dispatch_cancel_revoke_close_discards_without_retry(self):
        for action in ['cancel','revoke','close']:
            self.cancel.clear();self.allowed=True;self.events.clear()
            client = self.client()
            def transport(*args):
                self.events.append(('dispatched',))
                if action=='cancel': self.cancel.set()
                elif action=='revoke': self.allowed=False
                else: client.close()
                return self.response
            client._transport=transport
            with self.assertRaises(CanvasReadFault): self.read(client)
            self.assertEqual(self.events.count(('dispatched',)),1)

    def test_final_consent_clock_callback_cancel_or_close_wins(self):
        for callback in ['consent','clock']:
            self.cancel.clear();self.events.clear()
            counts={'clock':0,'consent':0}
            client=self.client()
            def current(origin,operation,path):
                counts['consent']+=1
                if callback=='consent' and counts['consent']==4: client.close()
                return True
            def clock():
                counts['clock']+=1
                if callback=='clock' and counts['clock']==5: self.cancel.set()
                return 1.0
            client._current=current;client._clock=clock
            with self.assertRaises(CanvasReadFault): self.read(client)

    def test_deadline_includes_credential_and_late_transport_no_physical_abort_claim(self):
        for stage in ['credential','transport']:
            self.now=1.0;self.events.clear()
            client=self.client()
            if stage=='credential':
                def credential(origin): self.now=6.0;return TOKEN
                client._credential=credential
            else:
                def transport(*args): self.now=6.0;return self.response
                client._transport=transport
            with self.assertRaises(CanvasReadFault):self.read(client)
            if stage=='credential':self.assertFalse(any(e[0]=='GET' for e in self.events))
        client=self.client(_clock=iter([2.0,1.0]).__next__)
        with self.assertRaises(CanvasReadFault):self.read(client)

    def test_malformed_status_encoding_type_size_and_redirect_refuse(self):
        for response in [(302,'application/json',None,b'{}'),(401,'application/json',None,b'SECRET'),
                         (True,'application/json',None,b'{}'),[200,'application/json',None,b'{}'],
                         (200,'text/html',None,b'{}'),(200,'application/json','gzip',b'{}'),
                         (200,'application/json',None,b''),(200,'application/json',None,b' '*65537),
                         (200,'application/json',None,'{}')]:
            self.response=response
            with self.subTest(response=str(response)[:60]),self.assertRaises(CanvasReadFault):self.read()
        self.response=(200,'application/json',None,b' '*65536)
        self.assertEqual(len(self.read().content),65536) # JSON parsing belongs to evidence adapter.

    def test_rate_limit_does_not_read_error_content_or_retry(self):
        calls = []
        response = Mock(status=429)
        response.getheader.return_value = None
        connection = Mock()
        connection.getresponse.return_value = response

        def transport(origin, path, token, timeout):
            calls.append((origin, path))
            return _https_get(origin, path, token, timeout)

        with patch('imperium.canvas_read.http.client.HTTPSConnection', return_value=connection):
            with self.assertRaisesRegex(CanvasReadFault, '^canvas-read-unavailable$'):
                self.read(self.client(_transport=transport))
        self.assertEqual(calls, [(ORIGIN, '/api/v1/courses/71')])
        connection.request.assert_called_once()
        connection.close.assert_called_once()
        response.read.assert_not_called()

    def test_private_callback_credential_and_transport_errors_are_opaque_no_chain(self):
        for stage in ['_current','_credential','_transport','_clock']:
            client=self.client()
            def fail(*args):raise RuntimeError('PRIVATE_CANARY '+TOKEN)
            setattr(client,stage,fail)
            try:self.read(client)
            except CanvasReadFault as error:
                self.assertEqual(str(error),'canvas-read-unavailable')
                self.assertIsNone(error.__context__)
                self.assertIsNone(error.__cause__)
            else:self.fail('must refuse')
        for token in ['', 'bad\r\nCookie: value','token space','x'*4097,object()]:
            client=self.client();client._credential=lambda origin:token
            with self.assertRaises(CanvasReadFault):self.read(client)

    def test_single_active_read_reentrant_or_threaded_busy_close_is_terminal(self):
        entered,release=threading.Event(),threading.Event()
        client=self.client()
        def transport(*args):entered.set();self.assertTrue(release.wait(2));return self.response
        client._transport=transport
        outcomes=[]
        def run():
            try:outcomes.append(self.read(client))
            except CanvasReadFault:outcomes.append('refused')
        thread=threading.Thread(target=run);thread.start()
        self.assertTrue(entered.wait(2))
        with self.assertRaisesRegex(CanvasReadFault,'canvas-busy'):
            client.read('course',71,cancel=threading.Event())
        client.close();release.set();thread.join(2)
        self.assertFalse(thread.is_alive());self.assertEqual(outcomes,['refused'])
        with self.assertRaises(CanvasReadFault):client.read('course',71,cancel=threading.Event())

    def test_assignment_continuation_is_bounded_to_exact_collection(self):
        collection = '/api/v1/courses/82/assignments'
        path = collection + '?per_page=10'
        target = ORIGIN + collection

        def link(url):
            return '<' + url + '>; rel="next"'

        valid = link(target + '?page=opaque_2&per_page=10')
        current = '<' + ORIGIN + path + '>; rel="current"'
        self.assertEqual(_assignment_next_page(ORIGIN, path, current + ', ' + valid), 'opaque_2')
        for header in (
            valid + ', ' + valid,
            link(target + '?page=1&per_page=10'),
            link(target + '?page=2&per_page=11'),
            link(target + '?page=2&per_page=10&access_token=CANARY'),
            link(target + '?page=2&per_page=10#fragment'),
            link(target + '?page=%32&per_page=10'),
            link(target.replace('/82/', '/83/') + '?page=2&per_page=10'),
            link(target.replace('school.', 'other.') + '?page=2&per_page=10'),
            link(target.replace('https://', 'http://') + '?page=2&per_page=10'),
            link(target.replace('https://', 'https://user@') + '?page=2&per_page=10'),
            link(target + '?page=' + 'a' * 97 + '&per_page=10'),
        ):
            with self.subTest(header=header):
                self.assertIsNone(_assignment_next_page(ORIGIN, path, header))
        self.assertIsNone(_assignment_next_page(ORIGIN, path + '&page=opaque_2', valid))
        self.assertIsNone(_assignment_next_page(ORIGIN, '/api/v1/courses/82', valid))

    def test_assignment_continuation_preserves_the_approved_search(self):
        for title in ('Bad\nlabel', 'Bad\u2028label', 'Bad\u2029label', 'Bad\u202elabel', ' Budget'):
            with self.subTest(title=title):
                self.assertFalse(_assignment_search_text(title))
        collection = '/api/v1/courses/82/assignments'
        path = collection + '?per_page=10&search_term=Budget%20%26%20cost'
        target = ORIGIN + collection

        def page(query):
            return _assignment_next_page(ORIGIN, path, '<' + target + '?' + query + '>; rel="next"')

        self.assertEqual(page('search_term=Budget+%26+cost&page=2&per_page=10'), '2')
        for query in (
            'page=2&per_page=10',
            'search_term=Other&page=2&per_page=10',
            'search_term=Budget+%26+cost&search_term=Other&page=2&per_page=10',
            'search_term=Budget+%26+cost&page=2&per_page=10&include%5B%5D=submission',
            'search_term=Budget+%26+cost&page=2&per_page=10#other',
        ):
            with self.subTest(query=query):
                self.assertIsNone(page(query))

    def test_default_https_transport_verified_tls_fixed_get_headers_and_body_cap(self):
        seen={}
        class Response:
            status=200
            def read(self,size):seen['read']=size;return b'{}'
            def getheader(self,name):return {'Content-Type':'application/json'}.get(name)
        class Connection:
            def __init__(self,host,**kw):seen.update(host=host,**kw)
            def request(self,method,path,headers):seen.update(method=method,path=path,headers=headers)
            def getresponse(self):return Response()
            def close(self):seen['closed']=True
        with patch('imperium.canvas_read.http.client.HTTPSConnection',Connection):
            result=_https_get(ORIGIN,'/api/v1/courses/71',TOKEN,2.0)
        self.assertEqual(result,(200,'application/json',None,b'{}'))
        self.assertEqual(seen['host'],'school.example.edu');self.assertEqual(seen['port'],443)
        self.assertEqual(seen['method'],'GET');self.assertEqual(seen['read'],65537)
        self.assertEqual(seen['headers'],{'Authorization':'Bearer '+TOKEN,'Accept':'application/json','Accept-Encoding':'identity'})
        self.assertIs(seen['context'].check_hostname,True)
        self.assertEqual(seen['context'].verify_mode,ssl.CERT_REQUIRED)
        self.assertGreaterEqual(seen['context'].minimum_version,ssl.TLSVersion.TLSv1_2)
        for name in ('VERIFY_X509_PARTIAL_CHAIN','VERIFY_X509_STRICT'):
            flag=getattr(ssl,name,0)
            self.assertEqual(seen['context'].verify_flags & flag,flag)
        self.assertTrue(seen['closed'])

    def test_no_ambient_tls_keylog_file_created(self):
        class Response:
            status=200
            def read(self,size):return b'{}'
            def getheader(self,name):return {'Content-Type':'application/json'}.get(name)
        class Connection:
            def __init__(self,*args,**kw):pass
            def request(self,*args,**kw):pass
            def getresponse(self):return Response()
            def close(self):pass
        with tempfile.TemporaryDirectory() as folder:
            log=Path(folder)/'test-only-keylog'
            with patch.dict(os.environ,{'SSLKEYLOGFILE':str(log)}), patch('imperium.canvas_read.http.client.HTTPSConnection',Connection):
                _https_get(ORIGIN,'/api/v1/courses/71',TOKEN,2.0)
            self.assertFalse(log.exists(),'transport must not create TLS key logs from ambient environment')


if __name__=='__main__':unittest.main()
