"""Explicit public-homepage launch only. No model URLs, browser reads or login.

Operations are bounded and replay-safe within this server lifetime. A restart
forgets ids and rejects old confirmations; it never retries them automatically.
"""
import copy
import subprocess
import threading
import uuid

from .runtime import RuntimeFault

URL = 'https://www.doordash.com/'
ARGV = ('/usr/bin/open', '-a', 'Google Chrome', URL)
PHRASES = frozenset(('open doordash', 'open doordash in chrome',
                     'open doordash in chrome for me', 'take me to doordash'))


def explicit_request(text):
    return type(text) is str and text.strip().lower().rstrip('.!') in PHRASES


def _spawn():
    # No inherited provider configuration, arguments, shell, URL or file paths.
    return subprocess.Popen(ARGV, shell=False, stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        env={'PATH':'/usr/bin:/bin', 'LANG':'en_US.UTF-8'})


class BrowserNavigation:
    def __init__(self, spawn=None):
        self._spawn = spawn or _spawn
        self._lock = threading.Lock()
        self._generation = 0
        self._closed = False
        self._operations = {}

    def prepare(self, text):
        if not explicit_request(text):
            raise RuntimeFault('browser-explicit-request')
        with self._lock:
            if self._closed:
                raise RuntimeFault('browser-closed')
            if len(self._operations) >= 64:
                raise RuntimeFault('browser-session-limit')
            identity = str(uuid.uuid4())
            result = {'status':'prepared','id':identity,'intent':'browser.doordash-home',
                'application':'Google Chrome','url':URL,'authority':'public-navigation-only',
                'desired':'running','page':'not-observed','final_origin':'not-observed',
                'session':'not-inspected','generation':self._generation}
            self._operations[identity] = result
            return copy.deepcopy(result)

    def cancel(self, close=False):
        with self._lock:
            self._generation += 1
            self._closed = self._closed or close
            for operation in self._operations.values():
                if operation['desired'] == 'running':
                    operation['desired'] = 'canceled'
                if operation['status'] == 'prepared':
                    operation['status'] = 'not-sent'
            return {'status':'canceled','scope':'unsent browser operations; no Chrome rollback'}

    def close(self):
        self.cancel(close=True)

    def launch(self, identity):
        if type(identity) is not str:
            raise RuntimeFault('browser-operation')
        with self._lock:
            operation = self._operations.get(identity)
            if operation is None:
                raise RuntimeFault('browser-operation')
            if operation['status'] != 'prepared':
                return copy.deepcopy(operation)
            if self._closed or operation['generation'] != self._generation or operation['desired'] != 'running':
                operation['status'] = 'not-sent'
                return copy.deepcopy(operation)
            # This lock orders dispatch against cancel/close. Nothing can turn
            # canceled into running or dispatch this id a second time.
            operation['status'] = 'launch-pending'
            try:
                child = self._spawn()
            except Exception:
                operation['status'] = 'launch-unavailable'
                return copy.deepcopy(operation)
        status = 'launch-uncertain'
        try:
            status = 'launch-requested' if child.wait(timeout=3) == 0 else 'launch-unavailable'
        except Exception:
            # Killing the launcher cannot retract a URL already sent to Chrome.
            try:
                child.kill()
                child.wait(timeout=1)
            except Exception:
                # Keep the child owned until a background reap finishes. This is
                # not a guarantee that the OS child or browser has terminated.
                threading.Thread(target=self._reap, args=(child,), daemon=True).start()
        with self._lock:
            operation['status'] = status
            return copy.deepcopy(operation)

    def status(self, identity):
        with self._lock:
            if type(identity) is not str or identity not in self._operations:
                raise RuntimeFault('browser-operation')
            return copy.deepcopy(self._operations[identity])

    def cancel_operation(self, identity):
        with self._lock:
            if type(identity) is not str or identity not in self._operations:
                raise RuntimeFault('browser-operation')
            operation = self._operations[identity]
            operation['desired'] = 'canceled'
            if operation['status'] == 'prepared':
                operation['status'] = 'not-sent'
            return copy.deepcopy(operation)

    @staticmethod
    def _reap(child):
        try:
            child.wait()
        except Exception:
            pass
