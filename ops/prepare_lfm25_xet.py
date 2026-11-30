"""Research-only public Xet acquisition using isolated, hash-verified wheels.

No account token, no new service or model selection; exact GGUF SHA before use.
"""
from argparse import ArgumentParser
import json
import os
from pathlib import Path
import subprocess
import time

from imperium.pilot.lifecycle import stop_event
from imperium.pilot.model_runtime import WindowsLifetime
from imperium.pilot.supervision import RuntimeLock

from prepare_lfm25_candidate import REPO, REV, FILE, SIZE, DIGEST, PRIVATE, digest, license_exact
import run_shared_voice_studio as studio

WHEELS=PRIVATE/"lfm25-xet-wheels-20261202"
DEPS=PRIVATE/"lfm25-xet-deps-20261202"
MANIFEST_SHA="e9a4a0a2e05977b383905e470e42dc51df6465e469d98edf21565ab1c2cd6484"
DIRECT=PRIVATE/"lfm25-8b-public-candidate-20261202"


def verified_wheels():
    manifest=WHEELS/"verified-wheel-manifest.json"
    if digest(manifest)!=MANIFEST_SHA:
        raise ValueError("wheel-manifest-pin")
    value=json.loads(manifest.read_text(encoding="utf8"))
    rows=value["wheels"]
    if value.get("complete") is not True or len(rows)!=16:
        raise ValueError("wheel-manifest-coverage")
    for row in rows:
        path=WHEELS/row["filename"]
        if (path.is_symlink() or path.resolve().parent!=WHEELS.resolve()
                or path.stat().st_size!=row["size"] or digest(path)!=row["sha256"]):
            raise ValueError("wheel-pin")
    return True


def child(folder):
    from importlib.metadata import version
    import huggingface_hub
    import hf_xet

    if (version("huggingface-hub")!="2.5.0" or version("hf-xet")!="1.8.0"
            or not Path(huggingface_hub.__file__).resolve().is_relative_to(DEPS.resolve())
            or not Path(hf_xet.__file__).resolve().is_relative_to(DEPS.resolve())
            or os.environ.get("HF_HUB_DISABLE_IMPLICIT_TOKEN")!="1"
            or any(name in os.environ for name in ("HF_TOKEN","HUGGING_FACE_HUB_TOKEN","HUGGINGFACE_HUB_TOKEN"))):
        raise ValueError("isolated-xet-runtime")
    target=folder/"payload"
    target.mkdir(exist_ok=True)
    returned=Path(huggingface_hub.hf_hub_download(
        repo_id=REPO,filename=FILE,revision=REV,token=False,local_dir=target,
        cache_dir=folder/"cache",local_files_only=False,etag_timeout=15,
    ))
    downloaded=returned.resolve()
    if (returned.is_symlink() or not downloaded.is_relative_to(target.resolve()) or downloaded.name!=FILE
            or downloaded.is_symlink() or downloaded.stat().st_size!=SIZE
            or digest(downloaded)!=DIGEST):
        raise ValueError("exact-xet-candidate-mismatch")
    final=folder/FILE
    if final.exists():
        raise ValueError("xet-candidate-already-published")
    os.replace(downloaded,final)
    print("Exact candidate bytes verified.",flush=True)


def run(folder,stop):
    if not folder.resolve().is_relative_to(PRIVATE.resolve()) or folder.resolve()==PRIVATE.resolve() or folder.is_symlink():
        raise ValueError("candidate-output")
    folder.mkdir(parents=True,exist_ok=True)
    if not verified_wheels() or not DEPS.is_dir():
        raise ValueError("isolated-xet-dependencies")
    report_file=folder/"report.json"
    if report_file.exists():
        raise ValueError("preserve-prior-xet-report")
    lock=RuntimeLock(folder/"download.lock")
    if not lock.claim():
        raise RuntimeError("xet-acquisition-already-active")
    report={"complete":False,"spend":0,"credentials_loaded":False,"production_selected":False,
            "revision":REV,"expected_bytes":SIZE,"expected_sha256":DIGEST,
            "wheel_manifest_sha256":MANIFEST_SHA,"released_wheels":16,"xet_version":"1.8.0",
            "hub_version":"2.5.0","high_performance":False}
    lifetime=WindowsLifetime()
    process=None
    start=time.monotonic()
    try:
        license_data=(DIRECT/"LICENSE").read_bytes()
        if not license_exact(license_data):
            raise ValueError("exact-license-pin")
        license_path=folder/"LICENSE"
        if license_path.exists():
            if license_path.read_bytes()!=license_data:
                raise ValueError("existing-license-changed")
        else:
            with license_path.open("xb") as file:
                file.write(license_data)
        env=studio.isolated_environment()
        # Override only this owned research process's cache and package paths.
        env.update({
            "PYTHONPATH":str(DEPS)+";"+str(studio.ROOT/"prototype")+";"+str(studio.ROOT/"ops"),
            "HF_HOME":str(folder/"hf-home"),"HF_XET_CACHE":str(folder/"xet-cache"),
            "HF_HUB_OFFLINE":"0", "TRANSFORMERS_OFFLINE":"0",
            "HF_TOKEN_PATH":str(folder/"no-token"),"HF_HUB_DISABLE_IMPLICIT_TOKEN":"1",
            "HF_HUB_DISABLE_TELEMETRY":"1","HF_HUB_DISABLE_PROGRESS_BARS":"1",
            "HF_HUB_VERBOSITY":"error","HF_HUB_DOWNLOAD_TIMEOUT":"30","RUST_LOG":"error",
        })
        python,env=studio.python_executable(env)
        with (folder/"child.log").open("xb") as log:
            process=subprocess.Popen([python,"-B",str(Path(__file__).resolve()),"--output",str(folder),"--child"],
                                     env=env,cwd=studio.ROOT,stdin=subprocess.DEVNULL,stdout=log,stderr=log,
                                     close_fds=True,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
            while process.poll() is None:
                if stop.wait(.5) or (folder/"stop.request").is_file():
                    report["stopped"]=True
                    studio.stop_process(process,timeout=8)
                    break
            report["child_exit"]=process.poll()
        final=folder/FILE
        if process.returncode==0 and final.is_file() and not final.is_symlink() and final.stat().st_size==SIZE and digest(final)==DIGEST:
            report.update(complete=True,verified_bytes=SIZE)
    except Exception as error:
        report["failure_type"]=type(error).__name__
        raise
    finally:
        if process is not None and process.poll() is None:
            studio.stop_process(process,timeout=8)
        report["child_reaped"]=process is not None and process.poll() is not None
        report["seconds"]=round(time.monotonic()-start,3)
        report["retained_incomplete_bytes"]=sum(p.stat().st_size for p in folder.rglob("*.incomplete") if p.is_file() and not p.is_symlink())
        if report["child_reaped"] or process is None:
            lifetime.close()
        with report_file.open("x",encoding="utf8") as file:
            json.dump(report,file,indent=2)
        lock.close()
    print(json.dumps(report,indent=2),flush=True)
    return report["complete"]


if __name__=="__main__":
    parser=ArgumentParser(description=__doc__)
    parser.add_argument("--output",type=Path,required=True)
    parser.add_argument("--child",action="store_true")
    args=parser.parse_args()
    try:
        if args.child:
            child(args.output)
        else:
            with stop_event() as stop:
                if not run(args.output,stop):
                    raise SystemExit(1)
    except Exception as error:
        print("Public Xet research stopped: "+type(error).__name__,flush=True)
        raise SystemExit(1) from None
