// Run the actual composer submission and keyboard functions with a minimal DOM.
import {readFileSync} from 'node:fs';
import {fileURLToPath} from 'node:url';
const check=(condition,message)=>{if(!condition)throw Error(message);};
export function run(voice,html,css){
  const a=voice.indexOf('function submitComposer(){'),b=voice.indexOf("el('form').onsubmit=",a);check(a>=0&&b>a,'missing actual composer functions');
  const fn=new Function(`${voice.slice(a,b)}
    return {submitComposer,composerKey};`);
  // Supply the exact controller dependencies inside the same lexical scope.
  const make=new Function('initial',`
    let connected=true,closed=false,browserMute=false,browserMuteRequest=null,priorityPending=null,transcriptReview=null,contact=true,coarse=false;
    const calls=[],requests=[],events=[];
    const composer={value:'',disabled:false,dispatchEvent:event=>events.push(event.type)};
    const button={disabled:false},form={requestSubmit:value=>requests.push(value)};
    const el=id=>({text:composer,send:button,form})[id];
    const WebSocket={OPEN:1},ws={readyState:1};
    const window={matchMedia:()=>({matches:coarse})};
    const Event=function(type){this.type=type;};
    const crewContactCurrent=()=>contact;
    const submitText=(text,review)=>calls.push({text,review});
    ${voice.slice(a,b)}
    return {submitComposer,composerKey,composer,button,ws,calls,requests,events,form,
      state(value){({connected=connected,closed=closed,browserMute=browserMute,browserMuteRequest=browserMuteRequest,priorityPending=priorityPending,transcriptReview=transcriptReview,contact=contact,coarse=coarse}=value);}};`);
  check(typeof fn==='function','source does not parse');
  const c=make();
  c.composer.value='  First line\nSecond line\n\nThird line  ';c.state({transcriptReview:'fixture-review'});
  check(c.submitComposer()===true&&c.calls.length===1&&c.calls[0].text==='First line\nSecond line\n\nThird line'&&c.calls[0].review==='fixture-review','internal newlines or review lost');
  check(c.composer.value===''&&c.events.at(-1)==='input','accepted composer did not clear/notify');
  for(const block of ['send','composer','transport','closed','disconnected','mute','priority','mute-request','contact']){
    const x=make();x.composer.value='Keep unsent\nDraft';
    if(block==='send')x.button.disabled=true;else if(block==='composer')x.composer.disabled=true;else if(block==='transport')x.ws.readyState=3;
    else if(block==='closed')x.state({closed:true});else if(block==='disconnected')x.state({connected:false});else if(block==='mute')x.state({browserMute:true});
    else if(block==='priority')x.state({priorityPending:'pending'});else if(block==='mute-request')x.state({browserMuteRequest:'pending'});else x.state({contact:false});
    check(x.submitComposer()===false&&x.calls.length===0&&x.composer.value==='Keep unsent\nDraft','blocked send erased draft: '+block);
  }
  const empty=make();empty.composer.value=' \n ';check(!empty.submitComposer()&&!empty.calls.length,'whitespace sent');
  function key(fixture,fields={},coarse=false){fixture.state({coarse});let prevented=false;const event={key:'Enter',preventDefault:()=>{prevented=true},...fields};fixture.composerKey(event);return prevented;}
  const keyboard=make();check(key(keyboard)&&keyboard.requests.length===1&&keyboard.requests[0]===keyboard.button,'desktop enter did not send');
  for(const fields of [{shiftKey:true},{altKey:true},{isComposing:true},{keyCode:229},{key:'a'}])check(!key(keyboard,fields),'non-submit input intercepted');
  check(key(keyboard,{repeat:true})&&keyboard.requests.length===1,'repeat submitted duplicate');
  check(!key(keyboard,{},true)&&keyboard.requests.length===1,'touch Return cannot insert newline');
  check(key(keyboard,{ctrlKey:true},true)&&key(keyboard,{metaKey:true},true)&&keyboard.requests.length===3,'explicit modified Enter unavailable');
  keyboard.button.disabled=true;check(!key(keyboard)&&keyboard.requests.length===3,'disabled send intercepted key');
  check(/<textarea id="text" rows="1" maxlength="2000"[^>]*aria-describedby="composer-hint"/.test(html)&&!/<input id="text"/.test(html),'actual composer is not multiline');
  check(html.includes('Enter to send · Shift+Enter for a new line')&&html.includes('Return adds a line · Use Send'),'keyboard hint absent');
  check(/#thread \.entry \{[^}]*white-space: pre-wrap/.test(css)&&/\.composer textarea \{[^}]*max-height: 144px/.test(css)&&css.includes('field-sizing: content'),'line break display or size bound missing');
  return {multiline_exact:true,previous_review_binding:true,rejected_draft_preserved:true,desktop_enter:true,shift_newline:true,touch_return:true,ime_and_repeat_fenced:true,visible_newlines_and_bounded_size:true,evidence:'actual production JavaScript deterministic functions + HTML/CSS, not browser'};
}
if(process.argv[1]&&fileURLToPath(import.meta.url)===process.argv[1]){
  const source=name=>readFileSync(new URL(`../prototype/imperium/pilot/voice_lab/${name}`,import.meta.url),'utf8');
  console.log(JSON.stringify(run(source('voice.js'),source('index.html'),source('studio.css'))));
}
