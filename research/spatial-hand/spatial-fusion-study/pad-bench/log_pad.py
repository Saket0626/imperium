"""Write an exclusive, raw JSONL log of a foil pad; no inferred release across dropouts."""
import argparse
import datetime as dt
import json
from pathlib import Path
import sys
import time

LIMIT = 1 << 32

class Decoder:
    def __init__(self):
        self.segment = 0
        self.last = None
        self.elapsed = 0
        self.raw_state = None

    def boundary(self, reason):
        self.segment += 1
        self.last = None
        self.elapsed = 0
        self.raw_state = None
        return {"kind":"boundary","reason":reason,"segment":self.segment}

    def decode(self, line, received_ns):
        try:
            msg = line.decode("ascii").strip()
            if msg == "B,1,125":
                return [self.boundary("board_boot")]
            cells = msg.split(",")
            if len(cells) != 6 or cells[0] != "S":
                raise ValueError
            nums = [int(s) for s in cells[1:]]
            seq, board_us, raw, skipped, dropped = nums
            if raw not in (0,1) or any(x<0 or x>=LIMIT for x in nums):
                raise ValueError
        except (UnicodeError, ValueError):
            return [self.boundary("malformed_input")]

        out = []
        if self.last is not None:
            prev_seq, prev_us, prev_host, prev_skipped, prev_dropped = self.last
            ds = (seq-prev_seq) % LIMIT
            du = (board_us-prev_us) % LIMIT
            host_gap_ns = received_ns-prev_host
            if ds==0 or ds>LIMIT//2 or du==0 or du>LIMIT//2 or host_gap_ns<0:
                out.append(self.boundary("duplicate_or_reset"))
            elif ds!=1 or du>20000 or host_gap_ns>100_000_000 or skipped!=prev_skipped or dropped!=prev_dropped:
                out.append(self.boundary("sample_or_delivery_gap"))
            else:
                self.elapsed += du
        if self.last is None and self.segment==0:
            out.append(self.boundary("attach_midstream"))
        self.last = (seq, board_us, received_ns, skipped, dropped)
        sample={"kind":"sample","segment":self.segment,"seq":seq,"board_us":board_us,
                    "segment_elapsed_us":self.elapsed,"pressed_raw":bool(raw),
                    "skipped_slots_total":skipped,"dropped_tx_total":dropped}
        out.append(sample)
        if self.raw_state is not None and self.raw_state != raw:
            out.append({**sample,"kind":"edge","transition":"press" if raw else "release"})
        self.raw_state = raw
        return out

def stream(read_chunk, sink, duration, idle_end=False):
    decoder=Decoder()
    end = None if duration is None else time.monotonic()+duration
    line = bytearray()
    discard=False
    origin=time.monotonic_ns()
    while end is None or time.monotonic()<end:
        data = read_chunk()
        clock = time.monotonic_ns()
        stamp = clock-origin
        received = {"host_rx_ns":stamp,"host_monotonic_ns":clock}
        if not data and idle_end: break
        if not data and decoder.last is not None and stamp-decoder.last[2]>100_000_000:
            sink({**decoder.boundary("source_silent"),**received})
        for item in data:
            if item==10:
                if not discard:
                    for row in decoder.decode(bytes(line),stamp):
                        sink({**row,**received})
                line.clear()
                discard=False
            elif not discard:
                if len(line)>=80:
                    sink({**decoder.boundary("overlong_line"),**received})
                    line.clear()
                    discard=True
                else:
                    line.append(item)
    if line or discard:
        clock=time.monotonic_ns()
        sink({**decoder.boundary("partial_final_line"),"host_rx_ns":clock-origin,"host_monotonic_ns":clock})

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    src=parser.add_mutually_exclusive_group(required=True)
    src.add_argument("--port",help="Board's serial port, e.g. COM5")
    src.add_argument("--replay",type=Path,help="Validate a text protocol fixture offline")
    parser.add_argument("--out",type=Path,required=True)
    parser.add_argument("--seconds",type=float,help="Capture duration; otherwise Ctrl+C ends capture")
    args=parser.parse_args()
    if args.seconds is not None and not (0<args.seconds<=86400):
        parser.error("--seconds must be in (0, 86400]")
    if args.port:
        import serial
    mode="fixture" if args.replay else "usb"
    # Exclusive open keeps an existing raw trial intact even when the board is missing.
    with args.out.open("x", encoding="utf-8") as out:
        def sink(row):
            out.write(json.dumps(row,separators=(",",":"))+'\n')
            out.flush()
        sink({"kind":"header","schema":1,"mode":mode,"wall_start_utc":dt.datetime.now(dt.timezone.utc).isoformat(),"host_monotonic_ns":time.monotonic_ns(),"baud":115200})
        try:
            if args.replay:
                with args.replay.open("rb") as f:
                    stream(lambda:f.read(32),sink,args.seconds,idle_end=True)
                reason="fixture_eof"
            else:
                with serial.Serial(args.port,115200,timeout=.05) as device:
                    stream(lambda:device.read(max(1,min(256,device.in_waiting))),sink,args.seconds)
                reason="duration"
        except KeyboardInterrupt:
            reason="operator_stop"
        except OSError as exc:
            sink({"kind":"end","reason":"device_or_input_error","message":str(exc),"host_monotonic_ns":time.monotonic_ns()})
            return 1
        sink({"kind":"end","reason":reason,"host_monotonic_ns":time.monotonic_ns()})
    return 0

if __name__=='__main__':
    sys.exit(main())
