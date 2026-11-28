// Exact saved-target presentation and transport fences in the production JS.
import {readFileSync} from 'node:fs';
import {fileURLToPath} from 'node:url';
const check=(ok,msg)=>{if(!ok)throw Error(msg);};
const section=(source,start,end)=>{const a=source.indexOf(start),b=source.indexOf(end,a);check(a>=0&&b>a,'missing production source '+start);return source.slice(a,b);};
class Element{
  constructor(tag='div'){this.tag=tag;this.children=[];this.hidden=false;this.disabled=false;this.open=true;this.value='';this._text='';this.attributes={};this.events=[];this.focused=false;}
  set textContent(value){this._text=String(value);this.children=[];}
  get textContent(){return this._text+this.children.map(child=>child.textContent).join(' ');}
  append(...children){this.children.push(...children);}
  replaceChildren(...children){this._text='';this.children=children;}
  setAttribute(key,value){this.attributes[key]=String(value);}
  querySelectorAll(tag){return this.children.flatMap(child=>[...(child.tag===tag?[child]:[]),...child.querySelectorAll(tag)]);}
  dispatchEvent(event){this.events.push(event.type);}
  click(){this.onclick?.();}
  focus(){this.focused=true;}
  setSelectionRange(start,end){this.selection=[start,end];}
  scrollIntoView(){}
}
const TASK='google-tasks-read',CONTACT='google-contacts-read',SHEET='google-sheets-read',OUTLOOK='outlook-mail-read',DISCORD='discord-read',DROPBOX='dropbox-read',SLIDES='google-slides-read',OUTLOOK_CALENDAR='outlook-calendar-read',LINEAR='linear-read',ASANA='asana-read',ONEDRIVE='onedrive-read',CLASSROOM='google-classroom-read',ONENOTE='microsoft-onenote-read',TRELLO='trello-read',GITLAB='gitlab-read',FORMS='google-forms-read';
const entries=[TASK,CONTACT,SHEET,OUTLOOK,DISCORD,DROPBOX,SLIDES,OUTLOOK_CALENDAR,LINEAR,ASANA,ONEDRIVE,CLASSROOM,ONENOTE,TRELLO,GITLAB,FORMS].map(namespace=>({namespace,authorization:'connected'}));
const taskId='fixture-task-list-abcdef',contactId='people/cFixtureContact',sheetId='fixtureSheet123456',outlookId='AAMkFixtureOpaqueFolder+/==',discordId='523456789012345678',dropboxId='id:FixtureFolderAb123456',presentationId='DeckFixture_A123',calendarId='AAMkCalendarFixture+/==',linearId='44444444-1234-4abc-8def-444444444444',asanaId='4444444444444444',oneId='0123ExactFolder',classId='1111111111111111',gitlabPath='Group/Subgroup/exact-project',formId='FormExactFixture-abcdef';
const commands={
  [FORMS]:[{label:'Prepare form metadata',text:`Read Google Forms metadata for form ID "${formId}"`}],
  [GITLAB]:[{label:'Prepare project metadata',text:`Read GitLab project metadata for project path "${gitlabPath}"`},{label:'Prepare 10-issue metadata',text:`Read GitLab issues from project path "${gitlabPath}" limit 10`}],
  [TASK]:[{label:'Prepare list metadata',text:'Read Google Tasks metadata for list ID '+taskId},{label:'Prepare 10-task page',text:'Read 10 tasks from Google Tasks list ID '+taskId}],
  [CONTACT]:[{label:'Prepare contact read',text:'Read Google Contacts resource '+contactId}],
  [SHEET]:[{label:'Prepare sheet metadata',text:'Read Google Sheets metadata for spreadsheet ID '+sheetId}],
  [OUTLOOK]:[{label:'Prepare folder metadata',text:`Read Outlook Mail metadata for folder ID "${outlookId}"`},{label:'Prepare 5-message page',text:`Read 5 Outlook Mail messages from folder ID "${outlookId}"`}],
  [DISCORD]:[{label:'Prepare channel metadata',text:'Read Discord metadata for channel ID '+discordId},{label:'Prepare 5-message page',text:'Read 5 Discord messages from channel ID '+discordId}],
  [DROPBOX]:[{label:'Prepare item metadata',text:'Read Dropbox metadata for item ID '+dropboxId},{label:'Prepare 10-item page',text:'List 10 Dropbox items from folder ID '+dropboxId}],
  [SLIDES]:[{label:'Prepare presentation metadata',text:'Read Google Slides metadata for presentation ID '+presentationId},{label:'Prepare saved page 1 text',text:'Read Google Slides text from presentation ID '+presentationId+' page ID page:Fixture_55'},{label:'Prepare saved page 2 text',text:'Read Google Slides text from presentation ID '+presentationId+' page ID page:Fixture_02'}],
  [OUTLOOK_CALENDAR]:[{label:'Prepare calendar metadata',text:`Read Outlook Calendar metadata for calendar ID "${calendarId}"`}],
  [LINEAR]:[{label:'Prepare project metadata',text:`Read Linear metadata for project ID ${linearId}`},{label:'Prepare issue metadata',text:`Read Linear issues from project ID ${linearId} limit 10`}],
  [ASANA]:[{label:'Prepare project metadata',text:`Read Asana metadata for project ID ${asanaId}`},{label:'Prepare task metadata',text:`Read Asana tasks from project ID ${asanaId} limit 10`}],
  [CLASSROOM]:[{label:'Prepare course metadata',text:`Read Google Classroom metadata for course ID ${classId}`},{label:'Prepare coursework metadata',text:`Read Google Classroom coursework from course ID ${classId} limit 10`}],
  [ONEDRIVE]:[{label:'Prepare item metadata',text:`Read OneDrive metadata for item ID "${oneId}"`},{label:'Prepare 10-item page',text:`Read OneDrive children from folder ID "${oneId}" limit 10`}],
};
const kinds={[TASK]:'List',[CONTACT]:'Contact record',[SHEET]:'Spreadsheet',[OUTLOOK]:'Folder',[DISCORD]:'Channel',[DROPBOX]:'Item',[SLIDES]:'Presentation',[OUTLOOK_CALENDAR]:'Calendar',[LINEAR]:'Project',[ASANA]:'Project',[ONEDRIVE]:'Item',[CLASSROOM]:'Course',[GITLAB]:'Project',[FORMS]:'Form'},idsByFamily={[TASK]:taskId,[CONTACT]:contactId,[SHEET]:sheetId,[OUTLOOK]:outlookId,[DISCORD]:discordId,[DROPBOX]:dropboxId,[SLIDES]:presentationId,[OUTLOOK_CALENDAR]:calendarId,[LINEAR]:linearId,[ASANA]:asanaId,[ONEDRIVE]:oneId,[CLASSROOM]:classId,[GITLAB]:gitlabPath,[FORMS]:formId};
const notebookId='OneNotebook_Fixture123456',sectionId='OneSection_Fixture654321';
const notebookCommand={label:'Prepare notebook metadata',text:`Read OneNote notebook metadata for notebook ID "${notebookId}"`};
const sectionCommands=[{label:'Prepare section metadata',text:`Read OneNote section metadata for notebook ID "${notebookId}" section ID "${sectionId}"`},{label:'Prepare 10-page metadata',text:`Read OneNote pages from notebook ID "${notebookId}" section ID "${sectionId}" limit 10`}];
const trelloBoard='a1'.repeat(12),trelloCard='b2'.repeat(12);
const boardCommand={label:'Prepare board metadata',text:`Read Trello board metadata for board ID "${trelloBoard}"`},cardCommand={label:'Prepare card metadata',text:`Read Trello card metadata for board ID "${trelloBoard}" card ID "${trelloCard}"`};
const page=(namespace,scope=4,generation=7)=>({namespace,scope,generation,targets:namespace===TRELLO?[{label:'Saved target 1 · …'+trelloBoard.slice(-6),commands:[boardCommand]},{label:'Saved target 2 · …'+trelloCard.slice(-6),commands:[cardCommand]}]:namespace===ONENOTE?[{label:'Saved target 1 · …'+notebookId.slice(-6),commands:[notebookCommand]},{label:'Saved target 2 · …'+sectionId.slice(-6),commands:sectionCommands}]:[{label:`${kinds[namespace]} 1 · …${idsByFamily[namespace].slice(-6)}`,commands:commands[namespace]}]});
function fixture(source){
  const ids={};for(const id of ['studio-room','studio-read-connections','send','text','studio-read-targets','studio-read-target-title','studio-read-target-status','studio-read-target-list'])ids[id]=new Element();
  ids['studio-read-targets'].hidden=true;
  const document={hidden:false,createElement:tag=>new Element(tag)};
  class Event{constructor(type){this.type=type;}}
  const code=section(source,'  const outlookFolderAliases=','  button(\'studio-read-target-close\'');
  const node=section(source,'  const node =','  function stopMicCheck()');
  const result=new Function('document','Event','ids','entries',`const $=id=>ids[id],text=(id,v)=>$(id).textContent=v;${node}\nlet connectionControlsEnabled=true,directoryVisibility='normal',ready=true,muted=false,ended=false,latestScope=4,connectionSelection=null,readTargetSelection=null,readTargetTimer=null,directoryEntries=entries;let scope=4,generation=7,idle=true,requestCount=0;const requests=[];const clearTimeout=()=>{},setTimeout=()=>1,closeConnectionGuide=()=>{},clearConnectionReview=()=>{connectionSelection=null;};const connectionNonce=()=>String(++requestCount).padStart(24,'0');const readTargetRequest=value=>{requests.push(value);return true;};const readTargetBinding=()=>idle?{scope,generation}:null;\n${code}\nreturn {targetRowAllowed,targetLive,readTargetProjection,openReadTargets,readTargetResponse,clearReadTargets,syncReadTargets,requests,selection:()=>readTargetSelection,state(v){if(Object.hasOwn(v,'scope'))scope=v.scope;if(Object.hasOwn(v,'latestScope'))latestScope=v.latestScope;if(Object.hasOwn(v,'generation'))generation=v.generation;if(Object.hasOwn(v,'idle'))idle=v.idle;if(Object.hasOwn(v,'visibility'))directoryVisibility=v.visibility;if(Object.hasOwn(v,'muted'))muted=v.muted;if(Object.hasOwn(v,'ended'))ended=v.ended;if(Object.hasOwn(v,'entries'))directoryEntries=v.entries;syncReadTargets();}};`)(document,Event,ids,entries);
  return {ids,document,view:result};
}
function transportFixture(voice){
  const block=section(voice,'const readTargetNamespaces=','window.VanceStudio?.setMediaIdle');
  const wire=[];let request,binding;
  const window={VanceStudio:{setReadTargets:(r,b)=>{request=r;binding=b;}}};
  const api=new Function('window','wire',`let studioReadConnectionControls=true,studioOwnerOffline=false,studioCompanyActive=false,connected=true,closed=false,companyMuted=false,browserMute=false,priorityPending=null,pending=false,stream=null,micStarting=false,transcribing=false,finishing=false,awaitingTranscript=null,transcriptReview=null,companyScope=4,generation=7,playing=false;const WebSocket={OPEN:1},ws={readyState:1};const replyIsPlaying=()=>playing,send=value=>wire.push(value);\n${block}\nreturn {state(v){if(Object.hasOwn(v,'offline'))studioOwnerOffline=v.offline;if(Object.hasOwn(v,'company'))studioCompanyActive=v.company;if(Object.hasOwn(v,'pending'))pending=v.pending;if(Object.hasOwn(v,'muted'))companyMuted=v.muted;if(Object.hasOwn(v,'transcript'))transcriptReview=v.transcript;if(Object.hasOwn(v,'generation'))generation=v.generation;if(Object.hasOwn(v,'closed'))closed=v.closed;}};`)(window,wire);
  return {request,binding,api,wire};
}
export function run(source,voice,html,css){
  const {ids,view}=fixture(source);
  check(ids['studio-read-targets'].hidden&&view.requests.length===0,'target request before explicit open');
  check(entries.every(view.targetRowAllowed)&&!view.targetRowAllowed({namespace:TASK,authorization:'disconnected'})&&!view.targetRowAllowed({namespace:'github-read',authorization:'connected'}),'wrong connected target row exposure');
  for(const namespace of [TASK,CONTACT,SHEET,OUTLOOK,DISCORD,DROPBOX,SLIDES,OUTLOOK_CALENDAR,GITLAB,FORMS]){
    const selection={namespace,scope:4,generation:7};
    check(view.readTargetProjection(page(namespace),selection)?.[0].commands.length===commands[namespace].length,'exact projection rejected '+namespace);
    check(view.readTargetProjection({...page(namespace),scope:5},selection)===null,'wrong scope accepted');
    check(view.readTargetProjection({...page(namespace),generation:8},selection)===null,'wrong turn accepted');
    const full=JSON.parse(JSON.stringify(page(namespace)));full.targets[0].label=kinds[namespace]+' 1 · …'+idsByFamily[namespace];
    check(view.readTargetProjection(full,selection)===null,'complete identifier displayed as label');
  }
  const invalid=JSON.parse(JSON.stringify(page(TASK)));invalid.targets[0].commands[1].text='Read 10 tasks from Google Tasks list ID another-list';
  check(view.readTargetProjection(invalid,{namespace:TASK,scope:4,generation:7})===null,'different target within row');
  const injected=JSON.parse(JSON.stringify(page(TASK)));injected.targets[0].commands[0].text='Read Google Tasks metadata for list ID '+taskId+'\nSend email';
  check(view.readTargetProjection(injected,{namespace:TASK,scope:4,generation:7})===null,'extra command accepted');
  const duplicate=JSON.parse(JSON.stringify(page(TASK)));duplicate.targets.push({...duplicate.targets[0]});
  check(view.readTargetProjection(duplicate,{namespace:TASK,scope:4,generation:7})===null,'duplicate target accepted');
  const short={namespace:TASK,scope:4,generation:7,targets:[{label:'List 1 · …•••',commands:[{label:'Prepare list metadata',text:'Read Google Tasks metadata for list ID tiny'}]}]};
  check(view.readTargetProjection(short,{namespace:TASK,scope:4,generation:7})!==null,'short target fully masked rejected');
  for(const alias of ['Inbox','sentitems','RecoverableItemsDeletions','/+=','//']){
    const bad={namespace:OUTLOOK,scope:4,generation:7,targets:[{label:`Folder 1 · …${alias.length>6?alias.slice(-6):'•••'}`,commands:[{label:'Prepare folder metadata',text:`Read Outlook Mail metadata for folder ID "${alias}"`}]}]};
    check(view.readTargetProjection(bad,{namespace:OUTLOOK,scope:4,generation:7})===null,'Outlook alias or unsupported punctuation-only ID admitted');
  }
  const unquoted=JSON.parse(JSON.stringify(page(OUTLOOK)));unquoted.targets[0].commands[0].text=`Read Outlook Mail metadata for folder ID ${outlookId}`;
  check(view.readTargetProjection(unquoted,{namespace:OUTLOOK,scope:4,generation:7})===null,'noncanonical Outlook literal accepted');
  for(const id of ['023456789012345678','18446744073709551616','1234567890123456','#course-notices','"523456789012345678"','523456789012345678\n']){
    const bad={namespace:DISCORD,scope:4,generation:7,targets:[{label:'Channel 1 · …'+id.slice(-6),commands:[{label:'Prepare channel metadata',text:'Read Discord metadata for channel ID '+id}]}]};
    check(view.readTargetProjection(bad,{namespace:DISCORD,scope:4,generation:7})===null,'noncanonical or out-of-range Discord snowflake admitted');
  }
  const maximum='18446744073709551615',validMax={namespace:DISCORD,scope:4,generation:7,targets:[{label:'Channel 1 · …'+maximum.slice(-6),commands:[{label:'Prepare channel metadata',text:'Read Discord metadata for channel ID '+maximum}]}]};
  check(view.readTargetProjection(validMax,{namespace:DISCORD,scope:4,generation:7})!==null,'exact maximum uint64 snowflake rejected');
  const mismatched=JSON.parse(JSON.stringify(page(DISCORD)));mismatched.targets[0].commands[1].text='Read 5 Discord messages from channel ID 623456789012345678';
  check(view.readTargetProjection(mismatched,{namespace:DISCORD,scope:4,generation:7})===null,'different Discord channel within row accepted');
  for(const id of ['id:abc','/folder','https://dropbox.test/file','id:fixture+id','id:fixture/id','id:fixtureId\n','ID:fixtureId']){
    const bad={namespace:DROPBOX,scope:4,generation:7,targets:[{label:'Item 1 · …'+id.slice(-6),commands:[{label:'Prepare item metadata',text:'Read Dropbox metadata for item ID '+id}]}]};
    check(view.readTargetProjection(bad,{namespace:DROPBOX,scope:4,generation:7})===null,'noncanonical Dropbox ID admitted');
  }
  const metadataOnly=JSON.parse(JSON.stringify(page(DROPBOX)));metadataOnly.targets[0].commands.pop();
  check(view.readTargetProjection(metadataOnly,{namespace:DROPBOX,scope:4,generation:7})?.[0].commands.length===1,'host file metadata-only row rejected');
  const mismatchDropbox=JSON.parse(JSON.stringify(page(DROPBOX)));mismatchDropbox.targets[0].commands[1].text='List 10 Dropbox items from folder ID id:AnotherFolder';
  check(view.readTargetProjection(mismatchDropbox,{namespace:DROPBOX,scope:4,generation:7})===null,'different Dropbox item within row accepted');
  const slideBinding={namespace:SLIDES,scope:4,generation:7};
  const mismatchSlide=structuredClone(page(SLIDES));mismatchSlide.targets[0].commands[1].text=mismatchSlide.targets[0].commands[1].text.replace(presentationId,'OtherDeck');check(view.readTargetProjection(mismatchSlide,slideBinding)===null,'wrong parent presentation accepted');
  const duplicateSlide=structuredClone(page(SLIDES));duplicateSlide.targets[0].commands[2].text=duplicateSlide.targets[0].commands[1].text;check(view.readTargetProjection(duplicateSlide,slideBinding)===null,'duplicate page accepted');
  const injectedPage=structuredClone(page(SLIDES));injectedPage.targets[0].commands[1].text+='\nSend email';check(view.readTargetProjection(injectedPage,slideBinding)===null,'compound page command accepted');
  for(const alias of ['default','primary','mycalendar','calendarView','//']){
    const invalid={namespace:OUTLOOK_CALENDAR,scope:4,generation:7,targets:[{label:`Calendar 1 · …${alias.length>6?alias.slice(-6):'•••'}`,commands:[{label:'Prepare calendar metadata',text:`Read Outlook Calendar metadata for calendar ID "${alias}"`}]}]};
    check(view.readTargetProjection(invalid,{namespace:OUTLOOK_CALENDAR,scope:4,generation:7})===null,'calendar alias admitted');
  }
  const linearBinding={namespace:LINEAR,scope:4,generation:7};
  for(const bad of ['00000000-0000-0000-0000-000000000000','44444444-1234-4ABC-8def-444444444444','project-name',linearId+'\n']){
    const invalid={namespace:LINEAR,scope:4,generation:7,targets:[{label:`Project 1 · …${bad.slice(-6)}`,commands:[{label:'Prepare project metadata',text:`Read Linear metadata for project ID ${bad}`}]}]};
    check(view.readTargetProjection(invalid,linearBinding)===null,'invalid Linear project admitted');
  }
  const wrongProject=structuredClone(page(LINEAR));wrongProject.targets[0].commands[1].text=wrongProject.targets[0].commands[1].text.replace(linearId,'55555555-1234-4abc-8def-555555555555');check(view.readTargetProjection(wrongProject,linearBinding)===null,'mixed Linear project admitted');
  const modifiedLimit=structuredClone(page(LINEAR));modifiedLimit.targets[0].commands[1].text=modifiedLimit.targets[0].commands[1].text.replace('limit 10','limit 25');check(view.readTargetProjection(modifiedLimit,linearBinding)===null,'forged chooser limit admitted');
  const asanaBinding={namespace:ASANA,scope:4,generation:7};
  for(const bad of ['0','0444444444444444','project-name','1'.repeat(65),asanaId+'\n']){
    const invalid={namespace:ASANA,scope:4,generation:7,targets:[{label:`Project 1 · …${bad.length>6?bad.slice(-6):'•••'}`,commands:[{label:'Prepare project metadata',text:`Read Asana metadata for project ID ${bad}`}]}]};
    check(view.readTargetProjection(invalid,asanaBinding)===null,'invalid Asana project admitted');
  }
  const wrongAsana=structuredClone(page(ASANA));wrongAsana.targets[0].commands[1].text=wrongAsana.targets[0].commands[1].text.replace(asanaId,'5555555555555555');check(view.readTargetProjection(wrongAsana,asanaBinding)===null,'mixed Asana project admitted');
  const modifiedAsana=structuredClone(page(ASANA));modifiedAsana.targets[0].commands[1].text=modifiedAsana.targets[0].commands[1].text.replace('limit 10','limit 25');check(view.readTargetProjection(modifiedAsana,asanaBinding)===null,'forged Asana chooser limit admitted');
  const oneBinding={namespace:ONEDRIVE,scope:4,generation:7};
  for(const bad of ['root','me','sharedwithme','/folder','https://onedrive.test/a','x'.repeat(513),oneId+'\n']){
    const invalid={namespace:ONEDRIVE,scope:4,generation:7,targets:[{label:`Item 1 · …${bad.length>6?bad.slice(-6):'•••'}`,commands:[{label:'Prepare item metadata',text:`Read OneDrive metadata for item ID "${bad}"`}]}]};
    check(view.readTargetProjection(invalid,oneBinding)===null,'invalid OneDrive item admitted');
  }
  const wrongOne=structuredClone(page(ONEDRIVE));wrongOne.targets[0].commands[1].text=wrongOne.targets[0].commands[1].text.replace(oneId,'0123OtherFolder');check(view.readTargetProjection(wrongOne,oneBinding)===null,'mixed OneDrive item admitted');
  const fileOnly=structuredClone(page(ONEDRIVE));fileOnly.targets[0].commands.pop();check(view.readTargetProjection(fileOnly,oneBinding)?.[0].commands.length===1,'file-only admitted metadata missing');
  const classroomBinding={namespace:CLASSROOM,scope:4,generation:7};
  check(view.readTargetProjection(page(CLASSROOM),classroomBinding)?.[0].commands.length===2,'exact Classroom chooser missing');
  const badClass=structuredClone(page(CLASSROOM));badClass.targets[0].commands[1].text=badClass.targets[0].commands[1].text.replace(classId,'2222222222222222');check(view.readTargetProjection(badClass,classroomBinding)===null,'mixed course admitted');
  const badClassLimit=structuredClone(page(CLASSROOM));badClassLimit.targets[0].commands[1].text=badClassLimit.targets[0].commands[1].text.replace('limit 10','limit 25');check(view.readTargetProjection(badClassLimit,classroomBinding)===null,'forged course limit admitted');
  const noteBinding={namespace:ONENOTE,scope:4,generation:7};
  check(view.readTargetProjection(page(ONENOTE),noteBinding)?.length===2,'OneNote exact notebook/section rows missing');
  const mixed=structuredClone(page(ONENOTE));mixed.targets[1].commands[1].text=mixed.targets[1].commands[1].text.replace(notebookId,'ForeignNotebook');check(view.readTargetProjection(mixed,noteBinding)===null,'mixed pair admitted');
  const mixedSection=structuredClone(page(ONENOTE));mixedSection.targets[1].commands[1].text=mixedSection.targets[1].commands[1].text.replace(sectionId,'WrongSection');check(view.readTargetProjection(mixedSection,noteBinding)===null,'mixed section admitted');
  const wrongMask=structuredClone(page(ONENOTE));wrongMask.targets[1].label='Saved target 2 · …'+notebookId.slice(-6);check(view.readTargetProjection(wrongMask,noteBinding)===null,'masked wrong target');
  const compound=structuredClone(page(ONENOTE));compound.targets[0].commands.push(sectionCommands[0]);check(view.readTargetProjection(compound,noteBinding)===null,'mixed notebook/section row admitted');
  const longPair=structuredClone(page(ONENOTE));longPair.targets[1].commands=sectionCommands.map(c=>({...c,text:c.text.replace(notebookId,'a'.repeat(500)).replace(sectionId,'b'.repeat(401))}));longPair.targets[1].label='Saved target 2 · …bbbbbb';check(view.readTargetProjection(longPair,noteBinding)===null,'oversize pair admitted');
  const aliases=structuredClone(page(ONENOTE));aliases.targets[0]={label:'Saved target 1 · …•••',commands:[{label:'Prepare notebook metadata',text:'Read OneNote notebook metadata for notebook ID "root"'}]};check(view.readTargetProjection(aliases,noteBinding)===null,'alias admitted');
  const noteMaximum={...page(ONENOTE),targets:[]};for(let i=0;i<20;i++){const n='Notebook_'+String(i).padStart(6,'0'),t='Section_'+String(i).padStart(6,'0');noteMaximum.targets.push({label:'Saved target '+(i+1)+' · …'+n.slice(-6),commands:[{label:'Prepare notebook metadata',text:`Read OneNote notebook metadata for notebook ID "${n}"`}]});noteMaximum.targets.push({label:'Saved target '+(i+21)+' · …'+t.slice(-6),commands:[{label:'Prepare section metadata',text:`Read OneNote section metadata for notebook ID "${n}" section ID "${t}"`}]});}check(view.readTargetProjection(noteMaximum,noteBinding)?.length===40,'closed 20+20 noteMaximum rejected');noteMaximum.targets[1]={label:'Saved target 21 · …extra1',commands:[{label:'Prepare notebook metadata',text:'Read OneNote notebook metadata for notebook ID "Notebook_extra1"'}]};check(view.readTargetProjection(noteMaximum,noteBinding)===null,'over 20 notebooks admitted');
  const formsBinding={namespace:FORMS,scope:4,generation:7};
  for(const bad of ['https://forms.google.com/x','group/form','a b','a'.repeat(257),'form%20id','form.id']){const f=structuredClone(page(FORMS));f.targets[0].commands[0].text=f.targets[0].commands[0].text.replace(formId,bad);f.targets[0].label='Form 1 · …'+(bad.length>6?bad.slice(-6):'•••');check(view.readTargetProjection(f,formsBinding)===null,'noncanonical Forms ID admitted');}
  const missingQuote=structuredClone(page(FORMS));missingQuote.targets[0].commands[0].text=`Read Google Forms metadata for form ID ${formId}`;check(view.readTargetProjection(missingQuote,formsBinding)===null,'unquoted Forms command accepted');
  const gitlabBinding={namespace:GITLAB,scope:4,generation:7};
  for(const bad of ['onepart','/group/project','group/project/','group/../project','group/project.git','group./project','group.git/project','group/project.','group/a b','group/%2Fproject','https://gitlab.test/project',Array(5).fill('a'.repeat(64)).join('/'),'group/'+'a'.repeat(65),'a/b/c/d/e/f/g']){const f=structuredClone(page(GITLAB));for(const cmd of f.targets[0].commands)cmd.text=cmd.text.replace(gitlabPath,bad);f.targets[0].label='Project 1 · …'+(bad.length>6?bad.slice(-6):'•••');check(view.readTargetProjection(f,gitlabBinding)===null,'noncanonical GitLab path admitted');}
  const gitlabOther=structuredClone(page(GITLAB));gitlabOther.targets[0].commands[1].text=gitlabOther.targets[0].commands[1].text.replace(gitlabPath,gitlabPath.toLowerCase());check(view.readTargetProjection(gitlabOther,gitlabBinding)===null,'case-distinct GitLab project accepted on same row');
  const gitlabLimit=structuredClone(page(GITLAB));gitlabLimit.targets[0].commands[1].text=gitlabLimit.targets[0].commands[1].text.replace('limit 10','limit 20');check(view.readTargetProjection(gitlabLimit,gitlabBinding)===null,'wrong page limit accepted');
  const trelloBinding={namespace:TRELLO,scope:4,generation:7};
  check(view.readTargetProjection(page(TRELLO),trelloBinding)?.length===2,'Trello exact board/card rows missing');
  for(const bad of [trelloBoard.toUpperCase(),'1'.repeat(23),'1'.repeat(25),'shortname','https://trello.test/board']){const f=structuredClone(page(TRELLO));f.targets[0].commands[0].text=f.targets[0].commands[0].text.replace(trelloBoard,bad);f.targets[0].label='Saved target 1 · …'+(bad.length>6?bad.slice(-6):'•••');check(view.readTargetProjection(f,trelloBinding)===null,'noncanonical Trello board admitted');}
  const trelloMixed=structuredClone(page(TRELLO));trelloMixed.targets[1].commands.push(boardCommand);check(view.readTargetProjection(trelloMixed,trelloBinding)===null,'mixed board/card row admitted');
  const trelloMask=structuredClone(page(TRELLO));trelloMask.targets[1].label='Saved target 2 · …'+trelloBoard.slice(-6);check(view.readTargetProjection(trelloMask,trelloBinding)===null,'wrong card mask admitted');
  const trelloDup=structuredClone(page(TRELLO));trelloDup.targets.push({label:'Saved target 3 · …'+trelloCard.slice(-6),commands:[{...cardCommand,text:cardCommand.text.replace(trelloBoard,'c3'.repeat(12))}]});check(view.readTargetProjection(trelloDup,trelloBinding)===null,'duplicate card with foreign parent admitted');
  const trelloMax={...page(TRELLO),targets:[]};for(let i=0;i<20;i++){const p=i.toString(16).padStart(24,'0'),c=(i+100).toString(16).padStart(24,'0');trelloMax.targets.push({label:'Saved target '+(i+1)+' · …'+p.slice(-6),commands:[{label:'Prepare board metadata',text:`Read Trello board metadata for board ID "${p}"`}]});trelloMax.targets.push({label:'Saved target '+(i+21)+' · …'+c.slice(-6),commands:[{label:'Prepare card metadata',text:`Read Trello card metadata for board ID "${p}" card ID "${c}"`}]});}check(view.readTargetProjection(trelloMax,trelloBinding)?.length===40,'exact Trello 20+20 maximum rejected');trelloMax.targets[1]={label:'Saved target 21 · …123456',commands:[{label:'Prepare board metadata',text:'Read Trello board metadata for board ID "aaaaaaaaaaaaaaaaaa123456"'}]};check(view.readTargetProjection(trelloMax,trelloBinding)===null,'over 20 Trello boards admitted');
  view.openReadTargets(entries[0]);const first=view.requests[0];
  check(first.namespace===TASK&&first.scope===4&&first.generation===7&&first.request.length===24&&!ids['studio-read-targets'].hidden,'exact local request not sent');
  const response={type:'studio-read-targets',...first,page:page(TASK)};
  view.readTargetResponse({...response,request:'f'.repeat(24)});check(ids['studio-read-target-list'].children.length===0,'wrong nonce displayed');
  view.readTargetResponse({...response,generation:8});check(ids['studio-read-target-list'].children.length===0,'wrong generation displayed');
  view.readTargetResponse(response);const list=ids['studio-read-target-list'],buttons=list.querySelectorAll('button');
  check(buttons.length===2&&list.textContent.includes('…abcdef')&&!list.textContent.includes(taskId)&&buttons.every(button=>!JSON.stringify(button.attributes).includes(taskId)),'masked list or accessible label leaked full identifier');
  ids.text.value='Keep my draft';view.syncReadTargets();buttons[1].click();check(ids.text.value==='Keep my draft'&&buttons[1].disabled,'nonempty composer overwritten');
  ids.text.value='';view.syncReadTargets();buttons[1].click();
  check(ids.text.value===commands[TASK][1].text&&ids.text.focused&&ids.text.events.join(',')==='input'&&ids['studio-read-targets'].hidden&&list.children.length===0,'selection did not copy-only/focus/close');
  buttons[0].click();check(ids.text.value===commands[TASK][1].text,'stale click overwrote current composer');
  ids.text.value='';view.openReadTargets(entries[1]);const second=view.requests[1];view.readTargetResponse(response);check(list.children.length===0,'late old family response displayed');
  view.readTargetResponse({type:'studio-read-targets',...second,page:page(CONTACT)});const old=list.querySelectorAll('button')[0];
  check(old&&!list.textContent.includes(contactId),'contact id visible outside composer');
  view.state({generation:8});old.click();check(ids['studio-read-targets'].hidden&&ids.text.value==='','stale generation click copied');
  view.openReadTargets(entries[2]);const third=view.requests[2];view.readTargetResponse({type:'studio-read-targets',...third,page:page(SHEET,4,8)});
  view.state({entries:entries.map(entry=>entry.namespace===SHEET?{...entry,authorization:'disconnected'}:entry)});check(ids['studio-read-targets'].hidden,'revoked target remained visible');
  view.state({entries,visibility:'private'});view.openReadTargets(entries[0]);check(view.requests.length===3,'private request allowed');
  view.state({visibility:'offline'});view.openReadTargets(entries[0]);check(view.requests.length===3,'offline request allowed');
  view.state({visibility:'normal',muted:true});view.openReadTargets(entries[0]);check(view.requests.length===3,'muted request allowed');
  view.state({muted:false});view.openReadTargets(entries[3]);const fourth=view.requests[3];view.readTargetResponse({type:'studio-read-targets',...fourth,page:page(OUTLOOK,4,8)});const outlookButtons=list.querySelectorAll('button');
  check(outlookButtons.length===2&&!list.textContent.includes(outlookId)&&outlookButtons.every(button=>!JSON.stringify(button.attributes).includes(outlookId)),'Outlook full folder ID leaked');
  outlookButtons[1].click();check(ids.text.value===commands[OUTLOOK][1].text&&ids['studio-read-targets'].hidden,'Outlook page command not copied exactly');
  ids.text.value='';view.openReadTargets(entries[4]);const fifth=view.requests[4];view.readTargetResponse({type:'studio-read-targets',...fifth,page:page(DISCORD,4,8)});
  const discordButtons=list.querySelectorAll('button');
  check(discordButtons.length===2&&list.textContent.includes('…345678')&&!list.textContent.includes(discordId)&&discordButtons.every(button=>!JSON.stringify(button.attributes).includes(discordId)),'Discord full channel ID leaked outside composer');
  discordButtons[1].click();check(ids.text.value===commands[DISCORD][1].text&&ids['studio-read-targets'].hidden,'Discord page command not copied exactly');
  ids.text.value='';view.openReadTargets(entries[5]);const sixth=view.requests[5];view.readTargetResponse({type:'studio-read-targets',...sixth,page:page(DROPBOX,4,8)});
  const dropboxButtons=list.querySelectorAll('button');
  check(dropboxButtons.length===2&&list.textContent.includes('…123456')&&!list.textContent.includes(dropboxId)&&dropboxButtons.every(button=>!JSON.stringify(button.attributes).includes(dropboxId)),'Dropbox full item ID leaked outside composer');
  dropboxButtons[1].click();check(ids.text.value===commands[DROPBOX][1].text&&ids['studio-read-targets'].hidden,'Dropbox page command not copied exactly');
  const transport=transportFixture(voice),good={namespace:TASK,scope:4,generation:7,request:'a'.repeat(24)};
  check(transport.binding().generation===7&&transport.request(good)&&JSON.stringify(transport.wire[0])===JSON.stringify({type:'studio-read-targets',namespace:TASK,request:good.request,scope:4,generation:7}),'controller did not send exact projection frame');
  check(transport.request({...good,namespace:OUTLOOK})&&transport.wire[1].namespace===OUTLOOK,'Outlook controller namespace missing');
  check(transport.request({...good,namespace:DISCORD})&&transport.wire[2].namespace===DISCORD,'Discord controller namespace missing');
  check(transport.request({...good,namespace:DROPBOX})&&transport.wire[3].namespace===DROPBOX,'Dropbox controller namespace missing');
  check(transport.request({...good,namespace:SLIDES})&&transport.wire[4].namespace===SLIDES,'Slides controller namespace missing');
  check(transport.request({...good,namespace:OUTLOOK_CALENDAR})&&transport.wire[5].namespace===OUTLOOK_CALENDAR,'Outlook Calendar controller namespace missing');
  check(transport.request({...good,namespace:LINEAR})&&transport.wire[6].namespace===LINEAR,'Linear controller namespace missing');
  check(transport.request({...good,namespace:ASANA})&&transport.wire[7].namespace===ASANA,'Asana controller namespace missing');
  check(transport.request({...good,namespace:ONEDRIVE})&&transport.wire[8].namespace===ONEDRIVE,'OneDrive controller namespace missing');
  check(transport.request({...good,namespace:CLASSROOM})&&transport.wire[9].namespace===CLASSROOM,'Classroom controller namespace missing');
  check(transport.request({...good,namespace:ONENOTE})&&transport.wire[10].namespace===ONENOTE,'OneNote controller namespace missing');
  check(transport.request({...good,namespace:TRELLO})&&transport.wire[11].namespace===TRELLO,'Trello controller namespace missing');
  check(transport.request({...good,namespace:GITLAB})&&transport.wire[12].namespace===GITLAB,'GitLab controller namespace missing');
  check(transport.request({...good,namespace:FORMS})&&transport.wire[13].namespace===FORMS,'Forms controller namespace missing');
  for(const wrong of [{...good,namespace:'github-read'},{...good,scope:5},{...good,generation:8},{...good,request:'x'}])check(transport.request(wrong)===false,'wrong wire binding admitted');
  for(const state of [{offline:true},{company:true},{pending:true},{muted:true},{transcript:'review'},{closed:true}]){
    const f=transportFixture(voice);f.api.state(state);check(f.binding()===null&&f.request(good)===false&&f.wire.length===0,'blocked wire state admitted');
  }
  check(section(voice,'function submitText(','function loadVoices(').includes('clearReadTargets')&&section(voice,'function stopSpeaking(','function speak(').includes('clearReadTargets')&&section(voice,'function clearPrivateMedia(','function requestPriorityMute(').includes('clearReadTargets'),'actual lifecycle did not clear chooser');
  check(source.includes("else if(value.type==='studio-read-targets'){readTargetResponse(value);}")&&voice.includes("if(value.type==='studio-read-targets')"),'response route missing');
  check(html.includes('id="studio-read-targets"')&&html.includes('Choose an operation to fill the empty message field')&&css.includes('.read-target-operation { min-height:44px; }'),'visible guidance or mobile touch boundary missing');
  return {only_sixteen_connected_families:true,closed_exact_commands:true,masked_ids:true,slides_exact_parent_and_distinct_page:true,calendar_exact_non_alias:true,linear_exact_uuid_and_limit:true,asana_exact_gid_and_limit:true,onedrive_exact_item_and_folder:true,classroom_exact_course_and_limit:true,onenote_exact_pair_and_40_targets:true,trello_exact_pair_and_40_targets:true,gitlab_exact_case_sensitive_bounded_path:true,forms_exact_quoted_opaque_id:true,no_auto_send:true,empty_composer_only:true,nonce_scope_generation:true,stale_revoked_private_offline_mute:true,actual_controller_wire:true,lifecycle_and_mobile_source:true,evidence:'production JS deterministic DOM + transport; not actual browser'};
}
if(process.argv[1]&&fileURLToPath(import.meta.url)===process.argv[1]){
  const source=name=>readFileSync(new URL('../prototype/imperium/pilot/voice_lab/'+name,import.meta.url),'utf8');
  console.log(JSON.stringify(run(source('studio.js'),source('voice.js'),source('index.html'),source('studio.css'))));
}
