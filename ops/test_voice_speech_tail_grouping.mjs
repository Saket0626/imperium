// Exact production planner and candidate tail grouping, no acoustic claim.
import {readFileSync} from 'node:fs';
import {fileURLToPath} from 'node:url';

const check=(v,m)=>{if(!v)throw Error(m);};
const same=(a,b)=>JSON.stringify(a)===JSON.stringify(b);
function section(source,start,end){const a=source.indexOf(start),b=source.indexOf(end,a);check(a>=0&&b>a,`missing ${start}`);return source.slice(a,b);}

export function run(source,boundaryHelper,tailHelper){
  const {plan,group}=new Function(boundaryHelper+'\n'+tailHelper+'\n'+section(source,'function codepoints(text)','function literalAliasPlan(')+section(source,'function speechChunks(','function acknowledge(')+'\nreturn {plan:speechChunks,group:VanceSpeechTailGrouping.group};')();
  const points=s=>Array.from(s).length;
  function compare(text,aliases=[]){
    const baseline=plan(text,null,aliases),candidate=group(baseline,text);
    const original=Array.from(text);
    check(candidate[0]===baseline[0],'first request changed');
    check(candidate.map(c=>c.text).join('')===baseline.map(c=>c.text).join(''),'spoken bytes changed');
    check(same(candidate.flatMap((c,i)=>i?c.boundaries.slice(1):c.boundaries),baseline.flatMap((c,i)=>i?c.boundaries.slice(1):c.boundaries)),'offset map changed');
    let prior=0;
    for(const c of candidate){
      check(c.boundaries[0]===prior&&c.boundaries.length===c.text.length+1&&c.boundaries.every((n,i,a)=>Number.isSafeInteger(n)&&(i===0||n>=a[i-1])),'corrupt offsets');
      check(points(c.text)<=180&&c.boundaries.at(-1)-prior<=180,'hard cap bypassed');
      const inside=baseline.filter(b=>b.boundaries[0]>=prior&&b.boundaries.at(-1)<=c.boundaries.at(-1));
      check(inside.length===1||inside.length===2,'group > two requests');
      if(inside.length===2){check(points(c.text)<=100&&c.boundaries.at(-1)-prior<=100,'pair cap bypassed');}
      prior=c.boundaries.at(-1);
    }
    check(prior===original.length,'lost literal range');
    return {baseline,candidate};
  }
  const positive=[
    "Here’s what I found. The first window is before lunch. The other is in the afternoon. I can draft both options. Nothing has been sent.",
    'The report is ready. I checked the sources. The results are consistent.',
    'I found two entries. The first is relevant. The second is also useful.',
    'I can help. We have enough context. This is a small next step.',
    'The result is saved. José lives nearby. That is all we know.',
    'I have the note. We can talk this through. I can help draft a reply.',
    'I checked the record. The topic is well-defined. I can summarize it.',
    'I read it. The second section is clear, concise and useful. I would keep it.',
  ];
  let baselineRequests=0,candidateRequests=0;
  for(const text of positive){const r=compare(text);check(r.candidate.length<r.baseline.length,'eligible tail failed to merge');baselineRequests+=r.baseline.length;candidateRequests+=r.candidate.length;}
  const preserved=[
    'Only one sentence.', 'First sentence. Second sentence.',
    'A question? The answer is here. The rest is unchanged.',
    'The reply starts. This is done! We can stop.',
    'The reply starts. Are you ready? We can begin.',
    'The reply starts. Go ahead. “Quoted sentence.”',
    'The reply starts. "Quoted sentence." We can stop.',
    'The reply starts. A new sentence.\nNew paragraph begins.',
    'The reply starts.\nNew paragraph begins. We can proceed.',
    'The reply starts. A list follows: items. We can go.',
    'The reply starts. Yes. We can go.',
    'The reply starts. We can go. No.',
    'The reply starts. I checked 12:30 p.m. This is correct.',
    'The reply starts. A comma, and colon: remain. Another part follows.',
    'The reply starts. A semi-colon; should stay. Another part follows.',
    'The reply starts. Dr. Rao is here. I can begin.',
    'The reply starts. I saw... We can begin.',
    'The reply starts. I saw 😀. We can begin.',
    'The reply starts. This is an extremely long sentence with many words that deliberately exceeds the short tail limit now. Another part follows.',
    'The reply starts. The subject contains a source code path file/name.py. Another part follows.',
    'The reply starts. The first part ends.  We can begin.',
    'The reply starts. The first part ends.\tWe can begin.',
    'The reply starts. ' + 'Longword '.repeat(21) + 'Last part. We can begin.',
    'The reply starts. The first part ends. - We can begin.',
  ];
  for(const text of preserved){const r=compare(text);check(r.candidate===r.baseline,`deliberate break merged: ${text}`);}
  // Actual host alias maps survive unchanged, including expanded and
  // compressed names. A merged range may not cross the 100-source bound.
  const named='The reply starts. I invited José-Luis. We can begin.';
  const pos=points(named.slice(0,named.indexOf('José-Luis')));
  const aliases=[{start:pos,end:pos+points('José-Luis'),guide:'ho say loo ees'}];
  const namedResult=compare(named,aliases);check(namedResult.candidate.length===2&&namedResult.candidate[1].text.includes('ho say loo ees'),'expanded host alias did not merge');
  const longName='Á'.repeat(60),raw=`The reply starts. I invited ${longName}. We can begin.`;
  const begin=points(raw.slice(0,raw.indexOf(longName)));
  const compressed=compare(raw,[{start:begin,end:begin+60,guide:'Ali'}]);check(compressed.candidate===compressed.baseline,'source short-part cap bypassed via compression');
  // Mixed punctuation, words and Unicode offsets sampled systematically
  // against the actual original algorithm. Only explicitly eligible parts
  // can be regrouped; all byte/offset identities hold in every combination.
  let generated=0;
  const bits=['We are ready. ','The meeting is tomorrow. ','I spoke with Zoë. ','I checked the list. ','I understand. ','This is new! ','Should we go? ','What I saw… ','The word “hello”. ','我了解。 ','One item.\n','We have time.  ','Yes. '];
  for(const a of bits)for(const b of bits)for(const c of ['Nothing has been sent.','I can help.','We can talk later.']){compare('The reply starts. '+a+b+c);generated++;}
  const invalid=[{text:'A.',boundaries:[0,1,2]},{text:'B.',boundaries:[3,4,5]},{text:'C.',boundaries:[5,6,7]}];
  check(group(invalid,'A.B.C.')===invalid,'malformed offset plan modified');
  return {positive:positive.length,baselineRequests,candidateRequests,preserved:preserved.length,aliasGroups:2,generated,firstRangeUnchanged:true,exactTextAndAliasMaps:true,noAcousticClaim:true};
}

if(process.argv[1]&&fileURLToPath(import.meta.url)===process.argv[1])console.log(JSON.stringify(run(...['voice.js','speech-boundary-refinements.js','speech-tail-grouping.js'].map(n=>readFileSync(new URL('../prototype/imperium/pilot/voice_lab/'+n,import.meta.url),'utf8')))));
