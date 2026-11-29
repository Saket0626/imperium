// Exact production planner regression; no browser, microphone or renderer.
import {readFileSync} from 'node:fs';
import {fileURLToPath} from 'node:url';

function check(condition,message){if(!condition)throw Error(message);}
function section(source,start,end){
  const a=source.indexOf(start),b=source.indexOf(end,a);
  check(a>=0&&b>a,`missing production code: ${start}`);return source.slice(a,b);
}
const points=text=>Array.from(text).length;
const oldParts=text=>text.match(/[^.!?]*[.!?]+\s*|[^.!?]+$/gu)||[text];

export function run(source,boundaryHelper){
  const helpers=section(source,'function codepoints(text)','function literalAliasPlan(');
  const planner=section(source,'function speechChunks(','function acknowledge(');
  const {parts,tokens,chunks}=new Function(boundaryHelper+'\n'+helpers+planner+'\nreturn {parts:speechSentenceParts,tokens:speechLiteralTokens,chunks:speechChunks};')();
  const assertParts=(text,expected)=>{
    const actual=parts(text);
    check(JSON.stringify(actual)===JSON.stringify(expected),`unexpected boundaries: ${JSON.stringify(text)} → ${JSON.stringify(actual)}`);
    check(actual.join('')===text,'source text changed in segmentation');
    check(tokens(text).join('')===text,'literal tokens changed source');
  };
  function bounds(result,original){
    let prior=0;
    for(const item of result){
      check(item.boundaries[0]===prior,'gap or overlap in original range');
      check(item.boundaries.length===item.text.length+1,'invalid UTF16 mapping');
      check(points(item.text)<=180&&item.boundaries.at(-1)-prior<=180,'source or spoken cap exceeded');
      check(item.boundaries.every((n,i,a)=>Number.isSafeInteger(n)&&(i===0||n>=a[i-1])),'invalid original offsets');
      prior=item.boundaries.at(-1);
    }
    check(prior===points(original),'original points lost');
  }
  function literal(original,aliasPlan){
    const result=chunks(original,null,aliasPlan);bounds(result,original);
    check(result.map(item=>item.text).join('')===original,'literal playback changed');
    for(const item of result){
      let offset=item.boundaries[0],index=0;
      for(const cp of item.text){
        for(let j=1;j<cp.length;j++)check(item.boundaries[index+j]===offset,'split UTF16 point');
        index+=cp.length;offset++;
        check(item.boundaries[index]===offset,'literal offset changed');
      }
    }
    return result;
  }
  const improved=[
    'The value is 3.14.',
    "Let's meet at 2:30 p.m. Central time.",
    'At 9 a.m. tomorrow, I can check.',
    'Version 1.2.3 is installed.',
    'At 09:05 A.M. UTC the test begins.',
    'At 9 a.m., I can check.',
    'From 2–3 p.m. Central time.',
    'At 12:05 p.m. today the reading is 0.25.',
    'Zoë 🔭 measures 1.25.',
    'Mr. Rao is available.',
    'Use e.g. the example.',
  ];
  for(const text of improved){
    assertParts(text,[text]);
    check(oldParts(text).length>1,'fixture did not exercise old failure');
    for(const aliasPlan of [null,[]])check(literal(text,aliasPlan).length===1,'repair not used by actual planner');
  }
  assertParts('At 9 a.m. I can check.',['At 9 a.m. ','I can check.']);
  assertParts('At 9 a.m.\nAnother task.',['At 9 a.m.\n','Another task.']);
  assertParts('It is 9 a.m.  ',['It is 9 a.m.  ']);
  assertParts('Meet at 2 p.m.! Then go.',['Meet at 2 p.m.! ','Then go.']);
  assertParts('About 3.14. Good.',['About 3.14. ','Good.']);
  assertParts('9 a.m. CENTRALIZE.',['9 a.m. ','CENTRALIZE.']);
  // Ambiguous/malformed/standalone dotted terms, unsupported abbreviations,
  // URLs and ordinary punctuation retain their preexisting sentence behavior.
  const controls=[
    '', '  ', 'Hello. Next!', 'First?\nSecond...  Third', 'No final dot',
    'https://example.com/path.', 'Dr. Next steps?', 'She became a Dr. Call someone.',
    'The marker is p.m. only.', 'At 13 p.m. tomorrow.', 'At 9:70 p.m. tomorrow.',
    'At 0 p.m. today.', 'At x9 p.m. today.', 'At 9 p.m.com.',
    'At 9 p.m./path.', '3. 14.', '3..14.', 'Score 2:5 p.m. unclear.',
    'Full-width ３.１４.', 'A. B. C.', 'Hello?! ... Goodbye.',
  ];
  for(const text of controls){
    assertParts(text,oldParts(text));
    for(const aliasPlan of [null,[]])literal(text,aliasPlan);
  }
  // Existing bounded chunk policy must keep a whole short explicit time
  // together even when the combined phrase requires a second render.
  for(const text of ['a '.repeat(86)+'2:30 p.m. Central time.','a '.repeat(89)+'3.14.']){
    for(const aliasPlan of [null,[]]){
      const result=literal(text,aliasPlan);
      check(result.length===2,'hard cap changed');
      check(result[1].text.startsWith(text.includes(':')?'2:30 p.m.':'3.14.'),'numeric token split at cap');
    }
  }
  const nameText='Zoë 🔭 met José at 2:30 p.m. Central time.';
  const start=points(nameText.slice(0,nameText.indexOf('José'))),end=start+4;
  const guide='ho ZAY';
  const variants=[chunks(nameText,{José:guide}),chunks(nameText,null,[{start,end,guide}])];
  for(const result of variants){
    bounds(result,nameText);check(result.length===1,'time and name need one render');
    const item=result[0],at=item.text.indexOf(guide);
    check(item.text===nameText.replace('José',guide),'alias changed other literal');
    for(let i=0;i<guide.length;i++)check(item.boundaries[at+i]===start,'partial pronunciation acknowledged');
    check(item.boundaries[at+guide.length]===end,'complete name offset changed');
  }
  // Counterexamples with many punctuation/whitespace/Unicode combinations.
  // There is no phonetic reinterpretation, and no loss of original offsets.
  let seed=3107;
  const bits=['Hi',' ','!','?','.', '...','\n','\t','é','🔭','3.14','2 p.m.','9 a.m.', '  '];
  for(let i=0;i<240;i++){
    let text='';for(let j=0;j<8;j++){
      seed=(seed*48271)%2147483647;text+=bits[seed%bits.length];
    }
    check(parts(text).join('')===text&&tokens(text).join('')===text,'mixed source altered');
    literal(text,null);literal(text,[]);
  }
  return {n_improved:improved.length,n_unchanged:controls.length,n_mixed:240,whole_time_at_cap:true,terminal_meridiem_boundary:true,legacy_and_host_alias:true,exact_unicode_offsets:true,evidence:'deterministic production text/offset contract, not acoustic'};
}

if(process.argv[1]&&fileURLToPath(import.meta.url)===process.argv[1])
  console.log(JSON.stringify(run(readFileSync(new URL('../prototype/imperium/pilot/voice_lab/voice.js',import.meta.url),'utf8'),readFileSync(new URL('../prototype/imperium/pilot/voice_lab/speech-boundary-refinements.js',import.meta.url),'utf8'))));
