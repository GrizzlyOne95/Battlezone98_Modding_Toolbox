"""BZ2 → Redux Assets: port Battlezone II .msh vehicles to Battlezone 98 Redux (no Blender)."""

from __future__ import annotations

import os
import tkinter as tk
from pathlib import Path
from tkinter import messagebox, ttk

from bztoolbox.app.widgets import Card, LogView, PathPicker, ScrollableFrame


class BZ2ModelPortPage(ScrollableFrame):
    def __init__(self, master, shell):
        super().__init__(master)
        self.shell = shell
        self.job = None
        self.data = tk.StringVar()
        self.units = tk.StringVar(value="ivtank")
        self.output = tk.StringVar()
        self.naming = tk.StringVar(value="auto")
        self.prefix = tk.StringVar()
        self.variant = tk.StringVar(value="1")
        self.reserve = tk.StringVar()
        self.redux = tk.BooleanVar(value=True)

        body = ttk.Frame(self.body, style="Toolbox.TFrame", padding=(18, 4, 18, 18))
        body.pack(fill="both", expand=True)
        src = Card(body, "Units", "Battlezone II data folder (unpacked .odf, .msh and .pic files) and the units to "
                   "port, by ODF name. Each unit gets its own output subfolder with the 1.5 VDF/GEO/MAP files and "
                   "the Redux .mesh, _cockpit.mesh, .skeleton, .material and textures.")
        src.pack(fill="x", pady=(0, 12))
        form = src.body
        PathPicker(form, "BZ2 data folder", self.data, kind="dir", surface=True).pack(fill="x", pady=2)
        row = ttk.Frame(form, style="Toolbox.Surface.TFrame")
        row.pack(fill="x", pady=2)
        ttk.Label(row, text="Units", style="Toolbox.Surface.TLabel", width=18).pack(side="left")
        ttk.Entry(row, textvariable=self.units).pack(side="left", fill="x", expand=True)
        PathPicker(form, "Output folder", self.output, kind="dir", surface=True).pack(fill="x", pady=2)
        ttk.Checkbutton(form, text="Also build the Redux files (BZRModelPorter)", variable=self.redux,
                        style="Toolbox.Surface.TCheckbutton").pack(anchor="w", pady=(4, 0))

        naming = Card(body, "GEO names", "A GEO is found by name alone, so two models with a part of the same "
                      "name replace each other in game. Names are PPP + tier + variant + part (ivt11bda). Auto "
                      "gives each unit a 3-character prefix not used by stock, the reserved folder, or units "
                      "already in this output's bz2_geo_prefixes.json, and keeps it on re-runs.")
        naming.pack(fill="x", pady=(0, 12))
        form = naming.body
        grid = ttk.Frame(form, style="Toolbox.Surface.TFrame")
        grid.pack(fill="x")
        ttk.Label(grid, text="Prefix", style="Toolbox.Surface.TLabel", width=18).grid(row=0, column=0, sticky="w")
        ttk.Combobox(grid, textvariable=self.naming, values=("auto", "fixed"), state="readonly", width=9,
                     style="Toolbox.TCombobox").grid(row=0, column=1, sticky="w")
        ttk.Entry(grid, textvariable=self.prefix, width=6).grid(row=0, column=2, sticky="w", padx=(8, 0))
        ttk.Label(grid, text="fixed: 3 letters/digits, one unit at a time", style="Toolbox.SurfaceMuted.TLabel").grid(
            row=0, column=3, sticky="w", padx=(8, 0))
        ttk.Label(grid, text="Variant character", style="Toolbox.Surface.TLabel", width=18).grid(
            row=1, column=0, sticky="w", pady=(4, 0))
        ttk.Entry(grid, textvariable=self.variant, width=4).grid(row=1, column=1, sticky="w", pady=(4, 0))
        ttk.Label(grid, text="5th character; stock uses 1. Pick another (e.g. b) to keep a whole pack apart.",
                  style="Toolbox.SurfaceMuted.TLabel").grid(row=1, column=2, columnspan=2, sticky="w", padx=(8, 0),
                                                            pady=(4, 0))
        PathPicker(form, "Reserve prefixes from", self.reserve, kind="dir", surface=True).pack(fill="x", pady=(6, 2))
        ttk.Label(form, text="Optional: a mod folder whose .geo prefixes must not be reused.",
                  style="Toolbox.SurfaceMuted.TLabel").pack(anchor="w")

        self.port_button = ttk.Button(body, text="Port units", style="Toolbox.Accent.TButton", command=self.port)
        self.port_button.pack(anchor="w", pady=(0, 12))
        ttk.Label(body, text="RESULT", style="Toolbox.Heading.TLabel").pack(anchor="w")
        self.log = LogView(body, height=14)
        self.log.pack(fill="both", expand=True, pady=(4, 0))
        self.log.write("Vehicles only for now; skinned (animated) models and buildings are reported and skipped.",
                       "muted")

    def port(self) -> None:
        if self.job is not None and self.job.status in ("queued", "running"):
            return
        data, output = self.data.get().strip(), self.output.get().strip()
        units = self.units.get().replace(",", " ").split()
        prefix = self.prefix.get().strip() if self.naming.get() == "fixed" else None
        variant, reserve, redux = self.variant.get().strip() or "1", self.reserve.get().strip(), self.redux.get()
        if not data or not os.path.isdir(data) or not units or not output:
            messagebox.showerror("BZ2 port", "Choose the BZ2 data folder, one or more units, and an output folder.")
            return
        if prefix is not None and len(units) != 1:
            messagebox.showerror("BZ2 port", "A fixed prefix applies to one unit at a time.")
            return
        self.port_button.state(["disabled"])
        self.log.clear()

        def work(_job):
            from battlezone.meshes.bz2_port import PrefixRegistry, port_unit

            registry = PrefixRegistry(Path(output) / "bz2_geo_prefixes.json")
            if reserve:
                registry.reserve_folder(reserve)
            results = []
            for unit in units:
                try:
                    results.append(port_unit(data, unit, Path(output) / unit.lower(), registry=registry,
                                             redux=redux, prefix=prefix, variant=variant))
                except Exception as exc:  # noqa: BLE001 - report per unit, keep going
                    results.append({"unit": unit, "error": str(exc)})
            return results

        self.job = self.shell.jobs.submit(f"Port {len(units)} BZ2 unit(s)", work, on_done=self._done,
                                          on_error=self._failed, on_finally=self._finally)

    def _done(self, results) -> None:
        for r in results:
            if "error" in r:
                self.log.write(f"{r['unit']}: FAILED {r['error']}", "error")
                continue
            ok = r.get("redux_ok", True)
            self.log.write(f"{r['unit']}: prefix {r['prefix']}, {len(r['parts'])} GEOs"
                           + ("" if ok else " - Redux port failed, see the report JSON"), "success" if ok else "warning")
            if r.get("nacelles"):
                g = r["nacelles"]["pitchThrotNacelle"]
                self.log.write(f"  {len(r['nacelles']['parts'])} throttle-posed parts are nacelles; "
                               f"ODF: pitchThrotNacelle = {g} {g}, pitchSteerNacelle = 0 0", "info")
            for w in r["warnings"]:
                self.log.write(f"  warning: {w}", "warning")
        self.shell.status("BZ2 port finished")

    def _failed(self, error: str) -> None:
        self.log.write(error, "error")

    def _finally(self, job) -> None:
        self.port_button.state(["!disabled"])
        if job.status == "cancelled":
            self.log.write("Cancelled.", "warning")
