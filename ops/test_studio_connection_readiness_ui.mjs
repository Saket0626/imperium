// Execute production directory projection, dependency labels and filter logic.
import {readFileSync} from 'node:fs';
import {fileURLToPath} from 'node:url';
const check=(v,m)=>{if(!v)throw Error(m);};
const section=(s,a,b)=>{const i=s.indexOf(a),j=s.indexOf(b,i);check(i>=0&&j>i,'missing '+a);return s.slice(i,j);};
const groups=[{id:'work',label:'Work & planning'},{id:'school',label:'School'},{id:'developer',label:'Developer'}];
function row(namespace,app,label,auth,dependency,guide=null,group='work'){
  return {namespace,group,label,summary:'Exact metadata',mark:'X',authorization:auth,reachability:'reachable',apps:[{id:app,label,authorization:auth}],removable:auth==='connected',setup_guide:guide,setup_dependency:dependency};
}
const policy='provider-policy-and-admission',relay='signed-interaction-relay',https='private-https-redirect';
const entries=[row('trello-read','trello','Trello','connected',policy,'trello'),row('google-classroom-read','classroom','Google Classroom','not-configured',policy,'google-classroom','school'),row('microsoft-onenote-read','onenote','OneNote','disconnected',policy,'microsoft-onenote'),row('discord-read','discord','Discord','unavailable',relay,'discord','school'),row('slack-read','slack','Slack','not-configured',https),row('google-tasks-read','tasks','Google Tasks','disconnected',null,'google-tasks'),row('google-contacts-read','people','Contacts','unavailable',null,'google-contacts'),row('notion-read','notion','Notion','connected',null,'notion')];
const snapshot=(visibility='normal',rows=entries)=>({connection_directory:{version:'vance-connections-v1',visibility,groups,entries:rows}});
export function run(source,html,css){
  const directory=section(source,'  const directoryStateLabels=','  function renderDirectoryFallback('),logic=section(source,'  const setupNeeded=','  function applyDirectoryFilter(');
  const host=new Function(`${directory}\n${logic}\nreturn {directoryProjection,setupBlocked,setupNeeded,directoryUnavailable,directoryCounts,directoryMatch,authorizationLabel,setupDependencyLabels,setupGuides};`)();
  const projected=host.directoryProjection(snapshot()).entries,by=Object.fromEntries(projected.map(e=>[e.namespace,e]));check(projected.length===entries.length&&projected.every(e=>e.reachability==='not-checked'),'reachability or directory count invented');
  check(projected.filter(host.setupBlocked).length===5&&by['trello-read'].authorization==='connected'&&by['trello-read'].removable,'saved blocked authorization altered');
  check(host.authorizationLabel(by['trello-read'],'connected')==='Saved authorization'&&host.authorizationLabel(by['google-classroom-read'],'not-configured')==='Not configured'&&host.authorizationLabel(by['microsoft-onenote-read'],'disconnected')==='Not connected'&&host.authorizationLabel(by['discord-read'],'unavailable')==='Verification unavailable','authorization states collapsed into setup status');
  check(host.authorizationLabel(by['google-tasks-read'],'not-configured')==='Setup needed','ordinary configuration mislabeled');
  const counts=host.directoryCounts(projected);check(JSON.stringify(counts)===JSON.stringify({saved:2,setup:1,blocked:4,unverified:1}),'non-disjoint or inflated summary');
  const filter=(name,query='')=>projected.filter(e=>host.directoryMatch(e,name,query)).map(e=>e.namespace);
  check(filter('setup').join()==='google-tasks-read'&&filter('saved').join()==='trello-read,notion-read'&&filter('unavailable').length===6&&filter('unavailable').includes('trello-read'),'filter conflated setup and saved');
  check(filter('all','live setup unavailable').length===5&&filter('all','signed interaction relay').join()==='discord-read'&&filter('all','private https redirect').join()==='slack-read'&&filter('all','verification unavailable').length===2,'dependency/status search missing');
  for(const visibility of ['offline','private','unavailable'])check(host.directoryProjection(snapshot(visibility)).entries.length===0,'context leaked directory metadata');
  const mismatched=host.directoryProjection(snapshot('normal',[{...entries[0],setup_dependency:null},{...entries[5],setup_dependency:policy},{...entries[3],setup_dependency:'foreign arbitrary reason'}])).entries;
  check(mismatched[0].setup_dependency===policy&&mismatched[1].setup_dependency===null&&mismatched[2].setup_dependency===relay,'malformed declaration unlocked/misclassified');
  const legacy=host.directoryProjection({account_kind:'owner',trello:{state:'not-configured'},slack:{state:'disconnected'}}).entries;check(legacy.find(e=>e.namespace==='trello-read').setup_dependency===policy&&legacy.find(e=>e.namespace==='slack-read').setup_dependency===https,'legacy hard block lost');
  for(const guide of ['trello','google-classroom','microsoft-onenote','discord'])check(host.setupGuides[guide].command===null,'blocked guide gained command');
  check(host.setupGuides['google-tasks'].command.includes('vance-google-tasks-setup.ps1'),'ordinary guide lost');
  check(source.includes("blocked?'Requirements':'Setup guide'")&&source.includes("node('span','connection-badge','Live setup unavailable')")&&source.includes("!setupBlocked(entry)&&typeof guide.command==='string'")&&source.includes('connection surface')&&html.includes('data-connection-filter="unavailable"')&&css.includes('grid-template-columns:repeat(4,minmax(0,1fr))'),'actual UI distinct status/filter/requirements missing');
  return {exact_dependency_enum:true,authorization_independent:true,reachability_not_checked:true,disjoint_counts:true,needs_setup_excludes_blocked:true,unavailable_filter:true,search_requirements:true,legacy_and_malformed_fail_closed:true,no_blocked_command:true,scope_hidden:true,evidence:'production JS deterministic projection/filter, not actual browser'};
}
if(process.argv[1]&&fileURLToPath(import.meta.url)===process.argv[1]){const source=name=>readFileSync(new URL('../prototype/imperium/pilot/voice_lab/'+name,import.meta.url),'utf8');console.log(JSON.stringify(run(source('studio.js'),source('index.html'),source('studio.css'))));}
