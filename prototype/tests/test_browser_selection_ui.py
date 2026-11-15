"""Actual chat script in isolated DOM, no browser/page/model/account."""
import json,subprocess,unittest
from pathlib import Path
from tests.test_chat_start import _DRIVER

SCRIPT=_DRIVER.split('(async()=>{')[0].replace('const context={','const context={crypto:require("node:crypto").webcrypto,').replace(
    'setTimeout(f){timers.push(f);}',
    'setTimeout(f){timers.push(f);return f;},clearTimeout(f){const i=timers.indexOf(f);if(i>=0)timers.splice(i,1);}',
)+r'''
const assert=require('node:assert/strict'),crypto=require('node:crypto');
const id='00000000-0000-4000-8000-000000000001';
const text='<script>UNTRUSTED_PAGE_CANARY</script> Synthetic syllabus';
const p={status:'browser-selection-preview',id,authority:'preview-only',packet:{version:1,kind:'browser-selection',text,source:{url:'https://canvas.example.test/course'},authority:'read-only-source',page:'unverified'}};
const r={status:'attachment-stored',id,filename:'browser-selection.txt',source_id:'selected:'+id,grant_id:'upload:'+id,sha256:crypto.createHash('sha256').update(text).digest('hex'),eligible:true,kind:'text'};
function button(page,label){const visit=e=>{if(e.textContent===label&&e.listeners.click)return e;for(const c of e.children){const got=visit(c);if(got)return got;}};return visit(page.get('chat-transcript'));}
(async()=>{
 const normal=await boot();normal.handlers['browser-selection-pending']=()=>p;normal.handlers['browser-selection-confirm']=()=>r;
 normal.run('modelState="error"');normal.get('chat-text').value='review browser selection';await normal.run('sendChat({preventDefault(){}})');
 assert.ok(normal.get('chat-transcript').textContent.includes(text));assert.equal(normal.calls.filter(c=>c.cmd==='browser-selection-confirm').length,0);
 const use=button(normal,'Use selected text');await use.listeners.click();await use.listeners.click();
 assert.equal(normal.calls.filter(c=>c.cmd==='browser-selection-confirm').length,1);assert.equal(normal.run('activeAttachment.id'),id);assert.equal(normal.run('attachmentBusy'),false);
 assert.ok(!normal.calls.some(c=>c.cmd==='model-start'||c.cmd==='agent-chat'));
 const late=await boot(),held=deferred();late.handlers['browser-selection-pending']=()=>held.promise;
 const pending=late.run('reviewBrowserSelection()');await flush();await late.run('clearChat()');held.resolve(p);await pending;
 assert.ok(!late.get('chat-transcript').textContent.includes('UNTRUSTED_PAGE_CANARY'));
 const clear=await boot(),commit=deferred();clear.handlers['browser-selection-pending']=()=>p;clear.handlers['browser-selection-confirm']=()=>commit.promise;
 await clear.run('reviewBrowserSelection()');const submitted=button(clear,'Use selected text').listeners.click();await flush();await clear.run('clearChat()');
 commit.resolve(r);await submitted;assert.equal(clear.run('activeAttachment'),null);assert.equal(clear.run('attachmentBusy'),false);
 const bad=await boot();bad.handlers['browser-selection-pending']=()=>p;bad.handlers['browser-selection-confirm']=()=>({...r,sha256:'f'.repeat(64)});
 await bad.run('reviewBrowserSelection()');await button(bad,'Use selected text').listeners.click();assert.equal(bad.run('activeAttachment'),null);assert.ok(bad.get('chat-transcript').textContent.includes('may already have committed'));
 const cancel=await boot();cancel.handlers['browser-selection-pending']=()=>p;await cancel.run('reviewBrowserSelection()');await button(cancel,'Cancel').listeners.click();
 assert.deepEqual(cancel.calls.find(c=>c.cmd==='browser-selection-cancel'),{cmd:'browser-selection-cancel',id});assert.ok(!cancel.calls.some(c=>c.cmd==='browser-selection-confirm'));
 const absent=await boot();absent.handlers['browser-selection-pending']=()=>({status:'browser-selection-unavailable'});await absent.run('reviewBrowserSelection()');assert.ok(absent.get('chat-transcript').textContent.includes('not connected'));
 const stale=await boot(),reply=deferred();stale.handlers['browser-selection-pending']=()=>p;stale.handlers['browser-selection-confirm']=()=>reply.promise;
 await stale.run('reviewBrowserSelection()');const old=button(stale,'Use selected text').listeners.click();await flush();await stale.run('clearChat()');
 stale.run('attachmentTicket++;attachmentBusy=true');reply.resolve(r);await old;assert.equal(stale.run('attachmentBusy'),true);
 const stopped=await boot();stopped.handlers['browser-selection-pending']=()=>p;await stopped.run('reviewBrowserSelection()');
 const staleUse=button(stopped,'Use selected text');await stopped.run('stopModel()');assert.equal(staleUse.disabled,true);await staleUse.listeners.click();assert.ok(!stopped.calls.some(c=>c.cmd==='browser-selection-confirm'));
 for (const mode of ["pending","shown","committed"]){
  const page=await boot(), entered=deferred(), held=deferred();
  const change=async()=>{
   await page.get("open-account-setup").listeners.click();
   await page.get("skip-account-setup").listeners.click();
  };
  page.handlers["browser-selection-pending"]=()=>{
   if(mode==="pending"){entered.resolve();return held.promise;}
   return p;
  };
  page.handlers["browser-selection-confirm"]=()=>{
   entered.resolve();return held.promise;
  };
  const work=page.run("reviewBrowserSelection({forProfessor:true})");
  if(mode==="pending"){
   await entered.promise;
   await change();
   held.resolve(p);
   await work;
   assert.doesNotMatch(page.get("chat-transcript").textContent,/UNTRUSTED_PAGE_CANARY/);
  }else{
   await work;
   const use=button(page,"Use selected text");
   assert.ok(use);
   if(mode==="shown"){
    await change();
    await use.listeners.click();
    assert.ok(!page.calls.some(q=>q.cmd==="browser-selection-confirm"));
   }else{
    const commit=use.listeners.click();
    await entered.promise;
    await change();
    held.resolve(r);
    await commit;
    assert.equal(page.run("activeAttachment"),null);
   }
   assert.equal(use.disabled,true);
  }
  assert.equal(page.run("attachmentBusy"),false);
  assert.equal(page.run("chatBusy"),false);
  page.handlers["browser-selection-pending"]=()=>p;
  page.handlers["browser-selection-confirm"]=()=>r;
  await page.run("reviewBrowserSelection({forProfessor:true})");
  const cards=page.get("chat-transcript").children;
  const currentUse=cards[cards.length-1].children.find(n=>n.textContent==="Use selected text");
  await currentUse.listeners.click();
  assert.equal(page.run("activeAttachment.id"),id);
 }
 for(const mode of ["web","empty","inactive","stale"]){
  const native=[];
  const bridge={messageHandlers:{canvasAssignment:{postMessage:async q=>{native.push(q);return {
   profile:"canvas-discover-courses-v1",course_clue:"ACCT",origin:"https://canvas.example.test",
   matches:[],coverage_complete:false};}}}};
  const page=mode==="web"?await boot():await boot(bridge,"canvas");
  const origin="https://canvas.example.test",generation=7;
  const statusCall={cmd:"browser-read-status"};
  const previewCall={cmd:"browser-selection-pending-current",origin,generation};
  page.handlers["browser-read-status"]=()=>({
   status:"browser-read-consent",scope:"selected-browser-text",authority:"local-consent-only",
   origin,generation,phase:mode==="inactive"?"expired":"active",remaining_seconds:mode==="inactive"?0:60});
  page.handlers["browser-selection-pending-current"]=()=>p;
  page.handlers["browser-selection-confirm"]=()=>r;
  page.get("chat-text").value="Email my ACCT professor that I will be late";
  await page.run("sendChat({preventDefault(){}})");
  const fallback=button(page,"Review selected browser text instead");
  const browserCalls=()=>page.calls.filter(c=>c.cmd.startsWith("browser-"));
  assert.ok(fallback);
  assert.deepEqual(browserCalls(),[]);
  if(mode==="stale")await page.run("clearChat()");
  await fallback.listeners.click();
  const use=button(page,"Use selected text");
  if(mode==="stale"||mode==="inactive"){
   assert.deepEqual(browserCalls(),mode==="stale"?[]:[statusCall]);
   assert.equal(use,undefined);
   continue;
  }
  assert.deepEqual(browserCalls(),[statusCall,previewCall]);
  await use.listeners.click();await use.listeners.click();
  assert.equal(page.run("activeAttachment.id"),id);
  assert.ok(page.get("chat-transcript").textContent.includes("Show contact addresses."));
  assert.deepEqual(browserCalls(),[statusCall,previewCall,
   {cmd:"browser-selection-confirm",id,human_confirmed:true,acknowledged:true}]);
  assert.ok(!page.calls.some(c=>/send|grant|contact|agent-chat|model-start/.test(c.cmd)));
  assert.deepEqual(JSON.parse(JSON.stringify(native)),mode==="web"?[]:[{course_clue:"ACCT"},{cancel:true}]);
 }
 process.stdout.write(JSON.stringify({scenarios:15,confirmCalls:normal.calls.filter(c=>c.cmd==='browser-selection-confirm').length,noModel:true}));
})().catch(e=>{process.stderr.write(String(e.stack));process.exitCode=1;});
'''
class BrowserSelectionUITests(unittest.TestCase):
 def test_preview_confirm_cancel_late_clear_and_source_witness(self):
  path=Path(__file__).resolve().parents[1]/'ui/app.js'
  result=subprocess.run(['node','-e',SCRIPT,str(path)],capture_output=True,text=True,timeout=10)
  self.assertEqual(result.returncode,0,result.stderr);self.assertEqual(json.loads(result.stdout)['scenarios'],15)
