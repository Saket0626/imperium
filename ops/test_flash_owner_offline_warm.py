"""One owned warm host plus real owner-Offline alternate renderer join."""
from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
import time

import probe_studio_warm_model as probe
import run_shared_voice_studio as studio
import run_studio_warm_model as warm_runner
from imperium.pilot.studio_warm_model import warm_host_active,warm_status,request_host_stop
from test_flash_owner_offline_browser import run as owner_browser


def run(output,chrome):
    output.mkdir(parents=True,exist_ok=False)
    report={"complete":False,"spend":0,"actual_owner":False,"physical_hearing":False,"stages":[]}
    host=None
    host_report=output/"warm-host.json"
    try:
        if warm_host_active(warm_runner.ROOT):
            raise RuntimeError("existing-warm-host-not-used-for-fixture")
        began=time.monotonic()
        host=probe.start("run_studio_warm_model.py",["--minutes","15","--device","vulkan",
                        "--threads","6","--context-size","4096","--report-file",str(host_report)])
        probe.wait_for(lambda:warm_status(warm_runner.ROOT).get("phase")=="ready",host,240,"warm-host")
        report["host_ready_seconds"]=round(time.monotonic()-began,3)
        report["stages"].append("actual-owned-pinned-warm-host-ready")
        owner_browser(output/"owner-session",chrome,prefer_warm=True)
        result=json.loads((output/"owner-session/report.json").read_text(encoding="utf8"))
        assert result["complete"] and result["warm_lease_reset_verified"] and result["warm_lease_expected"]
        assert host.poll() is None and warm_status(warm_runner.ROOT).get("phase")=="ready"
        report["owner_join_authenticated_seconds"]=result["authenticated_seconds"]
        report["owner_join_preparation_seconds"]=result["preparation_visible_seconds"]
        report["owner_model_ms"]=result["actual_model_ms"]
        report["owner_report_sha256"]=sha256((output/"owner-session/report.json").read_bytes()).hexdigest()
        report["stages"].append("actual-alternate-owner-warm-join-conversation-reminder")
        report["stages"].append("same-warm-host-ready-after-lease-reset")
    finally:
        if host is not None:
            probe.stop_owned(host,lambda:request_host_stop(warm_runner.ROOT))
        report["host_reaped"]=host is not None and host.poll() is not None
        report["host_inactive"]=not warm_host_active(warm_runner.ROOT)
        report["host_exit"]=host.returncode if host is not None else None
        if host_report.is_file():
            proof=json.loads(host_report.read_text(encoding="utf8"))
            report["host_report_sha256"]=sha256(host_report.read_bytes()).hexdigest()
            report["host_slot_reset_count"]=proof.get("slot_reset_count")
            report["host_ports_closed"]=proof.get("native_port_closed") is True and proof.get("gateway_closed") is True
            report["host_native_reaped"]=proof.get("child_reaped",proof.get("children_reaped",False))
        if report["host_reaped"] and report["host_inactive"] and report["host_exit"]==0 and report.get("host_ports_closed") and report.get("host_native_reaped") and (report.get("host_slot_reset_count") or 0)>=1:
            report["stages"].append("explicit-owned-host-stop-and-ports-closed")
        report["complete"]=len(report["stages"])==4
        (output/"report.json").write_text(json.dumps(report,indent=2),encoding="utf8")
    assert report["complete"]
    print(json.dumps(report,indent=2))


def reconcile_existing(output):
    """Recompute final closure from the retained actual nested reports.

    The first run used the wrong aggregate field name ("ports_closed");
    the host's own report has native_port_closed and gateway_closed.
    Never overwrite the original failed harness report or claim a rerun.
    """
    output=Path(output).resolve()
    if not output.is_relative_to(studio.PRIVATE.resolve()):
        raise ValueError("private-fixture-evidence-required")
    old_path=output/"report.json"
    owner_path=output/"owner-session/report.json"
    host_path=output/"warm-host.json"
    old=json.loads(old_path.read_text(encoding="utf8"))
    owner=json.loads(owner_path.read_text(encoding="utf8"))
    host=json.loads(host_path.read_text(encoding="utf8"))
    if (old.get("complete") is not False or old.get("host_ports_closed") is not False
        or old.get("actual_owner") is not False or old.get("spend")!=0
        or old.get("owner_report_sha256")!=sha256(owner_path.read_bytes()).hexdigest()
        or old.get("host_report_sha256")!=sha256(host_path.read_bytes()).hexdigest()
        or len(old.get("stages",[]))!=3 or not old.get("host_reaped") or not old.get("host_inactive")
        or old.get("host_exit")!=0 or not owner.get("complete") or not owner.get("source_unchanged")
        or not owner.get("warm_lease_reset_verified") or owner.get("actual_owner") is not False
        or owner.get("spend")!=0 or host.get("outcome")!="stopped"
        or host.get("native_port_closed") is not True or host.get("gateway_closed") is not True
        or host.get("child_reaped") is not True or host.get("slot_actions_directory_empty") is not True
        or type(host.get("slot_reset_count")) is not int or host["slot_reset_count"]<1
        or not all(proof.get("idle_after") is True for proof in host.get("slot_reset_proofs",[]))):
        raise ValueError("retained-warm-proof-not-reconcilable")
    result={"complete":True,"evidence_type":"derived-from-retained-actual-run-not-rerun",
            "original_report_sha256":sha256(old_path.read_bytes()).hexdigest(),
            "original_harness_complete":False,"original_harness_issue":"wrong-host-aggregate-port-field",
            "owner_report_sha256":old["owner_report_sha256"],"host_report_sha256":old["host_report_sha256"],
            "stages":old["stages"]+["retained-host-report-native-and-gateway-closed"],
            "host_ready_seconds":old["host_ready_seconds"],"owner_join_authenticated_seconds":old["owner_join_authenticated_seconds"],
            "owner_model_ms":old["owner_model_ms"],"host_slot_reset_count":host["slot_reset_count"],
            "host_native_port_closed":True,"host_gateway_closed":True,"host_native_reaped":True,
            "host_inactive":True,"actual_owner":False,"physical_hearing":False,"spend":0}
    destination=output/"reconciled-report.json"
    with destination.open("x",encoding="utf8") as stream:
        json.dump(result,stream,indent=2)
    print(json.dumps(result,indent=2))


if __name__=="__main__":
    parser=ArgumentParser(description=__doc__)
    group=parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--output",type=Path)
    group.add_argument("--reconcile",type=Path)
    parser.add_argument("--chrome",type=Path,default=Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe"))
    args=parser.parse_args()
    if args.reconcile:
        reconcile_existing(args.reconcile)
    else:
        run(studio.private_file(args.output),args.chrome)
