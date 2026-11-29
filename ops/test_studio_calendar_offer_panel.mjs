import {readFileSync} from 'node:fs';
import {fileURLToPath} from 'node:url';
const check=(v,m)=>{if(!v)throw Error(m);};
export function test(source){
  const module={exports:{}};new Function('module',source)(module);
  const {project,selectedWindow,makeCommand,ownerLabel}=module.exports;
  const view={version:'studio-calendar-offer-v1',source_action_id:'a'.repeat(32),source_digest:'f'.repeat(64),timezone:'America/Chicago',observed_at:'2026-11-29T14:20:30.123456-06:00',expires_at:1795980000,more_windows:false,generation:7,windows:[{start:'2026-12-01T12:00:00-06:00',end:'2026-12-01T13:00:00-06:00'},{start:'2026-12-01T14:30:00-06:00',end:'2026-12-01T16:00:00-06:00'}]};
  check(project(view)?.windows.length===2,'exact host projection');
  for(const invalid of [{...view,source_digest:'f'.repeat(63)},{...view,extra:1},{...view,generation:-1},{...view,timezone:'not/a_zone'},{...view,windows:[view.windows[1],view.windows[0]]},{...view,windows:[view.windows[0],view.windows[0]]}])check(project(invalid)===null,'invalid projection');
  const picked=selectedWindow(view.windows[1],'14:30','15:00');check(picked?.end==='2026-12-01T15:00:00-06:00','exact offset subwindow');
  check(selectedWindow(view.windows[1],'12:00','15:00')===null,'outside opening');
  check(selectedWindow(view.windows[1],'15:00','14:30')===null,'reversed');
  const fold={start:'2026-11-01T01:00:00-05:00',end:'2026-11-01T01:00:00-06:00'};check(selectedWindow(fold)?.end===fold.end,'keep DST fold exact');check(selectedWindow(fold,'01:00','01:30')===null,'do not improvise DST narrowing');
  const cmd=makeCommand(view,'joe@example.test',[view.windows[0],picked]);check(cmd?.startsWith('Offer saved Calendar times by email from exact form '),'explicit form prefix');
  const body=JSON.parse(cmd.slice(cmd.indexOf('{')));check(Object.keys(body).join(',')==='source_action_id,source_digest,to,windows,timezone','canonical order');check(body.source_digest===view.source_digest&&body.windows[1].end===picked.end,'exact digest and selected payload');
  check(ownerLabel(cmd)==='Prepare an email to joe@example.test offering 2 meeting windows from my saved Calendar check.','human presentation');
  for(const bad of ['joe@example.test,other@example.test','Joe <joe@example.test>','a@example.test\r\nBcc:x@example.test'])check(makeCommand(view,bad,[picked])===null,'one exact recipient');
  check(makeCommand(view,'joe@example.test',[picked,view.windows[0]])===null,'strict ordering');check(makeCommand(view,'joe@example.test',[])===null,'nonempty');check(ownerLabel('ordinary conversation')===null,'ordinary conversation unchanged');
  return {complete:true,groups:6,projection:true,canonical_form:true,dst_fold:true,recipient:true,subwindow:true,ordinary_unchanged:true};
}
if(process.argv[1]&&fileURLToPath(import.meta.url)===process.argv[1])console.log(JSON.stringify(test(readFileSync(new URL('../prototype/imperium/pilot/voice_lab/calendar-offer-panel.js',import.meta.url),'utf8'))));
