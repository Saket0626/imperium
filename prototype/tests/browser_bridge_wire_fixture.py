"""Disposable subprocess fixture; never installed, no Chrome/network/accounts."""
import sys
from imperium.browser_bridge import BrowserBridge
from imperium.browser_bridge_wire import NativeConnection, serve


class FixtureConnection(NativeConnection):
    def handle(self, message):
        reply = super().handle(message)
        if reply['type'] == 'hello':
            self._bridge.prepare('open doordash')
        return reply


if __name__ == '__main__':
    bridge = BrowserBridge('a' * 32)
    connection = FixtureConnection(bridge, 'chrome-extension://' + 'a' * 32 + '/')
    serve(connection, sys.stdin.buffer, sys.stdout.buffer)
