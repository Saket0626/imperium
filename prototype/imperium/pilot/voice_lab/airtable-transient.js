/* Closed, ephemeral Airtable scalar preview. The Studio review binding and
 * lifetime remain with the existing transient-read controller. */
(()=>{
  'use strict';
  const operationName='airtable.records.list',namespace='airtable-read';
  const exact=(value,keys)=>value!==null&&typeof value==='object'&&!Array.isArray(value)&&Object.keys(value).sort().join(',')===keys;
  function utf8(value){
    if(typeof value!=='string')return null;
    let bytes=0;
    for(const char of value){const n=char.codePointAt(0);if(n<32&&n!==9&&n!==10||n>=127&&n<=159||n>=0xd800&&n<=0xdfff)return null;bytes+=n<=127?1:n<=2047?2:n<=65535?3:4;}
    return bytes;
  }
  // Match the provider's Decimal tuple/exponent bounds without ever parsing or
  // coercing the scalar numeric value into a JS binary floating point number.
  function decimal(value){
    if(typeof value!=='string'||value.length>96)return false;
    const match=/^-?(0|[1-9][0-9]*)(?:\.([0-9]+))?(?:[Ee]([+-]?[0-9]{1,3}))?$/.exec(value);
    if(!match||match[0]!==value)return false;
    const fractional=match[2]||'',exponent=Number(match[3]||0)-fractional.length,digits=(match[1]+fractional).replace(/^0+/,'');
    const adjusted=exponent+(digits?digits.length-1:0);
    return Math.abs(exponent)<=308&&Math.abs(adjusted)<=308;
  }
  function cell(value){
    if(!value||typeof value!=='object'||Array.isArray(value))return false;
    if(value.kind==='text'){
      if(!exact(value,'bytes_reported,kind,truncated,value'))return false;
      const bytes=utf8(value.value),reported=value.bytes_reported;
      return bytes!==null&&bytes<=192&&Number.isSafeInteger(reported)&&reported>=0&&reported<=4096&&typeof value.truncated==='boolean'&&value.truncated===(reported>192)&&(value.truncated?bytes>=189:bytes===reported);
    }
    if(!exact(value,'kind,value'))return false;
    if(value.kind==='number')return decimal(value.value);
    if(value.kind==='boolean')return typeof value.value==='boolean';
    return (value.kind==='null'||value.kind==='not-returned')&&value.value===null;
  }
  function projection(value,operation){
    if(operation!==operationName||!exact(value,'auto_import,column_count,metadata_retention,ownership_verified,page,recipient_authorized')||value.metadata_retention!=='transient-only'||value.auto_import!==false||value.ownership_verified!==false||value.recipient_authorized!==false||!Number.isSafeInteger(value.column_count)||value.column_count<1||value.column_count>4||!exact(value.page,'coverage,more_available,rows')||value.page.coverage!=='bounded-first-page-unspecified-order'||typeof value.page.more_available!=='boolean'||!Array.isArray(value.page.rows)||value.page.rows.length>10)return null;
    for(const row of value.page.rows){if(!Array.isArray(row)||row.length!==value.column_count)return null;for(let i=0;i<row.length;i++)if(!cell(row[i]))return null;}
    return value;
  }
  function render({document,root,value,operation}){
    const data=projection(value,operation);if(!data||!root)return false;
    function node(tag,className,text){const element=document.createElement(tag);if(className)element.className=className;if(text!==undefined)element.textContent=text;return element;}
    const count=data.page.rows.length,columns=data.column_count;
    const summary=node('p','task-meta',`${count} ${count===1?'record':'records'} shown · ${columns} selected ${columns===1?'field':'fields'}`);
    const coverage=node('p','note',data.page.more_available?'Airtable reported another page; it was not retrieved.':'Airtable did not report another page in this response.');
    const scope=node('p','note','One bounded first page, in unspecified provider order. Not a verified total or a complete table snapshot. Fields follow your reviewed ID order.');
    root.append(summary,coverage,scope);
    if(count===0)root.append(node('p','note','No records returned on this page.'));
    data.page.rows.forEach((row,index)=>{
      const section=node('section','activity-receipt');section.style.minWidth='0';
      section.append(node('h4','',`Record ${index+1}`));
      const list=node('dl','');list.style.display='grid';list.style.gridTemplateColumns='minmax(0, 1fr)';list.style.gap='.35rem';list.style.margin='0';
      row.forEach((entry,i)=>{
        const type={text:'Text',number:'Number',boolean:'Boolean',null:'Null','not-returned':'Not returned'}[entry.kind];
        const term=node('dt','task-meta',`Field ${i+1} · ${type}`),value=node('dd','');value.style.margin='0 0 .5rem';value.style.minWidth='0';value.style.overflowWrap='anywhere';value.style.whiteSpace='pre-wrap';
        if(entry.kind==='text'){
          value.append(node('span','',entry.value===''?'Empty text':entry.value));
          if(entry.truncated)value.append(node('p','note',`Text shortened for display · ${entry.bytes_reported} UTF-8 bytes reported`));
        }else if(entry.kind==='number')value.textContent=entry.value;
        else if(entry.kind==='boolean')value.textContent=entry.value?'True (boolean)':'False (boolean)';
        else value.textContent=entry.kind==='null'?'Null (explicit)':'Not returned';
        list.append(term,value);
      });
      section.append(list);root.append(section);
    });
    root.append(node('p','note','Missing fields can be omitted by Airtable, including some empty values; not returned is not false, null or blank.'),node('p','note','Selected scalar values only. No record identifiers, record links, imports or recipient authority supplied by this view. This read does not prove ownership.'));
    return true;
  }
  // Exact local saved target projection. The authoritative grant and action
  // review still validate all fields before an external request can occur.
  function targetProjection(page,selection){
    if(!selection||selection.namespace!==namespace||!Number.isSafeInteger(selection.scope)||selection.scope<0||!Number.isSafeInteger(selection.generation)||selection.generation<0||!exact(page,'generation,namespace,scope,targets')||page.namespace!==namespace||page.scope!==selection.scope||page.generation!==selection.generation||!Array.isArray(page.targets)||page.targets.length<1||page.targets.length>20)return null;
    const result=[],numbers=new Set(),targets=new Set();
    for(const row of page.targets){
      if(!exact(row,'commands,label')||typeof row.label!=='string'||!Array.isArray(row.commands)||row.commands.length!==1)return null;
      const label=/^Table ([1-9]|1[0-9]|20) · …([A-Za-z0-9]{6})$/.exec(row.label),command=row.commands[0];
      if(!label||label[0]!==row.label||numbers.has(label[1])||!exact(command,'label,text')||command.label!=='Prepare 5-record page'||typeof command.text!=='string')return null;
      const match=/^Read Airtable records for base ID "(app[A-Za-z0-9]{14})" table ID "(tbl[A-Za-z0-9]{14})" field IDs "(fld[A-Za-z0-9]{14}(?:,fld[A-Za-z0-9]{14}){0,3})" limit 5$/.exec(command.text);
      if(!match||match[0]!==command.text||label[2]!==match[2].slice(-6))return null;
      const key=match[1]+':'+match[2],fields=match[3].split(',');
      if(targets.has(key)||new Set(fields).size!==fields.length)return null;
      numbers.add(label[1]);targets.add(key);result.push({label:row.label,commands:[{label:command.label,text:command.text}]});
    }
    return result;
  }
  window.VanceAirtableTransient=Object.freeze({projection,render,targetProjection});
})();
