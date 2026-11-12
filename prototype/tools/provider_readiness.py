"""Inspect provider setup configuration in a reviewed release without starting it."""
import argparse
import json
from pathlib import Path

from imperium.runtime import RuntimeFault

from .owned_runtime import (
    _release_canvas_catalog,
    _release_canvas_client,
    _release_discord_install_url,
    _release_discord_oauth_publisher,
    _release_google_client,
    verified_launcher,
)


def inspect_release(release, record_sha):
    verified_launcher(release, record_sha)
    canvas_client = _release_canvas_client(release, record_sha)
    canvas_catalog = _release_canvas_catalog(release, record_sha)
    workspace = _release_google_client(release, record_sha, 'workspace')
    purposes = set(workspace['purposes']) if workspace else set()
    google_clients = {purpose: _release_google_client(release, record_sha, purpose)
                      for purpose in ('inbox', 'gmail', 'calendar')}
    if workspace and any(google_clients.values()):
        raise ValueError('Conflicting Google publisher configuration')
    if canvas_client and canvas_catalog:
        raise ValueError('Conflicting Canvas publisher configuration')
    discord = _release_discord_oauth_publisher(release, record_sha)
    return {
        'profile': 'provider-release-configuration-v1',
        'canvas': 'school-selection-required' if canvas_catalog else (
            'configured' if canvas_client else 'missing-institution-configuration'),
        'gmail_inbox': 'configured' if ('gmail-inbox' in purposes or
            google_clients['inbox']) else 'missing-inbox-configuration',
        'gmail_send': 'configured' if ('gmail-send' in purposes or
            google_clients['gmail']) else 'missing-sender-configuration',
        'calendar': 'configured' if ('calendar-read' in purposes or
            google_clients['calendar']) else 'missing-calendar-configuration',
        'discord': 'configured' if discord else (
            'missing-oauth-publisher' if _release_discord_install_url(release, record_sha)
            else 'missing-application-configuration'),
        'live_authorization_verified': False,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('release', type=Path)
    parser.add_argument('record_sha', help='Independently reviewed release.json SHA-256')
    args = parser.parse_args()
    try:
        print(json.dumps(inspect_release(args.release, args.record_sha), indent=2))
    except (OSError, ValueError, RuntimeFault):
        parser.exit(1, 'Provider configuration inspection refused.\n')


if __name__ == '__main__':
    main()
