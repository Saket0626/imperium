"""Acquire only the pinned ungated, public LFM2.5 Q4_0 candidate for local research.

Never reads a Hugging Face token, executes downloaded code, changes the selected
model, or promotes partial data. Actual inference is a separate admission gate.
"""
from argparse import ArgumentParser
from hashlib import sha1, sha256
import json
import os
from pathlib import Path
import re
from urllib.parse import urljoin

import requests

from imperium.pilot.supervision import RuntimeLock
from prepare_tontaube_flash_assets import public_origin

ROOT=Path(__file__).resolve().parents[1]
PRIVATE=ROOT/".vance"
REPO="LiquidAI/LFM2.5-8B-A1B-GGUF"
REV="49c14831707011e64d70b2ebd8462ba08d608434"
FILE="LFM2.5-8B-A1B-Q4_0.gguf"
SIZE=4_844_678_368
DIGEST="48ed1465d761311b2fd57b7fb46cf969a20b3a8281945b04e10f52bd1609e715"
LICENSE_SIZE=10574
LICENSE_BLOB="25e731c697c4fe4c52ee654cedf7106a827748d2"
BASE=f"https://huggingface.co/{REPO}/resolve/{REV}/"
META=f"https://huggingface.co/api/models/{REPO}/revision/{REV}?blobs=true"
RANGE=re.compile(r"bytes (\d+)-(\d+)/(\d+)\Z")
MIN_WINDOW=1*1024*1024
START_WINDOW=16*1024*1024
MAX_WINDOW=64*1024*1024


def metadata(session):
    with session.get(META,allow_redirects=False,timeout=(15,20)) as response:
        response.raise_for_status()
        if len(response.content)>256*1024:
            raise ValueError("metadata-bound")
        value=response.json()
    if value.get("sha")!=REV or value.get("private") is not False or value.get("gated") is not False:
        raise ValueError("public-revision-unverified")
    files=value.get("siblings",[])
    model=[x for x in files if x.get("rfilename")==FILE]
    license_file=[x for x in files if x.get("rfilename")=="LICENSE"]
    if (len(model)!=1 or model[0].get("size")!=SIZE
            or model[0].get("lfs",{}).get("sha256")!=DIGEST
            or model[0].get("lfs",{}).get("size")!=SIZE
            or len(license_file)!=1 or license_file[0].get("size")!=LICENSE_SIZE
            or license_file[0].get("blobId")!=LICENSE_BLOB):
        raise ValueError("public-asset-metadata-mismatch")
    return {"repository":REPO,"revision":REV,"private":False,"gated":False,
            "model":model[0],"license":license_file[0]}


def get_range(session,name,start,end,total):
    if name not in (FILE,"LICENSE") or not 0<=start<=end<total:
        raise ValueError("invalid-public-range")
    url=BASE+name
    for _ in range(5):
        if not public_origin(url):
            raise ValueError("public-download-origin")
        session.cookies.clear()
        response=session.get(url,allow_redirects=False,timeout=(15,90),stream=True,
                             headers={"Accept-Encoding":"identity","Range":f"bytes={start}-{end}",
                                      "User-Agent":"VANCE-local-model-research/1.0"})
        if response.is_redirect:
            url=urljoin(url,response.headers.get("Location",""))
            response.close()
            continue
        break
    else:
        raise ValueError("public-redirect-bound")
    with response:
        if response.status_code in (401,403):
            raise ValueError("public-access-not-available")
        coords=RANGE.fullmatch(response.headers.get("Content-Range",""))
        expected=end-start+1
        exact_partial=(response.status_code==206 and coords is not None
                       and tuple(map(int,coords.groups()))==(start,end,total))
        exact_whole=(response.status_code==200 and start==0 and end+1==total and coords is None)
        if not (exact_partial or exact_whole):
            if response.status_code in (429,500,502,503,504):
                raise requests.ConnectionError("public-temporary-transfer")
            raise ValueError("public-range-not-exact")
        if response.headers.get("Content-Encoding","identity").lower()!="identity" or response.headers.get("Content-Length") not in (None,str(expected)):
            raise ValueError("public-range-header-mismatch")
        data=bytearray()
        for block in response.iter_content(256*1024):
            data.extend(block)
            if len(data)>expected:
                raise ValueError("public-range-too-large")
        if len(data)!=expected:
            raise requests.ConnectionError("public-range-truncated")
        return data


def digest(path):
    h=sha256()
    with path.open("rb") as file:
        for block in iter(lambda:file.read(1024*1024),b""):
            h.update(block)
    return h.hexdigest()


def license_exact(content):
    return len(content)==LICENSE_SIZE and sha1(f"blob {LICENSE_SIZE}\0".encode()+content,usedforsecurity=False).hexdigest()==LICENSE_BLOB


def acquire(folder,attempt):
    if (not re.fullmatch(r"[a-z][a-z0-9-]{0,40}",attempt)
            or not folder.resolve().is_relative_to(PRIVATE.resolve()) or folder.resolve()==PRIVATE.resolve() or folder.is_symlink()):
        raise ValueError("private-candidate-output")
    folder.mkdir(parents=True,exist_ok=True)
    report_path=folder/(attempt+".json")
    if report_path.exists():
        raise ValueError("preserve-prior-attempt")
    lock=RuntimeLock(folder/"download.lock")
    if not lock.claim():
        raise RuntimeError("candidate-acquisition-already-active")
    report={"complete":False,"spend":0,"provider_credentials_used":False,"production_selected":False,
            "revision":REV,"expected_bytes":SIZE,"expected_sha256":DIGEST,"verified_ranges":0,"request_attempts":0}
    target=folder/FILE
    partial=folder/(FILE+".partial")
    license_path=folder/"LICENSE"
    try:
        if report_path.exists() or any(p.is_symlink() for p in (target,partial,license_path,folder/'metadata.json',report_path)):
            raise ValueError("candidate-symlink")
        with requests.Session() as session:
            session.trust_env=False
            report["metadata"]=metadata(session)
            existing_metadata=folder/"metadata.json"
            if not existing_metadata.exists():
                existing_metadata.write_text(json.dumps(report["metadata"],indent=2),encoding="utf8")
            elif json.loads(existing_metadata.read_text(encoding="utf8"))!=report["metadata"]:
                raise ValueError("prior-metadata-changed")
            if license_path.exists():
                content=license_path.read_bytes()
            else:
                content=get_range(session,"LICENSE",0,LICENSE_SIZE-1,LICENSE_SIZE)
                if not license_exact(content):
                    raise ValueError("candidate-license-pin")
                with license_path.open("xb") as file:
                    file.write(content)
            if not license_exact(content):
                raise ValueError("candidate-license-pin")
            if target.exists():
                if target.stat().st_size!=SIZE or digest(target)!=DIGEST:
                    raise ValueError("published-candidate-drift")
                report.update(complete=True,reused=True,bytes=SIZE)
                return report
            offset=partial.stat().st_size if partial.exists() else 0
            if offset>SIZE:
                raise ValueError("candidate-prefix-bound")
            report["initial_partial_bytes"]=offset
            report["initial_partial_sha256"]=digest(partial) if partial.exists() else sha256(b"").hexdigest()
            if not partial.exists():
                partial.touch(exist_ok=False)
            window=START_WINDOW
            consecutive=0
            while offset<SIZE:
                if (folder/"stop.request").is_file():
                    report["stopped"]=True
                    return report
                data=None
                for retry in range(6):
                    end=min(SIZE-1,offset+window-1)
                    report["request_attempts"]+=1
                    try:
                        data=get_range(session,FILE,offset,end,SIZE)
                        break
                    except requests.RequestException:
                        consecutive=0
                        if retry==5 or window==MIN_WINDOW and retry>=2:
                            raise
                        window=max(MIN_WINDOW,window//2)
                if data is None or partial.stat().st_size!=offset or target.exists():
                    raise ValueError("candidate-prefix-concurrent-change")
                with partial.open("ab") as stream:
                    stream.write(data)
                offset=end+1
                report["verified_ranges"]+=1
                report["bytes"]=offset
                consecutive+=1
                print(f"Verified public ranges: {offset}/{SIZE} bytes",flush=True)
                if consecutive>=4:
                    window=min(MAX_WINDOW,window*2)
                    consecutive=0
            if partial.stat().st_size!=SIZE or digest(partial)!=DIGEST:
                raise ValueError("candidate-final-digest-mismatch")
            if target.exists():
                raise ValueError("candidate-publish-conflict")
            os.replace(partial,target)
            report.update(complete=True,bytes=SIZE)
            return report
    except (OSError,ValueError,RuntimeError,requests.RequestException) as error:
        # Never persist signed redirects, request headers or exception URLs.
        report["failure_type"]=type(error).__name__
        if type(error) is ValueError and str(error) in ("public-access-not-available","candidate-final-digest-mismatch","public-range-not-exact"):
            report["failure_code"]=str(error)
        raise
    finally:
        if partial.exists():
            report["retained_partial_bytes"]=partial.stat().st_size
        with report_path.open("x",encoding="utf8") as file:
            json.dump(report,file,indent=2)
        lock.close()


if __name__=="__main__":
    parser=ArgumentParser(description=__doc__)
    parser.add_argument("--output",type=Path,required=True)
    parser.add_argument("--attempt",required=True)
    args=parser.parse_args()
    try:
        print(json.dumps(acquire(args.output,args.attempt),indent=2))
    except Exception as error:
        print("Candidate acquisition stopped: "+type(error).__name__)
        raise SystemExit(1) from None
