#!/usr/bin/env python3
"""
Bulk Offboarding UI
====================
Tkinter front-end for offboard_bulk.py.

Usage:
    python offboard_ui.py
    python offboard_ui.py --config custom_config.yaml
"""

import argparse
import csv
import io
import logging
import queue
import re
import sys
import threading
from datetime import datetime
from pathlib import Path
import tkinter as tk
from tkinter import END, filedialog, messagebox, ttk

# ── Backend import ────────────────────────────────────────────────────────────

sys.path.insert(0, str(Path(__file__).parent))
try:
    from offboard_bulk import (
        Ticket, load_config, process_ticket, write_report,
        _EMAIL_RE, _USER_RE, LOG_DIR,
    )
    BACKEND_OK = True
except Exception as _be:
    BACKEND_OK = False
    _BACKEND_ERR = str(_be)

# ── Colours ───────────────────────────────────────────────────────────────────

C_BG        = "#1e1e2e"
C_PANEL     = "#27273a"
C_ACCENT    = "#7c6af7"
C_ACCENT2   = "#5a4fcf"
C_SUCCESS   = "#3ddc84"
C_WARN      = "#f5a623"
C_FAIL      = "#ff5f5f"
C_TEXT      = "#e0e0f0"
C_SUBTEXT   = "#9090b0"
C_ENTRY_BG  = "#32324a"
C_BORDER    = "#3a3a55"
C_ROW_ALT   = "#2c2c42"

_EMAIL_RE_UI = re.compile(r'^[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}$')

# ── Helpers ───────────────────────────────────────────────────────────────────

def _auto_ticket(index: int) -> str:
    return f"OFB-{datetime.now().strftime('%Y%m%d')}-{index:04d}"


def _validate_row(name: str, email: str) -> str | None:
    """Return an error string or None if valid."""
    if not email.strip():
        return "Email is required."
    if not _EMAIL_RE_UI.match(email.strip()):
        return f"Invalid email: {email!r}"
    return None


# ── Add-User dialog ───────────────────────────────────────────────────────────

class AddUserDialog(tk.Toplevel):
    def __init__(self, parent, prefill_name="", prefill_email="",
                 prefill_username="", prefill_agent=""):
        super().__init__(parent)
        self.result: dict | None = None
        self.title("Add User")
        self.resizable(False, False)
        self.configure(bg=C_BG)
        self.grab_set()

        pad = {"padx": 14, "pady": 6}

        def lbl(text):
            return tk.Label(self, text=text, bg=C_BG, fg=C_SUBTEXT, font=("Segoe UI", 9))

        def ent(var):
            e = tk.Entry(self, textvariable=var, bg=C_ENTRY_BG, fg=C_TEXT,
                         insertbackground=C_TEXT, relief="flat",
                         font=("Segoe UI", 10), width=34)
            e.configure(highlightthickness=1, highlightbackground=C_BORDER,
                        highlightcolor=C_ACCENT)
            return e

        fields = [
            ("Full Name",   tk.StringVar(value=prefill_name)),
            ("Email *",     tk.StringVar(value=prefill_email)),
            ("Username",    tk.StringVar(value=prefill_username)),
            ("Agent Name",  tk.StringVar(value=prefill_agent)),
            ("Department",  tk.StringVar()),
            ("Ticket #",    tk.StringVar()),
        ]
        self._vars = {k: v for k, v in fields}

        for row_i, (label, var) in enumerate(fields):
            lbl(label).grid(row=row_i, column=0, sticky="e", **pad)
            ent(var).grid(row=row_i, column=1, sticky="ew", **pad)

        btn_frame = tk.Frame(self, bg=C_BG)
        btn_frame.grid(row=len(fields), column=0, columnspan=2, pady=10)

        tk.Button(btn_frame, text="Add", command=self._ok,
                  bg=C_ACCENT, fg="white", relief="flat",
                  font=("Segoe UI", 10, "bold"), padx=20, pady=4,
                  cursor="hand2").pack(side="left", padx=6)
        tk.Button(btn_frame, text="Cancel", command=self.destroy,
                  bg=C_PANEL, fg=C_SUBTEXT, relief="flat",
                  font=("Segoe UI", 10), padx=14, pady=4,
                  cursor="hand2").pack(side="left")

        self.after(50, lambda: self.focus_force())

    def _ok(self):
        name   = self._vars["Full Name"].get().strip()
        email  = self._vars["Email *"].get().strip()
        err    = _validate_row(name, email)
        if err:
            messagebox.showerror("Validation Error", err, parent=self)
            return
        self.result = {
            "full_name":     name,
            "email":         email,
            "username":      self._vars["Username"].get().strip(),
            "agent_name":    self._vars["Agent Name"].get().strip(),
            "department":    self._vars["Department"].get().strip(),
            "ticket_number": self._vars["Ticket #"].get().strip(),
        }
        self.destroy()


# ── Main window ───────────────────────────────────────────────────────────────

class OffboardUI(tk.Tk):
    def __init__(self, config_path: str = "offboard_config.yaml"):
        super().__init__()
        self.config_path = Path(config_path)
        self._config: dict | None = None
        self._running = False
        self._log_q: queue.Queue = queue.Queue()
        self._rows: list[dict] = []   # list of row dicts

        self.title("Bulk Offboarding Tool")
        self.configure(bg=C_BG)
        self.minsize(900, 620)
        self._apply_style()
        self._build_ui()
        self._load_config_safe()
        self._poll_log()

    # ── ttk style ────────────────────────────────────────────────────────────

    def _apply_style(self):
        s = ttk.Style(self)
        s.theme_use("clam")
        s.configure("Treeview",
                    background=C_PANEL, foreground=C_TEXT,
                    fieldbackground=C_PANEL, borderwidth=0,
                    rowheight=28, font=("Segoe UI", 9))
        s.configure("Treeview.Heading",
                    background=C_BG, foreground=C_SUBTEXT,
                    font=("Segoe UI", 9, "bold"), relief="flat")
        s.map("Treeview",
              background=[("selected", C_ACCENT2)],
              foreground=[("selected", "white")])
        s.configure("TScrollbar", background=C_PANEL, troughcolor=C_BG, borderwidth=0)

    # ── UI construction ───────────────────────────────────────────────────────

    def _build_ui(self):
        # ── Header ──
        hdr = tk.Frame(self, bg=C_ACCENT, height=52)
        hdr.pack(fill="x")
        hdr.pack_propagate(False)
        tk.Label(hdr, text="  Bulk Offboarding Tool",
                 bg=C_ACCENT, fg="white",
                 font=("Segoe UI", 15, "bold")).pack(side="left", padx=10)
        self._cfg_lbl = tk.Label(hdr, text="", bg=C_ACCENT, fg="#d0c8ff",
                                  font=("Segoe UI", 9))
        self._cfg_lbl.pack(side="right", padx=14)

        # ── Toolbar ──
        bar = tk.Frame(self, bg=C_BG, pady=8)
        bar.pack(fill="x", padx=14)

        def tbtn(parent, text, cmd, accent=False):
            bg = C_ACCENT if accent else C_PANEL
            fg = "white" if accent else C_TEXT
            b = tk.Button(parent, text=text, command=cmd,
                          bg=bg, fg=fg, relief="flat",
                          font=("Segoe UI", 9), padx=12, pady=5,
                          cursor="hand2", activebackground=C_ACCENT2,
                          activeforeground="white")
            b.pack(side="left", padx=3)
            return b

        tbtn(bar, "Import CSV",       self._import_csv)
        tbtn(bar, "Download Template", self._download_template)
        tbtn(bar, "+ Add User",       self._add_user_dialog)
        tbtn(bar, "Remove Selected",  self._remove_selected)
        tbtn(bar, "Clear All",        self._clear_all)

        # right-side controls
        right = tk.Frame(bar, bg=C_BG)
        right.pack(side="right")

        self._dry_var = tk.BooleanVar(value=False)
        chk = tk.Checkbutton(right, text="Dry Run", variable=self._dry_var,
                              bg=C_BG, fg=C_TEXT, selectcolor=C_ENTRY_BG,
                              activebackground=C_BG, activeforeground=C_TEXT,
                              font=("Segoe UI", 9))
        chk.pack(side="left", padx=(0, 10))

        self._run_btn = tk.Button(right, text="Run Offboarding",
                                   command=self._run_offboarding,
                                   bg=C_SUCCESS, fg="#0a1a0a", relief="flat",
                                   font=("Segoe UI", 10, "bold"),
                                   padx=18, pady=6, cursor="hand2",
                                   activebackground="#2db86a")
        self._run_btn.pack(side="left")

        # ── Table ──
        tbl_frame = tk.Frame(self, bg=C_BG)
        tbl_frame.pack(fill="both", expand=True, padx=14, pady=(0, 6))

        cols = ("#", "Full Name", "Email", "Username", "Agent Name", "Department", "Ticket #", "Status")
        self._tree = ttk.Treeview(tbl_frame, columns=cols, show="headings",
                                   selectmode="extended")

        widths = [38, 150, 210, 110, 130, 100, 120, 100]
        for col, w in zip(cols, widths):
            self._tree.heading(col, text=col)
            self._tree.column(col, width=w, minwidth=30,
                               anchor="center" if col == "#" else "w")

        self._tree.tag_configure("alt",     background=C_ROW_ALT)
        self._tree.tag_configure("success", foreground=C_SUCCESS)
        self._tree.tag_configure("failed",  foreground=C_FAIL)
        self._tree.tag_configure("dry_run", foreground=C_WARN)
        self._tree.tag_configure("skipped", foreground=C_SUBTEXT)

        vsb = ttk.Scrollbar(tbl_frame, orient="vertical",   command=self._tree.yview)
        hsb = ttk.Scrollbar(tbl_frame, orient="horizontal",  command=self._tree.xview)
        self._tree.configure(yscrollcommand=vsb.set, xscrollcommand=hsb.set)

        vsb.pack(side="right",  fill="y")
        hsb.pack(side="bottom", fill="x")
        self._tree.pack(fill="both", expand=True)
        self._tree.bind("<Double-1>", self._on_double_click)

        # ── Log pane ──
        log_frame = tk.Frame(self, bg=C_BG)
        log_frame.pack(fill="x", padx=14, pady=(0, 4))

        tk.Label(log_frame, text="Activity Log", bg=C_BG, fg=C_SUBTEXT,
                 font=("Segoe UI", 8, "bold")).pack(anchor="w")

        self._log_box = tk.Text(log_frame, height=8, bg=C_PANEL, fg=C_TEXT,
                                 font=("Consolas", 8), relief="flat",
                                 state="disabled", wrap="word",
                                 insertbackground=C_TEXT)
        self._log_box.configure(highlightthickness=1, highlightbackground=C_BORDER)

        log_sb = ttk.Scrollbar(log_frame, command=self._log_box.yview)
        self._log_box.configure(yscrollcommand=log_sb.set)
        log_sb.pack(side="right", fill="y")
        self._log_box.pack(fill="x")

        self._log_box.tag_configure("ok",   foreground=C_SUCCESS)
        self._log_box.tag_configure("err",  foreground=C_FAIL)
        self._log_box.tag_configure("warn", foreground=C_WARN)
        self._log_box.tag_configure("info", foreground=C_TEXT)

        # ── Status bar ──
        sb = tk.Frame(self, bg=C_BG, height=24)
        sb.pack(fill="x")
        sb.pack_propagate(False)
        self._status_lbl = tk.Label(sb, text="Ready", bg=C_BG, fg=C_SUBTEXT,
                                     font=("Segoe UI", 8))
        self._status_lbl.pack(side="left", padx=14)
        self._count_lbl = tk.Label(sb, text="0 users", bg=C_BG, fg=C_SUBTEXT,
                                    font=("Segoe UI", 8))
        self._count_lbl.pack(side="right", padx=14)

    # ── Config loading ────────────────────────────────────────────────────────

    def _load_config_safe(self):
        if not BACKEND_OK:
            self._log(f"Backend import failed: {_BACKEND_ERR}", "err")
            self._cfg_lbl.configure(text="Backend unavailable")
            return
        if not self.config_path.exists():
            self._log(f"Config not found: {self.config_path}  (dry-run forced)", "warn")
            self._dry_var.set(True)
            self._cfg_lbl.configure(text=f"Config: {self.config_path.name} (missing)")
            return
        try:
            self._config = load_config(self.config_path)
            domains = len(self._config.get("domains", []))
            apps    = len(self._config.get("applications", []))
            self._cfg_lbl.configure(text=f"Config: {self.config_path.name}  |  {domains} domain(s)  {apps} app(s)")
            self._log(f"Loaded config: {self.config_path}", "ok")
        except Exception as e:
            self._log(f"Config load error: {e}", "err")

    # ── Import CSV ────────────────────────────────────────────────────────────

    def _import_csv(self):
        path = filedialog.askopenfilename(
            title="Select CSV file",
            filetypes=[("CSV files", "*.csv"), ("All files", "*.*")],
        )
        if not path:
            return
        try:
            loaded, skipped = self._parse_csv(Path(path))
            self._refresh_table()
            self._log(f"Imported {loaded} user(s) from {Path(path).name}  ({skipped} skipped)", "ok")
            self._set_status(f"Imported from {Path(path).name}")
        except Exception as e:
            messagebox.showerror("Import Error", str(e), parent=self)

    def _download_template(self):
        path = filedialog.asksaveasfilename(
            title="Save CSV Template",
            defaultextension=".csv",
            initialfile="offboarding_template.csv",
            filetypes=[("CSV files", "*.csv")],
        )
        if not path:
            return
        rows = [
            ["full_name", "username", "email", "agent_name", "department", "ticket_number"],
            ["John Doe",  "jdoe",     "john.doe@yourcompany.com",   "IT Agent 1", "Engineering", "INC-001"],
            ["Alice Jones","ajones",  "alice.jones@yourcompany.com","IT Agent 2", "Finance",     "INC-002"],
            ["Bob Smith",  "bsmith",  "bob.smith@yourcompany.com",  "IT Agent 1", "HR",          "INC-003"],
        ]
        with open(path, "w", newline="", encoding="utf-8") as f:
            csv.writer(f).writerows(rows)
        self._log(f"Template saved: {Path(path).name}", "ok")
        messagebox.showinfo("Template Saved",
                            f"Template saved to:\n{path}\n\n"
                            "Fill in your users and import via 'Import CSV'.",
                            parent=self)

    def _parse_csv(self, path: Path) -> tuple[int, int]:
        loaded = skipped = 0
        with open(path, newline="", encoding="utf-8-sig") as f:
            reader = csv.DictReader(f)
            for i, raw in enumerate(reader, 1):
                row = {k.strip().lower().replace(" ", "_"): (v or "").strip()
                       for k, v in raw.items()}
                email = row.get("email", "")
                name  = row.get("full_name") or row.get("name") or ""
                if not email or not _EMAIL_RE_UI.match(email):
                    skipped += 1
                    self._log(f"Row {i}: invalid/missing email {email!r} — skipped", "warn")
                    continue
                self._rows.append({
                    "full_name":     name,
                    "email":         email,
                    "username":      row.get("username") or row.get("user") or email.split("@")[0],
                    "agent_name":    row.get("agent_name") or row.get("agent") or "",
                    "department":    row.get("department") or row.get("dept") or "",
                    "ticket_number": row.get("ticket_number") or row.get("ticket_no") or row.get("ticket") or "",
                    "status":        "",
                })
                loaded += 1
        return loaded, skipped

    # ── Manual add/remove ─────────────────────────────────────────────────────

    def _add_user_dialog(self):
        dlg = AddUserDialog(self)
        self.wait_window(dlg)
        if dlg.result:
            self._rows.append({**dlg.result, "status": ""})
            self._refresh_table()
            self._log(f"Added: {dlg.result['email']}", "info")

    def _remove_selected(self):
        selected = self._tree.selection()
        if not selected:
            return
        indices = sorted(
            [int(self._tree.item(iid, "values")[0]) - 1 for iid in selected],
            reverse=True,
        )
        for idx in indices:
            if 0 <= idx < len(self._rows):
                del self._rows[idx]
        self._refresh_table()

    def _clear_all(self):
        if self._rows and not messagebox.askyesno("Clear All", "Remove all users from the list?", parent=self):
            return
        self._rows.clear()
        self._refresh_table()
        self._log("List cleared.", "info")

    def _on_double_click(self, event):
        iid = self._tree.identify_row(event.y)
        if not iid:
            return
        idx = int(self._tree.item(iid, "values")[0]) - 1
        if 0 <= idx < len(self._rows):
            r = self._rows[idx]
            dlg = AddUserDialog(self, prefill_name=r["full_name"], prefill_email=r["email"],
                                prefill_username=r.get("username", ""),
                                prefill_agent=r.get("agent_name", ""))
            self.wait_window(dlg)
            if dlg.result:
                self._rows[idx] = {**dlg.result, "status": self._rows[idx]["status"]}
                self._refresh_table()

    # ── Table refresh ─────────────────────────────────────────────────────────

    def _refresh_table(self):
        self._tree.delete(*self._tree.get_children())
        for i, r in enumerate(self._rows, 1):
            status  = r.get("status", "")
            tag     = _status_tag(status)
            alt_tag = "alt" if i % 2 == 0 else ""
            tags    = tuple(t for t in [tag, alt_tag] if t)
            self._tree.insert("", END, iid=str(i), tags=tags, values=(
                i,
                r.get("full_name", ""),
                r.get("email", ""),
                r.get("username", ""),
                r.get("agent_name", ""),
                r.get("department", ""),
                r.get("ticket_number", "") or _auto_ticket(i),
                status,
            ))
        self._count_lbl.configure(text=f"{len(self._rows)} user(s)")

    # ── Run offboarding ───────────────────────────────────────────────────────

    def _run_offboarding(self):
        if self._running:
            return
        if not self._rows:
            messagebox.showinfo("Nothing to do", "Add at least one user first.", parent=self)
            return
        if not BACKEND_OK:
            messagebox.showerror("Backend Error", _BACKEND_ERR, parent=self)
            return
        if self._config is None and not self._dry_var.get():
            if not messagebox.askyesno(
                "Config Missing",
                f"Config file not found:\n{self.config_path}\n\nForce dry-run and continue?",
                parent=self,
            ):
                return
            self._dry_var.set(True)

        dry = self._dry_var.get()
        prefix = "[DRY RUN] " if dry else ""
        n = len(self._rows)
        if not messagebox.askyesno(
            "Confirm",
            f"{prefix}Offboard {n} user(s)?\n\nThis will disable AD accounts"
            f"{' (simulated)' if dry else ''}.",
            parent=self,
        ):
            return

        self._running = True
        self._run_btn.configure(state="disabled", text="Running…", bg=C_WARN)
        self._log(f"{prefix}Starting offboarding for {n} user(s)…", "info")
        self._set_status(f"{prefix}Processing…")

        config = self._config or {"domains": [], "applications": []}
        rows_copy = [dict(r) for r in self._rows]

        threading.Thread(
            target=self._worker,
            args=(rows_copy, config, dry),
            daemon=True,
        ).start()

    def _worker(self, rows: list[dict], config: dict, dry_run: bool):
        results = []
        for i, row in enumerate(rows):
            ticket = Ticket(
                ticket_number=row.get("ticket_number") or _auto_ticket(i + 1),
                email=row["email"],
                username=row.get("username") or row["email"].split("@")[0],
                full_name=row.get("full_name") or "",
                department=row.get("department") or "",
            )
            try:
                res = process_ticket(ticket, config, dry_run)
                # Determine overall row status
                if dry_run:
                    status = "dry_run"
                elif res.failed_count == 0 and res.success_count > 0:
                    status = "success"
                elif res.failed_count > 0 and res.success_count == 0:
                    status = "failed"
                elif res.failed_count > 0:
                    status = "partial"
                else:
                    status = "skipped"
                for a in res.actions:
                    tag = "ok" if a.status == "success" else ("err" if a.status == "failed" else "warn")
                    self._log(f"  [{ticket.ticket_number}] {a.target}: {a.status} — {a.message}", tag)
            except Exception as e:
                status = "failed"
                self._log(f"  [{ticket.ticket_number}] ERROR: {e}", "err")
                res = None

            self._log_q.put(("row_status", i, status))
            results.append((res, status))

        ok      = sum(1 for _, s in results if s == "success")
        failed  = sum(1 for _, s in results if s == "failed")
        partial = sum(1 for _, s in results if s == "partial")
        dry_ct  = sum(1 for _, s in results if s == "dry_run")

        self._log(f"\n{'='*55}", "info")
        if dry_run:
            self._log(f"DRY RUN complete — {dry_ct} simulated, {failed} error(s).",
                      "warn" if failed else "ok")
        else:
            self._log(
                f"Done — {ok} succeeded, {partial} partial, {failed} failed out of {len(rows)}.",
                "ok" if failed == 0 else "err",
            )
        self._log(f"{'='*55}", "info")

        # Save report
        try:
            valid_results = [r for r, _ in results if r is not None]
            if valid_results:
                ts = datetime.now().strftime("%Y%m%d_%H%M%S")
                rpt = LOG_DIR / f"offboard_report_{ts}.csv"
                write_report(valid_results, rpt)
                self._log(f"Report saved: {rpt}", "ok")
        except Exception as e:
            self._log(f"Report save failed: {e}", "err")

        self._log_q.put(("done",))

    # ── Log polling ───────────────────────────────────────────────────────────

    def _poll_log(self):
        try:
            while True:
                item = self._log_q.get_nowait()
                if item[0] == "row_status":
                    _, idx, status = item
                    if 0 <= idx < len(self._rows):
                        self._rows[idx]["status"] = status
                    self._refresh_table()
                elif item[0] == "done":
                    self._running = False
                    self._run_btn.configure(state="normal", text="Run Offboarding", bg=C_SUCCESS)
                    self._set_status("Finished")
        except Exception:
            pass
        self.after(120, self._poll_log)

    # ── Logging ───────────────────────────────────────────────────────────────

    def _log(self, msg: str, level: str = "info"):
        ts = datetime.now().strftime("%H:%M:%S")
        line = f"{ts}  {msg}\n"
        self._log_box.configure(state="normal")
        self._log_box.insert(END, line, level)
        self._log_box.see(END)
        self._log_box.configure(state="disabled")

    def _set_status(self, msg: str):
        self._status_lbl.configure(text=msg)


# ── Helpers ───────────────────────────────────────────────────────────────────

def _status_tag(status: str) -> str:
    return {"success": "success", "failed": "failed", "partial": "failed",
            "dry_run": "dry_run", "skipped": "skipped"}.get(status, "")


# ── Entry point ───────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(description="Bulk Offboarding UI")
    parser.add_argument("--config", default="offboard_config.yaml",
                        help="Config YAML (default: offboard_config.yaml)")
    args = parser.parse_args()

    app = OffboardUI(config_path=args.config)
    app.mainloop()


if __name__ == "__main__":
    main()
