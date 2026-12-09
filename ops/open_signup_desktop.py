"""Windows desktop alpha for the local Everyday signup project."""

import csv
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tkinter as tk
from tkinter import filedialog, simpledialog, ttk
import webbrowser

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "prototype"))
from imperium.pilot.signup_preview import Preview
from imperium.pilot.signup_workspace import STALE_EDIT, Workspace, WorkspaceUnavailable


class Desktop:
    def __init__(self, root, workspace, preview, *, home=None):
        self.root, self.workspace, self.preview = root, workspace, preview
        self.home = home or workspace
        self.pending = None
        self.pair_command = None
        self.selected = None
        root.title("VANCE · Signup workspace")
        root.geometry("800x675")
        root.minsize(540, 580)
        self.frame = ttk.Frame(root, padding=24)
        self.frame.pack(expand=True, fill="both")
        f = self.frame
        ttk.Label(f, text="VANCE   /   EVERYDAY", font=("Segoe UI", 11, "bold")).pack(anchor="w")
        ttk.Label(f, text="Signup workspace", font=("Georgia", 28)).pack(anchor="w", pady=(4, 12))
        ttk.Button(f, text="Open Site Studio…", command=self.open_site_studio).pack(anchor="e")
        self.projects = ttk.Combobox(f, state="readonly")
        self.projects.pack(fill="x")
        self.projects.bind("<<ComboboxSelected>>", self.select)
        self.detail = tk.StringVar()
        ttk.Label(f, textvariable=self.detail, wraplength=420).pack(anchor="w", pady=8)
        actions = ttk.Frame(f)
        actions.pack(fill="x")
        self.open_page = ttk.Button(actions, text="Open private signup page", command=self.open_preview)
        self.open_page.pack(side="left")
        self.export = ttk.Button(actions, text="Export guest list", command=self.export_guests)
        self.export.pack(side="left", padx=5)
        ttk.Button(actions, text="Connect owner workspace…", command=self.connect_owner).pack(side="right")
        self.reply = tk.StringVar(value="Create a project by text or choose a saved page above.")
        ttk.Label(f, textvariable=self.reply, wraplength=420).pack(anchor="w", pady=(22, 8))
        self.prompt = tk.StringVar(value="Make a signup page for Saturday Car Meet")
        self.entry = ttk.Entry(f, textvariable=self.prompt, font=("Segoe UI", 13))
        self.entry.pack(fill="x")
        self.entry.bind("<Return>", self.submit)
        ttk.Button(f, text="Send", command=self.submit).pack(anchor="e", pady=5)
        ttk.Label(
            f, text="Try “Set the venue to East Hall and cap it at 60” or “Undo last edit”.", wraplength=520
        ).pack(anchor="w")
        self.identity = tk.StringVar()
        footer = ttk.Frame(f)
        footer.pack(fill="x", pady=6)
        ttk.Label(footer, textvariable=self.identity).pack(side="left")
        self.copy_id = ttk.Button(footer, text="Copy project ID", command=self.copy_project)
        self.copy_id.pack(side="right")
        self.disconnect = ttk.Button(footer, text="Disconnect phone", command=self.disconnect_owner)
        self.disconnect.pack(side="right", padx=5)
        self.copy_pair = ttk.Button(footer, text="Copy pairing text", command=self.copy_pairing)
        ttk.Label(f, text="Recent changes", font=("Segoe UI", 11, "bold")).pack(anchor="w", pady=(8, 3))
        self.timeline = tk.Text(f, height=4, wrap="word", relief="flat", padx=6, pady=4)
        self.timeline.pack(fill="both", expand=True)
        self.reload()
        if self.rows:
            self.prompt.set("")
        self.root.bind(
            "<FocusIn>",
            lambda event: self.reload() if event.widget is self.root and not self.prompt.get() else None,
        )
        self.timer = self.root.after(1800, self.refresh)
        self.root.bind("<Destroy>", self.destroy, add="+")
        self.entry.focus_set()
        self.root.protocol("WM_DELETE_WINDOW", self.root.destroy)

    def refresh(self):
        if self.pending:
            try:
                linked = Workspace.claim_pairing(self.pending)
                if linked:
                    self.switch_owner(linked)
                    self.pending = None
                    self.pair_command = None
                    self.copy_pair.pack_forget()
            except (OSError, ValueError, sqlite3.Error):
                self.pending = None
                self.pair_command = None
                self.copy_pair.pack_forget()
                self.reply.set("Pairing expired or became unavailable. Start a new request to reconnect.")
        if (
            self.workspace.account
            and not self.prompt.get().strip()
            and self.root.focus_get() != self.projects
        ):
            self.reload()
        self.timer = self.root.after(1800, self.refresh)

    def destroy(self, event):
        if event.widget is self.root:
            self.root.after_cancel(self.timer)

    def select(self, event=None):
        index = self.projects.current()
        self.selected = self.rows[index]["id"] if index >= 0 else None
        try:
            row = self.workspace.get(self.selected)
        except WorkspaceUnavailable:
            row = None
        self.display_revision = row["revision"] if row else None
        self.identity.set(
            f"Pilot owner · {self.workspace.account}" if self.workspace.account else "Local Windows workspace"
        )
        self.disconnect.state(["!disabled" if self.workspace.account else "disabled"])
        for control in (self.open_page, self.export, self.copy_id):
            control.state(["!disabled" if row else "disabled"])
        if row is None:
            self.detail.set("Your projects will appear here.")
            self.open_page.state(["disabled"])
        else:
            limit = row["capacity"] if row["capacity"] is not None else "open"
            self.detail.set(
                f"Revision {row['revision']}   ·   Capacity {limit}   ·   {row['filled']} registered\n"
                + " · ".join(filter(None, (row["event_date"], row["venue"])))
            )
            self.open_page.state(["!disabled"])
        self.timeline.configure(state="normal")
        self.timeline.delete("1.0", "end")
        if row:
            try:
                self.timeline.insert("end", "\n".join(self.workspace.history(self.selected)))
            except WorkspaceUnavailable:
                self.timeline.delete("1.0", "end")
        self.timeline.configure(state="disabled")

    def reload(self):
        try:
            self.rows = self.workspace.projects()
        except WorkspaceUnavailable as error:
            self.rows = []
            self.reply.set(str(error))
        self.projects["values"] = [row["title"] for row in self.rows]
        if self.rows:
            self.projects.current(
                next((i for i, row in enumerate(self.rows) if row["id"] == self.selected), 0)
            )
        self.select()

    def submit(self, event=None):
        if not self.prompt.get().strip():
            return
        try:
            self.selected, result = self.workspace.command(
                self.selected, self.prompt.get(), expected_revision=self.display_revision
            )
        except WorkspaceUnavailable as error:
            self.reload()
            self.reply.set(str(error))
            return
        self.reply.set(result)
        if result != STALE_EDIT:
            self.prompt.set("")
        self.reload()
        self.entry.focus_set()

    def open_preview(self):
        if self.selected:
            webbrowser.open(self.preview.url(self.selected))

    def copy_project(self):
        if self.selected:
            self.root.clipboard_clear()
            self.root.clipboard_append(self.selected)

    def open_site_studio(self):
        subprocess.Popen([sys.executable, str(Path(__file__).with_name("open_site_studio.py"))])

    def connect_owner(self):
        filename = filedialog.askopenfilename(
            title="Choose your provisioned pilot database",
            filetypes=[("Pilot database", "*.sqlite3"), ("Database", "*.db")],
        )
        if not filename:
            return
        owner = simpledialog.askstring(
            "Connect owner workspace",
            "Which local pilot account should share signup projects with its linked owner phone?",
            initialvalue="owner",
            parent=self.root,
        )
        if not owner:
            return
        try:
            self.pending, command = Workspace.request_pairing(filename, owner.strip())
        except (OSError, ValueError, sqlite3.Error):
            self.reply.set(
                "Couldn't connect. Choose the existing pilot database and an enabled Bandwidth owner in normal mode."
            )
            return
        self.reply.set(f"Text this from your linked owner phone within 10 minutes: {command}")
        self.pair_command = command
        self.copy_pair.pack(side="right")

    def copy_pairing(self):
        if self.pending and self.pair_command:
            self.root.clipboard_clear()
            self.root.clipboard_append(self.pair_command)

    def switch_owner(self, linked):
        new_preview = Preview(linked)
        if self.workspace.account and (linked.path, linked.scope) != (
            self.workspace.path,
            self.workspace.scope,
        ):
            try:
                self.workspace.pause_text_access()
            except WorkspaceUnavailable:
                pass
        self.preview.close()
        self.workspace, self.preview = linked, new_preview
        self.home.save_desktop_choice(linked)
        self.selected = None
        self.prompt.set("")
        self.reload()
        self.reply.set("Owner workspace connected. Text a signup request to the linked VANCE number.")

    def disconnect_owner(self):
        self.pending = None
        self.pair_command = None
        self.copy_pair.pack_forget()
        try:
            self.workspace.pause_text_access()
        except WorkspaceUnavailable:
            pass
        self.home.save_desktop_choice(None)
        self.preview.close()
        self.workspace, self.preview = self.home, Preview(self.home)
        self.selected = None
        self.prompt.set("")
        self.reload()
        self.reply.set("Phone access disconnected. The owner's saved projects remain in the pilot database.")

    def export_guests(self):
        target = filedialog.asksaveasfilename(
            title="Save guest list",
            defaultextension=".csv",
            initialfile="guest-list.csv",
            filetypes=[("CSV", "*.csv")],
        )
        if not target:
            return
        try:
            guests = self.workspace.guest_list(self.selected)
            with open(target, "w", encoding="utf-8-sig", newline="") as stream:
                writer = csv.writer(stream)
                writer.writerow(["Name"])
                for guest in guests:
                    writer.writerow(
                        ["'" + guest if guest.lstrip().startswith(("=", "+", "-", "@")) else guest]
                    )
        except (OSError, WorkspaceUnavailable):
            self.reply.set("The guest list could not be exported.")
            return
        self.reply.set(f"Exported {len(guests)} registrations.")


def main():
    directory = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "VANCE" / "Everyday"
    home = Workspace(directory / "signup.sqlite3")
    try:
        workspace = home.saved_desktop_choice()
    except (OSError, sqlite3.Error, WorkspaceUnavailable):
        workspace = home
    root = tk.Tk()
    preview = Preview(workspace)
    app = None
    try:
        app = Desktop(root, workspace, preview, home=home)
        root.mainloop()
    finally:
        (app.preview if app else preview).close()


if __name__ == "__main__":
    main()
