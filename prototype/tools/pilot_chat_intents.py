"""Local-only synthetic selector pilot; never dispatch a selected tool.

Measures only this hand-authored intent-family sample, not date interpretation,
fulfillment, account use, permissions, unseen population accuracy or acceptance.
"""
import argparse
import hashlib
import json
from pathlib import Path
import sys
import time
from datetime import datetime, timezone
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from imperium.agent_session import AgentSession, TOOLS, _text
from imperium.local_model import _parse_json
from imperium.runtime import LocalRuntime


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--label",choices=("diagnostic","refined","holdout"),default="refined")
    parser.add_argument("--ids",nargs="*")
    parser.add_argument("--fixture",choices=("development","holdout"),default="development")
    args=parser.parse_args()
    root=Path(__file__).resolve().parents[1]
    fixture=root/('fixtures/chat_intents_holdout.json' if args.fixture=='holdout' else 'fixtures/chat_intents.json')
    content=fixture.read_bytes()
    cases=json.loads(content)['cases']
    if type(cases) is not list or len(cases)!=(8 if args.fixture=="holdout" else 24):raise ValueError('fixture-shape')
    if args.ids:
        cases=[case for case in cases if case["id"] in args.ids]
        if len(cases)!=len(set(args.ids)):raise ValueError("fixture-case-ids")
    runtime=LocalRuntime();results=[]
    report={'scope':__doc__,'fixture_sha256':hashlib.sha256(content).hexdigest(),
        'selector_sha256':hashlib.sha256((root/'imperium/agent_session.py').read_bytes()).hexdigest(),
        'started_at':datetime.now(timezone.utc).isoformat(),'cases':results}
    try:
        runtime.start();deadline=time.monotonic()+60
        while runtime.status()['state']=='loading' and time.monotonic()<deadline:time.sleep(.1)
        if runtime.status()['state']!='ready':raise RuntimeError('runtime-not-ready')
        for case in cases:
            user=_text(case['user'],1024,'fixture-text');history=case.get('history',[])
            if type(history) is not list or len(history)>6:raise ValueError('fixture-history')
            prompt=AgentSession._prompt(history,user)
            _text(prompt,7500,'fixture-prompt')
            result={'id':case['id'],'user':user,'expected':case['expected']}
            try:
                completion=runtime.complete(prompt,max_tokens=512,selector=True)
                result["raw_selection"]=completion.content
                selection=_parse_json(completion.content);tool=selection.get('tool')
                valid=(tool=='none' and set(selection)=={'tool','reply'} and
                    type(selection['reply']) is str and bool(selection['reply'].strip()) and
                    len(selection['reply'].encode('utf-8'))<=2048 and '\x00' not in selection['reply']) or (
                    tool in TOOLS and set(selection)=={'tool','arguments'} and type(selection['arguments']) is dict and not selection['arguments'])
                expected=case['expected'];allowed=[expected['tool']] if 'tool' in expected else expected['ambiguous']
                result.update(selection=selection,format_valid=bool(valid),within_expected_set=bool(valid and tool in allowed),
                    elapsed_seconds=completion.elapsed_seconds,tools_executed=False)
            except Exception as error:
                result.update(error=type(error).__name__,reason=str(error)[:200],format_valid=False,within_expected_set=False,tools_executed=False)
            results.append(result);print(json.dumps(result),flush=True)
    finally:
        runtime.close();report['runtime_final']=runtime.status()
        report['ended_at']=datetime.now(timezone.utc).isoformat()
        report['summary']={'cases_completed':len(results),'format_valid':sum(r['format_valid'] for r in results),
            'within_expected_set':sum(r['within_expected_set'] for r in results),'tools_executed':0,
            'note':'Hand-authored synthetic intent-family labels, includes ambiguity; not temporal correctness or population reliability.'}
        (root/('evidence/chat-intent-pilot-'+args.label+'.json')).write_text(json.dumps(report,indent=2))

if __name__=='__main__':main()
