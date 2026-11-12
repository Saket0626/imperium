"""Chat navigation adapter for an explicitly supplied paired local bridge.

Preparation alone NEVER queues a command. No launcher fallback or retry: after
extension dispatch, uncertainty remains uncertainty. Page loading is unobserved.
"""
import copy
import threading

from .browser_navigation import BrowserNavigation
from .runtime import RuntimeFault


class ExtensionNavigation(BrowserNavigation):
    def __init__(self, bridge):
        super().__init__()
        self._lock = threading.RLock()
        self._bridge = bridge
        self._bridge_ids = {}

    def prepare(self, text):
        try:
            return super().prepare(text)
        except RuntimeFault as error:
            if str(error) == 'browser-session-limit':
                return {'status': 'extension-limit'}
            raise

    def launch(self, identity):
        with self._lock:
            if type(identity) is not str or identity not in self._operations:
                raise RuntimeFault('browser-operation')
            op = self._operations[identity]
            if op['status'] != 'prepared':
                return self.status(identity)
            if self._closed or op['desired'] != 'running' or op['generation'] != self._generation:
                op['status'] = 'not-sent'
                return copy.deepcopy(op)
            # Only this host-side commit queues the fixed, explicitly requested URL.
            try:
                queued = self._bridge.prepare('open doordash')
            except RuntimeFault as error:
                op['status'] = 'extension-limit' if str(error) == 'bridge-session-limit' else 'extension-unavailable'
                return copy.deepcopy(op)
            except Exception:
                op['status'] = 'extension-unavailable'
                return copy.deepcopy(op)
            self._bridge_ids[identity] = queued['id']
            op['status'] = 'extension-queued'
            op['transport'] = 'paired-native-extension'
            return copy.deepcopy(op)

    def status(self, identity):
        with self._lock:
            if type(identity) is not str or identity not in self._operations:
                raise RuntimeFault('browser-operation')
            op = self._operations[identity]
            queued = self._bridge_ids.get(identity)
            if queued is not None:
                status = self._bridge.status(queued)
                mapped = {'queued':'extension-queued', 'dispatched':'extension-dispatched',
                          'outcome-unknown':'extension-unknown', 'not-sent':'not-sent',
                          'extension-reported-opened':'extension-reported-opened',
                          'extension-reported-failed':'extension-reported-failed'}
                op['status'] = mapped.get(status['status'], 'extension-unknown')
                op['tab_id'] = status['tab_id']
            return copy.deepcopy(op)

    def cancel(self, close=False):
        with self._lock:
            result = super().cancel(close)
            for identity in self._bridge_ids.values():
                self._bridge.cancel_operation(identity)
            return result

    def cancel_operation(self, identity):
        with self._lock:
            super().cancel_operation(identity)
            queued = self._bridge_ids.get(identity)
            if queued is not None:
                self._bridge.cancel_operation(queued)
            return self.status(identity)
