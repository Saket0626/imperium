"""Full default pilot fixture gate from an immutable committed Git tree.

No local runtime or provider configuration is loaded. Optional native/real
scheduler opt-ins are deliberately absent. Existing archive wheel parity and
pass/skip reporting remain the authority, not the mutable source checkout.
"""
from argparse import ArgumentParser
import json
import os
from pathlib import Path, PurePosixPath
import re
import subprocess

from verify_pilot_archive import ROOT, verify
import run_shared_voice_studio as studio


REVISION=re.compile(r"[a-f0-9]{40}\Z")
MODULE=re.compile(r"test_pilot[a-z0-9_]*\Z")


def modules_from_tree(raw):
    modules=[]
    for name in raw.decode("utf8").split("\0"):
        if not name:
            continue
        path=PurePosixPath(name)
        if path.parent==PurePosixPath("prototype/tests") and path.suffix==".py" and MODULE.fullmatch(path.stem):
            modules.append(path.stem)
    if not modules or len(modules)!=len(set(modules)):
        raise ValueError("full-pilot-module-tree-invalid")
    return tuple(sorted(modules))


def exact_modules(revision):
    if not REVISION.fullmatch(revision):
        raise ValueError("full-commit-sha-required")
    raw=subprocess.check_output(["git","ls-tree","-r","--name-only","-z",revision,"--","prototype/tests"],cwd=ROOT)
    return modules_from_tree(raw)


def main():
    parser=ArgumentParser(description=__doc__)
    parser.add_argument("--revision",required=True)
    parser.add_argument("--output",type=Path,required=True)
    args=parser.parse_args()
    tests=exact_modules(args.revision)
    # Sanitize only this owned verifier process; do not touch the user's shell
    # or saved private configuration.
    env=studio.isolated_environment()
    env.pop("PYTHONPATH",None)
    os.environ.clear()
    os.environ.update(env)
    print(f"Exact committed default pilot modules: {len(tests)}",flush=True)
    report=verify(args.revision,args.output,tests,verbose=True)
    print(json.dumps(report,indent=2),flush=True)


if __name__=="__main__":
    main()
