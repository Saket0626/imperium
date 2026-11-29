// Exact current browser planner + proposed two-line integration. This test
// uses no browser, synthesis, microphone, inference or provider.
import {readFileSync} from 'node:fs';
import {fileURLToPath} from 'node:url';
import {execFileSync} from 'node:child_process';

function check(value,message){if(!value)throw Error(message);}
function extract(source,start,end){
  const first=source.indexOf(start),last=source.indexOf(end,first);
  check(first>=0&&last>first,`missing current planner: ${start}`);
  return source.slice(first,last);
}
const same=(a,b)=>JSON.stringify(a)===JSON.stringify(b);
const points=text=>Array.from(text).length;
const equal=(actual,expected,context)=>check(same(actual,expected),`${context}: ${JSON.stringify(actual)} != ${JSON.stringify(expected)}`);

// Matches the proposed integration exactly, not a second implementation of
// the existing planner. Fail if the relevant original source has drifted.
export function planners(voiceSource,helperSource,currentVoiceSource=null){
  const baseHelpers=extract(voiceSource,'function codepoints(text)','function literalAliasPlan('),planner=extract(voiceSource,'function speechChunks(','function acknowledge(');
  const anchor1='  const parts=[];let start=0,i=0;',anchor2='    while(i<text.length&&boundary(i))i++;';
  check(baseHelpers.split(anchor1).length===2&&baseHelpers.split(anchor2).length===2,'candidate anchors changed');
  const augmented=baseHelpers.replace(anchor1,'  VanceSpeechBoundaryRefinements.addProtectedDots(text,protectedDots);\n  const matchedClosers=VanceSpeechBoundaryRefinements.matchedClosers(text);\n'+anchor1)
    .replace(anchor2,anchor2+'\n    i=VanceSpeechBoundaryRefinements.afterBoundary(text,i,boundary,matchedClosers);');
  const finish='\nreturn {parts:speechSentenceParts,chunks:speechChunks};';
  let integrationState='extracted-candidate-only';
  if(currentVoiceSource!==null){
    const currentHelpers=extract(currentVoiceSource,'function codepoints(text)','function literalAliasPlan('),currentPlanner=extract(currentVoiceSource,'function speechChunks(','function acknowledge(');
    check(currentPlanner===planner,'current offset planner changed; revalidate the candidate');
    check(currentHelpers===baseHelpers||currentHelpers===augmented,'current planner is neither exact baseline nor proposed helper integration');
    integrationState=currentHelpers===augmented?'current-exact-integrated-helper':'current-baseline-only';
  }
  return {base:new Function(baseHelpers+planner+finish)(),candidate:new Function(helperSource+'\n'+augmented+planner+finish)(),integrationState};
}

export function run(voiceSource,helperSource,currentVoiceSource=null){
  const {base,candidate,integrationState}=planners(voiceSource,helperSource,currentVoiceSource);
  const cases=[
    ['Mr. Rao is available.',['Mr. Rao is available.']],
    ['I can ask Dr. Patel. Then I will report back.',['I can ask Dr. Patel. ','Then I will report back.']],
    ['I can check with Prof. Élodie tomorrow.',['I can check with Prof. Élodie tomorrow.']],
    ['Hi. Ms. O’Connor said yes.',['Hi. ','Ms. O’Connor said yes.']],
    ['Please email Mr. José-Luis.',['Please email Mr. José-Luis.']],
    ['Use e.g. the example.',['Use e.g. the example.']],
    ['One choice, i.e., the first.',['One choice, i.e., the first.']],
    ['The U.S. forecast is available.',['The U.S. forecast is available.']],
    ['I checked the U.S. Next steps?',['I checked the U.S. ','Next steps?']],
    ['The U.S. National Weather Service issued an update.',['The U.S. ','National Weather Service issued an update.']],
    ['The E.U. said no.',['The E.U. said no.']],
    ['The label A.B.C. is present.',['The label A.B.C. is present.']],
    ['The U.S.\nAnother example.',['The U.S.\n','Another example.']],
    ['The U.S. law is clear. Today is new.',['The U.S. law is clear. ','Today is new.']],
    ['Use e.g.\nOne example.',['Use e.g.\n','One example.']],
    ['“Are you free?” I can check.',['“Are you free?” ','I can check.']],
    ['“Any questions?”',['“Any questions?”']],
    ['Use “A.B.”. Then proceed.',['Use “A.B.”. ','Then proceed.']],
    ['"Are you free?". I can check.',['"Are you free?". ','I can check.']],
    ['"Could we meet? Or should we call?" I can check.',['"Could we meet? ','Or should we call?" ','I can check.']],
    ['For example (yes!). Please check.',['For example (yes!). ','Please check.']],
    ['Try this: [“Are you free?”]. Then proceed.',['Try this: [“Are you free?”]. ','Then proceed.']],
    ['‘You’re ready!’ Good.',['‘You’re ready!’ ','Good.']],
    ['«Will this work?» I think so.',['«Will this work?» ','I think so.']],
    ['“Dr. José at 2:30 p.m. Central time.” Good.',['“Dr. José at 2:30 p.m. Central time.” ','Good.']],
  ];
  const controls=[
    '', '  ', 'A. B. C.', 'A. B. C. Next.', 'p.m.', 'Mr.\nRao is available.',
    'She became a Dr. Call someone.', 'Dr. Next steps?', 'Dr. I can check.', 'Dr. PAUSE for now.',
    'St. Louis is busy.', 'What about U.S.A', 'go to example.U.S.com.', 'e.g.test',
    'https://example.com/e.g./path', 'https://e.g.com/path', 'x@example.U.S.com', 'https://example.com/path.',
    '12 p.m. Tomorrow?', '9 a.m. Central time.', 'Version 1.2.3. Next.', 'We measured 3.14.',
    'Hello. Next!', 'First?\nSecond... Third', 'Hello?! ... Goodbye.', 'The marker is p.m. only.',
    'Hello. ”Unmatched marker here.', 'Hello. )Unmatched mark.', 'Hello! [Something starts here.',
    'No final dot', 'A sentence.\nAnother sentence.', 'At 13 p.m. tomorrow.',
  ];
  function boundChunks(result,source){
    let prior=0;
    for(const row of result){
      check(row.boundaries[0]===prior,'source range gap or overlap');
      check(row.boundaries.length===row.text.length+1,'wrong UTF16 map');
      check(points(row.text)<=180&&row.boundaries.at(-1)-prior<=180,'renderer/source limit exceeded');
      check(row.boundaries.every((v,i,a)=>Number.isSafeInteger(v)&&(!i||v>=a[i-1])),'invalid boundary order');
      prior=row.boundaries.at(-1);
    }
    check(prior===points(source),'original codepoints lost');
  }
  function literal(side,text,aliases){
    const result=side.chunks(text,null,aliases);boundChunks(result,text);
    equal(result.map(c=>c.text).join(''),text,'exact original text');
    for(const row of result){
      let seen=row.boundaries[0],at=0;
      for(const cp of row.text){
        for(let i=1;i<cp.length;i++)check(row.boundaries[at+i]===seen,'split UTF16 point');
        at+=cp.length;seen++;
        check(row.boundaries[at]===seen,'literal codepoint changed');
      }
    }
    return result;
  }
  const comparative=[];let baselineRequests=0,candidateRequests=0;
  for(const [text,expected] of cases){
    const previous=base.parts(text),rebuilt=candidate.parts(text);
    equal(rebuilt,expected,`candidate parts for ${text}`);
    check(rebuilt.join('')===text,'lost literal punctuation');
    check(previous.length>=rebuilt.length,'increased punctuation fragments');
    const old=literal(base,text,[]),fresh=literal(candidate,text,[]);
    equal(literal(candidate,text,null),fresh,'old/host no-alias modes diverged');
    baselineRequests+=old.length;candidateRequests+=fresh.length;
    comparative.push({text,old_parts:previous,new_parts:rebuilt,old_requests:old.length,new_requests:fresh.length});
  }
  for(const text of controls){
    equal(candidate.parts(text),base.parts(text),`unchanged control ${text}`);
    equal(literal(candidate,text,[]),literal(base,text,[]),`unchanged control chunks ${text}`);
  }
  // Test long-range exactness and atomic host/legacy alias mapping in an
  // utterance that uses both numeric and candidate-protected boundaries.
  const names='I can ask Dr. José, e.g. at 2:30 p.m. Central time. “Ready?”';
  const start=points(names.slice(0,names.indexOf('José'))),end=start+4,guide='ho ZAY';
  const aliasRows=[candidate.chunks(names,{José:guide}),candidate.chunks(names,null,[{start,end,guide}])];
  equal(aliasRows[0],aliasRows[1],'actual browser and host alias planner diverged');
  for(const result of aliasRows){
    boundChunks(result,names);equal(result.map(r=>r.text).join(''),names.replace('José',guide),'alias changed surrounding literal');
    const part=result.find(row=>row.text.includes(guide)),at=part.text.indexOf(guide);
    for(let i=0;i<guide.length;i++)check(part.boundaries[at+i]===start,'partial alias acknowledged');
    check(part.boundaries[at+guide.length]===end,'complete alias offset changed');
  }
  for(const text of ['a '.repeat(86)+'U.S. is not the same as U.K.', 'é🔭 '.repeat(56)+'“Sentence?” Next.', 'x'.repeat(205)+' e.g. word.', 'a '.repeat(87)+'2:30 p.m. Central time.']){
    literal(candidate,text,null);literal(candidate,text,[]);
  }
  // Hundreds of mixed combinations verify exact text/control safety and
  // continuity independently of any judgment about natural intonation.
  let seed=12411;const bits=['Hi',' ','!','?','.', '...','\n','\t','é','🔭','3.14','2 p.m.','U.S.','i.e.','Dr.','José','Mr.','Then','“','”','"','(',')','‘','’','[',']','x@y.com'];
  for(let i=0;i<360;i++){
    let input='';for(let j=0;j<12;j++){seed=(seed*48271)%2147483647;input+=bits[seed%bits.length];}
    equal(candidate.parts(input).join(''),input,'mixed original punctuation lost');
    literal(candidate,input,null);literal(candidate,input,[]);
  }
  return {integration_state:integrationState,evidence:'fixture using exact current production JS with the specified proposed additive planner patch; not actual runtime or audio',positive_cases:cases.length,unchanged_controls:controls.length,mixed_offset_cases:360,hard_cap_checks:4,exact_alias_fences:true,baseline_requests:baselineRequests,candidate_requests:candidateRequests,request_reduction:baselineRequests-candidateRequests,comparative};
}
if(process.argv[1]&&fileURLToPath(import.meta.url)===process.argv[1]){
  console.log(JSON.stringify(run(execFileSync('git',['show','22b154503a3e3ec6acc9e71b1ad7edbffb44925b:prototype/imperium/pilot/voice_lab/voice.js'],{encoding:'utf8'}).replace(/\r\n/g,'\n'),readFileSync(new URL('../prototype/imperium/pilot/voice_lab/speech-boundary-refinements.js',import.meta.url),'utf8'),readFileSync(new URL('../prototype/imperium/pilot/voice_lab/voice.js',import.meta.url),'utf8').replace(/\r\n/g,'\n')),null,2));
}
