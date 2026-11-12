"""Explicitly seed synthetic data for a live local chat-tool component trial.

Requires a caller-selected disposable state directory. No account/model/network
calls. These statements and times are test assumptions, not the owner's facts.
"""
import argparse
from datetime import datetime, timedelta, timezone
import json
import sys
from pathlib import Path
import uuid

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from imperium.broker import Broker
from imperium.personal_context import PersonalContext
from imperium.reviewed_obligations import ReviewedObligations


def seed(path):
    broker=Broker(path)
    broker.grant('agent-demo-course','source-fixture')
    quote='Synthetic component trial: prepare the fixture essay. This is not a real assignment.'
    broker.register_source('fixture:agent-chat-demo',quote.encode(),'synthetic-agent-v1','agent-demo-course')
    source=broker.source_snapshot('fixture:agent-chat-demo')
    citation=dict(source_id=source.source_id,revision=source.revision,sha256=source.sha256,
        grant_generation=source.generation,start=0,end=len(source.content),offset_basis='utf8-bytes')
    now=datetime.now(timezone.utc).replace(microsecond=0)
    stamp=lambda value:value.isoformat().replace('+00:00','Z')
    human=dict(title='Prepare the synthetic fixture essay',role='assignment-due',qualifier=None,
        applicability='applicable',signup='not-required',time_form='instant',date=None,start=None,end=None,
        earliest=stamp(now+timedelta(minutes=1)),deadline=stamp(now+timedelta(hours=2)),minutes=25,
        priority=50,state='open',work_key='fixture:agent-chat-demo:essay')
    review=ReviewedObligations(broker).admit(str(uuid.uuid4()),citation,quote,human)
    broker.grant('agent-demo-profile','profile-fixture',reuse_active=True)
    context=PersonalContext(broker)
    preference=context.author('synthetic.invalid','demo','agent-demo-profile','preference','Study place',
        'Synthetic preference: study in the quiet fixture room.')
    goal=context.author('synthetic.invalid','demo','agent-demo-profile','goal','Applications',
        'Synthetic goal: draft two internship applications; no submissions are recorded.')
    return {'scope':'synthetic component trial only; no real obligations, preferences or applications',
        'created_at':stamp(now),'human_time_assumptions':human,'review':review,
        'preference_id':preference['id'],'goal_id':goal['id'],'effects':broker.effects(),
        'cleanup_grants':['agent-demo-course','agent-demo-profile']}


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--state',required=True,type=Path,help='explicit disposable synthetic state only')
    args=parser.parse_args()
    print(json.dumps(seed(args.state),indent=2))
