"""Exercise framing, USB loss, counter wrap and exclusive capture without an Uno."""
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from log_pad import Decoder, stream

class RecorderTests(unittest.TestCase):
    def test_protocol_and_rollover(self):
        p=Decoder()
        self.assertEqual(p.decode(b'B,1,125',0)[0]['reason'],'board_boot')
        p.decode(b'S,4294967295,4294962000,1,0,0',1)
        row=p.decode(b'S,0,2704,0,0,0',8_000_001)
        self.assertEqual([(r['kind'],r['segment_elapsed_us']) for r in row],[('sample',8000),('edge',8000)])
        self.assertFalse(row[0]['pressed_raw'])

    def test_new_segment_on_gap_reset_or_bad_input(self):
        p=Decoder()
        self.assertEqual(p.decode(b'S,10,8000,1,0,0',0)[0]['reason'],'attach_midstream')
        self.assertEqual(p.decode(b'S,12,24000,1,0,1',16_000_000)[0]['reason'],'sample_or_delivery_gap')
        self.assertEqual(p.decode(b'S,13,40000,1,1,1',32_000_000)[0]['reason'],'sample_or_delivery_gap')
        self.assertEqual(p.decode(b'S,13,40000,1,1,1',35_000_000)[0]['reason'],'duplicate_or_reset')
        self.assertEqual(p.decode(b'B,1,125',38_000_000)[0]['reason'],'board_boot')
        self.assertEqual(p.decode(b'S,1,2,3,0,0',38_000_000)[0]['reason'],'malformed_input')

    def test_fragmented_input_and_idle(self):
        out=[]
        chunks=iter([b'B,1,125\r\nS,',b'1,10000,0,0,0\n',b'x'*85,b'\nS,2,18000,1,0,0\n',b''])
        stream(lambda:next(chunks),out.append,None,True)
        self.assertIn('overlong_line',[x.get('reason') for x in out])
        self.assertEqual([x['pressed_raw'] for x in out if x['kind']=='sample'],[False,True])
        out=[]
        chunks=iter([b'B,1,125\nS,1,8000,1,0,0\n',b'',b''])
        with patch('log_pad.time.monotonic',side_effect=[0.,0.,.12,.20]), patch('log_pad.time.monotonic_ns',side_effect=[0,1,120_000_001]):
            stream(lambda:next(chunks),out.append,.2)
        self.assertEqual(out[-1]['reason'],'source_silent')
        self.assertEqual(sum(x.get('pressed_raw')==False for x in out),0)

    def test_exclusive_output(self):
        with TemporaryDirectory() as tmp:
            temp=Path(tmp)
            raw=temp/'trial.txt'
            raw.write_bytes(b'B,1,125\nS,0,0,0,0,0\nS,1,8000,1,0,0\n')
            dest=temp/'trial.jsonl'
            cmd=[sys.executable,str(Path(__file__).with_name('log_pad.py')),'--replay',str(raw),'--out',str(dest)]
            subprocess.run(cmd,check=True,capture_output=True)
            before=dest.read_bytes()
            parsed=[json.loads(line) for line in before.splitlines()]
            self.assertEqual([p['kind'] for p in parsed],['header','boundary','sample','sample','edge','end'])
            self.assertEqual(parsed[-2]['transition'],'press')
            self.assertEqual(parsed[0]['mode'],'fixture')
            clocks=[p['host_monotonic_ns'] for p in parsed]
            self.assertEqual(clocks,sorted(clocks))
            self.assertNotEqual(subprocess.run(cmd,capture_output=True).returncode,0)
            self.assertEqual(dest.read_bytes(),before)

if __name__=='__main__':
    unittest.main()
