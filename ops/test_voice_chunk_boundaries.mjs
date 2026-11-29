// Deterministic production text/offset contract, not a listening test.
import {readFileSync} from 'node:fs';
import {fileURLToPath} from 'node:url';

function check(condition,message){if(!condition)throw Error(message);}
function section(source,start,end){
  const a=source.indexOf(start),b=source.indexOf(end,a);
  check(a>=0&&b>a,`missing production code: ${start}`);return source.slice(a,b);
}

export function run(source,boundaryHelper){
  const helpers=section(source,'function codepoints(text)','function literalAliasPlan(');
  const planner=section(source,'function speechChunks(','function acknowledge(');
  const chunks=new Function(boundaryHelper+'\n'+helpers+planner+'\nreturn speechChunks;')();
  const points=text=>Array.from(text).length;
  function bounds(result,original){
    let prior=0;
    for(const chunk of result){
      check(chunk.boundaries[0]===prior,'gap or overlap between original ranges');
      check(chunk.boundaries.length===chunk.text.length+1,'UTF16 boundary map size');
      check(points(chunk.text)<=180&&chunk.boundaries.at(-1)-prior<=180,'hard renderer/source cap');
      check(chunk.boundaries.every((n,i,a)=>Number.isSafeInteger(n)&&(i===0||n>=a[i-1])),'nonmonotonic original offsets');
      prior=chunk.boundaries.at(-1);
    }
    check(prior===points(original),'original character range lost');
  }
  function literal(original){
    const result=chunks(original,null,[]);bounds(result,original);
    check(result.map(c=>c.text).join('')===original,'literal text altered');
    for(const chunk of result){
      let offset=chunk.boundaries[0],index=0;
      for(const cp of chunk.text){
        for(let i=1;i<cp.length;i++)check(chunk.boundaries[index+i]===offset,'split UTF16 code point');
        index+=cp.length;offset++;
        check(chunk.boundaries[index]===offset,'literal offset changed');
      }
    }
    return result;
  }
  const long='a '.repeat(86)+'observatory instruments telescope adjustment';
  const result=literal(long);
  check(result.length===2&&result[1].text.startsWith('observatory'),'word unexpectedly split at hard limit');
  check(/\s$/u.test(result[0].text),'natural break does not end at whitespace');
  const short='The copper mount is sturdy, with a smooth fine adjustment.';
  check(literal(short).length===1,'short reply unnecessarily segmented');
  const multilingual='a '.repeat(85)+'João-Martín 🔭 telescope';
  const mixed=literal(multilingual);
  check(mixed[1].text.startsWith('João-Martín'),'multilingual word split');
  const combining='a '.repeat(89)+'e\u0301clair.';
  check(literal(combining)[1].text==='e\u0301clair.','combining sequence split from its word');
  const overlong='x'.repeat(201)+' last word.';
  check(literal(overlong).length===2,'overlong token did not use bounded fallback');
  const aliasInput='a '.repeat(89)+'José-Luis, Joselyn and José.';
  const browserAliases=chunks(aliasInput,{'José-Luis':'ho say loo ees',José:'ho ZAY',Joselyn:'<tag>'});
  bounds(browserAliases,aliasInput);
  check(browserAliases[0].text.length===178&&browserAliases[1].text==='ho say loo ees, Joselyn and ho ZAY.','existing alias boundary changed');
  check(browserAliases[1].boundaries[3]===178&&browserAliases[1].boundaries[14]===187,'alias partial acknowledged');
  const hostAliases=chunks(aliasInput,null,[{start:178,end:187,guide:'ho say loo ees'},{start:201,end:205,guide:'ho ZAY'}]);
  bounds(hostAliases,aliasInput);
  check(hostAliases[1].boundaries[3]===178&&hostAliases[1].boundaries[14]===187,'host alias split');
  const n='A'.repeat(80),compressed=n+' '+n+' '+n+'.';
  const compact=chunks(compressed,null,[{start:0,end:80,guide:'A'},{start:81,end:161,guide:'B'},{start:162,end:242,guide:'C'}]);
  bounds(compact,compressed);check(compact.length===2,'compressed aliases bypassed original range cap');
  const sentences='First sentence. Second sentence.';
  check(literal(sentences).length===2,'sentence break changed');
  return {word_boundary:true,short_unchanged:true,multilingual_offsets:true,overlong_bounded:true,legacy_alias:true,host_alias:true,original_range_cap:true,sentence_boundary:true,evidence:'production JS deterministic text and offset contract, not acoustic'};
}

if(process.argv[1]&&fileURLToPath(import.meta.url)===process.argv[1])
  console.log(JSON.stringify(run(readFileSync(new URL('../prototype/imperium/pilot/voice_lab/voice.js',import.meta.url),'utf8'),readFileSync(new URL('../prototype/imperium/pilot/voice_lab/speech-boundary-refinements.js',import.meta.url),'utf8'))));
