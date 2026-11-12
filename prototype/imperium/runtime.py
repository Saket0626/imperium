"""Managed, pinned local inference. This is configuration, not OS containment.

No download, login shell, inherited provider configuration or host tools. The
only supported model is the artifact measured in the synthetic pilot. Runtime
and model remain local; the web API never accepts a model path or destination.
"""
from pathlib import Path
import hashlib
import http.client
import json
import os
import stat
import socket
import subprocess
import tempfile
import threading
import time

from .local_model import complete_fixture, new_session_key, ModelError, MODEL_ALIAS

ROOT = Path(__file__).resolve().parents[1]
MODEL_DIGEST = "2fde00ce69dd4899c70d020845e2638353015bba0fdf161b3eb965f2bca4464e"
MODEL_NAME = "Qwen_Qwen3-4B-Instruct-2507-Q4_K_M.gguf"
RUNTIME_MANIFEST_SHA = "26a8e696fdd7e0236735372171925cbdcb710265c6cc31a37e6db973ff00d904"


class RuntimeFault(Exception):
    pass


def _sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for block in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _asset_root(value):
    failed=False
    try:
        path=Path(value)
        info=path.stat()
        failed=(not path.is_absolute() or '..' in path.parts or path.resolve(strict=True)!=path or
            not stat.S_ISDIR(info.st_mode) or info.st_uid!=os.getuid() or bool(info.st_mode&0o022))
    except Exception:failed=True
    if failed:raise RuntimeFault('inference-configuration')
    return path


def _pinned_manifest(path):
    path=Path(path)
    if not path.is_absolute() or '..' in path.parts or path.resolve(strict=True)!=path:
        raise RuntimeFault('inference-configuration')
    fd=os.open(str(path),os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    with os.fdopen(fd,'rb') as stream:
        before=os.fstat(stream.fileno())
        if not stat.S_ISREG(before.st_mode) or before.st_size>8192:raise RuntimeFault('inference-configuration')
        raw=stream.read(8193);after=os.fstat(stream.fileno())
    fields=('st_dev','st_ino','st_size','st_mtime_ns','st_ctime_ns','st_mode','st_uid','st_nlink')
    if (not stat.S_ISREG(before.st_mode) or before.st_uid!=os.getuid() or before.st_mode&0o022 or
            before.st_size!=len(raw) or len(raw)>8192 or any(getattr(before,f)!=getattr(after,f) for f in fields) or
            hashlib.sha256(raw).hexdigest()!=RUNTIME_MANIFEST_SHA):
        raise RuntimeFault('inference-configuration')
    return raw


def verify_inference_assets(asset_root, manifest_raw):
    """Fixed existing local artifacts only; verification does not execute them.

    Caller binds the canonical root and manifest in a reviewed launcher. Hashes
    are point-in-time checks, not containment of same-user later substitution.
    """
    if type(manifest_raw) is not bytes or hashlib.sha256(manifest_raw).hexdigest()!=RUNTIME_MANIFEST_SHA:
        raise RuntimeFault('runtime-manifest')
    directory=_asset_root(asset_root)
    return _verify_directory(directory,json.loads(manifest_raw))


def _verify_directory(directory, hashes):
    if type(hashes) is not dict or len(hashes)!=42 or 'llama-b11669/llama-server' not in hashes:
        raise RuntimeFault('runtime-manifest')
    for name,digest in hashes.items():
        if type(name) is not str or type(digest) is not str or len(digest)!=64 or any(c not in '0123456789abcdef' for c in digest):
            raise RuntimeFault('runtime-manifest')
        candidate=directory/name
        if not candidate.resolve().is_relative_to(directory.resolve()) or candidate.is_symlink() or not candidate.is_file():
            raise RuntimeFault('runtime-path')
        if _sha256(candidate)!=digest:raise RuntimeFault('runtime-digest')
    model=directory/'models'/MODEL_NAME
    if (not model.resolve().is_relative_to(directory.resolve()) or
            model.is_symlink() or not model.is_file()):raise RuntimeFault('model-path')
    if model.stat().st_size!=2497280736 or _sha256(model)!=MODEL_DIGEST:raise RuntimeFault('model-digest')
    return directory/'llama-b11669/llama-server',model


class LocalRuntime:
    def __init__(self, asset_root=None, manifest_path=None):
        self._assets=None
        if asset_root is not None or manifest_path is not None:
            failed=False
            try:
                if asset_root is None or manifest_path is None:raise ValueError()
                root=_asset_root(asset_root);_pinned_manifest(manifest_path)
                self._assets=(root,Path(manifest_path))
            except Exception:failed=True
            if failed:raise RuntimeFault('inference-configuration')
        self._lock = threading.RLock()
        self._serial = threading.BoundedSemaphore(1)
        self._cleanup_lock = threading.Lock()
        self._epoch = 0
        self._state = "stopped"
        self._reason = None
        self._process = None
        self._temporary = None
        self._worker = None
        self._key = None
        self._port = None

    def status(self):
        with self._lock:
            if self._process is not None and self._process.poll() is not None and self._state == "ready":
                self._state, self._reason = "error", "runtime-exited"
                self._epoch += 1
            return {"state": self._state, "reason": self._reason,
                    "model": MODEL_ALIAS, "destination": "this Mac, loopback only",
                    "authority": "text-only; no tool execution", "provider_key_required": False}

    def start(self):
        with self._lock:
            if self._state != "stopped":
                return self.status()
            if self._worker is not None and self._worker.is_alive():
                status = self.status()
                status["reason"] = "runtime-still-stopping"
                return status
            if self._process is not None:
                raise RuntimeFault("runtime-needs-stop")
            self._state, self._reason = "loading", None
            self._epoch += 1
            epoch = self._epoch
            self._worker = threading.Thread(target=self._launch, args=(epoch,), daemon=True)
            self._worker.start()
            return self.status()

    def _verify(self):
        if Path("/etc/llama.cpp/config.ini").exists():
            raise RuntimeFault("system-config-present")
        if self._assets is not None:
            directory,manifest=self._assets
            return verify_inference_assets(directory,_pinned_manifest(manifest))
        return _verify_directory(ROOT/".runtime-review",json.loads((ROOT/"evidence/runtime-files.json").read_text()))

    def _launch(self, epoch):
        temporary = None
        process = None
        try:
            binary, model = self._verify()
            temporary = tempfile.TemporaryDirectory(prefix="imperium-inference-")
            folder = Path(temporary.name)
            (folder / "config").mkdir()
            (folder / "cache").mkdir()
            with socket.socket() as selected:
                selected.bind(("127.0.0.1", 0))
                port = selected.getsockname()[1]
            key = new_session_key()
            env = {"PATH": "/usr/bin:/bin", "LANG": "C",
                   "XDG_CONFIG_HOME": str(folder / "config"),
                   "LLAMA_CACHE": str(folder / "cache"), "LLAMA_API_KEY": key}
            args = [str(binary), "--model", str(model), "--alias", MODEL_ALIAS,
                    "--host", "127.0.0.1", "--port", str(port), "--offline",
                    "--no-agent", "--no-webui", "--no-ui-mcp-proxy",
                    "--no-models-autoload", "--cors-origins", "localhost",
                    "--ctx-size", "4096", "--parallel", "1", "--n-predict", "128",
                    "--cache-ram", "0"]
            with self._lock:
                if epoch != self._epoch:
                    return
                process = subprocess.Popen(args, cwd=folder, env=env,
                                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                self._process, self._temporary = process, temporary
                self._port, self._key = port, key
            deadline = time.monotonic() + 60
            while time.monotonic() < deadline:
                with self._lock:
                    if epoch != self._epoch:
                        return
                if process.poll() is not None:
                    raise RuntimeFault("runtime-start-failed")
                if self._probe(port, key, "/health") == 200:
                    if any(self._probe(port, key, path) != 403 for path in ("/tools", "/cors-proxy")):
                        raise RuntimeFault("tools-not-disabled")
                    with self._lock:
                        if epoch == self._epoch:
                            self._state = "ready"
                            temporary = None  # ownership stays with this instance
                            process = None
                    return
                time.sleep(0.1)
            raise RuntimeFault("startup-timeout")
        except Exception as error:
            reason = str(error) if isinstance(error, RuntimeFault) else "runtime-unavailable"
            with self._lock:
                if epoch == self._epoch:
                    self._state, self._reason = "error", reason
                    self._key, self._port = None, None
        finally:
            if process is not None or temporary is not None:
                self._dispose(process, temporary)

    @staticmethod
    def _probe(port, key, path):
        connection = http.client.HTTPConnection("127.0.0.1", port, timeout=1)
        try:
            connection.request("GET", path, headers={"Authorization": "Bearer " + key})
            response = connection.getresponse()
            return response.status
        except (OSError, http.client.HTTPException):
            return None
        finally:
            connection.close()

    @staticmethod
    def _terminate(process):
        try:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=5)
            return True
        except (subprocess.TimeoutExpired, OSError):
            # A bounded wait is not evidence of exit. Keep the handle so a
            # later Stop can retry, rather than orphaning the owned process.
            return process.poll() is not None

    def _dispose(self, process, temporary):
        with self._cleanup_lock:
            reaped = process is None or self._terminate(process)
            clean = True
            if temporary is not None:
                try:
                    temporary.cleanup()
                except OSError:
                    clean = False
            with self._lock:
                if reaped and self._process is process:
                    self._process = None
                elif not reaped:
                    self._process = process
                if clean and self._temporary is temporary:
                    self._temporary = None
                elif not clean:
                    self._temporary = temporary
                if not reaped or not clean:
                    self._state, self._reason = "error", "runtime-cleanup-pending"
            return reaped and clean

    def stop(self):
        with self._lock:
            self._epoch += 1
            epoch = self._epoch
            process, temporary = self._process, self._temporary
            self._key, self._port = None, None
            # Keep handles attached until cleanup establishes actual exit.
            self._state, self._reason = "stopping", None
        self._dispose(process, temporary)
        with self._lock:
            if epoch == self._epoch and self._process is None and self._temporary is None:
                self._state, self._reason = "stopped", None
        return self.status()

    def complete(self, prompt, max_tokens=128, selector=False, *, timeout_seconds=30):
        if type(selector) is not bool:
            raise RuntimeFault("selector-mode")
        if type(timeout_seconds) is not int or not 1 <= timeout_seconds <= 30:
            raise RuntimeFault("timeout-budget")
        if not self._serial.acquire(blocking=False):
            raise RuntimeFault("model-busy")
        try:
            with self._lock:
                if self.status()["state"] != "ready":
                    raise RuntimeFault("model-not-ready")
                epoch, port, key = self._epoch, self._port, self._key
            try:
                # Full bounded conversation/source contexts can legitimately
                # take longer than the transport's five-second smoke default.
                if selector:
                    completion = complete_fixture(port, key, prompt, max_tokens, timeout_seconds, selector=True)
                else:
                    completion = complete_fixture(port, key, prompt, max_tokens, timeout_seconds)
            except ModelError as error:
                raise RuntimeFault("model-" + error.reason) from None
            except OSError:
                raise RuntimeFault("model-unavailable") from None
            with self._lock:
                if epoch != self._epoch or self.status()["state"] != "ready":
                    raise RuntimeFault("stale-response")
            return completion
        finally:
            self._serial.release()

    def close(self):
        self.stop()
        worker = self._worker
        if worker is not None and worker is not threading.current_thread():
            worker.join(timeout=5)
