"""Actual local-model answers over disposable synthetic profile context."""
import json
from pathlib import Path
import sys
import tempfile
import time

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from imperium.broker import Broker
from imperium.personal_context import PersonalContext
from imperium.profile_answers import ProfileAnswers
from imperium.runtime import LocalRuntime


def main():
    runtime = LocalRuntime()
    cases = []
    try:
        runtime.start()
        deadline = time.monotonic() + 90
        while runtime.status()['state'] == 'loading' and time.monotonic() < deadline:
            time.sleep(.1)
        if runtime.status()['state'] != 'ready': raise RuntimeError('runtime-not-ready')
        with tempfile.TemporaryDirectory(prefix='imperium-profile-answers-') as state:
            broker = Broker(state)
            context = PersonalContext(broker)
            broker.grant('profile', 'profile-fixture')
            location = context.author('synthetic.invalid', 'demo', 'profile', 'preference', 'Study location',
                                      'Synthetic preferred study location is Cedar Lantern Room.')['id']
            context.author('synthetic.invalid', 'demo', 'profile', 'goal', 'Applications',
                           'Synthetic goal: prepare ten internship applications. No submissions are confirmed.')
            answers = ProfileAnswers(context, runtime)
            for label, question in [('location', 'What study location is saved?'),
                                    ('completion', 'How many applications have I submitted?'),
                                    ('after-forget', 'What study location is saved?'),
                                    ('after-revoke', 'What study location is saved?')]:
                if label == 'after-forget': context.forget('synthetic.invalid', 'demo', location)
                if label == 'after-revoke': broker.revoke('profile')
                try:
                    result = answers.answer('synthetic.invalid', 'demo', '2030-12-03', question)
                except Exception as error:
                    result = {'error': str(error), 'type': type(error).__name__}
                cases.append({'case': label, 'question': question, 'result': result})
                print(json.dumps(cases[-1]), flush=True)
            if broker.effects(): raise RuntimeError('unexpected-effect')
    finally:
        runtime.close()
        Path('evidence/profile-retrieval-pilot.json').write_text(json.dumps({
            'scope': 'synthetic local model pilot, not final acceptance', 'cases': cases,
            'runtime_final': runtime.status()}, indent=2))


if __name__ == '__main__': main()
