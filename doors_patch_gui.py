#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 lols11
# SPDX-License-Identifier: MIT AND Beerware
"""Windows GUI for the VW CC mirror-fold V4 generator."""

from pathlib import Path
import sys
import tkinter as tk
from tkinter import filedialog, font, ttk
from tkinter.scrolledtext import ScrolledText
import webbrowser

from doors_patch import AUTHOR_TEXT, DISCLAIMER, FREE_TEXT, LICENSE_TEXT, SUPPORT_URL, VERSION, build_patch


class PatchWindow:
    def __init__(self, root):
        self.root = root
        self.source = tk.StringVar()
        self.dflash = tk.StringVar()
        self.version = tk.StringVar()
        self.output = tk.StringVar()
        self.status = tk.StringVar()
        root.title(f"VW CC Mirror Fold V4 v{VERSION}")
        root.iconbitmap(str(Path(__file__).with_name("clippy.ico")))
        root.minsize(600, 425)

        frame = ttk.Frame(root, padding=16)
        frame.pack(fill="both", expand=True)
        frame.columnconfigure(1, weight=1)
        frame.rowconfigure(6, weight=1)

        ttk.Label(frame, text="Original PFlash BIN").grid(row=0, column=0, sticky="w", pady=(0, 8))
        ttk.Entry(frame, textvariable=self.source).grid(row=0, column=1, sticky="ew", padx=8, pady=(0, 8))
        browse = ttk.Button(frame, text="Browse...", command=lambda: self.select_file(self.source, "PFlash"))
        browse.grid(row=0, column=2, pady=(0, 8))
        browse.focus_set()

        ttk.Label(frame, text="DFlash BIN (optional)").grid(row=1, column=0, sticky="w", pady=(0, 8))
        ttk.Entry(frame, textvariable=self.dflash).grid(row=1, column=1, sticky="ew", padx=8, pady=(0, 8))
        ttk.Button(frame, text="Browse...", command=lambda: self.select_file(self.dflash, "DFlash")).grid(
            row=1, column=2, pady=(0, 8),
        )

        ttk.Label(frame, text="Software version (F189)").grid(row=2, column=0, sticky="w", pady=(0, 8))
        version_row = ttk.Frame(frame)
        version_row.grid(row=2, column=1, columnspan=2, sticky="w", padx=8, pady=(0, 8))
        ttk.Entry(version_row, width=8, textvariable=self.version).pack(side="left")
        ttk.Label(version_row, text="Optional with manifest.json or DFlash").pack(side="left", padx=8)

        ttk.Label(frame, text="Output folder (optional)").grid(row=3, column=0, sticky="w")
        ttk.Entry(frame, textvariable=self.output).grid(row=3, column=1, columnspan=2, sticky="ew", padx=(8, 0))
        ttk.Label(frame, text="Default: doors-v4 next to the input BIN").grid(row=4, column=1, sticky="w", padx=8)

        ttk.Button(frame, text="Build patch", command=self.build).grid(row=5, column=0, sticky="w", pady=(12, 8))
        ttk.Label(frame, textvariable=self.status).grid(row=5, column=1, columnspan=2, sticky="w", padx=8)
        self.result = ScrolledText(frame, width=70, height=8, wrap="char", state="disabled")
        self.result.grid(row=6, column=0, columnspan=3, sticky="nsew")

        footer = ttk.Frame(frame)
        footer.grid(row=7, column=0, columnspan=3, sticky="ew", pady=(12, 0))
        footer.columnconfigure(2, weight=1)
        default_font = font.nametofont("TkDefaultFont")
        self.free_font = default_font.copy()
        size = int(default_font.cget("size"))
        self.free_font.configure(size=size + (4 if size > 0 else -4), weight="bold")
        ttk.Label(footer, text=FREE_TEXT, foreground="#b00020", font=self.free_font).grid(row=0, column=0, sticky="w")
        ttk.Label(footer, text=AUTHOR_TEXT).grid(row=0, column=1, sticky="w", padx=(4, 0))

        actions = ttk.Frame(footer)
        actions.grid(row=0, column=2, sticky="e")
        ttk.Button(actions, text="Support me or check out my work",
                   command=lambda: webbrowser.open(SUPPORT_URL)).pack(side="left", padx=8)
        ttk.Button(actions, text="Licenses", command=self.show_licenses).pack(side="left")
        ttk.Label(footer, text=DISCLAIMER, wraplength=550, justify="left").grid(
            row=1, column=0, columnspan=3, sticky="w", pady=(8, 0),
        )

    def select_file(self, field, region):
        path = filedialog.askopenfilename(parent=self.root, title=f"Select the original {region} BIN",
                                          filetypes=((f"{region} BIN", "*.bin"), ("All files", "*.*")))
        if path:
            field.set(path)
            if field is self.source:
                self.dflash.set("")
                self.version.set("")
                self.output.set("")

    def build(self):
        source = self.source.get().strip().strip('"')
        dflash = self.dflash.get().strip().strip('"')
        target = self.output.get().strip().strip('"')
        try:
            if not source:
                raise ValueError("Select the original PFlash BIN.")
            report = build_patch(Path(source), Path(target) if target else None,
                                 self.version.get().strip() or None, Path(dflash) if dflash else None)
        except FileExistsError:
            self.status.set("Build failed")
            report = "The output folder already exists. Enter the path to a new output folder."
        except (OSError, ValueError) as error:
            self.status.set("Build failed")
            report = str(error)
        else:
            self.status.set("Patch created")
        self.result.configure(state="normal")
        self.result.delete("1.0", "end")
        self.result.insert("1.0", report)
        self.result.configure(state="disabled")

    def show_licenses(self):
        dialog = tk.Toplevel(self.root)
        dialog.title("MIT and Beerware")
        dialog.transient(self.root)
        text = ScrolledText(dialog, width=76, height=26, wrap="word", padx=12, pady=12)
        text.pack(fill="both", expand=True)
        text.insert("1.0", LICENSE_TEXT)
        text.configure(state="disabled")
        ttk.Button(dialog, text="Close", command=dialog.destroy).pack(pady=(0, 8))


def main():
    root = tk.Tk()
    patcher = PatchWindow(root)
    if sys.argv[1:] == ["--license"]:
        patcher.show_licenses()
    root.mainloop()


if __name__ == "__main__":
    main()
