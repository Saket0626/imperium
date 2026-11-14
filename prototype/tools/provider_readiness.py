"""Inspect provider setup configuration in a reviewed release without starting it."""
import argparse
import json
import os
import plistlib
import stat
import sys
from xml.parsers.expat import ExpatError
from pathlib import Path
from urllib.parse import urlsplit

from imperium.canvas_connection_setup import INSTRUCTOR_DISCOVERY_SCOPES
from imperium.runtime import RuntimeFault

from .owned_runtime import (
    _release_canvas_catalog,
    _release_canvas_client,
    _release_discord_install_url,
    _release_discord_oauth_publisher,
    _release_google_client,
    verified_launcher,
)


def inspect_release(release, record_sha, *, canvas_institution=None):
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
    course_scope = 'url:GET|/api/v1/courses'
    selected_institution = None
    if canvas_catalog is not None and canvas_institution is not None:
        selected_institution = next(
            (choice for choice in canvas_catalog.choices() if choice['key'] == canvas_institution), None)
    if canvas_institution is not None and selected_institution is None:
        canvas = 'missing-requested-institution'
    elif canvas_catalog:
        if canvas_catalog.supports_scope(course_scope, institution_key=canvas_institution):
            canvas = 'school-selection-required' if canvas_institution is None else 'configured'
        else:
            canvas = 'missing-course-read-scope'
    elif canvas_client:
        canvas = 'configured' if course_scope in canvas_client.scopes else 'missing-course-read-scope'
    else:
        canvas = 'missing-institution-configuration'
    instructor = canvas
    if canvas in ('configured', 'school-selection-required'):
        supported = (canvas_catalog.supports_scopes(INSTRUCTOR_DISCOVERY_SCOPES, institution_key=canvas_institution)
                     if canvas_catalog else INSTRUCTOR_DISCOVERY_SCOPES.issubset(canvas_client.scopes))
        if not supported:
            instructor = 'missing-instructor-read-scopes'
    if canvas_catalog:
        callback_hosts = list(canvas_catalog.required_callback_hosts(
            institution_key=canvas_institution, scopes=(course_scope,)))
    elif canvas == 'configured':
        callback_hosts = [urlsplit(canvas_client.callback).hostname]
    else:
        callback_hosts = []
    instructor_hosts = []
    if canvas_catalog:
        instructor_hosts = list(canvas_catalog.required_callback_hosts(
            institution_key=canvas_institution, scopes=INSTRUCTOR_DISCOVERY_SCOPES))
    elif instructor == 'configured':
        instructor_hosts = callback_hosts
    return {
        'profile': 'provider-release-configuration-v1',
        'canvas': canvas,
        'canvas_selected_institution': selected_institution,
        'canvas_instructor': instructor,
        'canvas_instructor_https_callback_hosts': instructor_hosts,
        'canvas_https_callback_requires_app_association': bool(callback_hosts),
        'canvas_https_callback_hosts': callback_hosts,
        'gmail_inbox': 'configured' if ('gmail-inbox' in purposes or
            google_clients['inbox']) else 'missing-inbox-configuration',
        'gmail_send': 'configured' if ('gmail-send' in purposes or
            google_clients['gmail']) else 'missing-sender-configuration',
        'calendar': 'configured' if ('calendar-read' in purposes or
            google_clients['calendar']) else 'missing-calendar-configuration',
        'discord': 'configured' if discord else (
            'missing-oauth-publisher' if _release_discord_install_url(release, record_sha)
            else 'missing-application-configuration'),
        'discord_signed_installation_configured': bool(discord and discord.get('signed_installation')),
        'native_package_verified': False,
        'live_authorization_verified': False,
    }


_PILOT_PROVIDERS = ('canvas', 'gmail_inbox', 'discord')
_CONNECTOR_PILOT_PROVIDERS = (*_PILOT_PROVIDERS, 'calendar')
_PROVIDER_STATUS = {
    'canvas': {'configured', 'school-selection-required'},
    'canvas_instructor': {'configured', 'school-selection-required'},
    'gmail_inbox': {'configured'},
    'discord': {'configured'},
    'gmail_send': {'configured'},
    'calendar': {'configured'},
}


def pilot_missing(report, providers=None):
    """Return missing configuration for the selected providers or the default read-only pilot."""
    selected = _PILOT_PROVIDERS if providers is None else providers
    missing = [provider for provider, accepted in _PROVIDER_STATUS.items()
               if provider in selected and report[provider] not in accepted]
    if 'discord_signed_installation' in selected and not report['discord_signed_installation_configured']:
        missing.append('discord_signed_installation')
    return missing


def canvas_callback_hosts_missing(hosts, entitlements):
    """Compare exact host entries in exported entitlements without trusting their provenance."""
    if not isinstance(entitlements, dict):
        raise ValueError('Invalid entitlements')
    domains = entitlements.get('com.apple.developer.associated-domains', [])
    if not isinstance(domains, list) or any(not isinstance(entry, str) for entry in domains):
        raise ValueError('Invalid associated domains')
    return [host for host in hosts
            if f'applinks:{host}' not in domains and f'webcredentials:{host}' not in domains]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('release', type=Path)
    parser.add_argument('record_sha', help='Independently reviewed release.json SHA-256')
    selection = parser.add_mutually_exclusive_group()
    selection.add_argument('--require-provider', action='append', choices=(*_PROVIDER_STATUS, 'discord_signed_installation'),
                           help='Require configuration for a selected connector. Repeat to select multiple.')
    selection.add_argument('--require-pilot', action='store_true',
                        help='Require Canvas, Gmail inbox and Discord OAuth configuration')
    selection.add_argument('--require-connector-pilot', action='store_true',
                        help='Require Canvas, Gmail inbox, Calendar and Discord configuration')
    selection.add_argument('--require-professor-pilot', action='store_true',
                        help='Require Canvas instructor discovery and Gmail sending configuration')
    parser.add_argument('--require-discord-installation', action='store_true',
                        help='Also require reviewed Discord installation verification configuration')
    parser.add_argument('--canvas-institution',
                        help='Require a specific institution key in the reviewed Canvas catalog')
    parser.add_argument('--canvas-entitlements', type=Path,
                        help='Compare exact Canvas callback hosts against an exported entitlement plist')
    parser.add_argument('--require-canvas-entitlements', action='store_true',
                        help='Require a matching entitlement export for the selected Canvas pilot')
    args = parser.parse_args()
    required = args.require_provider or ()
    if args.require_pilot:
        required = _PILOT_PROVIDERS
    elif args.require_connector_pilot:
        required = _CONNECTOR_PILOT_PROVIDERS
    elif args.require_professor_pilot:
        required = ('canvas_instructor', 'gmail_send')
    if args.require_discord_installation:
        if 'discord' not in required:
            parser.error('--require-discord-installation requires a Discord preflight')
        required = (*required, 'discord_signed_installation')
    canvas_checks = tuple(provider for provider in required if provider in ('canvas', 'canvas_instructor'))
    if not canvas_checks:
        if args.canvas_institution is not None:
            parser.error('--canvas-institution requires a Canvas preflight')
        if args.canvas_entitlements is not None:
            parser.error('--canvas-entitlements requires a Canvas preflight')
        if args.require_canvas_entitlements:
            parser.error('--require-canvas-entitlements requires a Canvas preflight')
    try:
        report = inspect_release(args.release, args.record_sha, canvas_institution=args.canvas_institution)
        if args.canvas_institution is None and (
                args.require_professor_pilot or args.require_pilot or args.require_connector_pilot
                or args.require_canvas_entitlements):
            for provider in ('canvas', 'canvas_instructor'):
                if report[provider] == 'school-selection-required':
                    report[provider] = 'missing-selected-institution'
                    report[f'{provider}_https_callback_hosts'] = []
            report['canvas_https_callback_requires_app_association'] = bool(report['canvas_https_callback_hosts'])
        hosts = []
        if 'canvas' in canvas_checks and not pilot_missing(report, ('canvas',)):
            hosts = report['canvas_https_callback_hosts']
        elif 'canvas_instructor' in canvas_checks:
            hosts = report['canvas_instructor_https_callback_hosts']
        if args.canvas_entitlements is not None and hosts:
            descriptor = os.open(args.canvas_entitlements, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
            with os.fdopen(descriptor, 'rb') as source:
                if not stat.S_ISREG(os.fstat(source.fileno()).st_mode):
                    raise ValueError('Entitlement export must be a regular file')
                raw = source.read(65537)
            if len(raw) > 65536:
                raise ValueError('Entitlement plist too large')
            report['canvas_callback_hosts_missing_exact_entitlement_entries'] = (
                canvas_callback_hosts_missing(hosts, plistlib.loads(raw)))
    except (OSError, ValueError, RuntimeFault, plistlib.InvalidFileException, ExpatError):
        parser.exit(1, 'Provider configuration inspection refused.\n')

    if canvas_checks:
        missing_entries = report.get('canvas_callback_hosts_missing_exact_entitlement_entries')
        if not hosts:
            entitlement_status = 'no-configured-callback-hosts'
        elif missing_entries is None:
            entitlement_status = 'export-not-supplied'
        else:
            entitlement_status = 'missing-entries' if missing_entries else 'matched-export'
        report['canvas_callback_entitlement_check'] = entitlement_status
    if required:
        report['pilot_missing'] = pilot_missing(report, required)
    print(json.dumps(report, indent=2))
    missing = report.get('pilot_missing') or report.get('canvas_callback_hosts_missing_exact_entitlement_entries')
    if args.require_canvas_entitlements and report['canvas_callback_entitlement_check'] != 'matched-export':
        return 2
    return 2 if missing else 0


if __name__ == '__main__':
    sys.exit(main())
