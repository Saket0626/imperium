"""Windows desktop alpha for the local Everyday signup project."""
import os
from pathlib import Path
import sys
import tkinter as tk
from tkinter import ttk
import webbrowser

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "prototype"))
from imperium.pilot.signup_preview import Preview
from imperium.pilot.signup_workspace import Workspace


class Desktop:
    def __init__(self, root, workspace, preview):
        self.root, self.workspace, self.preview = root, workspace, preview
        self.selected = None
        root.title("VANCE · Signup workspace")
        root.geometry("700x490")
        root.minsize(480, 410)
        self.frame = ttk.Frame(root, padding=24)
        self.frame.pack(expand=True, fill="both")
        f = self.frame
        ttk.Label(f, text="VANCE   /   EVERYDAY", font=("Segoe UI", 11, "bold")).pack(anchor="w")
        ttk.Label(f, text="Signup workspace", font=("Georgia", 28)).pack(anchor="w", pady=(4, 12))
        self.projects = ttk.Combobox(f, state="readonly")
        self.projects.pack(fill="x")
        self.projects.bind("<<ComboboxSelected>>", self.select)
        self.detail = tk.StringVar()
        ttk.Label(f, textvariable=self.detail, wraplength=420).pack(anchor="w", pady=8)
        self.open_page = ttk.Button(f, text="Open private signup page", command=self.open_preview)
        self.open_page.pack(anchor="w")
        self.reply = tk.StringVar(value="Create a project by text or choose a saved page above.")
        ttk.Label(f, textvariable=self.reply, wraplength=420).pack(anchor="w", pady=(22, 8))
        self.prompt = tk.StringVar(value="Make a signup page for Saturday Car Meet")
        self.entry = ttk.Entry(f, textvariable=self.prompt, font=("Segoe UI", 13))
        self.entry.pack(fill="x")
        self.entry.bind("<Return>", self.submit)
        ttk.Button(f, text="Send", command=self.submit).pack(anchor="e", pady=5)
        ttk.Label(f, text="Try “Cap it at 60”, “Make it darker”, or “How many signed up?”",
                  wraplength=420).pack(anchor="w")
        self.reload()
        if self.rows:
            self.prompt.set("")
        self.root.bind("<FocusIn>", lambda event: self.select() if event.widget is self.root else None)
        self.entry.focus_set()
        self.root.protocol("WM_DELETE_WINDOW", self.root.destroy)

    def select(self, event=None):
        index = self.projects.current()
        self.selected = self.rows[index]["id"] if index >= 0 else None
        row = self.workspace.get(self.selected)
        if row is None:
            self.detail.set("Your projects will appear here.")
            self.open_page.state(["disabled"])
        else:
            limit = row["capacity"] if row["capacity"] is not None else "open"
            self.detail.set(f"Revision {row['revision']}   ·   Capacity {limit}   ·   {row['filled']} registered")
            self.open_page.state(["!disabled"])

    def reload(self):
        self.rows = self.workspace.projects()
        self.projects["values"] = [row["title"] for row in self.rows]
        if self.rows:
            self.projects.current(next((i for i, row in enumerate(self.rows) if row["id"] == self.selected), 0))
        self.select()

    def submit(self, event=None):
        if not self.prompt.get().strip():
            return
        self.selected, result = self.workspace.command(self.selected, self.prompt.get())
        self.reply.set(result)
        self.prompt.set("")
        self.reload()
        self.entry.focus_set()

    def open_preview(self):
        if self.selected:
            webbrowser.open(self.preview.url(self.selected))


def main():
    directory = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "VANCE" / "Everyday"
    workspace = Workspace(directory / "signup.sqlite3")
    root = tk.Tk()
    preview = Preview(workspace)
    try:
        Desktop(root, workspace, preview)
        root.mainloop()
    finally:
        preview.close()


if __name__ == "__main__":
    main()
