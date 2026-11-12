"""Local URL evidence only: no network/provider/action APIs are available."""
import base64
import dataclasses
import hashlib
import json
from pathlib import Path
import subprocess
import unittest
from unittest.mock import patch

from imperium.broker import SourceSnapshot, Rejected
from imperium.runtime import RuntimeFault
from imperium.source_links import source_links
from tests import test_upload_web as web_helpers
from tests.test_chat_start import _DRIVER


def snapshot(text, message=False, **changes):
    identity='11111111-1111-4111-8111-111111111111'
    if message:
        body=text.encode();content=json.dumps(dict(id='synthetic',threadId='synthetic',internalDate='1710000000000',
            payload=dict(mimeType='text/plain',body=dict(data=base64.urlsafe_b64encode(body).decode().rstrip('='),size=len(body))))).encode()
    else:content=text.encode()
    values=dict(source_id=('message:' if message else 'selected:')+identity,content=content,
        revision='selected-gmail-message-v1' if message else 'selected-text-v1',sha256=hashlib.sha256(content).hexdigest(),
        grant_id=('message-upload:' if message else 'upload:')+identity,generation=1,store_epoch='synthetic-epoch')
    values.update(changes);return SourceSnapshot(**values)


class SourceLinksTests(unittest.TestCase):
    def test_exact_utf8_text_and_decoded_message_citations_without_purpose_inference(self):
        text='SYNTHETIC café: registration may use https://testing.example/register\nThis does NOT confirm signup.'
        for message in (False,True):
            source=snapshot(text,message);result=source_links(source);row=result['links'][0]
            self.assertEqual(row['url'],'https://testing.example/register')
            self.assertEqual(row['complete_plain_context'],text)
            self.assertIn('unclassified',row['purpose']);self.assertEqual(result['effects'],[])
            citation=row['citation']
            if message:
                from imperium.gmail_citation import validate_gmail_citation
                self.assertEqual(validate_gmail_citation(source,citation,row['quote'])['status'],'gmail-citation')
            else:self.assertEqual(source.content[citation['start']:citation['end']],row['url'].encode())

    def test_unsupported_and_credential_like_tokens_never_rewritten_or_in_context(self):
        unsupported=['https://user:SECRET@testing.example/register','https://testing.example/register?token=SECRET',
            'https://testing.example/register#SECRET','http://testing.example/register','https://127.0.0.1/register',
            'https://localhost/register','https://testing.local/register','https://testing.example/%2fsecret',
            'https://testing.example\\evil','https://testing.example/register.', 'https://testing.example:80/register',
            'https://téśt.example/register','https://[::1]/register']
        for token in unsupported:
            with self.subTest(token=token):
                result=source_links(snapshot('https://testing.example/register\n'+token))
                self.assertEqual(len(result['links']),1);self.assertEqual(result['omitted_tokens'],1)
                self.assertIsNone(result['links'][0]['complete_plain_context'])
                self.assertNotIn('SECRET',json.dumps(result))

    def test_bounds_precede_hash_no_truncation_and_long_context_is_not_excerpted(self):
        source=snapshot('x'*16385)
        with patch('imperium.source_links.hashlib.sha256',side_effect=AssertionError('too early')):
            with self.assertRaisesRegex(RuntimeFault,'links-bounds'):source_links(source)
        with self.assertRaisesRegex(RuntimeFault,'links-count-bound'):
            source_links(snapshot('\n'.join(['https://testing.example/register']*11)))
        result=source_links(snapshot('x'*800+' https://testing.example/register'))
        self.assertIsNone(result['links'][0]['complete_plain_context'])
        self.assertEqual(source_links(snapshot('No literal URL here.'))['links'],[])

    def test_hash_partial_message_and_other_source_profiles_refuse(self):
        source=snapshot('https://testing.example/register')
        with self.assertRaisesRegex(RuntimeFault,'links-hash'):source_links(dataclasses.replace(source,sha256='0'*64))
        for source in [snapshot('x',revision='selected-calendar-v1'),snapshot('x',source_id=None)]:
            with self.assertRaisesRegex(RuntimeFault,'links-source-profile'):source_links(source)
        source=snapshot('https://testing.example/register',True)
        value=json.loads(source.content);del value['internalDate'];raw=json.dumps(value).encode()
        with self.assertRaisesRegex(RuntimeFault,'links-message-coverage'):
            source_links(dataclasses.replace(source,content=raw,sha256=hashlib.sha256(raw).hexdigest()))


class SourceLinksHTTPTests(unittest.TestCase):
    setUp=web_helpers.UploadHTTPTests.setUp
    tearDown=web_helpers.UploadHTTPTests.tearDown
    post=web_helpers.UploadHTTPTests.post
    raw=web_helpers.UploadHTTPTests.raw
    body=web_helpers.UploadHTTPTests.body

    def test_current_source_route_no_model_scope_or_side_effect_and_forget(self):
        body=self.body(['SYNTHETIC register at https://testing.example/register\nNot a signup receipt.'])
        self.assertEqual(self.raw(json.dumps(body))[0],200)
        request=dict(cmd='source-links',id=body['id'],kind='text')
        status,result=self.post(request)
        self.assertEqual(status,200);self.assertEqual(len(result['links']),1)
        self.assertEqual(self.post(dict(request,path='/not-read'))[0],400)
        self.assertEqual(self.post(dict(request,kind='canvas'))[1]['reason'],'links-source-profile')
        self.post(dict(cmd='attachment-forget',id=body['id']))
        self.assertEqual(self.post(request)[1]['reason'],'attachment-excluded')
        self.assertEqual(self.predictor.starts,0);self.assertEqual(self.server.broker.effects(),[])

    def test_cancel_and_forget_during_read_discard_success(self):
        for change in ('cancel','forget'):
            body=self.body(['https://testing.example/register']);self.raw(json.dumps(body))
            original=source_links
            def changed(snapshot):
                result=original(snapshot)
                if change=='cancel':self.server.uploads.cancel()
                else:self.server.uploads.forget(body['id'])
                return result
            with patch('imperium.source_links.source_links',side_effect=changed):
                with self.assertRaises((RuntimeFault,Rejected)):self.server.uploads.links(body['id'],'text')


class SourceLinksUITests(unittest.TestCase):
    def test_actual_script_uses_inert_model_less_read_and_discards_late_clear(self):
        payload=source_links(snapshot('SYNTHETIC https://testing.example/register\nNo signup is confirmed.'))
        driver=_DRIVER.split('(async()=>{')[0].replace('createElement(){return new El();}',
            'createElement(tag){const el=new El();el.tagName=tag;return el;}')
        script=driver+r'''
(async()=>{
 const payload=JSON.parse(process.argv[2]);const p=await boot();
 p.run('modelState="failed";activeAttachment={id:"source-id",filename:"Synthetic.txt",kind:"text"}');
 p.handlers['source-links']=()=>payload;p.get('chat-text').value='where do i register';await p.run('sendChat({preventDefault(){}})');
 const late=await boot(),hold=deferred();late.run('modelState="failed";activeAttachment={id:"source-id",filename:"Synthetic.txt",kind:"text"}');
 late.handlers['source-links']=()=>hold.promise;late.get('chat-text').value='show source links';const pending=late.run('sendChat({preventDefault(){}})');await flush();await late.run('clearChat()');hold.resolve(payload);await pending;
 const absent=await boot();absent.get('chat-text').value='where do i register';await absent.run('sendChat({preventDefault(){}})');
 const anchors=el=>(el.tagName==='a'?1:0)+el.children.reduce((n,child)=>n+anchors(child),0);
 process.stdout.write(JSON.stringify({calls:p.calls,text:p.get('chat-transcript').textContent,
  links:anchors(p.get('chat-transcript')),late:late.get('chat-transcript').textContent,absentCalls:absent.calls}));
})().catch(e=>{process.stderr.write(String(e.stack));process.exitCode=1;});'''
        root=Path(__file__).resolve().parents[1]
        result=subprocess.run(['node','-e',script,str(root/'ui/app.js'),json.dumps(payload)],capture_output=True,text=True,timeout=10)
        self.assertEqual(result.returncode,0,result.stderr);report=json.loads(result.stdout)
        self.assertEqual([x['cmd'] for x in report['calls']],['model-status','source-links'])
        self.assertIn('No signup is confirmed',report['text']);self.assertIn('unverified',report['text'])
        self.assertEqual(report['links'],0);self.assertNotIn('testing.example',report['late'])
        self.assertEqual([x['cmd'] for x in report['absentCalls']],['model-status'])


if __name__=='__main__':unittest.main()
