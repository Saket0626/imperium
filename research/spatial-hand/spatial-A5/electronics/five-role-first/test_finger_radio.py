import asyncio
import json
import unittest
from angle_trial import score
from types import SimpleNamespace
from unittest.mock import patch
from finger_radio import Bridge, Digit, IDENTITY, MOTION, OPTICAL, PACKET, ROLES, SERVICE, hold


def packet(digit, seq, tick, gyro=100, version=2):
    return PACKET.pack(version,digit,seq,tick,0,0,8197,0,gyro,0)


class FingerTests(unittest.TestCase):
    def test_two_stop_measurement_and_missing_sample(self):
        def obs(phase,ang,epoch):
            return (phase,{"bridgeId":"A","roles":{"little":{"state":"fresh","identityVerified":True,
                "biasReady":True,"chipId":"12","session":1,"integrationEpoch":epoch,"integratedDeg":[0,ang,0]}}},"little")
        rows=[obs("start",10,7)]*12+[obs("turn",25,7)]+[obs("end",55.7,7)]*12
        self.assertAlmostEqual(score(rows,45,1)["signedErrorDeg"],.7)
        for extra in (obs("end",55,8),("turn",{},"little")):
            self.assertIsNone(score(rows+[extra],45,1)["measuredDeg"])

    def test_calibrated_travel_is_signed_and_gap_invalidates_clutch(self):
        for role_id,role in enumerate(ROLES,1):
            d=Digit(role)
            d.identify(b"VF"+bytes([1,role_id,3,2,2,0])+bytes(range(8)))
            rate_bias=12
            for i in range(50):
                d.ingest(d.session,packet(role_id,i,20*i,rate_bias),20*i)
            entry=d.read(980)
            self.assertTrue(entry["biasReady"])
            self.assertEqual(entry["integratedDeg"],[0,0,0])
            sign=1 if role_id%2 else -1
            for i in range(50,100):
                d.ingest(d.session,packet(role_id,i,20*i,rate_bias+sign*2000),20*i)
            # Ramp from 0 to 70 dps is one trapezoidal half sample.
            self.assertAlmostEqual(d.read(1980)["integratedDeg"][1],sign*69.3,places=3)
            self.assertIsNone(d.read(2066)["integratedDeg"])
            d.ingest(d.session,packet(role_id,101,2020,rate_bias+2000),2090)
            self.assertGreater(d.read(2090)["integrationEpoch"],entry["integrationEpoch"])
            self.assertIsNone(d.read(2090)["integratedDeg"])
            d.reset("Disconnected")
            self.assertFalse(d.read(2091)["biasReady"])

    def test_motion_gravity_and_clipping_gate_integration(self):
        d=Digit("index")
        for i in range(75):
            d.ingest(d.session,packet(2,i,i*20,200),i*20)
        self.assertFalse(d.read(1480)["biasReady"])
        for i in range(75,125):
            d.ingest(d.session,packet(2,i,20*i,0),20*i)
        a=d.read(2480)
        self.assertTrue(a["biasReady"])
        d.ingest(d.session,packet(2,125,2500,32767),2500)
        self.assertGreater(d.read(2500)["integrationEpoch"],a["integrationEpoch"])
        self.assertIsNone(d.read(2500)["integratedDeg"])

    def test_identity_bound_to_role_and_factory_serial(self):
        d=Digit("little")
        valid=b"VF"+bytes([1,5,3,2,2,0])+bytes(range(8))
        for bad in (valid[:15],valid[:3]+bytes([4])+valid[4:],valid[:8]+bytes(8)):
            with self.assertRaises(ValueError): d.identify(bad)
        d.identify(valid)
        self.assertTrue(d.read(0)["identityVerified"])
        d.reset("Disconnected")
        self.assertFalse(d.read(1)["identityVerified"])
        with self.assertRaises(ValueError): d.identify(valid[:-1]+bytes([99]))
        d.identify(valid)

    def test_chip_cannot_claim_two_fingers(self):
        b=Bridge()
        for i in (1,2):
            rec=b"VF"+bytes([1,i,3,2,2,0])+bytes(range(8))
            if i==1:
                b.digits["thumb"].identify(rec)
            else:
                with self.assertRaises(ValueError): b.digits["index"].identify(rec)

    def test_all_roles_move_independently(self):
        bridge = Bridge()
        for role_id, role in enumerate(ROLES, 1):
            d = bridge.digits[role]
            for seq in range(5):
                d.ingest(d.session, packet(role_id,seq,19*seq,role_id*100),1000+19*seq)
        record=bridge.snapshot(1076)
        self.assertEqual([r["gyroDps"][1] for r in record["roles"].values()], [3.5,7,10.5,14,17.5])
        self.assertTrue(all(.999<x["accelG"][2]<1.001 for x in record["roles"].values()))
        self.assertTrue(all(x["gyroDps"] is None for x in bridge.snapshot(1200)["roles"].values()))

    def test_wrap_duplicate_reorder_role_version_saturation_and_queue(self):
        d=Digit("little")
        epoch=d.session
        self.assertTrue(d.ingest(epoch, packet(5,65535,0xfffffff8), 20))
        self.assertTrue(d.ingest(epoch, packet(5,0,11), 39))
        self.assertEqual(d.read(39)["state"],"fresh")
        for frame in (packet(5,0,11),packet(5,65534,2),packet(4,1,30),packet(5,1,30,version=3),b""):
            self.assertFalse(d.ingest(epoch,frame,60))
        d.ingest(epoch,packet(5,2,49),210)
        self.assertIsNone(d.read(210)["gyroDps"])
        self.assertEqual(d.read(210)["dropped"],1)
        self.assertEqual(d.read(210)["rejected"],5)
        d.reset("Disconnected")
        self.assertFalse(d.ingest(epoch,packet(5,3,68),215))
        self.assertEqual(d.read(216)["state"],"waiting")
        for i in range(3): d.ingest(d.session,packet(5,i,19*i,32767),1000+19*i)
        self.assertIsNone(d.read(1038)["gyroDps"])

    def test_initial_queued_batch_and_fast_index(self):
        d=Digit("index")
        for i in range(8): d.ingest(d.session,packet(2,i,i*10,version=3),400)
        self.assertEqual(d.read(400)["state"],"stale")
        self.assertTrue(d.ingest(d.session,packet(2,8,80,version=3),410))
        self.assertEqual(d.read(410)["state"],"fresh")
        self.assertFalse(d.ingest(d.session,packet(2,9,90,version=2),420))


class IntegrationTests(unittest.IsolatedAsyncioTestCase):
    async def test_actual_http_connection_and_roles(self):
        b=Bridge()
        async with await asyncio.start_server(b.http,"127.0.0.1",0) as server:
            port=server.sockets[0].getsockname()[1]
            for host,status in (("127.0.0.1",200),("other",403)):
                reader, writer=await asyncio.open_connection("127.0.0.1",port)
                writer.write(f"GET /modules HTTP/1.1\r\nHost: {host}:{port}\r\n\r\n".encode())
                await writer.drain()
                header,body=(await reader.read()).split(b"\r\n\r\n")
                self.assertIn(str(status).encode(),header)
                if status==200:
                    self.assertEqual(set(json.loads(body)["roles"]),set(ROLES))
                writer.close()
                await writer.wait_closed()

    async def test_gatt_subscription_callback_and_disconnect(self):
        class Client:
            def __init__(self,dev,disconnected_callback,services):
                self.disconnected=disconnected_callback
                self.services=SimpleNamespace(get_service=lambda s: self if s==SERVICE else None)
                self.callbacks={}
                self.event=asyncio.Event()
                created.append(self)
            def get_characteristic(self,s):
                return s if s in (MOTION,IDENTITY) else None
            async def read_gatt_char(self,char,**kwargs):
                return b"VF"+bytes([1,4,3,2,2,0])+bytes(range(8))
            async def connect(self): pass
            async def start_notify(self,char,callback):
                self.callbacks[char]=callback
                if char==OPTICAL:self.event.set()
            async def disconnect(self): pass
        d=Digit("ring")
        created=[]
        t=asyncio.create_task(hold(Client,None,d,True,asyncio.Lock()))
        await asyncio.sleep(0)
        await asyncio.wait_for(created[0].event.wait(),1)
        cb=created[0].callbacks[MOTION]
        with patch("finger_radio.now_ms",side_effect=[100,119,138,160]):
            cb(None,packet(4,1,10)); cb(None,packet(4,2,29)); cb(None,packet(5,3,48))
            self.assertEqual(d.read(138)["gyroDps"], [0,3.5,0])
            created[0].disconnected(None)
            await t
            cb(None,packet(4,3,48))
            self.assertEqual(d.read(160)["state"],"waiting")


if __name__=="__main__":
    unittest.main()
