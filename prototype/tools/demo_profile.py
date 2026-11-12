"""Separate CLI processes verify a disposable synthetic profile lifecycle."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile


def main():
    runs = []
    with tempfile.TemporaryDirectory(prefix='imperium-profile-demo-') as state:
        def run(*command):
            proc = subprocess.run([sys.executable, '-m', 'imperium.cli', '--state', state, *command],
                                  capture_output=True, text=True, check=True, timeout=10,
                                  cwd=Path(__file__).resolve().parent.parent)
            value = json.loads(proc.stdout)
            runs.append({'command': list(command), 'result': value, 'exit': proc.returncode})
            return value
        identity = ['--host', 'synthetic.invalid', '--account', 'student']
        run('grant', 'profile', 'profile-fixture')
        first = run('profile-author', *identity, '--grant', 'profile', '--kind', 'preference',
                    '--subject', 'breakfast', '--text', 'Synthetic breakfast at 8 AM', '--until-date', '2030-12-04')
        assert run('profile-list', *identity, '--as-of', '2030-12-03')[0]['id'] == first['id']
        assert run('profile-list', *identity, '--as-of', '2030-12-05') == []
        second = run('profile-author', *identity, '--grant', 'profile', '--kind', 'preference',
                     '--subject', 'breakfast', '--text', 'Synthetic breakfast at 9 AM', '--supersedes', first['id'])
        assert [r['id'] for r in run('profile-list', *identity, '--as-of', '2030-12-03')] == [second['id']]
        run('profile-forget', *identity, '--id', second['id'])
        assert run('profile-list', *identity, '--as-of', '2030-12-03') == []
        run('profile-author', *identity, '--grant', 'profile', '--kind', 'goal', '--subject', 'applications',
            '--text', 'Synthetic goal: ten applications')
        run('revoke', 'profile')
        run('grant', 'profile', 'profile-fixture')
        assert run('profile-list', *identity, '--as-of', '2030-12-03') == []
        assert run('recall') == []
    print(json.dumps({'runs': runs, 'scope': 'synthetic subprocess lifecycle, no account/model/action; temporary state disposed'}, indent=2))


if __name__ == '__main__': main()
