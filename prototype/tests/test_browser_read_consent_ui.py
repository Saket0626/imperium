"""Execute actual chat JS in synthetic DOM; no OS or browser grant is issued."""
import json
from pathlib import Path
import subprocess
import unittest
from tests.test_chat_start import _DRIVER

PREFIX=_DRIVER.split('(async()=>{')[0].replace(
    'setTimeout(f){timers.push(f);}',
    'setTimeout(f){timers.push(f);return f;},clearTimeout(f){const i=timers.indexOf(f);if(i>=0)timers.splice(i,1);}')
SCRIPT=PREFIX+r'''
const assert=require('node:assert/strict');
const status=(phase='disabled',generation=0,origin='https://canvas.example.test')=>({status:'browser-read-consent',origin,scope:'selected-browser-text',phase,generation,remaining_seconds:phase==='active'?300:0,authority:'local-consent-only'});
function button(page,label){const visit=e=>{if(e.textContent===label&&e.listeners.click)return e;for(const c of e.children){const found=visit(c);if(found)return found;}};return visit(page.get('chat-transcript'));}
async function show(page){page.get('chat-text').value='allow selected browser text';await page.run('sendChat({preventDefault(){}})');}
(async()=>{
 const normal=await boot();normal.handlers['browser-read-status']=()=>status();normal.handlers['browser-read-issue']=b=>{assert.deepEqual(b,{cmd:'browser-read-issue',generation:0,human_confirmed:true,acknowledged:true});return status('active',2);};
 normal.run('modelState="error"');await show(normal);
 assert.equal(normal.calls.filter(c=>c.cmd==='browser-read-issue').length,0);
 assert.ok(normal.get('chat-transcript').textContent.includes('not Chrome, screen or account access'));
 const use=button(normal,'Enable for 5 minutes');await use.listeners.click();await use.listeners.click();
 assert.equal(normal.calls.filter(c=>c.cmd==='browser-read-issue').length,1);
 assert.ok(normal.get('chat-transcript').textContent.includes('Local preview permission enabled'));
 assert.ok(!normal.calls.some(c=>['model-start','agent-chat','browser-selection-confirm'].includes(c.cmd)));
 assert.equal(normal.run('chatBusy'),false);assert.equal(normal.run('activeAttachment'),null);

 const cancel=await boot();cancel.handlers['browser-read-status']=()=>status();await show(cancel);
 await button(cancel,'Cancel').listeners.click();await button(cancel,'Enable for 5 minutes').listeners.click();
 assert.equal(cancel.calls.filter(c=>c.cmd==='browser-read-issue').length,0);

 const revoke=await boot();revoke.handlers['browser-read-status']=()=>status('active',4);revoke.handlers['browser-read-revoke-current']=body=>{assert.deepEqual(body,{cmd:'browser-read-revoke-current',origin:'https://canvas.example.test',generation:4});return status('revoked',5);};
 await show(revoke);await button(revoke,'Revoke now').listeners.click();
 assert.equal(revoke.calls.filter(c=>c.cmd==='browser-read-revoke-current').length,1);assert.ok(revoke.get('chat-transcript').textContent.includes('Pending text was discarded'));

 for(const method of ['clearChat','stopModel']){
  const p=await boot();p.handlers['browser-read-status']=()=>status();await show(p);const old=button(p,'Enable for 5 minutes');
  await p.run(method+'()');assert.equal(old.disabled,true);await old.listeners.click();
  assert.equal(p.calls.filter(c=>c.cmd==='browser-read-issue').length,0);
 }

 const late=await boot(),pending=deferred();late.handlers['browser-read-status']=()=>pending.promise;
 const drawing=show(late);await flush();await late.run('clearChat()');pending.resolve(status('disabled',0,'https://STALE.example.test'));await drawing;
 assert.equal(button(late,'Enable for 5 minutes'),undefined);assert.ok(!late.get('chat-transcript').textContent.includes('STALE'));

 const stopped=await boot(),grant=deferred();stopped.handlers['browser-read-status']=()=>status();stopped.handlers['browser-read-issue']=()=>grant.promise;
 await show(stopped);const enabling=button(stopped,'Enable for 5 minutes').listeners.click();await flush();await stopped.run('stopModel()');
 stopped.run('chatTicket++;chatBusy=true');grant.resolve(status('active',2));await enabling;
 assert.equal(stopped.run('chatBusy'),true);assert.ok(!stopped.get('chat-transcript').textContent.includes('Local preview permission enabled'));

 const mismatch=await boot();mismatch.handlers['browser-read-status']=()=>status();mismatch.handlers['browser-read-issue']=()=>status('active',2,'https://other.example.test');
 await show(mismatch);await button(mismatch,'Enable for 5 minutes').listeners.click();
 assert.ok(mismatch.get('chat-transcript').textContent.includes('Permission could not be confirmed'));
 assert.ok(!mismatch.get('chat-transcript').textContent.includes('Local preview permission enabled'));

 for(const value of [{status:'browser-read-unavailable'},status('active',0,'http://canvas.example.test'),{...status(),generation:true},{...status('active'),remaining_seconds:0}]){
  const invalid=await boot();invalid.handlers['browser-read-status']=()=>value;await show(invalid);
  assert.equal(button(invalid,'Enable for 5 minutes'),undefined);assert.equal(invalid.calls.filter(c=>c.cmd==='browser-read-issue').length,0);
 }
 for(const method of ['clearChat','stopModel']){
  const p=await boot();p.handlers[method==='clearChat'?'chat-clear':'model-stop']=()=>({status:method==='clearChat'?'cleared':'off',browser_text_consent:'revoked'});
  await p.run(method+'()');assert.ok(p.get('chat-transcript').textContent.includes('permission was revoked'));assert.ok(p.get('chat-transcript').textContent.includes('Previously saved sources remain'));
 }
 process.stdout.write(JSON.stringify({scenarios:11,noModel:true,grantOnlyOnExplicitClick:true}));
})().catch(error=>{process.stderr.write(String(error.stack));process.exitCode=1;});
'''


class BrowserReadConsentUITests(unittest.TestCase):
    def test_single_chat_consent_disclosure_explicit_click_and_late_action_guards(self):
        script=Path(__file__).resolve().parents[1]/'ui/app.js'
        result=subprocess.run(['node','-e',SCRIPT,str(script)],capture_output=True,text=True,timeout=10)
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertEqual(json.loads(result.stdout)['scenarios'],11)
