// Execute the *actual* production planner and isolated research transform.
import {readFileSync} from 'node:fs';
import {fileURLToPath} from 'node:url';

const check=(value,message)=>{if(!value)throw new Error(message);};
const same=(a,b)=>JSON.stringify(a)===JSON.stringify(b);
const points=value=>Array.from(value).length;
export const SHORT='The copper telescope mount is sturdy.';
export const LONG='The copper telescope mount is sturdy, with a smooth fine adjustment that lets you keep a distant star centered while the sky slowly changes.';

function planner(source,candidate){
  const start=source.indexOf('function codepoints('),end=source.indexOf('function acknowledge(',start);
  check(start>=0&&end>start,'production planner source anchors changed');
  return new Function(source.slice(start,end)+candidate+'\nreturn {speechChunks,phraseClauseChunks};')();
}

function flattened(chunks){
  return {text:chunks.map(chunk=>chunk.text).join(''),
    mapping:chunks.flatMap((chunk,i)=>i?chunk.boundaries.slice(1):chunk.boundaries)};
}

export function run(voiceSource,candidateSource){
  const {speechChunks,phraseClauseChunks}=planner(voiceSource,candidateSource);
  const unicode='At the telescope 🌠, Zoë checks the copper mount with a steady hand, while José waits for the distant star to remain centered on the dark sky.';
  const name='Zoë',index=unicode.indexOf(name),start=points(unicode.slice(0,index));
  const aliases=[{start,end:start+points(name),guide:'ZOH ee'}];
  const cases=[
    {name:'short-control',text:SHORT,unchanged:true},
    {name:'exact-long-study',text:LONG,split:true,expected:['The copper telescope mount is sturdy, ',LONG.slice(38)]},
    {name:'no-natural-boundary',text:'A carefully balanced telescope mounted on a steady tripod can retain the position of a distant star during a slow and controlled adjustment without shaking',unchanged:true},
    {name:'decimal-and-time',text:'The distant object is at 12:30 and the adjustment value is 1,000 units while the frame number remains exactly 42 with its current stable position',unchanged:true},
    {name:'short-tail-not-worthwhile',text:'The balanced telescope stays steady and keeps the distant object in the center of its lens, while you wait.',unchanged:true},
    {name:'no-weak-list-comma',text:'The kit includes a copper mount, a fine adjustment handle, a balance weight, a tripod, a cleaning cloth and a protective cover stored inside the carrying bag',unchanged:true},
    {name:'unicode-and-atomic-server-alias',text:unicode,aliases,split:true},
    {name:'multiple-strong-clauses',text:'The mount is balanced and steady at this position; the lens has enough clearance to track the distant star; the adjustment is now smooth for the next trial.',split:true},
    {name:'hard-cap-existing-fallback',text:'An exceptionally large unbroken token '+('x'.repeat(205)),unchanged:true},
  ];
  const rows=[];
  for(const fixture of cases){
    const baseline=speechChunks(fixture.text,null,fixture.aliases??[]);
    const candidate=phraseClauseChunks(baseline);
    check(same(flattened(baseline),flattened(candidate)),fixture.name+': changed words or offset mapping');
    check(candidate[0].boundaries[0]===0&&candidate.at(-1).boundaries.at(-1)===points(fixture.text),fixture.name+': coverage');
    for(const chunk of candidate){
      check(points(chunk.text)<=180&&chunk.boundaries.at(-1)-chunk.boundaries[0]<=180,fixture.name+': cap');
      check(chunk.text.trim().length>0,fixture.name+': whitespace-only render');
      for(const alias of fixture.aliases||[]){
        check(!(alias.start<chunk.boundaries[0]&&chunk.boundaries[0]<alias.end),fixture.name+': start inside alias');
        check(!(alias.start<chunk.boundaries.at(-1)&&chunk.boundaries.at(-1)<alias.end),fixture.name+': end inside alias');
      }
    }
    if(fixture.unchanged)check(same(baseline,candidate),fixture.name+': unexpected extra split');
    if(fixture.split)check(candidate.length>baseline.length,fixture.name+': failed beneficial boundary candidate');
    if(fixture.expected)check(same(candidate.map(chunk=>chunk.text),fixture.expected),fixture.name+': unexpected literal range');
    rows.push({name:fixture.name,baseline:baseline.map(chunk=>({points:points(chunk.text),start:chunk.boundaries[0],end:chunk.boundaries.at(-1)})),
      candidate:candidate.map(chunk=>({points:points(chunk.text),start:chunk.boundaries[0],end:chunk.boundaries.at(-1)})),exact_mapping:true});
  }
  return {evidence:'actual production planner + isolated research transform; no voice/native activity',rows};
}

if(process.argv[1]&&fileURLToPath(import.meta.url)===process.argv[1]){
  const voice=readFileSync(new URL('../prototype/imperium/pilot/voice_lab/voice.js',import.meta.url),'utf8');
  const candidate=readFileSync(new URL('./phrase_clause_candidate.js',import.meta.url),'utf8');
  console.log(JSON.stringify(run(voice,candidate),null,2));
}
