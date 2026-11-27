"""Open an opt-in reminder cue on the signed-in Windows desktop.

The monitor is independent of Studio and has no network/model/provider code.
It is not a logon service, notification sender, or reminder delivery receipt.
"""

from __future__ import annotations

import argparse
import ctypes
from ctypes import wintypes
from pathlib import Path
import shutil
import subprocess
import sys
import time
import tkinter as tk
from tkinter import ttk

from imperium.pilot.studio_reminder_monitor import ReminderMonitor, database_from_config


ROOT = Path(__file__).resolve().parents[1]
POLL_MS = 2000
PAPER = "#f7f6f2"
INK = "#21201d"
MUTED = "#65635c"
ACCENT = "#a53613"


def interactive_desktop() -> bool:
    """Never present a notice on a locked or unavailable Windows desktop."""
    if sys.platform != "win32":
        return False
    try:
        user = ctypes.WinDLL("user32", use_last_error=True)
        user.OpenInputDesktop.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
        user.OpenInputDesktop.restype = wintypes.HANDLE
        user.GetUserObjectInformationW.argtypes = (
            wintypes.HANDLE,
            ctypes.c_int,
            wintypes.LPVOID,
            wintypes.DWORD,
            ctypes.POINTER(wintypes.DWORD),
        )
        user.GetUserObjectInformationW.restype = wintypes.BOOL
        user.CloseDesktop.argtypes = (wintypes.HANDLE,)
        user.CloseDesktop.restype = wintypes.BOOL
        # Default read-only input desktop, UOI_NAME. Winlogon/secure desktops
        # are different or inaccessible. Fail closed rather than guessing.
        handle = user.OpenInputDesktop(0, False, 0x0001)
        if not handle:
            return False
        try:
            buf = ctypes.create_unicode_buffer(64)
            needed = wintypes.DWORD()
            return bool(
                user.GetUserObjectInformationW(handle, 2, buf, ctypes.sizeof(buf), ctypes.byref(needed))
                and buf.value.casefold() == "default"
            )
        finally:
            user.CloseDesktop(handle)
    except (OSError, ValueError, AttributeError):
        return False


def launch_studio(account, config, device):
    """Only an explicit local click can open existing offline Studio."""
    shell = shutil.which("pwsh.exe")
    if not shell:
        raise OSError("offline-studio-launch-unavailable")
    return subprocess.Popen(
        [
            shell,
            "-NoProfile",
            "-File",
            str(ROOT / "ops/vance-owner-studio.ps1"),
            "-Account",
            account,
            "-Config",
            str(config.resolve()),
            "-Device",
            device,
            "-Offline",
            "-OpenBrowser",
        ],
        cwd=ROOT,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )


class MonitorWindow:
    def __init__(
        self,
        root,
        account,
        config,
        device,
        *,
        desktop=interactive_desktop,
        launch=launch_studio,
        clock=time.time,
    ):
        self.root, self.account, self.config, self.device = root, account, config, device
        self.desktop, self.launch = desktop, launch
        self.clock = clock
        self.monitor = None
        self.database = None
        self.child = None
        self.timer = None
        root.title("VANCE | Local reminder monitor")
        root.configure(bg=PAPER)
        root.minsize(420, 260)
        root.columnconfigure(0, weight=1)
        root.protocol("WM_DELETE_WINDOW", self.close)
        try:
            root.iconbitmap(str(ROOT / "ops/assets/vance-studio.ico"))
        except tk.TclError:
            pass

        style = ttk.Style(root)
        style.configure("Monitor.TButton", font=("Segoe UI", 10), padding=(12, 7))
        body = tk.Frame(root, bg=PAPER, padx=24, pady=18)
        body.grid(row=0, column=0, sticky="nsew")
        body.columnconfigure(0, weight=1)
        tk.Label(body, text="VANCE    /    LOCAL", bg=PAPER, fg=MUTED, font=("Segoe UI", 10, "bold")).grid(
            row=0, column=0, sticky="w"
        )
        tk.Label(body, text="Reminder monitor", bg=PAPER, fg=INK, font=("Segoe UI", 22, "bold")).grid(
            row=1, column=0, sticky="w", pady=(6, 9)
        )
        self.status = tk.Label(
            body,
            text="Monitoring is off",
            font=("Segoe UI", 13, "bold"),
            bg=PAPER,
            fg=INK,
            justify="left",
            wraplength=365,
        )
        self.status.grid(row=2, column=0, sticky="w", pady=(2, 5))
        self.detail = tk.Label(
            body,
            text="Start to see a private, generic cue here. Details stay in Studio. No sound or messages.",
            bg=PAPER,
            fg=MUTED,
            font=("Segoe UI", 10),
            justify="left",
            wraplength=365,
        )
        self.detail.grid(row=3, column=0, sticky="w")
        buttons = tk.Frame(body, bg=PAPER)
        buttons.grid(row=4, column=0, sticky="w", pady=(15, 0))
        self.toggle = ttk.Button(
            buttons, text="Start monitoring", command=self.switch, style="Monitor.TButton"
        )
        self.toggle.grid(row=0, column=0, padx=(0, 8), sticky="w")
        self.open = ttk.Button(
            buttons,
            text="Open Studio offline",
            command=self.open_studio,
            state="disabled",
            style="Monitor.TButton",
        )
        self.open.grid(row=0, column=1, sticky="w")
        self.toggle.focus_set()

    def _show(self, text, detail, *, attention=False):
        self.status.configure(text=text, fg=ACCENT if attention else INK)
        self.detail.configure(text=detail)

    def _stop_timer(self):
        if self.timer is not None:
            self.root.after_cancel(self.timer)
            self.timer = None

    def pause(self):
        self._stop_timer()
        self.monitor = None
        self.database = None
        self.toggle.configure(text="Start monitoring")
        self.open.configure(state="disabled")
        self._show(
            "Monitoring is off",
            "No reminder status is shown. Start again to check the current owner profile.",
        )

    def switch(self):
        if self.monitor is not None:
            self.pause()
            return
        if not self.desktop():
            self._show("Monitoring is off", "Start from your unlocked Windows desktop.")
            return
        try:
            self.database = database_from_config(self.config)
            self.monitor = ReminderMonitor(self.database, self.account)
        except ValueError:
            self._show(
                "Profile unavailable",
                "An enabled, verified local owner profile is required. No changes made.",
            )
            return
        self.toggle.configure(text="Pause monitoring")
        self.refresh()

    def refresh(self):
        self.timer = None
        if self.monitor is None:
            return
        if not self.desktop():
            self._show("No reminder shown", "Monitoring notices are hidden until your desktop is available.")
            self.open.configure(state="disabled")
        else:
            try:
                same_database = database_from_config(self.config) == self.database
            except ValueError:
                same_database = False
            if not same_database:
                self.pause()
                self._show(
                    "Profile changed",
                    "The previous monitor has stopped. Start again to use the current profile.",
                )
                return
            status = self.monitor.poll(now=self.clock())
            if status == "retired":
                self.pause()
                self._show(
                    "Profile changed",
                    "The previous monitor has stopped. Start again to use the current profile.",
                )
                return
            running = self.child is not None and self.child.poll() is None
            self.open.configure(state="normal" if status != "unavailable" and not running else "disabled")
            if status == "ready":
                self._show(
                    "A reminder is ready",
                    "Open Studio to read or manage it. Nothing has been sent or acknowledged.",
                    attention=True,
                )
            elif status == "unavailable":
                self._show(
                    "No reminder shown",
                    "Current state could not be checked. Retrying locally; no stale notice is shown.",
                )
            else:
                self._show(
                    "No reminder shown",
                    "Monitoring locally. Quiet hours, privacy and contact settings still apply.",
                )
            if running:
                self.detail.configure(
                    text="Offline Studio has been requested. Use its own close / stop controls."
                )
        self.timer = self.root.after(POLL_MS, self.refresh)

    def open_studio(self):
        # Recheck immediately. A painted cue is never authority for a launch.
        try:
            same_database = database_from_config(self.config) == self.database
        except ValueError:
            same_database = False
        if (
            self.monitor is None
            or not self.desktop()
            or not same_database
            or self.monitor.poll(now=self.clock()) in {"retired", "unavailable"}
            or (self.child is not None and self.child.poll() is None)
        ):
            self._stop_timer()
            self.refresh()
            return
        try:
            self.child = self.launch(self.account, self.config, self.device)
        except OSError:
            self._show(
                "Studio could not open", "Open the existing VANCE Studio - Offline shortcut or try again."
            )
            return
        self._stop_timer()
        self.refresh()

    def close(self):
        self.pause()
        self.root.destroy()


def main():
    parser = argparse.ArgumentParser(description="Read-only VANCE local reminder monitor for Windows")
    parser.add_argument("--account", required=True)
    parser.add_argument("--config", type=Path, default=ROOT / "pilot.local.json")
    parser.add_argument("--device", choices=("cpu", "vulkan"), default="cpu")
    args = parser.parse_args()
    if sys.platform != "win32":
        parser.error("Windows desktop required")
    root = tk.Tk()
    MonitorWindow(root, args.account, args.config, args.device)
    root.mainloop()


if __name__ == "__main__":
    main()
