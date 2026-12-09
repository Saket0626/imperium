"""Desktop authoring and revision review for private, portable VANCE sites."""
import csv
import json
import os
import sqlite3
from copy import deepcopy
from pathlib import Path
from queue import Empty, Queue
import tempfile
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
import webbrowser

from site_studio_model import session
from imperium.pilot.site_studio_design import brief_theme, describe, fetch_palette, validate_design
from imperium.pilot.site_studio_project import Projects, parse_catalog, validate
from imperium.pilot.site_studio_render import ASSETS, export

ROOT = Path(__file__).resolve().parents[1]
COVER = ROOT / "prototype/imperium/pilot/voice_lab/assets/sound-study.jpg"


def outline(doc):
    lines = [doc["title"], doc["intro"], f'{doc["theme"].title()} theme  ·  Budget \u0024{doc["budget"]:,}']
    if "design" in doc:
        lines[2] += "  ·  " + describe(doc["design"])
    for section in doc["sections"]:
        lines.extend(["", section["title"]])
        for item in section["items"]:
            lines.append(f'  {item["title"]}\n  {item["body"]}')
    return "\n".join(lines)


def differences(old, new):
    if not old:
        return outline(new)
    lines = []
    if old.get("design") != new.get("design"):
        lines.append(f"Design\n  − {describe(old.get('design'))}\n  + {describe(new.get('design'))}")
    for key in ("title", "intro", "theme", "budget", "sections"):
        if old[key] != new[key]:
            if key == "sections":
                import difflib
                before, after = (outline(d).splitlines()[3:] for d in (old, new))
                lines.extend(line for line in difflib.ndiff(before, after) if not line.startswith("?"))
            else:
                lines.append(f"{key.title()}\n  − {old[key]}\n  + {new[key]}")
    return "\n\n".join(lines)


class Studio:
    def __init__(self, root, directory, model=session):
        self.root, self.directory, self.model = root, Path(directory), model
        self.db = Projects(self.directory / "projects.sqlite3")
        self.project = self.pending = self.job = self.catalog = self.cover = None
        self.next_design = None
        self.events = Queue()
        self.previews = tempfile.TemporaryDirectory(prefix="vance-site-preview-")
        root.title("VANCE · Site Studio")
        root.geometry("970x750")
        f = ttk.Frame(root, padding=20)
        f.pack(fill="both", expand=True)
        ttk.Label(f, text="Site Studio", font=("Georgia", 29)).pack(anchor="w")
        bar = ttk.Frame(f)
        bar.pack(fill="x", pady=8)
        self.selector = ttk.Combobox(bar, state="readonly", width=33)
        self.selector.pack(side="left", fill="x", expand=True)
        self.selector.bind("<<ComboboxSelected>>", lambda _: self.select())
        for title, action in [("New site", self.new), ("Open example", self.example)]:
            ttk.Button(bar, text=title, command=self.guard(action)).pack(side="left", padx=3)
        self.revs = ttk.Combobox(bar, state="readonly", width=12)
        self.revs.pack(side="left", padx=4)
        self.revs.bind("<<ComboboxSelected>>", lambda _: self.show())
        self.status = tk.StringVar()
        ttk.Label(f, textvariable=self.status, wraplength=850).pack(anchor="w", pady=3)
        self.review = tk.Text(f, height=14, font=("Segoe UI", 11), wrap="word", padx=12, pady=10)
        self.review.pack(expand=True, fill="both")
        actions = ttk.Frame(f)
        actions.pack(fill="x", pady=5)
        for title, action in [("Preview in browser", self.preview), ("Export HTML…", self.save_html),
                              ("Design…", self.choose_design),
                              ("Edit wording…", self.edit_wording),
                              ("Restore this version", self.restore)]:
            ttk.Button(actions, text=title, command=self.guard(action)).pack(side="left", padx=2)
        ttk.Label(f, text="Describe the site or a change", font=("Segoe UI", 11,"bold")).pack(anchor="w", pady=(9,2))
        self.brief = tk.Text(f, height=3, font=("Segoe UI", 12), wrap="word", padx=8)
        self.brief.pack(fill="x")
        bottom = ttk.Frame(f)
        bottom.pack(fill="x", pady=6)
        self.attach = ttk.Button(bottom, text="Catalog CSV…", command=self.guard(self.pick_catalog))
        self.art = ttk.Button(bottom, text="Cover JPEG…", command=self.guard(self.pick_cover))
        for b in (self.attach, self.art):
            b.pack(side="left", padx=2)
        self.draft = ttk.Button(bottom, text="Generate draft", command=self.guard(self.generate))
        self.apply = ttk.Button(bottom, text="Save reviewed draft", command=self.guard(self.accept))
        self.discard = ttk.Button(bottom, text="Discard draft", command=self.discard_draft)
        for b in (self.apply, self.discard, self.draft):
            b.pack(side="right", padx=2)
        self.refresh()
        if self.ids:
            self.load(self.ids[0])
        else:
            self.new()
        root.protocol("WM_DELETE_WINDOW", self.close)

    def guard(self, fn):
        def wrapped():
            try:
                fn()
            except (ValueError, OSError, RuntimeError, csv.Error, sqlite3.Error) as exc:
                messagebox.showerror("Site Studio", str(exc), parent=self.root)
        return wrapped

    def refresh(self):
        items = self.db.list()
        self.ids = [p for p, _ in items]
        self.selector["values"] = [title for _, title in items]
        if self.project in self.ids:
            self.selector.current(self.ids.index(self.project))

    def body(self, text):
        self.review.configure(state="normal")
        self.review.delete("1.0", "end")
        self.review.insert("1.0", text)
        self.review.configure(state="disabled")

    def controls(self):
        new = not self.project
        locked = self.pending is not None or self.job is not None
        self.selector.configure(state="disabled" if locked else "readonly")
        self.revs.configure(state="readonly" if self.project and not locked else "disabled")
        self.draft.state(["disabled" if locked else "!disabled"])
        for b in self.attach, self.art:
            b.state(["!disabled" if new and not locked else "disabled"])
        self.apply.state(["!disabled" if self.pending else "disabled"])
        self.discard.state(["!disabled" if self.pending else "disabled"])

    def idle(self):
        if self.job or self.pending:
            raise ValueError("Finish reviewing the current draft first.")

    def new(self):
        self.idle()
        self.next_design = None
        self.project = self.catalog = self.cover = None
        self.revs.set("")
        self.selector.set("")
        self.brief.delete("1.0", "end")
        self.attach.configure(text="Catalog CSV…")
        self.art.configure(text="Cover JPEG…")
        self.body("Describe a guide, checklist or FAQ. Attach a priced catalog to give readers a searchable shortlist and budget calculator.")
        self.status.set("New local site")
        self.controls()

    def load(self, project):
        self.project = project
        self.refresh()
        self.history = self.db.history(project)
        self.revs["values"] = [f"Version {rev}" for rev, _ in self.history]
        self.revs.current(0)
        self.show()
        self.controls()

    def select(self):
        self.load(self.ids[self.selector.current()])

    def version(self):
        if not self.project:
            raise ValueError("Create or open a site first.")
        return self.history[self.revs.current()][0]

    def show(self):
        rev = self.version()
        _, doc, rows, _ = self.db.read(self.project, rev)
        self.status.set(f"Version {rev}  ·  {len(rows)} catalog items")
        self.body(outline(doc))
        self.brief.delete("1.0", "end")

    def example(self):
        self.idle()
        demo = json.loads((ASSETS / "room-tone-example.json").read_text("utf8"))
        project = self.db.create(demo["doc"], demo["brief"], parse_catalog(ASSETS/"room-tone.csv"), COVER.read_bytes())
        self.load(project)

    def pick_catalog(self):
        path = filedialog.askopenfilename(filetypes=[("Catalog CSV", "*.csv")])
        if path:
            self.catalog = parse_catalog(path)
            self.attach.configure(text=f"{len(self.catalog)} items ✓")

    def pick_cover(self):
        path = filedialog.askopenfilename(filetypes=[("JPEG image", "*.jpg *.jpeg")])
        if path:
            if Path(path).stat().st_size > 4000000:
                raise ValueError("Choose a JPEG smaller than 4 MB.")
            cover = Path(path).read_bytes()
            if not cover.startswith(b"\xff\xd8\xff"):
                raise ValueError("Choose a JPEG image.")
            self.cover = cover
            self.art.configure(text="Cover attached ✓")

    def generate(self):
        self.idle()
        prompt = self.brief.get("1.0", "end-1c").strip()
        if not 1 <= len(prompt) <= 3000:
            raise ValueError("Enter a brief between 1 and 3,000 characters.")
        base = self.version() if self.project else 0
        if base and self.db.history(self.project)[0][0] != base:
            raise ValueError("Select the latest version or restore this one first.")
        current = self.db.read(self.project, base)[1] if base else None
        theme_request = brief_theme(prompt)
        colors_only = bool(current and theme_request and theme_request[2])
        chosen = current.get("design") if current else self.next_design
        stop = self.job = threading.Event()
        self.controls()
        self.status.set("Preparing the selected 21st.dev design…" if colors_only else
                        "Drafting your site. Your saved site is available in Preview.")

        def work():
            try:
                palette = (chosen or {}).get("palette")
                if theme_request:
                    url, mode, _ = theme_request
                    if not palette or (palette["source"], palette["mode"]) != (url, mode):
                        palette = fetch_palette(url, mode)
                if stop.is_set():
                    return
                if colors_only:
                    patch = {}
                else:
                    model_doc = None
                    if current:
                        model_doc = {k:v for k,v in current.items() if k != "design"}
                        model_doc["layout"] = (current.get("design") or {}).get("layout", "Editorial")
                    with self.model(stop) as author:
                        patch = author(prompt, model_doc)
                if not isinstance(patch, dict) or "design" in patch:
                    raise ValueError("The model returned an invalid design draft.")
                layout = patch.pop("layout", None)
                existing = chosen or {"layout":"Editorial", "palette":None}
                design = {**existing, "palette":palette}
                if layout is not None and (current or not self.next_design):
                    design["layout"] = layout
                if design != existing or (chosen and not current):
                    patch["design"] = design
                proposed = validate({**(current or {}), **patch})
                if current == proposed:
                    raise ValueError("The requested edit produced no change.")
                self.events.put((base, prompt, current, proposed, patch))
            except Exception as exc:
                self.events.put(str(exc) or "The local model could not finish.")
        threading.Thread(target=work, daemon=True).start()
        self.root.after(120, self.collect)

    def collect(self):
        try:
            result = self.events.get_nowait()
        except Empty:
            self.root.after(120, self.collect)
            return
        self.job = None
        if isinstance(result, str):
            self.status.set("Draft failed. " + result)
        else:
            self.pending = result
            self.body(differences(result[2], result[3]))
            self.status.set("Review the proposed changes. Preview opens the draft before saving.")
        self.controls()

    def discard_draft(self):
        self.pending = None
        if self.project:
            prompt = self.brief.get("1.0","end-1c")
            self.load(self.project)
            self.brief.insert("1.0",prompt)
        else:
            self.body("Draft discarded. Edit your brief to try again.")
            self.status.set("New local site")
        self.controls()

    def accept(self):
        base, prompt, _, proposed, patch = self.pending
        if self.project:
            self.db.change(self.project, base, prompt, patch)
        else:
            self.project = self.db.create(proposed, prompt, self.catalog or [], self.cover)
        self.pending = None
        self.load(self.project)

    def restore(self):
        self.idle()
        version = self.version()
        self.db.change(self.project, self.history[0][0], f"Restore version {version}", restore=version)
        self.load(self.project)

    def page(self):
        if self.pending:
            if self.project:
                _, _, rows, cover = self.db.read(self.project, self.pending[0])
            else:
                rows, cover = self.catalog or [], self.cover
            return self.pending[3], rows, cover
        return self.db.read(self.project, self.version())[1:]

    def preview(self):
        page = self.page()
        path = Path(self.previews.name) / f"preview-{self.project or 'draft'}.html"
        export(path, *page)
        webbrowser.open(path.resolve().as_uri())

    def choose_design(self):
        from site_studio_design_dialog import choose
        if self.job:
            raise ValueError("Wait for the draft to finish.")
        if self.project and self.version() != self.db.history(self.project)[0][0]:
            raise ValueError("Restore the selected version before designing it.")
        design = self.page()[0].get("design") if self.project or self.pending else self.next_design
        choose(self.root, design, self.stage_design)

    def stage_design(self, design):
        validate_design(design)
        if not self.project and not self.pending:
            self.next_design = design
            self.status.set("New site · " + describe(design))
            return
        if self.pending:
            base, prompt, current, doc, patch = self.pending
        else:
            base, current, _, _ = self.db.read(self.project, self.version())
            doc, prompt, patch = current, "Update site design", {}
        proposed = {**doc, "design":design}
        if proposed == doc:
            return
        self.pending = (base, prompt, current, proposed, {**patch, "design":design})
        self.body(differences(current, proposed))
        self.status.set("Design staged. Preview in browser, then save or discard.")
        self.controls()

    def edit_wording(self):
        if self.job:
            raise ValueError("Wait for the draft to finish.")
        doc = self.page()[0]
        if self.project and self.version() != self.db.history(self.project)[0][0]:
            raise ValueError("Restore the selected version before editing it.")
        fields = [("Page title", ("title",)), ("Introduction", ("intro",))]
        for i, section in enumerate(doc["sections"]):
            fields.append((section["title"] + " · Heading", ("sections", i, "title")))
            for j, item in enumerate(section["items"]):
                for key in ("title", "body"):
                    fields.append((item["title"] + " · " + key, ("sections", i, "items", j, key)))
        dialog = tk.Toplevel(self.root)
        dialog.title("Edit wording")
        dialog.transient(self.root)
        dialog.grab_set()
        box = ttk.Frame(dialog, padding=15)
        box.pack(fill="both", expand=True)
        picker = ttk.Combobox(box, state="readonly", width=65, values=[name for name, _ in fields])
        picker.pack(fill="x")
        entry = tk.Text(box, height=5, width=60, wrap="word")
        entry.pack(fill="both", expand=True, pady=8)

        def select(_=None):
            value = doc
            for key in fields[picker.current()][1]:
                value = value[key]
            entry.delete("1.0", "end")
            entry.insert("1.0", value)

        def stage():
            self.stage_wording(fields[picker.current()][1], entry.get("1.0", "end-1c"))
            dialog.destroy()

        picker.current(0)
        picker.bind("<<ComboboxSelected>>", select)
        select()
        ttk.Button(box, text="Review change", command=self.guard(stage)).pack(anchor="e")

    def stage_wording(self, path, value):
        if self.pending:
            base, prompt, current, doc, _ = self.pending
        else:
            base, current, _, _ = self.db.read(self.project, self.version())
            doc, prompt = current, "Manual wording edit"
        proposed = deepcopy(doc)
        target = proposed
        for key in path[:-1]:
            target = target[key]
        target[path[-1]] = value.strip()
        validate(proposed)
        if doc == proposed:
            raise ValueError("The wording is unchanged.")
        patch = {k: v for k, v in proposed.items() if not current or current[k] != v}
        if not patch:
            raise ValueError("This returns the draft to its saved wording. Discard the draft to keep it.")
        self.pending = (base, prompt, current, proposed, patch)
        self.body(differences(current, proposed))
        self.status.set("Wording updated in your draft. Review before saving.")
        self.controls()

    def save_html(self):
        self.idle()
        page = self.page()
        path = filedialog.asksaveasfilename(defaultextension=".html", filetypes=[("Website", "*.html")])
        if path:
            export(path, *page)
            self.status.set("Exported " + Path(path).name)

    def close(self):
        if self.job:
            self.job.set()
        self.previews.cleanup()
        self.root.destroy()


if __name__ == "__main__":
    root = tk.Tk()
    Studio(root, Path(os.environ["LOCALAPPDATA"]) / "VANCE" / "Site Studio")
    root.mainloop()
