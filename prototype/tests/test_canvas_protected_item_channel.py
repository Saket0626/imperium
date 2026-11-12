"""Socket framing and exact-item coordinator with a synthetic storage owner."""
import base64
from pathlib import Path
import socket
import tempfile
import threading
import unittest

from imperium.canvas_connection_setup import CanvasExactItemStore, CanvasPublicClient
from imperium.native_web import CanvasControlFault, CanvasProtectedItemChannel, _control_receive, _control_send
from tests.test_canvas_protected_refresh import CALLBACK, ORIGIN, SCOPE


class ProtectedItemChannelTests(unittest.TestCase):
    def test_exact_create_never_treats_unavailable_as_absent(self):
        for first_status in ('absent', 'unavailable'):
            with self.subTest(first_status=first_status), tempfile.TemporaryDirectory() as path:
                left, right = socket.socketpair()
                with left, right:
                    right.setblocking(False)
                    epoch = 'a'*32
                    locator = 'canvas-refresh-v1:' + 'b'*64
                    stop = threading.Event()
                    client = CanvasPublicClient(ORIGIN, '1234', CALLBACK, SCOPE)
                    channel = CanvasProtectedItemChannel(left, epoch, client, locator, 'retain-refresh', stop)
                    store = CanvasExactItemStore(str(Path(path).resolve()), channel)
                    requests = []

                    def owner():
                        try:
                            for status in (first_status, 'ok') if first_status == 'absent' else (first_status,):
                                request = _control_receive(right, stop)
                                requests.append(request)
                                _control_send(right, stop, dict(profile='canvas-protected-item-reply-v1',
                                              epoch=epoch, id=request['id'], status=status, data=None))
                        except ValueError:
                            pass

                    worker = threading.Thread(target=owner)
                    worker.start()
                    try:
                        with self.assertRaises(CanvasControlFault):
                            channel.read('canvas-refresh-v1:' + 'c'*64)
                        with self.assertRaises(CanvasControlFault):
                            channel.delete(locator)
                        if first_status == 'absent':
                            self.assertTrue(store.compare_and_swap(locator, None, b'synthetic'))
                            self.assertEqual([request['op'] for request in requests], ['read', 'create'])
                            self.assertEqual(base64.b64decode(requests[-1]['data']), b'synthetic')
                        else:
                            with self.assertRaisesRegex(ValueError, 'canvas-protected-item-unavailable'):
                                store.compare_and_swap(locator, None, b'synthetic')
                            self.assertEqual([request['op'] for request in requests], ['read'])
                    finally:
                        stop.set()
                        worker.join(3)
                        self.assertFalse(worker.is_alive())

    def test_inherited_owner_datagram_adopts_exact_lease_and_retires_descriptor(self):
        import array
        import json
        from imperium.native_web import CanvasProtectedLeaseReceiver

        epoch = 'a'*32
        locator = 'canvas-refresh-v1:' + 'b'*64
        client = CanvasPublicClient(ORIGIN, '1234', CALLBACK, SCOPE)
        for sent_generation, sent_epoch in ((4, epoch), (5, epoch), (4, 'c'*32)):
            with self.subTest(generation=sent_generation, epoch=sent_epoch), tempfile.TemporaryDirectory() as path:
                owner, incoming = socket.socketpair(socket.AF_UNIX, socket.SOCK_DGRAM)
                local, peer = socket.socketpair()
                with owner, incoming, local, peer:
                    receiver = CanvasProtectedLeaseReceiver(incoming, client, str(Path(path).resolve()))
                    approval = dict(profile='canvas-protected-lease-v1', epoch=sent_epoch,
                                    locator=locator, intent='retain-refresh', generation=sent_generation)
                    owner.sendmsg([json.dumps(approval).encode('ascii')], [
                        (socket.SOL_SOCKET, socket.SCM_RIGHTS, array.array('i', [local.fileno()]))])
                    local.close()
                    if sent_generation == 4 and sent_epoch == epoch:
                        with receiver(locator, 'retain-refresh', 4, epoch) as store:
                            self.assertFalse(store._items._socket.get_inheritable())
                    else:
                        with self.assertRaises(CanvasControlFault):
                            with receiver(locator, 'retain-refresh', 4, epoch):
                                self.fail('mismatched lease generation')
                    with self.assertRaises(CanvasControlFault):
                        with receiver(locator, 'retain-refresh', 4, epoch):
                            self.fail('replayed ticket')
                    peer.settimeout(1)
                    self.assertEqual(peer.recv(1), b'')
