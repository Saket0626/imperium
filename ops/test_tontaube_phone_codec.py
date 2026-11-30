"""Phone codec fixture tests: exact G.711 result and packet alignment."""
import audioop
import struct
import unittest

from probe_tontaube_phone_codec import codec
from imperium.pilot.audio import Mulaw16k


class PhoneCodecProbeTests(unittest.TestCase):
    def test_exact_codec_and_packet_independence(self):
        pcm = struct.pack('<'+'h'*481, *([0, -1234, 4321, -32767, 32767]*97)[:481])
        encoded, received = codec(pcm)
        direct, _ = audioop.ratecv(pcm, 2, 1, 24000, 8000, None)
        self.assertEqual(encoded, audioop.lin2ulaw(direct, 2))
        self.assertEqual(len(encoded), 161)
        dec = Mulaw16k()
        self.assertEqual(received, dec.feed(encoded, source_start=0)+dec.flush())
        self.assertEqual(len(received), len(encoded)*4)

    def test_invalid_source(self):
        for value in (b'', b'123', bytearray(4), b'\0'*(24000*2*20+2)):
            with self.subTest(value_type=type(value).__name__, size=len(value)):
                with self.assertRaisesRegex(ValueError, 'phone-source-format'):
                    codec(value)


if __name__=='__main__':
    unittest.main()
