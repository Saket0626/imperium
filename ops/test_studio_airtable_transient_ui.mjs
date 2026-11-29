import {readFileSync} from 'node:fs';
import {fileURLToPath} from 'node:url';

const check=(condition,message)=>{if(!condition)throw Error(message);};
const operation='airtable.records.list',namespace='airtable-read',selection={namespace,scope:4,generation:9};
class E{
  constructor(tag='div'){this.tag=tag;this.children=[];this.style={};this.text='';}
  append(...nodes){this.children.push(...nodes);}
  set textContent(value){this.text=String(value);this.children=[];}
  get textContent(){return this.text+this.children.map(child=>child.textContent).join(' ');}
  set innerHTML(_){throw Error('unexpected HTML insertion');}
}
const walk=e=>[e,...e.children.flatMap(walk)],clone=value=>JSON.parse(JSON.stringify(value));
const doc={createElement:tag=>new E(tag)};
const markup='<img src=x onerror=alert(1)> https://example.test',decimal='9007199254740993.000000000000000001',unicode='x'.repeat(189),
  textCell={kind:'text',value:markup,bytes_reported:markup.length,truncated:false},truncated={kind:'text',value:unicode,bytes_reported:193,truncated:true};
const model={metadata_retention:'transient-only',page:{rows:[[textCell,{kind:'number',value:decimal},{kind:'boolean',value:false},{kind:'null',value:null}],
  [{kind:'text',value:'',bytes_reported:0,truncated:false},{kind:'not-returned',value:null},truncated,{kind:'boolean',value:true}]],more_available:true,coverage:'bounded-first-page-unspecified-order'},column_count:4,ownership_verified:false,recipient_authorized:false,auto_import:false};
const single=cell=>({...model,column_count:1,page:{...model.page,rows:[[cell]]}});
const base='appAbcdef12345678', table='tblCdefgh12345678',f1='fldZxcvbn12345678',f2='fldQwerty12345678';
const row=(n=1,b=base,t=table,fields=[f1,f2])=>({label:`Table ${n} · …${t.slice(-6)}`,commands:[{label:'Prepare 5-record page',text:`Read Airtable records for base ID "${b}" table ID "${t}" field IDs "${fields.join(',')}" limit 5`}]});
const page=(targets=[row()])=>({...selection,targets});
export function run(source){
  const cases=[],window={};new Function('window',source)(window);const api=window.VanceAirtableTransient;
  check(api.projection(model,operation)===model,'valid exact display refused');
  for(const value of ['0','-0','0E-308','1E+308','1.0000000000000000001','1.2E-307','-9007199254740993','1E+001'])check(api.projection(single({kind:'number',value}),operation),'valid decimal refused '+value);
  for(const value of [1,Infinity,'NaN','+12','01','1e309','1.0e-308','100e307','0e+309','-1\n','1.' ,'1e0000','9'.repeat(97)])check(!api.projection(single({kind:'number',value}),operation),'invalid decimal '+value);
  for(const value of [{...model,column_count:0},{...model,column_count:5},{...model,column_count:1.5},{...model,auto_import:true},{...model,ownership_verified:true},{...model,recipient_authorized:true},{...model,metadata_retention:'durable'},{...model,record_id:'recHidden'},{...model,page:{...model.page,cursor:'opaque'}},{...model,page:{...model.page,more_available:'true'}},{...model,page:{...model.page,coverage:'complete'}},{...model,page:{...model.page,rows:Array(11).fill(model.page.rows[0])}},{...model,page:{...model.page,rows:[[textCell]]}},{...model,page:{...model.page,rows:[Array(4)]}}])check(!api.projection(value,operation),'nonclosed projection');
  const max={...model,page:{...model.page,rows:Array(10).fill(model.page.rows[0])}};check(api.projection(max,operation)&&!api.projection(model,'airtable.record.get'),'page limit/operation');
  cases.push('closed-projection-decimal-precision-and-provider-page-bound');
  for(const value of [{...textCell,bytes_reported:2},{...textCell,bytes_reported:4097,truncated:true},{...textCell,truncated:true},{...truncated,value:'x'.repeat(188)},{...truncated,value:'x'.repeat(193)},{...textCell,value:'\ud800'},{...textCell,value:'\x00'},{...textCell,value:'\x7f'},{...textCell,value:'\r'},{...textCell,field_id:f1},{kind:'null',value:false},{kind:'not-returned',value:''},{kind:'boolean',value:'false'},{kind:'text',value:'x',bytes_reported:1,truncated:0},{kind:'object',value:{url:markup}},{kind:'array',value:[markup]}])check(!api.projection(single(value),operation),'invalid cell admitted');
  for(const c of [{kind:'text',value:'🧭 café\n\t',bytes_reported:12,truncated:false},{kind:'text',value:'é'.repeat(96),bytes_reported:192,truncated:false},truncated,{kind:'text',value:'',bytes_reported:0,truncated:false}])check(api.projection(single(c),operation),'valid byte proof rejected '+JSON.stringify(c));
  cases.push('exact-utf8-scalar-type-and-truncation-proof');
  const root=new E(),bad=new E();check(!api.render({document:doc,root:bad,value:{...model,recipient_authorized:true},operation})&&!bad.children.length,'invalid projection rendered');
  check(api.render({document:doc,root,value:model,operation}),'valid render failed');const all=walk(root),copy=root.textContent;
  check(copy.includes(markup)&&copy.includes(decimal)&&copy.includes('False (boolean)')&&copy.includes('Null (explicit)')&&copy.includes('Not returned')&&copy.includes('Empty text')&&copy.includes('True (boolean)')&&copy.includes('193 UTF-8 bytes')&&copy.includes('reported another page; it was not retrieved')&&copy.includes('Not a verified total')&&copy.includes('reviewed ID order')&&copy.includes('does not prove ownership'),'literal value/type/coverage omitted');
  check(!all.some(e=>['a','img','script','input','button','textarea'].includes(e.tag))&&all.filter(e=>e.tag==='dd').every(e=>e.style.overflowWrap==='anywhere'&&e.style.minWidth==='0'&&e.style.whiteSpace==='pre-wrap')&&all.filter(e=>e.tag==='dt').every(e=>e.textContent.includes(' · ')),'markup, controls or overflow');
  const empty=new E();check(api.render({document:doc,root:empty,value:{...model,page:{...model.page,rows:[],more_available:false}},operation})&&empty.textContent.includes('0 records shown')&&empty.textContent.includes('No records returned on this page')&&empty.textContent.includes('did not report another page')&&empty.textContent.includes('Not a verified total'),'empty page claims completeness');
  cases.push('literal-semantic-stacked-render-empty-null-missing-and-coverage-distinct');
  check(api.targetProjection(page(),selection)?.[0].commands[0].text===row().commands[0].text,'valid target refused');
  check(api.targetProjection(page([row(1,base,table,[f2,f1])]),selection)?.[0].commands[0].text.includes(f2+','+f1),'field order changed');
  for(const target of [row(1,base,table,[f1,f1]),row(1,base,table,[]),row(1,base,table,[f1,f2,'fld123456789ABCDE','fld987654321ABCDE','fldX23456789ABCDE']),row(1,'app-invalid',table),row(1,base,'TABLE123456789012'),row(1,base,table,['fldA\n123456789012']),{...row(),label:table},{...row(),label:'Table 1 · …FFFFFF'},{...row(),commands:[{...row().commands[0],text:row().commands[0].text.replace('limit 5','limit 10')}]},{...row(),commands:[{...row().commands[0],text:row().commands[0].text+'\n'}]},{...row(),commands:[{...row().commands[0],label:'Run now'}]},{...row(),commands:[]},{...row(),commands:[{...row().commands[0],auto:true}]}])check(!api.targetProjection(page([target]),selection),'unsafe target admitted '+JSON.stringify(target));
  check(!api.targetProjection(page([row(),row(2)]),selection)&&!api.targetProjection(page([row(),row(1,base,'tblX1234567890123')]),selection)&&!api.targetProjection({...page(),scope:5},selection)&&!api.targetProjection({...page(),generation:10},selection)&&!api.targetProjection({...page(),namespace:'asana-read'},selection)&&!api.targetProjection({...page(),extra:1},selection),'stale or duplicated targets accepted');
  const twenty=Array.from({length:20},(_,i)=>row(i+1,base,'tbl'+String(i).padStart(14,'0')));check(api.targetProjection(page(twenty),selection)?.length===20&&!api.targetProjection(page([...twenty,row(21,base,'tbl12345678901234')]),selection),'target maximum');
  cases.push('exact-case-sensitive-masked-target-and-ordered-unique-fields');
  const input=clone(model),snapshot=JSON.stringify(input);api.render({document:doc,root:new E(),value:input,operation});check(JSON.stringify(input)===snapshot,'render mutated input');
  return {cases,evidence:'isolated actual Airtable transient renderer, no model/provider/data persistence or browser layout claim'};
}
if(process.argv[1]&&fileURLToPath(import.meta.url)===process.argv[1])console.log(JSON.stringify(run(readFileSync(new URL('../prototype/imperium/pilot/voice_lab/airtable-transient.js',import.meta.url),'utf8')),null,2));
