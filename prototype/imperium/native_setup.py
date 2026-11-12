"""Stage an UNINSTALLED navigation package. Never registers or loads software.

Fresh development keypair is generated only in subprocess pipes/memory; only its
public SPKI bytes are persisted. This does not promise physical memory erasure.
"""
import argparse
import base64
import hashlib
import json
import os
from pathlib import Path
import shlex
import subprocess

from .runtime import RuntimeFault

PROTOTYPE = Path(__file__).resolve().parents[1]
OPENSSL = '/usr/bin/openssl'
PYTHON = '/usr/bin/python3'
ENV = {'PATH': '/usr/bin:/bin', 'LANG': 'en_US.UTF-8'}


def new_public_key():
    private = subprocess.run([OPENSSL, 'genrsa', '2048'], stdout=subprocess.PIPE,
                             stderr=subprocess.DEVNULL, timeout=20, env=ENV, check=True).stdout
    try:
        return subprocess.run([OPENSSL, 'pkey', '-pubout', '-outform', 'DER'], input=private,
                              stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                              timeout=5, env=ENV, check=True).stdout
    finally:
        del private


def extension_id(public_der):
    if type(public_der) is not bytes or not 128 <= len(public_der) <= 4096:
        raise RuntimeFault('native-setup-public-key')
    result = subprocess.run([OPENSSL, 'pkey', '-pubin', '-inform', 'DER', '-pubout', '-outform', 'DER'], input=public_der,
                            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                            timeout=5, env=ENV)
    # LibreSSL accepts a valid object followed by garbage. Require a complete,
    # canonical public SPKI so the identifier hashes exactly the reviewed key.
    if result.returncode or result.stdout != public_der:
        raise RuntimeFault('native-setup-public-key')
    return ''.join(chr(ord('a') + int(nibble, 16)) for nibble in hashlib.sha256(public_der).hexdigest()[:32])


def _boot(hashes, invocation, prototype=None, payload_hashes=None):
    # Isolated interpreter; fixed trusted package only; no inherited provider env.
    # Redirect pycache lookups below a system non-directory, so stale bytecode
    # cannot bypass the source-change check. This is NOT same-user containment.
    base = PROTOTYPE if prototype is None else Path(prototype)
    payload_check = ''
    if payload_hashes is not None:
        payload_check = (" if base.is_symlink() or base.resolve(strict=True)!=base: raise ValueError()\n"
            + " payload=" + repr(payload_hashes) + '\n'
            + " entries=list(base.rglob('*'))\n"
            + " if any(p.is_symlink() or not (p.is_file() or p.is_dir()) for p in entries): raise ValueError()\n"
            + " dirs={str(p) for n in payload for p in pathlib.Path(n).parents if str(p)!='.'}\n"
            + " if {str(p.relative_to(base)) for p in entries if p.is_dir()} != dirs: raise ValueError()\n"
            + " if {str(p.relative_to(base)) for p in entries if p.is_file()} != set(payload): raise ValueError()\n"
            + ' import json,os,stat\n'
            + " marker=base.parent/'release.json'\n"
            + ' fd=os.open(str(marker),os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)\n'
            + " with os.fdopen(fd,'rb') as stream:\n"
            + '  info=os.fstat(stream.fileno())\n'
            + '  if not stat.S_ISREG(info.st_mode) or not 2<=info.st_size<=262144: raise ValueError()\n'
            + '  data=stream.read(262145)\n'
            + '  after=os.fstat(stream.fileno())\n'
            + ' if (info.st_dev,info.st_ino,info.st_size,info.st_mtime_ns)!=(after.st_dev,after.st_ino,after.st_size,after.st_mtime_ns): raise ValueError()\n'
            + ' if len(data)!=info.st_size: raise ValueError()\n'
            + ' def unique(pairs):\n'
            + '  result={}\n'
            + '  for k,v in pairs:\n'
            + '   if k in result: raise ValueError()\n'
            + '   result[k]=v\n'
            + '  return result\n'
            + " record=json.loads(data.decode('utf-8'),object_pairs_hook=unique)\n"
            + " fields={'status','extension_id','source_origin','payload_sha256','files_sha256','bundle_checksums_sha256','installation_performed','permission_issued','effects'}\n"
            + ' if type(record) is not dict or set(record)!=fields: raise ValueError()\n'
            + " if record['status']!='UNINSTALLED independent selected-text release' or record['payload_sha256']!=payload: raise ValueError()\n"
            + " if record['installation_performed'] is not False or record['permission_issued'] is not False or type(record['effects']) is not list or record['effects']: raise ValueError()\n"
            + " if type(record['extension_id']) is not str or len(record['extension_id'])!=32 or any(c not in 'abcdefghijklmnop' for c in record['extension_id']): raise ValueError()\n"
            + " if type(record['source_origin']) is not str or not 1<=len(record['source_origin'])<=2048 or type(record['files_sha256']) is not dict or not 1<=len(record['files_sha256'])<=256: raise ValueError()\n"
            + " if type(record['bundle_checksums_sha256']) is not str or len(record['bundle_checksums_sha256'])!=64 or any(c not in '0123456789abcdef' for c in record['bundle_checksums_sha256']): raise ValueError()\n"
            + " if not all(hashlib.sha256((base/n).read_bytes()).hexdigest()==h for n,h in payload.items()): raise ValueError()\n")
    return ('import hashlib,pathlib,sys\n'
            "sys.pycache_prefix='/dev/null/imperium-bytecode'\n"
            'try:\n'
            ' base=pathlib.Path(' + repr(str(base)) + ')\n'
            ' expected=' + repr(hashes) + '\n' + payload_check +
            " if {p.name for p in (base/'imperium').iterdir() if p.name!='__pycache__'} != set(expected): raise ValueError()\n"
            " if not all(hashlib.sha256((base/'imperium'/n).read_bytes()).hexdigest()==h for n,h in expected.items()): raise ValueError()\n"
            ' sys.path.insert(0,str(base))\n' + invocation + '\n'
            'except BaseException:\n result=1\n'
            'raise SystemExit(result)\n')


def _wrapper(code):
    return ('#!/bin/sh\n[ "$#" -eq 1 ] || exit 2\n'
            'exec /usr/bin/env -i PATH=/usr/bin:/bin LANG=en_US.UTF-8 ' + PYTHON +
            ' -I -B -c ' + shlex.quote(code) + ' "$1"\n')


def build_bundle(destination, config_directory, public_der=None, *, prototype=None, payload_hashes=None):
    source = PROTOTYPE if prototype is None else Path(prototype)
    destination = Path(destination)
    configuration = Path(config_directory)
    if not destination.is_absolute() or '..' in destination.parts or destination.parent.resolve(strict=True) != destination.parent:
        raise RuntimeFault('native-setup-destination')
    if not configuration.is_absolute() or configuration == Path('/') or '..' in configuration.parts or configuration == PROTOTYPE.parent or PROTOTYPE.parent in configuration.parents:
        raise RuntimeFault('native-setup-config-directory')
    public_der = new_public_key() if public_der is None else public_der
    identity = extension_id(public_der)
    origin = 'chrome-extension://' + identity + '/'
    config_path = str(configuration / 'connection.json')
    source_hashes = {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                     for p in sorted((source / 'imperium').glob('*.py'))}
    manifest = json.loads((source / 'chrome_extension/manifest.json').read_text())
    manifest['key'] = base64.b64encode(public_der).decode('ascii')
    host_code = _boot(source_hashes, ' from imperium.native_bridge_host import main\n'
                      ' result=main(["--config",' + repr(config_path) + ',sys.argv[1]])', source, payload_hashes)
    server_code = _boot(source_hashes, ' from imperium.native_web import main\n'
                        ' result=main(["--state",sys.argv[1],"--extension-id",' + repr(identity) +
                        ',"--config-directory",' + repr(str(configuration)) + '])', source, payload_hashes)
    metadata = {'status': 'UNINSTALLED; actual Chrome behavior unverified', 'extension_id': identity,
                'origin': origin, 'configuration_path': config_path, 'source_sha256': source_hashes,
                'private_key_persisted': False, 'containment': 'not provided against same-user code'}
    host = {'name': 'com.imperium.companion', 'description': 'Imperium public navigation development bridge',
            'path': str(destination / 'native-host'), 'type': 'stdio', 'allowed_origins': [origin]}
    # Exclusive new directory: never overwrite an existing bundle or register it.
    destination.mkdir(mode=0o700)
    extension = destination / 'extension'
    extension.mkdir(mode=0o700)
    def write(path, data, mode=0o600):
        with os.fdopen(os.open(str(path), os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, mode), 'wb') as output:
            output.write(data if type(data) is bytes else data.encode('utf-8'))
    write(extension / 'manifest.json', json.dumps(manifest, indent=2) + '\n')
    for name in ('worker.mjs', 'controller.mjs'):
        write(extension / name, (source / 'chrome_extension' / name).read_bytes())
    write(destination / 'native-host', _wrapper(host_code), 0o700)
    write(destination / 'start-imperium', _wrapper(server_code), 0o700)
    write(destination / 'com.imperium.companion.json', json.dumps(host, indent=2) + '\n')
    write(destination / 'bundle.json', json.dumps(metadata, indent=2) + '\n')
    instructions = '''# Imperium navigation setup — UNINSTALLED review bundle

This generator did not load an extension, register a native host, connect an
account, request screen access or open DoorDash. Only public development identity
bytes are stored; the fresh private key was not written to disk. No physical
memory erasure guarantee is made. This is an unpacked development identity, not
a signed distribution or a Web Store entitlement.

Review CHECKSUMS.json and bundle.json. The launchers pin the current package
source hashes; changing or adding Python source requires a newly reviewed bundle.
Do not substitute tests/browser_bridge_wire_fixture.py as the native host.

Human setup, only after specific approval:
1. Create the chosen config directory's parents in your own Application Support
   area. The final directory is created private0700 by the server; all symlink
   path components and insecure directories are refused. Use canonical paths.
2. Run start-imperium with one argument: a fresh absolute synthetic STATE_DIR.
   It prints a loopback URL only. No Chrome connection is automatic.
3. Review Chrome Developer mode and Load unpacked for this bundle's extension
   directory. Compare the displayed extension id with bundle.json; stop on any
   mismatch. This is a separate installation/permission decision.
4. Separately register the reviewed com.imperium.companion.json in your Chrome
   user NativeMessagingHosts directory. Nothing has copied it there for you.
5. Click the extension toolbar action to connect. Then ask the chat to open
   DoorDash. Only its fixed public homepage is supported. No page reading,
   account access, reservations, orders or payment is included.

Receipts are extension claims, not independent page observations. Queued requests
expire after5s; dispatched outcomes can remain unknown and are never retried.
Service-worker lifecycle and actual installed Chrome behavior remain unverified.

Rollback: disconnect the toolbar action, unload the unpacked extension, remove
only this bundle's registered host manifest if you registered it, then stop the
server. Ctrl-C/SIGTERM normally removes its config and socket; SIGKILL may leave
stale files. The next explicit startup rotates the token. The nonsecret lockfile
persists. Do not delete another application's files. No same-user containment,
encryption, continuous lifecycle or complete personal-agent acceptance is claimed.
'''
    write(destination / 'README.md', instructions)
    checksums = {str(p.relative_to(destination)): hashlib.sha256(p.read_bytes()).hexdigest()
                 for p in sorted(destination.rglob('*')) if p.is_file()}
    write(destination / 'CHECKSUMS.json', json.dumps(checksums, indent=2) + '\n')
    return metadata


def main(argv=None):
    parser = argparse.ArgumentParser(description='Stage an uninstalled reviewed navigation bundle')
    parser.add_argument('--output', required=True)
    parser.add_argument('--config-directory', required=True)
    args = parser.parse_args(argv)
    value = build_bundle(args.output, args.config_directory)
    print('UNINSTALLED extension id: ' + value['extension_id'])
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
