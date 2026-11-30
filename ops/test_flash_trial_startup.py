"""Startup surface contract, exact state transitions and loopback auth."""
from contextlib import closing
import http.client
import json
import threading
import unittest
from urllib.parse import urlsplit

from flash_trial_startup import StartupProgress


def request(port, path, *, method="GET", key=None, origin=None, host=None, body=None):
    headers={}
    if key is not None:
        headers["X-Vance-Startup-Key"]=key
    if origin is not None:
        headers["Origin"]=origin
    if host is not None:
        headers["Host"]=host
    with closing(http.client.HTTPConnection("127.0.0.1",port,timeout=3)) as conn:
        conn.request(method,path,headers=headers,body=body)
        response=conn.getresponse()
        return response.status,dict(response.getheaders()),response.read()


class StartupProgressTest(unittest.TestCase):
    def test_bound_private_handoff_and_cancel_after_ready(self):
        stop=threading.Event()
        progress=StartupProgress(stop)
        with progress.serve() as url:
            parts=urlsplit(url)
            port=parts.port
            token=parts.fragment
            origin=f"http://127.0.0.1:{port}"
            target=f"http://127.0.0.1:{port+1 if port < 65535 else port-1}/#{'z'*43}"
            self.assertEqual(request(port,"/status")[0],404)
            self.assertEqual(request(port,"/status",key='x'*43)[0],404)
            self.assertEqual(request(port,"/status",key=token,origin="https://example.test")[0],403)
            self.assertEqual(request(port,"/status",key=token,host="example.test")[0],403)
            self.assertEqual(request(port,"/status?key=x",key=token)[0],404)
            status,headers,raw=request(port,"/",key=None)
            self.assertEqual(status,200)
            self.assertEqual(headers["Cache-Control"],"no-store")
            self.assertIn("default-src 'none'",headers["Content-Security-Policy"])
            self.assertNotIn(token.encode(),raw)
            self.assertNotIn(target.encode(),raw)
            self.assertEqual(json.loads(request(port,"/status",key=token)[2]),{"phase":"prepare","target":None})
            with self.assertRaises(ValueError):
                progress.handoff(target)
            self.assertTrue(progress.update("model"))
            self.assertTrue(progress.update("check"))
            self.assertTrue(progress.update("audio"))
            with self.assertRaises(ValueError):
                progress.update("model")
            for wrong in ("https://example.test/#"+'z'*43, origin+"/#"+'z'*43,
                          target.replace("/#","/wrong#"),target.replace("/#","/?q=x#")):
                with self.assertRaises(ValueError):
                    progress.handoff(wrong)
            self.assertTrue(progress.handoff(target))
            self.assertEqual(json.loads(request(port,"/status",key=token)[2]),{"phase":"ready","target":target})
            self.assertNotIn(target.encode(),request(port,"/status",key='x'*43)[2])
            self.assertEqual(request(port,"/cancel",method="POST",key=token,origin=origin,body=b"")[0],409)
            self.assertFalse(stop.is_set())

    def test_only_exact_authorized_cancel_stops_preparation(self):
        stop=threading.Event()
        progress=StartupProgress(stop)
        with progress.serve() as url:
            p=urlsplit(url)
            origin=f"http://127.0.0.1:{p.port}"
            for args in (dict(method="GET",key=p.fragment,origin=origin),dict(method="POST",key=p.fragment,origin=None,body=b""),
                         dict(method="POST",key='z'*43,origin=origin,body=b""),dict(method="POST",key=p.fragment,origin=origin,body=b"extra")):
                self.assertNotEqual(request(p.port,"/cancel",**args)[0],200)
                self.assertFalse(stop.is_set())
            progress.update("model")
            response=request(p.port,"/cancel",method="POST",key=p.fragment,origin=origin,body=b"")
            self.assertEqual(response[0],200)
            self.assertEqual(json.loads(response[2]),{"phase":"cancelled","target":None})
            self.assertTrue(stop.is_set())
            self.assertFalse(progress.update("check"))
            self.assertFalse(progress.handoff(f"http://127.0.0.1:{p.port-1}/#{'z'*43}"))

    def test_race_cancel_and_handoff_has_one_winner(self):
        for _ in range(30):
            stop=threading.Event()
            progress=StartupProgress(stop)
            progress.port=12345
            progress.update("model")
            progress.update("check")
            progress.update("audio")
            barrier=threading.Barrier(2)
            results=[]
            def cancel():
                barrier.wait()
                results.append(progress.cancel())
            thread=threading.Thread(target=cancel)
            thread.start()
            barrier.wait()
            results.append(progress.handoff(f"http://127.0.0.1:12346/#{'z'*43}"))
            thread.join(2)
            self.assertEqual(sorted(results),[False,True])
            self.assertEqual(stop.is_set(),progress.snapshot()["phase"]=="cancelled")


if __name__=="__main__":
    unittest.main()
