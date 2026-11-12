"""Build the reviewed Discord user-app install URL for a publisher application."""
import json
import re
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from urllib.parse import urlencode


def user_install_url(application_id):
    """Request command installation for the user's account."""
    if (type(application_id) is not str or not re.fullmatch('[1-9][0-9]{16,19}', application_id)
            or int(application_id) >= 2**64):
        raise ValueError('Discord publisher application ID')
    return 'https://discord.com/oauth2/authorize?' + urlencode({
        'client_id': application_id,
        'integration_type': '1',
        'scope': 'applications.commands',
    })


def ed25519_verifier(public_key, *, openssl):
    """Bind verification to the publisher key and an absolute OpenSSL 3 path."""
    executable = Path(openssl)
    if (not executable.is_absolute() or type(public_key) is not str
            or not re.fullmatch('[0-9a-fA-F]{64}', public_key)):
        raise ValueError('Discord signature configuration')
    # RFC 8410 SubjectPublicKeyInfo for the 32-byte Ed25519 public key.
    public_der = bytes.fromhex('302a300506032b6570032100' + public_key)

    def verify(message, signature):
        if (type(message) is not bytes or not 1 <= len(message) <= 16396
                or type(signature) is not bytes or len(signature) != 64):
            return False
        try:
            with TemporaryDirectory(prefix='imperium-discord-') as directory:
                root = Path(directory)
                key, data, signed = (root / name for name in ('key.der', 'message', 'signature'))
                key.write_bytes(public_der)
                data.write_bytes(message)
                signed.write_bytes(signature)
                result = subprocess.run(
                    [str(executable), 'pkeyutl', '-verify', '-pubin', '-keyform', 'DER',
                     '-inkey', str(key), '-rawin', '-in', str(data), '-sigfile', str(signed)],
                    stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL, env={}, timeout=3, check=False)
                return result.returncode == 0
        except (OSError, subprocess.TimeoutExpired):
            return False

    return verify


def verified_user_installation(body, *, timestamp, signature, application_id, expected_user_id,
                               command_id, verify_signature, now):
    """Check one signed Discord command as evidence of a user installation.

    The receiver supplies a verifier bound to the configured application's public
    key. A positive result describes this interaction, with no durable grant.
    """
    if (type(body) is not bytes or not 1 <= len(body) <= 16384
            or type(timestamp) is not str or not re.fullmatch('[0-9]{1,12}', timestamp)
            or abs(now - int(timestamp)) > 60
            or type(signature) is not str or not re.fullmatch('[0-9a-fA-F]{128}', signature)):
        return False
    for identity in (application_id, expected_user_id, command_id):
        if (type(identity) is not str or not re.fullmatch('[1-9][0-9]{16,19}', identity)
                or int(identity) >= 2**64):
            return False

    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError('Duplicate Discord field')
            result[key] = value
        return result

    try:
        if verify_signature(timestamp.encode('ascii') + body, bytes.fromhex(signature)) is not True:
            return False
        payload = json.loads(body.decode('utf-8'), object_pairs_hook=unique)
        if (type(payload) is not dict or payload.get('application_id') != application_id
                or type(payload.get('type')) is not int or payload['type'] != 2):
            return False
        command = payload.get('data')
        owners = payload.get('authorizing_integration_owners')
        if type(command) is not dict or command.get('id') != command_id or type(owners) is not dict:
            return False
        member = payload.get('member')
        actor = member.get('user') if type(member) is dict else payload.get('user')
        return (type(actor) is dict and actor.get('id') == expected_user_id
                and owners.get('1') == expected_user_id)
    except (ValueError, TypeError, RecursionError):
        return False
