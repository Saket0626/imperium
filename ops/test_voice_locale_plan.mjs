// The actual local delivery selector, not native language/acoustic evidence.
import {readFileSync} from 'node:fs';
import {fileURLToPath} from 'node:url';
const check=(v,m)=>{if(!v)throw Error(m);};
export function run(source){
  const first=source.indexOf('function voiceLocaleTag('),last=source.indexOf('function loadVoices(',first);check(first>=0&&last>first,'missing exact selector');
  const {voiceLocalePlan,voiceLocaleTag}=new Function(source.slice(first,last)+'\nreturn {voiceLocalePlan,voiceLocaleTag};')();
  const voices=[{voiceURI:'us',lang:'en-US',localService:true,default:true},{voiceURI:'gb',lang:'en-GB',localService:true},{voiceURI:'es',lang:'es-MX',localService:true},{voiceURI:'no-remote',lang:'fr-FR',localService:false},{voiceURI:'zh',lang:'zh-Hans-CN',localService:true}];
  let p=voiceLocalePlan({language_explicit:false,language:'es-MX'},voices,'gb');check(p.voice.voiceURI==='gb'&&p.pocket,'automatic fallback preference changed stock English');
  p=voiceLocalePlan({language:'en',language_explicit:true,accent:'en-GB'},voices,'us');check(p.voice.voiceURI==='gb'&&!p.pocket&&!p.reason,'exact British regional local voice not selected');
  p=voiceLocalePlan({language:'es',language_explicit:true,accent:null},voices,'us');check(p.voice.voiceURI==='es'&&!p.pocket,'explicit non-English did not select matching local language');
  p=voiceLocalePlan({language:'en',language_explicit:true,accent:null},voices,'gb');check(p.voice.voiceURI==='gb'&&p.pocket,'English language without region excluded Pocket or override');
  p=voiceLocalePlan({language:'en',language_explicit:true,accent:'es-MX'},voices,'es');check(!p.voice&&!p.pocket&&p.reason==='invalid-or-conflicting-locale','conflict silently fell back');
  p=voiceLocalePlan({language:'fr',language_explicit:true},voices,'us');check(!p.voice&&!p.pocket&&p.reason==='no-compatible-installed-voice','remote/nonmatching voice selected');
  p=voiceLocalePlan({language:'en',language_explicit:true,accent:'en-AU'},voices,'us');check(!p.voice&&!p.pocket,'unsupported regional accent silently replaced');
  p=voiceLocalePlan({language:'zh',language_explicit:true,accent:'zh-Hans-CN'},voices,'us');check(p.voice.voiceURI==='zh'&&!p.pocket,'script+region matching broken');
  p=voiceLocalePlan({language:'es-MX'},voices,'us');check(p.voice.voiceURI==='es'&&!p.pocket,'legacy saved non-English lost');
  p=voiceLocalePlan({language_explicit:false},[],'none');check(!p.voice&&p.pocket,'no system voice should not disable valid English Pocket');
  for(const raw of ['British','en-GB\n','en--GB','x-private','en-GB and send email'])check(voiceLocaleTag(raw,true)===null,'malformed/unsupported locale tag admitted');
  check(voiceLocaleTag('en',true)===null&&voiceLocaleTag('en-GB',true).tag==='en-gb'&&voiceLocaleTag('es-419',true).region,'region validation missing');
  return {automatic_and_legacy:true,explicit_language:true,exact_regional_match:true,conflict_and_unavailability:true,local_only_no_remote:true,stock_compatibility:true,script_region:true,closed_locale_syntax:true,evidence:'production pure browser selector; no heard accent or native speech'};
}
if(process.argv[1]&&fileURLToPath(import.meta.url)===process.argv[1])console.log(JSON.stringify(run(readFileSync(new URL('../prototype/imperium/pilot/voice_lab/voice.js',import.meta.url),'utf8'))));
