"""Five independent board segment streams. Local read-only HTTP, Windows BLE."""
import argparse
import asyncio
import json
import math
import struct
import time
import uuid
from contextlib import suppress

ROLES = ("thumb", "index", "middle", "ring", "little")
SERVICE = "6d651000-ba65-4ad4-b7e7-81272ef1a101"
MOTION = "6d651001-ba65-4ad4-b7e7-81272ef1a101"
OPTICAL = "6d651002-ba65-4ad4-b7e7-81272ef1a101"
IDENTITY = "6d651003-ba65-4ad4-b7e7-81272ef1a101"
LIMIT_MS = 85
PACKET = struct.Struct("<BBHI6h")


def now_ms():
    return time.perf_counter_ns() / 1_000_000


class Digit:
    def __init__(self, role, known_chips=None):
        self.role = role
        self.role_id = ROLES.index(role) + 1
        self.session = 0
        self.integration_epoch = 0
        self.assigned_uid = None
        self.known_chips = {} if known_chips is None else known_chips
        self.identity_version = None
        self.reset("Off or undiscovered")

    def reset(self, reason):
        self.session += 1
        self.identity_version = None
        self.reason = reason
        self.last = None
        self.accepted = self.rejected = self.dropped = 0
        self.queue_ms = 0
        self.version = None
        self.acquired = False
        self.bias = None
        self.start_still()
        self.break_motion()
        return self.session

    def start_still(self):
        self.still_count = 0
        self.still_ms = 0
        self.gravity_reference = None
        self.still_sums = [0.,0.,0.]

    def break_motion(self):
        self.integration_epoch += 1
        self.integrated = [0.,0.,0.]
        self.previous_rate = None

    def integrate(self, axes, dt, contiguous):
        rate=[g*.035 for g in axes[3:]]
        accel=[a*.000122 for a in axes[:3]]
        gravity=math.hypot(*accel)
        clipped=any(abs(v)>=.98*bound for frame,bound in ((rate,1000.),(accel,4.)) for v in frame)
        if not contiguous or clipped:
            self.break_motion()
            self.start_still()
            return
        if self.bias is None:
            if not .93<=gravity<=1.07 or math.hypot(*rate)>3:
                self.start_still()
                return
            direction=[x/gravity for x in accel]
            if self.gravity_reference and sum(a*b for a,b in zip(direction,self.gravity_reference))<math.cos(math.radians(.8)):
                self.start_still()
            if self.gravity_reference is None:
                self.gravity_reference=direction
            else:
                self.still_ms+=dt
            self.still_count+=1
            self.still_sums=[s+x for s,x in zip(self.still_sums,rate)]
            if self.still_ms<750 or self.still_count<35:
                return
            self.bias=[s/self.still_count for s in self.still_sums]
            self.break_motion()
        corrected=[x-b for x,b in zip(rate,self.bias)]
        if self.previous_rate is not None:
            self.integrated=[ang+(g0+g1)*dt/2000 for ang,g0,g1 in zip(self.integrated,self.previous_rate,corrected)]
        self.previous_rate=corrected

    def identify(self, record):
        if (len(record) != 16 or bytes(record[:3]) != b"VF\x01" or
                tuple(record[3:8]) != (self.role_id, 3, 2, 2, 0)):
            raise ValueError("Board identity or configured role mismatch")
        chip = bytes(record[8:])
        if chip in (bytes(8), bytes([255]) * 8):
            raise ValueError("Invalid factory ID")
        uid = chip.hex()
        if self.known_chips.get(uid, self.role) != self.role:
            raise ValueError("Factory ID already assigned to a different finger")
        if self.assigned_uid not in (None, uid):
            raise ValueError("Different board for this role; restart bridge to deliberately reassign")
        self.assigned_uid = uid
        self.known_chips[uid] = self.role
        self.identity_version = record[5]

    def ingest(self, session, data, received):
        if session != self.session:
            return False
        if len(data) != PACKET.size:
            self.rejected += 1
            return False
        version, digit, seq, tick, *axes = PACKET.unpack(data)
        if digit != self.role_id or version not in (2, 3) or (version == 3 and digit != 2):
            self.rejected += 1
            return False
        if (self.version is not None and self.version != version) or (self.identity_version and self.identity_version != version):
            self.rejected += 1
            return False
        dt = 0
        contiguous = False
        if self.last is not None:
            old_seq, old_tick, old_rx, _ = self.last
            ds, dt = (seq - old_seq) & 65535, (tick - old_tick) & 0xffffffff
            if not (0 < ds < 32768 and 0 < dt < 0x80000000 and received >= old_rx):
                self.rejected += 1
                return False
            self.dropped += ds - 1
            # The minimum observed transport is unknown. Added queue residence can
            # be estimated as host elapsed time minus elapsed board time. Allow
            # 1% for RC-clock skew. A batch never becomes a second independent
            # timing observation until callback times actually advance.
            previous_lag = self.queue_ms
            self.queue_ms = max(0, self.queue_ms + received - old_rx - dt * 1.01)
            self.acquired = (self.acquired or received - old_rx >= 4) and dt <= 120 and ds <= 6
            contiguous = (ds == 1 and dt <= (36 if version==2 else 24) and
                          received-old_rx+previous_lag <= LIMIT_MS and
                          self.queue_ms <= LIMIT_MS and self.acquired)
        self.integrate(axes,dt,contiguous)
        self.last = (seq, tick, received, axes)
        self.version = version
        self.accepted += 1
        return True

    def read(self, at):
        result = dict(state="waiting", reason=self.reason, ageMs=None, sequence=None,
                      gyroDps=None, accelG=None, received=self.accepted, dropped=self.dropped,
                      rejected=self.rejected, session=self.session)
        result["identityVerified"] = self.identity_version is not None
        result["chipId"] = self.assigned_uid
        result["integrationEpoch"] = self.integration_epoch
        result["biasReady"] = self.bias is not None
        result["integratedDeg"] = None
        if self.last is None:
            return result
        seq, _, arrived, axes = self.last
        age = max(0, at - arrived) + self.queue_ms
        result.update(ageMs=round(age, 2), sequence=seq, profile=self.version)
        if age > LIMIT_MS or not self.acquired:
            result.update(state="stale", reason="Expired or waiting for sample timing")
        elif any(abs(a * .000122) >= 3.92 for a in axes[:3]) or any(abs(g * .035) >= 980 for g in axes[3:]):
            result.update(state="stale", reason="Sensor near full scale")
        else:
            result.update(state="fresh", reason="Matched motion notification",
                          accelG=[round(a * .000122, 6) for a in axes[:3]],
                          gyroDps=[round(g * .035, 4) for g in axes[3:]])
            if self.bias is not None and self.previous_rate is not None:
                result["integratedDeg"] = [round(v,4) for v in self.integrated]
        return result


class Bridge:
    def __init__(self):
        known_chips = {}
        self.digits = {role: Digit(role,known_chips) for role in ROLES}
        self.radio = "Starting"
        self.bridge_id = str(uuid.uuid4())
        self.listeners = set()

    def signal(self):
        for event in self.listeners:
            event.set()

    async def events(self, writer):
        event = asyncio.Event()
        self.listeners.add(event)
        try:
            writer.write(b"HTTP/1.1 200 OK\r\nContent-Type: text/event-stream\r\nCache-Control: no-store\r\nConnection: close\r\n\r\n")
            while True:
                event.clear()
                packet = self.snapshot()
                packet["sentEpochMs"] = time.time_ns() // 1000000
                data = json.dumps(packet, separators=(",", ":"), allow_nan=False).encode()
                writer.write(b"data: " + data + b"\n\n")
                await asyncio.wait_for(writer.drain(), 1)
                # On a quiet or disconnected radio, publish freshly evaluated per-digit age.
                with suppress(asyncio.TimeoutError):
                    await asyncio.wait_for(event.wait(), .07)
        finally:
            self.listeners.discard(event)

    def snapshot(self, at=None):
        at = now_ms() if at is None else at
        return dict(version=1, source="ble", bridgeId=self.bridge_id, radio=self.radio, freshnessLimitMs=LIMIT_MS,
                    roles={r: d.read(at) for r, d in self.digits.items()})

    async def http(self, reader, writer):
        try:
            header = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), timeout=2)
            request, *headers = header.decode("ascii", "replace").split("\r\n")
            method, uri, _ = request.split(" ", 2)
            fields = dict((k.strip().lower(), v.strip()) for k, v in
                          (h.split(":", 1) for h in headers if ":" in h))
            host = fields.get("host", "").partition(":")[0]
            if host not in ("127.0.0.1", "localhost"):
                code, body = "403 Forbidden", {"error":"Loopback host required"}
            elif method == "GET" and uri == "/events":
                if len(self.listeners) < 6:
                    await self.events(writer)
                    return
                code, body = "429 Too Many Requests", {"error":"Too many local viewers"}
            elif method == "GET" and uri in ("/modules", "/modules/"):
                code, body = "200 OK", self.snapshot()
            else:
                code, body = "404 Not Found", {"error":"Use GET /modules"}
            payload = json.dumps(body, separators=(",", ":"), allow_nan=False).encode()
            writer.write((f"HTTP/1.1 {code}\r\nContent-Type: application/json\r\n"
                          f"Cache-Control: no-store\r\nConnection: close\r\nContent-Length: {len(payload)}\r\n\r\n").encode() + payload)
            await writer.drain()
        except (TimeoutError, ValueError, ConnectionError, asyncio.IncompleteReadError, asyncio.LimitOverrunError):
            pass
        finally:
            writer.close()
            with suppress(ConnectionError):
                await writer.wait_closed()


async def hold(client_type, dev, digit, optical, setup_lock, signal=lambda:None):
    end = asyncio.Event()
    epoch = digit.reset("Connecting")
    def receive(_, data):
        digit.ingest(epoch, data, now_ms())
        signal()

    client = client_type(dev, disconnected_callback=lambda _: end.set(), services=[SERVICE])
    try:
        # Connect sequentially on Windows. Notifications for already connected
        # boards continue while another GATT session is being acquired.
        async with setup_lock:
            await asyncio.wait_for(client.connect(), 15)
            service = client.services.get_service(SERVICE)
            if service is None or service.get_characteristic(MOTION) is None:
                raise RuntimeError("Wrong GATT service or characteristic")
            if service.get_characteristic(IDENTITY) is None:
                raise RuntimeError("Load the A5 article image to obtain a hardware ID")
            digit.identify(await client.read_gatt_char(IDENTITY, use_cached=False))
            await client.start_notify(MOTION, receive)
            if optical:
                await client.start_notify(OPTICAL, lambda *_: None)
        digit.reason = "Subscribed; waiting for sensor data"
        await end.wait()
    except Exception as error:
        digit.reason = type(error).__name__ + ": " + str(error)[:160]
    finally:
        reason = digit.reason if not end.is_set() else "Disconnected"
        digit.reset(reason)
        signal()
        with suppress(Exception):
            await asyncio.wait_for(client.disconnect(), 4)


async def scan(bridge, roles, optical):
    from bleak import BleakClient, BleakScanner
    active = {}
    duplicates = set()
    setup_lock = asyncio.Lock()
    try:
        while True:
            try:
                seen = await BleakScanner.discover(timeout=3, return_adv=True)
                bridge.radio = "Scanning"
                for role in roles:
                    if role in duplicates:
                        continue
                    expected = "vance-" + role
                    matches = {d.address: d for d,a in seen.values()
                               if (a.local_name or d.name or "").casefold() == expected}
                    existing = active.get(role)
                    if existing and existing[1].done():
                        await existing[1]
                        del active[role]
                        existing = None
                    addresses = set(matches) | ({existing[0]} if existing else set())
                    if len(addresses) > 1:
                        duplicates.add(role)
                        if existing:
                            existing[1].cancel()
                            with suppress(asyncio.CancelledError):
                                await existing[1]
                            del active[role]
                        bridge.digits[role].reset("Duplicate role; remove extra board and restart bridge")
                    elif matches and existing is None:
                        address, device = next(iter(matches.items()))
                        task = asyncio.create_task(hold(BleakClient, device, bridge.digits[role], optical, setup_lock, bridge.signal))
                        active[role] = address, task
                await asyncio.sleep(1)
            except Exception as error:
                bridge.radio = type(error).__name__ + ": " + str(error)[:160]
                await asyncio.sleep(2)
    finally:
        for _, task in active.values():
            task.cancel()
        await asyncio.gather(*(task for _, task in active.values()), return_exceptions=True)


async def run(args):
    bridge = Bridge()
    server = await asyncio.start_server(bridge.http, "127.0.0.1", args.port, limit=8192)
    print(f"Reading real module notifications at http://127.0.0.1:{args.port}/modules. Ctrl+C to stop.", flush=True)
    async with server:
        worker = asyncio.create_task(scan(bridge, args.roles, args.beacons))
        try:
            if args.observe_seconds:
                done, _ = await asyncio.wait([worker], timeout=args.observe_seconds)
                if done:
                    await worker
                print(json.dumps(bridge.snapshot(), indent=2))
            else:
                await worker
        finally:
            worker.cancel()
            with suppress(asyncio.CancelledError):
                await worker


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--roles", nargs="+", choices=ROLES, default=list(ROLES))
    cli.add_argument("--port", type=int, default=8789)
    cli.add_argument("--beacons", action="store_true", help="Subscribe to optical characteristic to enable the programmed light pattern")
    cli.add_argument("--observe-seconds", type=float, default=0, help="Print a final real-adapter snapshot and stop")
    args = cli.parse_args()
    if not 1 <= args.port <= 65535 or not math.isfinite(args.observe_seconds) or args.observe_seconds < 0:
        cli.error("Check port and observation time")
    try:
        asyncio.run(run(args))
    except KeyboardInterrupt:
        pass
