"""Synthetic quoted planning admissions; explicit human assumptions, no model."""
import json
from pathlib import Path
import tempfile
import uuid

from imperium.broker import Broker
from imperium.reviewed_obligations import ReviewedObligations


def main():
    with tempfile.TemporaryDirectory(prefix='imperium-review-demo-') as folder:
        broker=Broker(folder)
        broker.grant('synthetic-course','source-fixture')
        content=(Path(__file__).resolve().parents[1]/'fixtures/obligations.txt').read_bytes()
        broker.register_source('fixture:review-demo',content,'synthetic-v1','synthetic-course')
        snap=broker.source_snapshot('fixture:review-demo')
        store=ReviewedObligations(broker)
        common=dict(qualifier=None,applicability='applicable',date=None,time_form='instant',
                    priority=0,state='open',work_key='synthetic:exam')
        def admit(quote,human):
            raw=quote.encode(); start=content.index(raw)
            citation=dict(source_id=snap.source_id,revision=snap.revision,sha256=snap.sha256,
                          grant_generation=snap.generation,start=start,end=start+len(raw),offset_basis='utf8-bytes')
            identity=str(uuid.uuid4())
            store.admit(identity,citation,quote,human)
            return identity
        registration=admit('Register by December 8 at noon at the school testing website.',dict(common,
            title='Synthetic testing registration preparation',role='registration-deadline',signup='not-required',
            start=None,end=None,earliest='2030-12-08T14:00:00Z',deadline='2030-12-08T18:00:00Z',minutes=15))
        exam=admit('The accounting exam sits December 10 at 9 AM.',dict(common,
            title='Synthetic exam with unknown signup',role='exam-sitting',signup='unknown',
            start='2030-12-10T15:00:00Z',end='2030-12-10T18:00:00Z',earliest=None,deadline=None,minutes=None))
        selected=[registration,exam]
        before=store.propose(selected,'2030-12-08T14:00:00Z','2030-12-08T18:00:00Z')
        assert len(before['proposal']['blocks'])==1
        assert exam in before['ineligible']
        assert not before['feasible_for_selected_reviewed_inputs']
        broker.revoke('synthetic-course')
        after=store.propose(selected,'2030-12-08T14:00:00Z','2030-12-08T18:00:00Z')
        assert after['rows']==[] and after['proposal']['blocks']==[]
        assert len(after['omitted'])==2 and broker.effects()==[]
        print(json.dumps({'scope':'synthetic local fixture; no model/account/action/full acceptance',
            'human_assumptions':'year, explicit UTC instants, duration, role and applicability supplied manually; not extracted facts',
            'before_revoke':before,'after_revoke':after,'effects':broker.effects()},indent=2))


if __name__=='__main__': main()
