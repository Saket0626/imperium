/* Exact literal reader controller under fake local speech, DOM and ownership. */
import {readFileSync} from 'node:fs';
import {fileURLToPath} from 'node:url';
export function run(source){
  let checks=0;const check=(v,m)=>{if(!v)throw Error(m);checks++;};
  const docEvents={},winEvents={},speechEvents={};
  const local={voiceURI:'local-a',name:'Installed A',lang:'en-US',localService:true},
    alternate={voiceURI:'local-b',name:'Installed B',lang:'fr-FR',localService:true},
    remote={voiceURI:'remote',name:'Remote',lang:'en-US',localService:false};
  let voices=[local,alternate,remote],binding=null,owner=null,busy=false,denyClaim=false,claimCount=0,releaseCount=0,cancelCount=0,serial=0,chunkMode='normal',throwSpeak=false;
  const utterances=[],jobs=new Map();
  class Element{
    constructor(tag){this.tag=tag;this.children=[];this.events={};this.attrs={};this.hidden=false;this.disabled=false;this.open=false;this.value='';this._text='';}
    set textContent(v){this._text=String(v);this.children=[];}get textContent(){return this._text+this.children.map(e=>e.textContent).join(' ');}
    append(...e){this.children.push(...e);}replaceChildren(...e){this._text='';this.children=e;}
    setAttribute(k,v){this.attrs[k]=String(v);}addEventListener(k,f){this.events[k]=f;}
    click(){if(!this.disabled)this.events.click?.({preventDefault(){}});}
    focus(){document.activeElement=this;}set innerHTML(_){throw Error('unsafe markup');}
  }
  const document={hidden:false,visibilityState:'visible',activeElement:null,createElement:t=>new Element(t),addEventListener:(k,f)=>docEvents[k]=f};
  const window={addEventListener:(k,f)=>winEvents[k]=f};
  // Browser native TextEncoder is used in production; this exact length-only
  // fixture counts Unicode UTF-8 bytes without introducing a Node dependency.
  class Encoder{encode(s){return {length:Array.from(s).reduce((n,c)=>{const p=c.codePointAt(0);return n+(p<128?1:p<2048?2:p<65536?3:4);},0)};}}
  new Function('window','document','TextEncoder',source)(window,document,Encoder);
  const speech={speak(u){if(throwSpeak)throw Error('speak');utterances.push(u);},cancel(){cancelCount++;},addEventListener(k,f){speechEvents[k]=f;}};
  const root=new Element('details'),api=window.VanceLiteralReader.mount(root,{
    binding:()=>binding,installed:()=>voices,preferred:()=>local.voiceURI,idle:()=>!busy&&!owner,
    claim:t=>{claimCount++;if(denyClaim||busy||owner)return false;owner=t;return true;},
    owns:t=>owner===t,release:t=>{if(owner===t){owner=null;releaseCount++;}},
    speech,utterance:text=>({text}),chunk:text=>{
      if(chunkMode==='rewrite')return [text+' extra'];
      if(chunkMode==='long')return [text];
      if(chunkMode==='two')return [text.slice(0,8),text.slice(8)];
      const p=Array.from(text),out=[];for(let i=0;i<p.length;i+=180)out.push(p.slice(i,i+180).join(''));return out;},
    schedule:(f,ms)=>{const id=++serial;jobs.set(id,{f,ms});return id;},cancel:id=>jobs.delete(id)
  });
  const all=e=>[e,...e.children.flatMap(all)],id=n=>all(root).find(e=>e.id==='literal-reader-'+n);
  const set=b=>{binding=b;api.sync();},open=()=>{root.open=true;root.events.toggle();};
  const field=text=>{id('text').value=text;id('text').events.input();};
  const choose=v=>{id('voice').value=v;id('voice').events.change();};
  const rate=v=>{id('pace').value=v;id('pace').events.change();};
  const read=()=>id('read').click(),last=()=>utterances.at(-1);
  const empty=()=>!id('text').value&&!id('status').textContent&&id('stop').disabled&&!jobs.size;
  const base={scope:2,generation:4,context:'normal'};
  check(root.hidden&&empty(),'unbound');set({...base,extra:true});check(root.hidden,'malformed binding');
  set({...base,context:'drycrew'});check(root.hidden,'wrong context');set(base);check(!root.hidden&&!root.open&&empty(),'closed eligible');
  open();check(id('voice').children.map(e=>e.value).join(',')===',local-a,local-b','strict local voices');
  check(id('voice').value==='local-a'&&id('read').disabled,'empty no autoplay');field('Literal <tag>\nSecond line.');
  choose('remote');check(id('read').disabled,'forged remote');choose('local-b');rate('0.85');busy=true;api.sync();check(id('read').disabled,'busy');busy=false;api.sync();
  check(!id('read').disabled&&!utterances.length&&!claimCount,'paste never speaks');
  for(const bad of ['x\x00y','x\r\ny','\ud800','😀'.repeat(1201),'  ']){field(bad);check(id('read').disabled,'invalid literal');}
  field('😀'.repeat(1200));check(!id('read').disabled,'max codepoint/bytes');
  field('Literal <tag>\nSecond line.');chunkMode='rewrite';read();check(!owner&&!utterances.length&&id('status').textContent.includes('cannot be read'),'literal transformation refused');
  field('x'.repeat(181));chunkMode='long';read();check(!owner&&!utterances.length,'oversize utterance refused');
  field('Literal <tag>\nSecond line.');chunkMode='two';denyClaim=true;read();check(!owner&&!utterances.length&&id('status').textContent.includes('busy'),'claim denied');denyClaim=false;
  read();const ticket=owner,one=last(),staleEnd=one.onend;
  check(!!ticket&&!Object.values(ticket).includes(id('text').value)&&one.text==='Literal '&&one.voice===alternate&&one.rate===.85&&jobs.size===1,'exact local owned first piece no literal host ticket');
  check([...jobs.values()][0].ms===6000&&id('stop').disabled===false,'bounded start watchdog');one.onstart();check(id('status').textContent.includes('part 1 of 2')&&[...jobs.values()][0].ms===45000,'system start event and completion watchdog');
  one.onend();const two=last();check(two!==one&&one.text+two.text===id('text').value&&two.voice===alternate,'serial literal chunks');staleEnd();check(last()===two&&jobs.size===1,'late chunk callback ignored');
  two.onstart();two.onend();check(!owner&&!jobs.size&&releaseCount===1&&id('status').textContent.includes('reported complete')&&id('status').textContent.includes('Hearing is not verified'),'honest complete');
  chunkMode='normal';field('Keep this text');read();const prior=last().onend,oldTicket=owner;id('stop').click();check(!owner&&id('text').value==='Keep this text'&&cancelCount===1,'explicit stop retains editor only');
  read();const fresh=last();prior();check(last()===fresh&&owner!==oldTicket,'stale stop cannot alter new read');
  check(!api.hostStop(oldTicket)&&cancelCount===1,'stale host stop no cancel');const currentTicket=owner;owner=null;check(api.hostStop(currentTicket)&&empty()&&cancelCount===2,'exact existing host stop clears/cancels');
  field('Voice removal');choose('local-b');read();voices=[local,remote];speechEvents.voiceschanged();check(!owner&&id('status').textContent.includes('no remote fallback')&&cancelCount===3,'voice removed no remote fallback');
  voices=[remote];speechEvents.voiceschanged();check(id('read').disabled&&id('availability').textContent.includes('No installed local'),'remote-only unavailable');
  voices=[local,{...local},remote];speechEvents.voiceschanged();check(id('read').disabled,'duplicate voice identity refused');
  voices=[local,alternate,remote];speechEvents.voiceschanged();choose('local-a');field('Error test');read();last().onerror();check(!owner&&id('status').textContent.includes('could not be confirmed'),'speech error');
  field('Missing start');read();last().onend();check(!owner&&id('status').textContent.includes('could not be confirmed'),'end without start denied');
  field('Start timeout');read();let job=[...jobs.values()][0];job.f();check(!owner&&id('status').textContent.includes('did not start')&&!jobs.size,'start watchdog no fallback');
  field('Completion timeout');read();last().onstart();job=[...jobs.values()][0];job.f();check(!owner&&id('status').textContent.includes('timed out')&&!jobs.size,'completion watchdog no retry');
  throwSpeak=true;field('Throw');read();check(!owner&&id('status').textContent.includes('could not be confirmed'),'speak exception');throwSpeak=false;
  field('New scope');read();set({...base,generation:5});check(empty()&&!owner,'ordinary new generation clears');
  field('Priority mute');read();set(null);check(root.hidden&&!root.open&&empty()&&!owner,'mute/revoke');
  set(base);open();field('Hidden');read();document.hidden=true;document.visibilityState='hidden';docEvents.visibilitychange();
  check(root.hidden&&!root.open&&empty()&&!owner,'hidden clear/cancel');document.hidden=false;document.visibilityState='visible';docEvents.visibilitychange();check(!root.hidden&&!root.open&&empty(),'no hidden replay');
  open();field('Collapse');read();id('summary').click();root.open=false;root.events.toggle();check(empty()&&!owner,'collapse');
  open();field('Escape');read();root.events.keydown({key:'Escape',preventDefault(){}});check(!owner&&id('text').value==='Escape','escape intentional stop');
  id('clear').click();check(empty(),'explicit clear');
  field('Freeze');read();docEvents.freeze();docEvents.resume();check(empty()&&!owner,'freeze no replay');
  field('Pagehide');read();winEvents.pagehide();set(base);open();check(root.hidden&&empty()&&!owner,'ended no auto resume');
  check(!/\b(?:WebSocket|fetch|localStorage|sessionStorage|MediaRecorder)\b/.test(source),'no network/storage/audio recording API');
  return {passed:true,checks};
}
if(process.argv[1]===fileURLToPath(import.meta.url))console.log(JSON.stringify(run(readFileSync(new URL('../prototype/imperium/pilot/voice_lab/literal-reader-panel.js',import.meta.url),'utf8'))));
