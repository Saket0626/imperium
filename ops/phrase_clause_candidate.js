/* Research-only post-plan candidate. Never modifies words, aliases, ranges
   or the production planner. Soft limit only; no forced word splitting. */
function phraseClauseChunks(chunks) {
  const points=value=>Array.from(value).length;
  const result=[];
  const target=100,minHead=32,minTail=24;
  for(const chunk of chunks){
    const {text,boundaries}=chunk;
    if(typeof text!=='string'||!Array.isArray(boundaries)||boundaries.length!==text.length+1)
      throw new Error('invalid-baseline-phrase-plan');
    if(points(text)<=target){result.push(chunk);continue;}
    // Deliberate conservative candidates: strong punctuation, or a comma
    // preceding a likely conjunction/subordinate clause. A number/URL colon
    // or comma without whitespace is not a clause. No claim of semantic parse.
    const breaks=[...text.matchAll(/(?:[;:—]|,(?=\s+(?:and|but|so|while|because|which|with|then)\b))\s+/giu)]
      .map(match=>match.index+match[0].length)
      // Production mapping advances at complete original Unicode points,
      // including the end of an atomic alias, never inside one.
      .filter(end=>Number.isSafeInteger(boundaries[end])&&boundaries[end]>boundaries[end-1]);
    let start=0;
    while(points(text.slice(start))>target){
      const allowed=breaks.filter(end=>end>start&&
        points(text.slice(start,end).trim())>=minHead&&points(text.slice(start,end))<=target&&
        points(text.slice(end).trim())>=minTail&&boundaries[end]>boundaries[start]);
      if(!allowed.length)break;
      const end=allowed.at(-1);
      result.push({text:text.slice(start,end),boundaries:boundaries.slice(start,end+1)});
      start=end;
    }
    if(start===0)result.push(chunk);
    else result.push({text:text.slice(start),boundaries:boundaries.slice(start)});
  }
  return result;
}
