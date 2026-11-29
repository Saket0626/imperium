'use strict';
// Exact-text local speech segmentation only. These helpers may suppress
// punctuation boundaries, never rewrite text, offsets, or speech authority.
const VanceSpeechBoundaryRefinements=(()=>{
  // A dotted marker can be part of an address, file, command, or URL. Keep
  // those out of this intentionally small language-only set.
  const standaloneStart='(?<![\\p{L}\\p{M}\\p{N}_.:/@+\\-])';
  const standaloneEnd='(?![\\p{L}\\p{M}\\p{N}_.@/\\-])';
  const starters=new Set(['I','We','You','He','She','They','It','Then','Next','Now','The','This','That','These','Those','Another','Good','Please','First','Finally','So','But','And','However','Therefore','Meanwhile','Today','Tomorrow','Yes','No','Okay','Here','There']);
  const continuation=rest=>/^[,;:]/u.test(rest)||/^[ \t\u00a0]+\p{Ll}/u.test(rest);

  function addProtectedDots(text,dots){
    // A contiguous all-uppercase series is one literal dotted initialism;
    // its last dot remains a sentence boundary unless the same-line clause
    // visibly continues. Standalone separated initials are unchanged.
    const markers=new RegExp(`${standaloneStart}(?:[A-Z]\\.){2,6}${standaloneEnd}|${standaloneStart}(?:e\\.g\\.|i\\.e\\.)${standaloneEnd}`,'gu');
    for(const match of text.matchAll(markers)){
      const end=match.index+match[0].length-1;
      for(let index=match.index;index<end;index++)if(text[index]==='.')dots.add(index);
      if(continuation(text.slice(end+1)))dots.add(end);
    }
    // The closed honorifics below followed by a same-line title-cased
    // name are useful in work/calendar conversation. Do not infer a name
    // from any arbitrary abbreviation, lone initial or sentence starter.
    const titles=new RegExp(`${standaloneStart}(?:Mr|Mrs|Ms|Dr|Prof)\\.(?=[ \\t\\u00a0])`,'gu');
    for(const match of text.matchAll(titles)){
      const end=match.index+match[0].length-1;
      // A title at a clear clause start or following a common reference
      // preposition/verb has positive local context. For example, do not
      // merge the ambiguous sentence ending "became a Dr. Call ...".
      const preceding=text.slice(0,match.index);
      if(!/(?:^|[.!?\n\r:][ \t\u00a0]*|[“"(\[]|\b(?:with|to|from|for|by|is|ask|asked|tell|told|call|called|meet|met|email|emailed|dear|contact|contacted|reply|invite|invited)[ \t\u00a0]+)$/iu.test(preceding))continue;
      const next=/^[ \t\u00a0]+(\p{Lu}[\p{L}\p{M}'’‐‑-]+)(?![\p{L}\p{M}\p{N}_@/])/u.exec(text.slice(end+1));
      if(next&&/\p{Ll}/u.test(next[1])&&!starters.has(next[1]))dots.add(end);
    }
  }

  // Closer marks are structural boundaries themselves when they actually
  // close previously seen delimiters. Precompute once to avoid rescanning
  // the prefix at every sentence break. ASCII double quotes are paired;
  // ASCII single quotes are deliberately excluded (contractions/possessives).
  function matchedClosers(text){
    const openToClose=new Map([['“','”'],['«','»'],['‘','’'],['(',')'],['[',']'],['{','}'],['「','」'],['『','』']]);
    const closerToOpen=new Map([...openToClose].map(([a,b])=>[b,a]));
    const stack=[],matched=new Set();
    let asciiQuote=false;
    for(let i=0;i<text.length;i++){
      const c=text[i];
      if(c==='"'&&text[i-1]!=='\\'){
        if(asciiQuote)matched.add(i);
        asciiQuote=!asciiQuote;
      }else if(openToClose.has(c)){
        stack.push(c);
      }else if(closerToOpen.has(c)&&stack.at(-1)===closerToOpen.get(c)){
        // A typographic apostrophe inside a word is not a quote closer.
        if(c==='’'&&/[\p{L}\p{M}\p{N}]/u.test(text[i+1]||'')&&/[\p{L}\p{M}\p{N}]/u.test(text[i-1]||''))continue;
        stack.pop();matched.add(i);
      }
    }
    return matched;
  }
  function afterBoundary(text,cursor,boundary,matched){
    // Punctuation immediately outside a paired quote/parenthesis belongs to
    // the same renderer phrase. A following opening quote, unmatched mark,
    // whitespace or actual next sentence is never consumed by this helper.
    if(!matched.has(cursor))return cursor;
    while(cursor<text.length&&(matched.has(cursor)||boundary(cursor)))cursor++;
    return cursor;
  }
  return Object.freeze({addProtectedDots,matchedClosers,afterBoundary});
})();
