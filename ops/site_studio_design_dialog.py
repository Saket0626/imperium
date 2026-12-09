"""Site Studio's optional public theme picker."""
from queue import Empty, Queue
from threading import Thread
import tkinter as tk
from tkinter import ttk
import webbrowser

from imperium.pilot.site_studio_design import LAYOUTS, MODES, THEMES, fetch_palette


def choose(root, current, stage):
    current = current or {"layout":"Editorial", "palette":None}
    saved = current["palette"]
    dialog = tk.Toplevel(root)
    dialog.title("Site design")
    dialog.transient(root)
    dialog.grab_set()
    frame = ttk.Frame(dialog, padding=18)
    frame.pack(fill="both", expand=True)
    ttk.Label(frame, text="Site design", font=("Georgia", 21)).pack(anchor="w")
    ttk.Label(frame, text="Layout").pack(anchor="w", pady=(13, 2))
    layout = ttk.Combobox(frame, values=LAYOUTS, state="readonly")
    layout.set(current["layout"])
    layout.pack(fill="x")
    ttk.Label(frame, text="21st.dev theme URL").pack(anchor="w", pady=(13, 2))
    source = ttk.Combobox(frame, width=59, values=["", *THEMES])
    source.set(saved["source"] if saved else "")
    source.pack(fill="x")
    ttk.Label(frame, text="Leave blank to use the site’s own colors.").pack(anchor="w")
    ttk.Button(frame, text="Browse themes ↗", command=lambda:
               webbrowser.open("https://21st.dev/community/themes")).pack(anchor="w", pady=4)
    mode = ttk.Combobox(frame, values=MODES, state="readonly", width=12)
    mode.set(saved["mode"] if saved else "light")
    mode.pack(anchor="w")
    status = tk.StringVar()
    ttk.Label(frame, textvariable=status, wraplength=410).pack(anchor="w", pady=6)
    result = Queue()

    def apply(design):
        try:
            stage(design)
        except ValueError as exc:
            status.set(str(exc))
            for control in (button, source, mode, layout):
                control.state(["!disabled"])
            return
        dialog.destroy()

    def submit():
        url, color_mode, selected = source.get().strip(), mode.get(), layout.get()
        if not url:
            apply({"layout":selected, "palette":None})
            return
        if saved and saved["source"] == url and saved["mode"] == color_mode:
            apply({"layout":selected, "palette":saved})
            return
        status.set("Reading public colors from 21st.dev…")
        for control in (button, source, mode, layout):
            control.state(["disabled"])

        def work():
            try:
                result.put(fetch_palette(url, color_mode))
            except (OSError, ValueError) as exc:
                result.put(str(exc))
            except Exception:
                result.put("21st.dev could not return this theme.")

        def collect():
            try:
                palette = result.get_nowait()
            except Empty:
                dialog.after(100, collect)
                return
            if isinstance(palette, str):
                status.set(palette)
                for control in (button, source, mode, layout):
                    control.state(["!disabled"])
            else:
                apply({"layout":selected, "palette":palette})
        Thread(target=work, daemon=True).start()
        dialog.after(100, collect)

    button = ttk.Button(frame, text="Use this design", command=submit)
    button.pack(anchor="e")
