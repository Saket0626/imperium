// Deterministic execution of the actual Studio reminder and voice wire
// control blocks, with a minimal DOM. This is not Chromium/render evidence.
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {fileURLToPath} from 'node:url';

const source = name => readFileSync(new URL(`../prototype/imperium/pilot/voice_lab/${name}`, import.meta.url), 'utf8');
const section = (text, start, end) => {
  const a = text.indexOf(start), b = text.indexOf(end, a);
  assert(a >= 0 && b > a, 'production section not found');
  return text.slice(a, b);
};

function fakeDOM() {
  class Element {
    constructor(kind='div', cls='', content='') {
      this.kind=kind; this.cls=cls; this.textContent=content; this.children=[];
      this.dataset={}; this.attributes={}; this.isConnected=true;
    }
    append(...children) { this.children.push(...children); }
    replaceChildren(...children) {
      for (const child of this.children) child.disconnect();
      this.children=children;
    }
    disconnect() { this.isConnected=false; this.children.forEach(child=>child.disconnect()); }
    setAttribute(k,v) { this.attributes[k]=v; }
    get childElementCount() { return this.children.length; }
  }
  const elements=new Map();
  const $=id=>{if(!elements.has(id))elements.set(id,new Element());return elements.get(id);};
  const node=(kind,cls,content)=>new Element(kind,cls,content);
  const text=(id,content)=>{$(id).textContent=content;};
  const button=(id,callback)=>{$(id).onclick=callback;};
  const descend=(item,predicate)=>[...(predicate(item)?[item]:[]),...item.children.flatMap(c=>descend(c,predicate))];
  return {$,node,text,button,descend};
}

export function run(studioSource, voiceSource) {
  const dom=fakeDOM();
  // Extract the actual reminder controls, not newly interleaved independent
  // provider/public panels whose DOM is outside this reminder-only fixture.
  const studioCode=section(studioSource,'  const reminderLabels=','  function nwsPublicForecastLive()')+
    section(studioSource,'  function syncReminderEntry()','  function calendarEntryLive()')+
    section(studioSource,"  button('studio-reminder-new'",'  function memoryLive()');
  const calls=[];
  const studio=new Function('dom','calls',`
    const {$,node,text,button}=dom;
    const formatDate=value=>String(value);
    let remindersEnabled=true,reminderRequest=value=>{calls.push({...value});return true;},reminderScope=-1,reminderAvailable=false;let reminderEntryPanel=null,reminderEntryBinding=null,reminderSeriesPanel=null;
    let ready=true,muted=false,ended=false,latestScope=0,dueReminders=[],savedReminders=[];
    let manageReminders=false,reminderOffset=0,reminderListPending=null,reminderMutation=null;
    ${studioCode}
    return {readReminderProjection,readReminderList,reminderResult,clearReminders,
      pending:()=>reminderMutation,seen:()=>({dueReminders,savedReminders}),changeScope:value=>{latestScope=value;}};
  `)(dom,calls);
  const action_id='a'.repeat(32),digest='b'.repeat(64);
  const exact={action_id,digest,text:'Exact workshop reminder <literal>',state:'due',due_at:100,
    due_recorded_at:101,notify_until:86500,snooze_revision:0,snoozed_until:null};
  const buttons=(area)=>dom.descend(dom.$(area),e=>e.kind==='button');
  const find=(area,label)=>buttons(area).find(e=>e.textContent===label);
  const content=(area)=>dom.descend(dom.$(area),()=>true).map(e=>e.textContent).join(' ');
  const projection=(rows,scope=0)=>studio.readReminderProjection({scope,notifications:rows});
  const result=(status,revision,minutes)=>studio.reminderResult({scope:0,action_id,digest,operation:'snooze',status,revision,minutes});
  projection([exact]);
  assert(find('studio-reminder-due','Snooze 10 min'));assert(find('studio-reminder-due','Snooze 1 hour'));
  const firstButton=find('studio-reminder-due','Snooze 10 min');firstButton.onclick();
  assert.deepEqual(calls.at(-1),{operation:'snooze',scope:0,action_id,digest,revision:0,minutes:10});
  result('snoozed',1,10);assert(studio.pending());assert.equal(studio.seen().dueReminders.length,1);
  result('snoozed',0,10);assert.equal(studio.pending(),null);assert.equal(studio.seen().dueReminders.length,0);
  // No client-side fabricated resume timestamp or audible/read receipt.
  assert(!content('studio-reminder-due').includes('701'));
  firstButton.onclick();assert.equal(calls.length,1);
  dom.$('studio-reminder-manage').onclick();
  assert.equal(calls.at(-1).operation,'list');
  studio.readReminderList({scope:0,offset:0,reminders:[{...exact,snooze_revision:1,snoozed_until:701}]});
  assert(content('studio-reminder-saved').includes('Snoozed'));
  assert(content('studio-reminder-saved').includes('701'));
  assert(!find('studio-reminder-saved','Snooze 10 min'));assert(find('studio-reminder-saved','Mark read'));
  projection([{...exact,snooze_revision:1}]);
  find('studio-reminder-due','Snooze 1 hour').onclick();
  assert.deepEqual(calls.at(-1),{operation:'snooze',scope:0,action_id,digest,revision:1,minutes:60});
  result('snoozed',0,10);assert(studio.pending());
  result('stale',1,60);assert.equal(studio.pending(),null);
  assert(content('studio-reminder-status').includes('changed'));
  studio.changeScope(2);projection(null,2);
  assert(dom.$('studio-reminders-panel').hidden);
  assert(!content('studio-reminder-saved').includes(exact.text));
  projection([{...exact,snooze_revision:-1},{...exact,snoozed_until:701}],2);
  assert.equal(studio.seen().dueReminders.length,0);

  const voiceCode=section(voiceSource,'window.VanceStudio?.setReminders?.(','function reminderEntryBinding()');
  const sent=[];
  const wire=new Function('sent',`
    let callback;const window={VanceStudio:{setReminders:value=>{callback=value;}}};
    let studioReminderAvailable=true,connected=true,closed=false,companyMuted=false,browserMute=false,priorityPending=null,companyScope=2;
    const send=value=>sent.push(value);
    ${voiceCode}
    return callback;
  `)(sent);
  const selection={operation:'snooze',scope:2,action_id,digest,revision:1,minutes:60};
  assert.equal(wire(selection),true);
  assert.deepEqual(sent.at(-1),{type:'studio-reminder-snooze',scope:2,action_id,digest,revision:1,minutes:60});
  for(const altered of [{minutes:15},{revision:-1},{scope:1},{digest:'bad'},{minutes:true},{operation:'approve'}])
    assert.equal(wire({...selection,...altered}),false);
  assert.equal(sent.length,1);
  // Other local controls still use their unchanged closed wire envelopes.
  assert.equal(wire({...selection,operation:'ack'}),true);
  assert.deepEqual(sent.at(-1),{type:'studio-reminder-ack',scope:2,action_id,digest});
  return {studio_controls:'passed',voice_wire:'passed',evidence:'production JS blocks with deterministic DOM stub; not browser rendering'};
}

if (process.argv[1] && fileURLToPath(import.meta.url) === process.argv[1])
  console.log(JSON.stringify(run(source('studio.js'),source('voice.js'))));
