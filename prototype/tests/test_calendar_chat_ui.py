"""Actual page script routes selected calendar bytes without model startup."""
import json
from pathlib import Path
import subprocess
import unittest
from tests.test_chat_start import _DRIVER

SCRIPT=_DRIVER.split('(async()=>{')[0].replace('calls.push(b);','calls.push({...b,target:url});')+r'''
(async()=>{
 const p=await boot();
 const receipt={status:'attachment-stored',id:'calendar-id',filename:'synthetic.ics',eligible:true,kind:'calendar'};
 p.handlers['calendar-prepare']=()=>({status:'attachment-prepared',id:'calendar-id',filename:'synthetic.ics',kind:'calendar'});
 p.handlers.undefined=()=>receipt;
 p.run('pendingAttachment={basename:"synthetic.ics",chunks:["ORIGINAL\\r\\n"],kind:"calendar"}');
 await p.run('confirmAttachment()');
 const active=p.run('activeAttachment');
 p.handlers['calendar-candidates']=()=>({status:'calendar-candidates',coverage:'partial',unparsed:[{reason:'recurrence'}],attachment:receipt,batch_id:'batch',candidates:[{title:'Synthetic class',role:null,quote:'ORIGINAL',semantic:{dtstart:'20300101T150000Z',dtend:'20300101T160000Z',value_type:'date-time'}}]});
 p.run('modelState="failed"');p.get('chat-text').value='show calendar events';await p.run('sendChat({preventDefault(){}})');
 const text=p.get('chat-transcript').textContent;
 p.handlers['calendar-list']=()=>({status:'attachments',items:[receipt]});p.get('chat-text').value='show saved calendars';await p.run('sendChat({preventDefault(){}})');
 p.handlers['calendar-forget']=()=>({status:'attachment-forgotten'});await p.run('forgetAttachment(activeAttachment)');
 const late=await boot(),held=deferred();late.handlers['calendar-prepare']=()=>held.promise;
 late.run('pendingAttachment={basename:"synthetic.ics",chunks:["ORIGINAL"],kind:"calendar"}');
 const waiting=late.run('confirmAttachment()');await flush();await late.run('clearChat()');held.resolve({status:'attachment-prepared',id:'late',filename:'synthetic.ics'});await waiting;
 process.stdout.write(JSON.stringify({calls:p.calls,active,text,after:p.run('activeAttachment'),late:late.calls}));
})().catch(e=>{process.stderr.write(String(e.stack));process.exitCode=1;});
'''

class CalendarChatUITests(unittest.TestCase):
    def test_calendar_commit_read_forget_and_late_clear(self):
        result=subprocess.run(['node','-e',SCRIPT,str(Path(__file__).resolve().parents[1]/'ui'/'app.js')],capture_output=True,text=True,timeout=10)
        self.assertEqual(result.returncode,0,result.stderr)
        value=json.loads(result.stdout)
        uploads=[x for x in value['calls'] if x['target']=='/api/selected-calendar']
        self.assertEqual(len(uploads),1)
        self.assertEqual(uploads[0]['chunks'],['ORIGINAL\r\n'])
        self.assertTrue(uploads[0]['human_selected']);self.assertTrue(uploads[0]['acknowledged'])
        self.assertEqual(value['active']['kind'],'calendar')
        self.assertEqual([x.get('cmd') for x in value['calls']],['model-status','calendar-prepare',None,'calendar-candidates','calendar-list','calendar-forget'])
        self.assertIn('20300101T150000Z',value['text'])
        self.assertIn('Calendar subset coverage: partial',value['text'])
        self.assertIn('role awaiting review',value['text'])
        self.assertNotIn('possible obligation',value['text'])
        self.assertNotIn('No explicit time extracted',value['text'])
        self.assertIsNone(value['after'])
        self.assertFalse(any(x['target']=='/api/selected-calendar' for x in value['late']))
