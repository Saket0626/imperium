/* Research-only exact source patch. No production worklet changes.
 *
 * Drop only a bounded still-unplayed suffix of the known 200ms all-zero
 * native Pocket padding at a terminal intermediate range. Never guess
 * silence, trim a breath, or present the omitted samples as rendered.
 */

export const version='pocket-intermediate-exact-zero-tail-v1';
export function candidateSource(source){
  function replace(before,after){
    if(source.split(before).length!==2)throw Error('baseline worklet source drift');
    source=source.replace(before,after);
  }
  replace(
    'this.playing=false;this.signal=false;this.ended=false;this.retired=false;this.underrun=0;',
    'this.playing=false;this.signal=false;this.ended=false;this.retired=false;this.underrun=0;this.trailingZeros=0;this.nonzeroSeen=false;this.omitted=0;'
  );
  replace(
    "if(data.type==='end'){this.ended=true;return;}",
    "if(data.type==='end'){if(this.ended)return;this.ended=true;if(data.intermediate===true)this.omitTail();return;}"
  );
  replace(
    'for(let i=0;i<block.length;i++)block[i]=data.samples[i]/32768;',
    'for(let i=0;i<block.length;i++){const sample=data.samples[i];block[i]=sample/32768;if(sample===0)this.trailingZeros++;else{this.trailingZeros=0;this.nonzeroSeen=true;}}'
  );
  replace(
    '  process(_inputs,outputs){',
    `  omitTail(){
    // Exactly 200ms observed, not a silence threshold or a guessed pause.
    // Keep at least 80ms of that original run, including any samples
    // already heard; remove only the suffix still in the queue after EOS.
    if(!this.nonzeroSeen||this.trailingZeros!==4800)return;
    const remove=Math.min(2880,this.count);
    if(!remove)return;
    let check=remove;
    for(let i=this.queue.length-1;i>=0&&check;i--){
      const block=this.queue[i],start=i===0?this.offset:0,n=Math.min(check,block.length-start);
      for(let j=block.length-n;j<block.length;j++)if(block[j]!==0)return;
      check-=n;
    }
    if(check!==0)return;
    let remaining=remove;
    while(remaining>0&&this.queue.length){
      const index=this.queue.length-1,block=this.queue[index],start=index===0?this.offset:0;
      const n=Math.min(remaining,block.length-start);
      if(n===block.length-start){this.queue.pop();if(this.queue.length===0)this.offset=0;}
      else this.queue[index]=block.subarray(0,block.length-n);
      remaining-=n;
    }
    this.count-=remove;this.omitted=remove;
  }
  process(_inputs,outputs){`
  );
  replace(
    "this.retired=true;this.port.postMessage({type:'finished',samples:this.total,underrun_samples:this.underrun});return false;",
    "this.retired=true;this.port.postMessage({type:'finished',samples:this.total,rendered_samples:this.total-this.omitted,omitted_zero_tail_samples:this.omitted,underrun_samples:this.underrun});return false;"
  );
  return source;
}
