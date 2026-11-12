"""Injected synthetic intake and real loopback HTTP; no browser/native read."""
import unittest
from imperium.browser_selection import BrowserSelectionFault
from imperium.browser_selection_inbox import BrowserSelectionInbox
from tests import test_web_chat as helpers
from tests.test_browser_selection import packet

class BrowserSelectionHTTPTests(unittest.TestCase):
 setUp=helpers.ChatHTTPTests.setUp
 tearDown=helpers.ChatHTTPTests.tearDown
 post=helpers.ChatHTTPTests.post
 def enable(self):
  self.granted=True;self.clock=100
  self.server.browser_selections=BrowserSelectionInbox(self.server.broker,'https://canvas.example.test',lambda origin:self.granted,lambda:self.clock)
  return self.server.browser_selections
 def test_default_disabled_closed_fields_and_no_packet_upload_route(self):
  self.assertEqual(self.post({'cmd':'browser-selection-pending'})[1]['status'],'browser-selection-unavailable')
  self.assertEqual(self.post({'cmd':'browser-selection-pending','packet':packet()})[0],400)
  self.assertEqual(self.post({'cmd':'browser-selection-offer','packet':packet()})[0],400)
  self.assertEqual(self.post({'cmd':'browser-selection-confirm','id':'x','human_confirmed':1,'acknowledged':True})[0],400)
  self.assertEqual(self.post({'cmd':'browser-selection-pending'},token='wrong')[0],403)
  self.assertEqual(self.server.broker.inspect_state()['grants'],[]);self.assertEqual(self.predictor.starts,0)
 def test_intake_preview_confirm_existing_text_chat_receipt_and_forget(self):
  inbox=self.enable();offered=inbox.offer(packet());p=self.post({'cmd':'browser-selection-pending'})[1]
  self.assertEqual(p['id'],offered['id']);self.assertEqual(p['packet'],packet());self.assertEqual(self.server.broker.inspect_state()['grants'],[])
  r=self.post({'cmd':'browser-selection-confirm','id':p['id'],'human_confirmed':True,'acknowledged':True})[1]
  self.assertTrue(r['eligible']);self.assertEqual(self.server.broker.source_snapshot(r['source_id']).content,packet()['text'].encode())
  self.assertEqual(self.post({'cmd':'attachment-list'})[1]['items'][0]['id'],r['id'])
  self.assertEqual(self.post({'cmd':'browser-selection-pending'})[1]['status'],'browser-selection-none')
  self.assertEqual(self.post({'cmd':'browser-selection-confirm','id':p['id'],'human_confirmed':True,'acknowledged':True})[1]['status'],'rejected')
  self.post({'cmd':'attachment-forget','id':r['id']});self.assertFalse(self.server.uploads.store.receipt(r['id'])['eligible'])
  self.assertEqual(self.predictor.starts,0);self.assertEqual(self.server.broker.effects(),[])
 def test_origin_and_grant_required_on_offer_poll_and_confirm(self):
  inbox=self.enable();wrong=packet();wrong['source']['url']='https://other.example.test/course'
  with self.assertRaises(BrowserSelectionFault):inbox.offer(wrong)
  self.granted=False
  with self.assertRaises(BrowserSelectionFault):inbox.offer(packet())
  self.granted=True;p=inbox.offer(packet());self.granted=False
  self.assertEqual(self.post({'cmd':'browser-selection-pending'})[1]['status'],'browser-selection-unavailable')
  self.assertEqual(self.post({'cmd':'browser-selection-confirm','id':p['id'],'human_confirmed':True,'acknowledged':True})[1]['status'],'rejected')
  self.assertEqual(self.server.broker.inspect_state()['sources'],[])
 def test_clear_stop_expiry_and_scoped_cancel_cannot_commit_or_cancel_new_preview(self):
  inbox=self.enable()
  for command in ['chat-clear','model-stop']:
   p=inbox.offer(packet());self.post({'cmd':command})
   self.assertEqual(self.post({'cmd':'browser-selection-confirm','id':p['id'],'human_confirmed':True,'acknowledged':True})[1]['status'],'rejected')
  old=inbox.offer(packet());new=inbox.offer(packet())
  self.assertEqual(self.post({'cmd':'browser-selection-cancel','id':old['id']})[1]['status'],'browser-selection-stale')
  self.assertEqual(self.post({'cmd':'browser-selection-pending'})[1]['id'],new['id'])
  self.assertEqual(self.post({'cmd':'browser-selection-cancel','id':new['id']})[1]['status'],'browser-selection-cancelled')
  inbox.offer(packet());self.clock=160
  self.assertEqual(self.post({'cmd':'browser-selection-pending'})[1]['status'],'browser-selection-none')
  self.assertEqual(self.server.broker.inspect_state()['sources'],[])
 def test_reentrant_grant_cancel_refuses_without_recursion_or_source(self):
  inbox=self.enable();calls=[]
  def grant(origin):calls.append(origin);inbox.cancel();return True
  inbox._has_grant=grant
  with self.assertRaises(BrowserSelectionFault):inbox.offer(packet())
  self.assertEqual(len(calls),1);self.assertEqual(self.server.broker.inspect_state()['sources'],[])
 def test_confirm_and_cancel_threads_linearize_without_partial_source(self):
  import threading
  inbox=self.enable();p=inbox.offer(packet());barrier=threading.Barrier(3);results=[]
  def confirm():
   barrier.wait()
   try:results.append(inbox.confirm(p['id'],True,True)['status'])
   except BrowserSelectionFault:results.append('refused')
  def cancel():barrier.wait();inbox.cancel(identity=p['id'])
  a=threading.Thread(target=confirm);b=threading.Thread(target=cancel);a.start();b.start();barrier.wait();a.join(3);b.join(3)
  self.assertFalse(a.is_alive() or b.is_alive());sources=self.server.broker.inspect_state()['sources']
  self.assertEqual(len(sources),1 if results==['attachment-stored'] else 0)
