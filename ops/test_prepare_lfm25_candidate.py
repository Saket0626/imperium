"""Exact public candidate admission and transfer fixtures (no actual network)."""
from hashlib import sha1,sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock,patch

import requests
import prepare_lfm25_candidate as lab


class Reply:
    def __init__(self,status,body=b"",headers=None,json_value=None):
        self.status_code=status
        self.content=body
        self.headers=headers or {}
        self.value=json_value
        self.closed=False
        self.is_redirect=status in (301,302,303,307,308)
    def __enter__(self):
        return self
    def __exit__(self,*_):
        self.close()
    def close(self):
        self.closed=True
    def raise_for_status(self):
        if self.status_code>=400:
            raise requests.HTTPError()
    def json(self):
        return self.value
    def iter_content(self,_):
        yield self.content


class CandidateAcquisitionTest(unittest.TestCase):
    def session(self,*replies):
        session=Mock()
        session.get.side_effect=list(replies)
        return session

    def test_metadata_exact_pins_and_public_status(self):
        value={"sha":lab.REV,"private":False,"gated":False,"siblings":[
            {"rfilename":lab.FILE,"size":lab.SIZE,"lfs":{"size":lab.SIZE,"sha256":lab.DIGEST}},
            {"rfilename":"LICENSE","size":lab.LICENSE_SIZE,"blobId":lab.LICENSE_BLOB}]}
        result=lab.metadata(self.session(Reply(200,b"metadata",json_value=value)))
        self.assertEqual(result["revision"],lab.REV)
        for wrong in (dict(gated=True),dict(private=True),dict(sha="wrong"),dict(siblings=[])):
            with self.assertRaises(ValueError):
                lab.metadata(self.session(Reply(200,b"metadata",json_value=value|wrong)))

    def test_exact_range_and_denied_redirect_or_mismatch(self):
        session=self.session(Reply(302,headers={"Location":"https://cdn-lfs.huggingface.co/exact"}),
                             Reply(206,b"abcd",{"Content-Range":"bytes 1-4/9","Content-Length":"4"}))
        self.assertEqual(lab.get_range(session,lab.FILE,1,4,9),b"abcd")
        self.assertEqual(session.get.call_count,2)
        bad=self.session(Reply(302,headers={"Location":"https://example.test/out"}))
        with self.assertRaises(ValueError):
            lab.get_range(bad,lab.FILE,1,4,9)
        self.assertEqual(bad.get.call_count,1)
        for reply in (Reply(206,b"abcd",{"Content-Range":"bytes 0-3/9"}),
                      Reply(206,b"abcd",{"Content-Range":"bytes 1-4/9","Content-Encoding":"gzip"}),
                      Reply(403)):
            with self.assertRaises(ValueError):
                lab.get_range(self.session(reply),lab.FILE,1,4,9)
        with self.assertRaises(requests.ConnectionError):
            lab.get_range(self.session(Reply(206,b"abc",{"Content-Range":"bytes 1-4/9"})),lab.FILE,1,4,9)

    def test_resume_final_digest_and_license(self):
        content=b"abcdef"
        license_content=b"fixed test license"
        license_blob=sha1(f"blob {len(license_content)}\0".encode()+license_content,usedforsecurity=False).hexdigest()
        for initial,ok in ((b"ab",True),(b"zz",False)):
            with TemporaryDirectory() as raw:
                root=Path(raw)
                folder=root/"candidate"
                folder.mkdir()
                partial=folder/(lab.FILE+".partial")
                partial.write_bytes(initial)
                def read(_session,name,start,end,total):
                    source=license_content if name=="LICENSE" else content
                    self.assertEqual(total,len(source))
                    return source[start:end+1]
                with patch.multiple(lab,PRIVATE=root,SIZE=len(content),DIGEST=sha256(content).hexdigest(),
                                    LICENSE_SIZE=len(license_content),LICENSE_BLOB=license_blob,
                                    metadata=Mock(return_value={"fixture":True}),get_range=Mock(side_effect=read)):
                    if ok:
                        result=lab.acquire(folder,"trial-a")
                        self.assertTrue(result["complete"])
                        self.assertEqual(result["initial_partial_bytes"],2)
                        self.assertEqual((folder/lab.FILE).read_bytes(),content)
                        self.assertFalse(partial.exists())
                    else:
                        with self.assertRaisesRegex(ValueError,"final-digest"):
                            lab.acquire(folder,"trial-a")
                        self.assertFalse((folder/lab.FILE).exists())
                        self.assertEqual(partial.read_bytes(),b"zzcdef")
                    self.assertTrue((folder/"trial-a.json").is_file())
                    self.assertEqual((folder/"LICENSE").read_bytes(),license_content)


if __name__=="__main__":
    unittest.main()
