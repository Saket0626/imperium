'use strict';
// Local stock-stream optimization only. The first planned range, original
// literal text and alias offsets remain exact. Merge at most two short plain
// declarative sentences; never cross a paragraph, quotation, question, or
// other deliberate speech break. The host still validates every range and
// acknowledgement still requires its complete drain.
const VanceSpeechTailGrouping=(()=>{
  const MAX_PART=60,MAX_PAIR=100,HARD_CAP=180;
  const points=text=>Array.from(text).length;
  const plain=text=>{
    if(points(text)>MAX_PART||!/^\p{Lu}[\p{L}\p{M}\p{N} ,\-'’‐‑]*\.[ ]*$/u.test(text))return false;
    // Apostrophes and hyphens may be inside words, never quote markers or
    // list delimiters. A lone word can intentionally be an emphatic pause.
    if((text.match(/[\p{L}\p{M}\p{N}]+(?:['’\-‐‑][\p{L}\p{M}\p{N}]+)*/gu)||[]).length<2)return false;
    for(const hit of text.matchAll(/['’\-‐‑]/gu)){
      const before=Array.from(text.slice(0,hit.index)).at(-1)||'';
      const after=Array.from(text.slice(hit.index+1))[0]||'';
      if(!/[\p{L}\p{M}]/u.test(before)||!/\p{L}/u.test(after))return false;
    }
    return true;
  };
  function group(chunks,original){
    if(!Array.isArray(chunks)||chunks.length<3||typeof original!=='string')return chunks;
    const source=Array.from(original);
    let prior=0;
    // No partial regrouping of a malformed plan. These are existing exact
    // spoken-UTF16 -> original-codepoint maps, not invented timing data.
    for(const c of chunks){
      if(!c||typeof c.text!=='string'||!c.text||!Array.isArray(c.boundaries)||
        c.boundaries.length!==c.text.length+1||c.boundaries[0]!==prior||
        c.boundaries.at(-1)<=prior||c.boundaries.at(-1)-prior>HARD_CAP||points(c.text)>HARD_CAP||
        !c.boundaries.every((v,i,a)=>Number.isSafeInteger(v)&&v>=0&&(i===0||v>=a[i-1])))return chunks;
      prior=c.boundaries.at(-1);
    }
    if(prior!==source.length)return chunks;
    const out=[chunks[0]];
    const literal=c=>source.slice(c.boundaries[0],c.boundaries.at(-1)).join('');
    // Require a clear original/spoken preceding break. This refuses hard
    // splits and intentionally separates different paragraphs or dialogue.
    const breakAfter=c=>c.text.endsWith('. ')&&literal(c).endsWith('. ');
    for(let i=1;i<chunks.length;i++){
      const a=chunks[i],b=chunks[i+1];
      if(b&&breakAfter(chunks[i-1])&&breakAfter(a)&&plain(a.text)&&plain(b.text)&&plain(literal(a))&&plain(literal(b))&&
        points(a.text)+points(b.text)<=MAX_PAIR&&b.boundaries.at(-1)-a.boundaries[0]<=MAX_PAIR){
        out.push({text:a.text+b.text,boundaries:a.boundaries.concat(b.boundaries.slice(1))});
        i++;
      }else out.push(a);
    }
    return out.length===chunks.length?chunks:out;
  }
  return Object.freeze({group});
})();
