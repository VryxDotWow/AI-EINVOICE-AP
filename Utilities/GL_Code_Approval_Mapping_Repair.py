#!/usr/bin/env python3
"""
VRYX GL Code Approval & Mapping Repair Utility
Standalone utility. Does not modify the AP application, frontend, OCR, posting,
VAT, JV/JE, database schema, sequences, or any existing source file.

Run from the project root or double-click RUN_GL_CODE_REPAIR_UTILITY.bat.
Requires the project's existing .env DATABASE_URL and psycopg package.
"""
from __future__ import annotations

import os
import sys
import re
import tkinter as tk
from tkinter import ttk, messagebox
from pathlib import Path
from datetime import datetime, timezone

try:
    import psycopg
    from psycopg.rows import dict_row
    from dotenv import load_dotenv
except Exception as exc:
    raise SystemExit(
        "Missing dependency. Install the project's requirements first.\n"
        f"Details: {exc}"
    )

HERE = Path(__file__).resolve()
PROJECT_ROOT = HERE.parent.parent
load_dotenv(PROJECT_ROOT / ".env")
DATABASE_URL = os.getenv("DATABASE_URL", "").strip()

def connect():
    if not DATABASE_URL:
        raise RuntimeError(
            f"DATABASE_URL was not found in: {PROJECT_ROOT / '.env'}\n"
            "This utility reads the existing .env only. It will not create or change it."
        )
    return psycopg.connect(DATABASE_URL, row_factory=dict_row)

def table_exists(conn, name):
    row = conn.execute(
        "SELECT to_regclass(%s) AS obj", (f"public.{name}",)
    ).fetchone()
    return bool(row and row["obj"])

def columns(conn, table):
    return {
        r["column_name"] for r in conn.execute(
            """SELECT column_name
               FROM information_schema.columns
               WHERE table_schema='public' AND table_name=%s""",
            (table,)
        ).fetchall()
    }

class Utility(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("VRYX | GL Code Approval & Mapping Repair")
        self.geometry("1360x760")
        self.minsize(1100, 680)
        self.configure(bg="#101010")
        self._style()
        self._build()
        self.log("Standalone utility loaded. No database changes have been made.")
        self.log(f"Project folder: {PROJECT_ROOT}")

    def _style(self):
        s = ttk.Style(self)
        try:
            s.theme_use("clam")
        except Exception:
            pass
        # Consistent low-glare black and gold theme across the entire utility.
        s.configure(".", background="#080808", foreground="#eee7d5",
                    fieldbackground="#080808")
        s.configure("TFrame", background="#080808")
        s.configure("TLabel", background="#080808", foreground="#eee7d5")
        s.configure("Header.TLabel", font=("Segoe UI", 17, "bold"),
                    foreground="#d4af37", background="#080808")
        s.configure("TButton", padding=7, background="#242424",
                    foreground="#e8dfc8", bordercolor="#5a4a20",
                    lightcolor="#242424", darkcolor="#111111")
        s.map("TButton",
              background=[("active", "#383020"), ("pressed", "#4a3b18")],
              foreground=[("disabled", "#777777"), ("!disabled", "#f0e6cc")])
        s.configure("TLabelframe", background="#080808",
                    foreground="#d4af37", bordercolor="#5a4a20")
        s.configure("TLabelframe.Label", background="#080808",
                    foreground="#d4af37")
        s.configure("TEntry", fieldbackground="#151515", foreground="#f2ead8",
                    insertcolor="#f2ead8", bordercolor="#5a4a20",
                    lightcolor="#5a4a20", darkcolor="#080808",
                    padding=(8, 8), font=("Segoe UI", 13))
        s.configure("Large.TCombobox", fieldbackground="#151515", background="#242424",
                    foreground="#f2ead8", arrowcolor="#d4af37",
                    bordercolor="#5a4a20", lightcolor="#5a4a20",
                    darkcolor="#080808", padding=(8, 8), font=("Segoe UI", 13))
        s.configure("TCombobox", fieldbackground="#151515", background="#242424",
                    foreground="#f2ead8", arrowcolor="#d4af37",
                    bordercolor="#5a4a20", lightcolor="#5a4a20",
                    darkcolor="#080808")
        s.map("TCombobox",
              fieldbackground=[("readonly", "#151515"), ("!disabled", "#151515")],
              foreground=[("readonly", "#f2ead8"), ("!disabled", "#f2ead8")],
              selectbackground=[("readonly", "#3a5268")],
              selectforeground=[("readonly", "#ffffff")])
        s.map("Large.TCombobox",
              fieldbackground=[("readonly", "#151515"), ("!disabled", "#151515")],
              foreground=[("readonly", "#f2ead8"), ("!disabled", "#f2ead8")],
              selectbackground=[("readonly", "#3a5268")],
              selectforeground=[("readonly", "#ffffff")])
        s.map("TEntry", fieldbackground=[("disabled", "#101010"),
                                        ("!disabled", "#151515")],
              foreground=[("disabled", "#777777"), ("!disabled", "#f2ead8")])
        s.configure("Treeview", background="#111111", foreground="#eee5cf",
                    fieldbackground="#111111", rowheight=27,
                    bordercolor="#4b4b4b")
        s.configure("Treeview.Heading", background="#242424",
                    foreground="#d4af37", font=("Segoe UI", 9, "bold"))
        s.map("Treeview",
              background=[("selected", "#3a5268")],
              foreground=[("selected", "#ffffff")])

    def _build(self):
        root = ttk.Frame(self, padding=14)
        root.pack(fill="both", expand=True)
        ttk.Label(root, text="VRYX GL CODE APPROVAL & MAPPING REPAIR",
                  style="Header.TLabel").pack(anchor="w")
        ttk.Label(root, text=(
            "Company Code 1  |  AP only  |  Standalone utility  |  No changes to existing application files"
        )).pack(anchor="w", pady=(3, 12))

        actions = ttk.Frame(root)
        actions.pack(fill="x", pady=(0, 10))
        ttk.Button(actions, text="Test Database Connection",
                   command=self.test_connection).pack(side="left", padx=(0, 6))
        ttk.Button(actions, text="Run Read-Only Diagnostics",
                   command=self.diagnostics).pack(side="left", padx=6)
        ttk.Button(actions, text="Refresh", command=self.diagnostics).pack(side="left", padx=6)
        ttk.Button(actions, text="Review Pending Invoice Categories",
                   command=self.open_invoice_category_review).pack(side="left", padx=6)

        cols = ("kind", "name", "code", "status", "active", "details")
        self.tree = ttk.Treeview(root, columns=cols, show="headings", height=5)
        widths = (120, 240, 110, 150, 75, 360)
        headings = ("Record", "Category / Account", "GL Code", "Approval", "Active", "Diagnostic")
        for c, w, h in zip(cols, widths, headings):
            self.tree.heading(c, text=h)
            self.tree.column(c, width=w, anchor="w")
        self.tree.pack(fill="both", expand=True)

        repair = ttk.LabelFrame(root, text="GL Mapping — type or select", padding=8, style="TLabelframe")
        repair.pack(fill="x", pady=(6, 4))
        repair.configure(labelanchor="nw")

        ttk.Label(repair, text="1. Select the expense category").grid(row=0, column=0, sticky="w", padx=5, pady=6)
        self.category = ttk.Combobox(repair, width=52, state="normal", style="Large.TCombobox")
        self.category.grid(row=0, column=1, sticky="ew", padx=5, pady=4, ipady=4)
        self.category.set("Loading active categories...")
        self.category.bind("<KeyRelease>", lambda e: self._filter_combo(self.category, self._category_values, e))
        self.category.bind("<<ComboboxSelected>>", self._suggest_gl_for_category)

        ttk.Label(repair, text="2. GL account (type code/name or select suggestion)").grid(row=1, column=0, sticky="w", padx=5, pady=6)
        self.glcode = ttk.Combobox(repair, width=76, state="normal", style="Large.TCombobox")
        self.glcode.grid(row=1, column=1, sticky="ew", padx=5, pady=4, ipady=4)
        self.glcode.configure(postcommand=self._refresh_gl_dropdown)
        self.glcode.set("Loading approved GL accounts...")
        self.glcode.bind("<KeyRelease>", lambda e: self._filter_combo(self.glcode, self._gl_values, e))

        ttk.Label(repair, text="3. Approver").grid(row=2, column=0, sticky="w", padx=5, pady=6)
        self.approver = ttk.Entry(repair, width=52)
        self.approver.insert(0, "VRYX Administrator")
        self.approver.grid(row=2, column=1, sticky="w", padx=5, pady=4, ipady=5)

        controls = ttk.Frame(repair)
        controls.grid(row=3, column=0, columnspan=2, sticky="w", padx=5, pady=(5, 2))
        ttk.Button(controls, text="Preview Mapping", command=self.preview_mapping).pack(side="left", padx=(0, 6))
        ttk.Button(controls, text="Confirm & Apply GL Mapping", command=self.apply_mapping).pack(side="left", padx=6)
        ttk.Button(controls, text="Review Invoice Categories", command=self.open_invoice_category_review).pack(side="left", padx=6)
        repair.columnconfigure(1, weight=1)
        self.mapping_hint = ttk.Label(repair, text="Loading lists automatically...",
                                      foreground="#d4af37", wraplength=1200)
        self.mapping_hint.grid(row=4, column=0, columnspan=2, sticky="w", padx=5, pady=(3, 0))

        ttk.Label(root, text=(
            "Safety: only active, APPROVED EXPENSE accounts for Company 1 can be mapped."
        ), wraplength=1050).pack(anchor="w", pady=(1, 3))

        ttk.Label(root, text="Activity log").pack(anchor="w")
        self.output = tk.Text(root, height=2, bg="#050505", fg="#e8dfc8",
                              insertbackground="#d4af37", selectbackground="#3a5268",
                              selectforeground="#ffffff", relief="flat", wrap="word")
        self.output.pack(fill="x", expand=False)
        self._category_values = []
        self._gl_values = []
        self.after(250, self.load_repair_lists)

    def _refresh_gl_dropdown(self):
        # Keep the editable field free-typing; the dropdown always offers the full
        # approved list, while key filtering narrows it as the operator types.
        typed = self.glcode.get().strip()
        if not typed:
            self.glcode["values"] = self._gl_values

    @staticmethod
    def _filter_combo(widget, values, event=None):
        if event and event.keysym in ("Up", "Down", "Left", "Right", "Return", "Escape", "Tab"):
            return
        typed = widget.get().strip().casefold()
        matches = [v for v in values if typed in v.casefold()] if typed else list(values)
        widget["values"] = matches[:100]

    def _suggest_gl_for_category(self, _event=None):
        category = self.category.get().strip().casefold()
        if not category or not self._gl_values:
            return
        tokens = [t for t in re.split(r"[^a-z0-9]+", category) if len(t) > 3]
        # Never suggest human Food Supplies for pet-related categories.
        if "pet" in tokens or "animal" in tokens:
            self.glcode.set("")
            self.glcode["values"] = self._gl_values
            self.mapping_hint.configure(
                text="No dedicated approved Pet Supplies GL account has been verified. "
                     "Do not select Food Supplies. Leave GL unassigned and use Accept Category Only "
                     "for the invoice line, or have an administrator establish an appropriate GL account."
            )
            return
        scored = []
        for value in self._gl_values:
            label = value.casefold()
            # Ignore generic words that create misleading matches.
            score = sum(2 if token in label else 0 for token in tokens if token not in ("supplies", "supply", "expense", "expenses"))
            if score:
                scored.append((score, value))
        scored.sort(key=lambda x: (-x[0], x[1]))
        suggestions = [v for _, v in scored[:5]]
        if suggestions:
            self.glcode["values"] = suggestions + [v for v in self._gl_values if v not in suggestions]
            self.mapping_hint.configure(
                text="Suggested approved GL account(s): " + "  |  ".join(suggestions) +
                     ". Suggestions are based on account-name similarity; verify suitability before applying."
            )
        else:
            self.glcode["values"] = self._gl_values
            self.mapping_hint.configure(
                text="No close account-name match found. Type a keyword or open the GL list to review all approved accounts."
            )

    def log(self, msg):
        stamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        self.output.insert("end", f"[{stamp}] {msg}\n")
        self.output.see("end")

    def test_connection(self):
        try:
            with connect() as conn:
                db = conn.execute(
                    "SELECT current_database() AS db, current_user AS role"
                ).fetchone()
            self.log(f"Connected to database '{db['db']}' as role '{db['role']}'.")
            messagebox.showinfo("Database connection", f"Connected:\n{db['db']}\nRole: {db['role']}")
        except Exception as exc:
            self.log(f"Connection failed: {exc}")
            messagebox.showerror("Connection failed", str(exc))

    def diagnostics(self):
        for item in self.tree.get_children():
            self.tree.delete(item)
        try:
            with connect() as conn:
                required = ("ap_expense_category_master", "ap_expense_category_gl_map",
                            "ap_gl_account_master")
                missing = [t for t in required if not table_exists(conn, t)]
                if missing:
                    raise RuntimeError("Required table(s) missing: " + ", ".join(missing))
                cat_cols = columns(conn, "ap_expense_category_master")
                map_cols = columns(conn, "ap_expense_category_gl_map")
                gl_cols = columns(conn, "ap_gl_account_master")
                needed = {
                    "ap_expense_category_master": {"expense_category_id", "category_name", "is_active"},
                    "ap_expense_category_gl_map": {"expense_category_id", "account_code", "approval_status", "is_active"},
                    "ap_gl_account_master": {"account_code", "account_name", "account_type", "is_active",
                                             "approval_status", "company_code"}
                }
                actual = {
                    "ap_expense_category_master": cat_cols,
                    "ap_expense_category_gl_map": map_cols,
                    "ap_gl_account_master": gl_cols
                }
                for t, req in needed.items():
                    absent = req - actual[t]
                    if absent:
                        raise RuntimeError(f"{t} is missing expected columns: {', '.join(sorted(absent))}")

                cats = conn.execute("""
                    SELECT c.expense_category_id, c.category_name, c.is_active AS category_active,
                           m.account_code, m.approval_status AS mapping_status,
                           m.is_active AS mapping_active,
                           g.account_name, g.account_type, g.is_active AS gl_active,
                           g.approval_status AS gl_status, g.company_code
                    FROM public.ap_expense_category_master c
                    LEFT JOIN public.ap_expense_category_gl_map m
                      ON m.expense_category_id=c.expense_category_id
                    LEFT JOIN public.ap_gl_account_master g
                      ON g.account_code=m.account_code
                    ORDER BY c.category_name, m.account_code
                """).fetchall()

                for r in cats:
                    if not r["account_code"]:
                        status, active, detail = "NO MAPPING", "-", "Category has no GL mapping"
                        code = ""
                    else:
                        code = r["account_code"]
                        active = str(bool(r["mapping_active"]))
                        if r["mapping_status"] != "APPROVED":
                            status = f"MAP {r['mapping_status'] or 'NULL'}"
                            detail = "Mapping is not approved"
                        elif not r["gl_active"]:
                            status, detail = "GL INACTIVE", "Mapped GL account is inactive"
                        elif r["gl_status"] != "APPROVED":
                            status, detail = f"GL {r['gl_status'] or 'NULL'}", "GL account is not approved"
                        elif r["account_type"] != "EXPENSE":
                            status, detail = "WRONG TYPE", "Mapped account is not EXPENSE"
                        elif r["company_code"] != 1:
                            status, detail = "WRONG COMPANY", f"GL belongs to company {r['company_code']}"
                        else:
                            status, detail = "READY", "Approved active mapping and GL account"
                    self.tree.insert("", "end", values=(
                        "CATEGORY", r["category_name"], code, status,
                        str(bool(r["category_active"])), detail
                    ))
                    if code and (r["mapping_status"] != "APPROVED" or not r["mapping_active"] or
                                 not r["gl_active"] or r["gl_status"] != "APPROVED" or
                                 r["account_type"] != "EXPENSE" or r["company_code"] != 1):
                        self.log(f"Review required: {r['category_name']} -> {code}: {detail}")
                self.log(f"Read-only diagnostics completed. {len(cats)} category/mapping rows reviewed.")
        except Exception as exc:
            self.log(f"Diagnostic failed: {exc}")
            messagebox.showerror("Diagnostic failed", str(exc))

    @staticmethod
    def _suggest_category(description, available_names):
        text = str(description or "").casefold()
        # Conservative suggestions for recognizable products only.
        if any(term in text for term in ("canary", "bird feed", "bird food", "pet food", "cat food", "dog food")):
            return next((n for n in available_names if n.casefold() in ("pet supplies", "pet food supplies")), "")
        if any(term in text for term in ("toothpaste", "shampoo", "bath soap", "hair dye", "hair brush", "comb")):
            return next((n for n in available_names if n.casefold() == "personal care supplies"), "")
        if any(term in text for term in ("dishwashing", "detergent", "bleach", "clorox", "mop", "broom", "scotch brite", "cleaner")):
            return next((n for n in available_names if n.casefold() in ("janitorial supplies", "janitorial")), "")
        if any(term in text for term in ("strawberry", "apple", "banana", "bread", "beef", "chocolate", "biscuit", "cake", "fruit")):
            return next((n for n in available_names if n.casefold() == "food supplies"), "")
        if any(term in text for term in ("glass container", "food container", "kitchen", "utensil", "plate", "cutlery")):
            return next((n for n in available_names if n.casefold() == "kitchen supplies"), "")
        return ""

    def open_invoice_category_review(self):
        win = tk.Toplevel(self)
        win.title("VRYX | Pending Invoice Category Review")
        win.geometry("1120x650")
        win.minsize(900, 500)
        win.configure(bg="#080808")
        frame = ttk.Frame(win, padding=12)
        frame.pack(fill="both", expand=True)
        ttk.Label(frame, text="PENDING INVOICE CATEGORY REVIEW",
                  style="Header.TLabel").pack(anchor="w")
        ttk.Label(frame, text=(
            "Choose a category for a line that needs human review. Accepting a category "
            "does NOT assign a GL code or approve posting."
        ), wraplength=1050).pack(anchor="w", pady=(4, 10))

        cols = ("file", "item", "current", "suggested", "confidence", "gl")
        tree = ttk.Treeview(frame, columns=cols, show="headings", height=13)
        headings = {
            "file": ("Invoice file", 250),
            "item": ("Invoice line description", 250),
            "current": ("Current category", 150),
            "suggested": ("Utility suggestion", 150),
            "confidence": ("Classification", 120),
            "gl": ("GL status", 120),
        }
        for col, (heading, width) in headings.items():
            tree.heading(col, text=heading)
            tree.column(col, width=width, anchor="w")
        tree.pack(fill="both", expand=True)

        bottom = ttk.LabelFrame(frame, text="Accept Category Only — GL remains pending", padding=10,
                                style="TLabelframe")
        bottom.pack(fill="x", pady=(10, 0))
        ttk.Label(bottom, text="Selected category").grid(row=0, column=0, sticky="w", padx=5, pady=6)
        category_box = ttk.Combobox(bottom, state="readonly", width=42)
        category_box.grid(row=0, column=1, sticky="w", padx=5, pady=6)
        approver_box = ttk.Entry(bottom, width=28)
        approver_box.insert(0, "VRYX Administrator")
        ttk.Label(bottom, text="Reviewed by").grid(row=1, column=0, sticky="w", padx=5, pady=6)
        approver_box.grid(row=1, column=1, sticky="w", padx=5, pady=6)
        hint = ttk.Label(bottom, text="Select a pending line to see its suggested category.",
                         foreground="#d4af37")
        hint.grid(row=2, column=0, columnspan=3, sticky="w", padx=5, pady=5)

        state = {"rows": {}, "categories": []}

        def refresh():
            for iid in tree.get_children():
                tree.delete(iid)
            state["rows"].clear()
            try:
                with connect() as conn:
                    required = ("ap_upload_intake_items", "ap_upload_intake_queue",
                                "ap_expense_category_master", "ap_expense_classification_audit")
                    missing = [t for t in required if not table_exists(conn, t)]
                    if missing:
                        raise RuntimeError("Required table(s) missing: " + ", ".join(missing))
                    cats = conn.execute("""
                        SELECT expense_category_id, category_name
                        FROM public.ap_expense_category_master
                        WHERE is_active=TRUE ORDER BY category_name
                    """).fetchall()
                    rows = conn.execute("""
                        SELECT i.intake_item_id, i.intake_id, i.line_number,
                               i.item_description, i.expense_category_id,
                               i.expense_category, i.category_confidence,
                               i.classification_status, i.classification_source,
                               i.gl_code, i.gl_approval_status,
                               q.original_filename, q.processing_status
                        FROM public.ap_upload_intake_items i
                        JOIN public.ap_upload_intake_queue q ON q.intake_id=i.intake_id
                        WHERE q.processing_status='PENDING_REVIEW'
                          AND (
                               upper(i.classification_status) IN ('NEEDS_REVIEW','PENDING','UNCLASSIFIED')
                               OR i.expense_category_id IS NULL
                               OR lower(coalesce(i.expense_category,''))='general expense'
                          )
                        ORDER BY q.uploaded_at DESC NULLS LAST, i.line_number
                    """).fetchall()
                state["categories"] = cats
                names = [r["category_name"] for r in cats]
                category_box["values"] = names
                for row in rows:
                    suggested = self._suggest_category(row["item_description"], names)
                    current = row["expense_category"] or "(not classified)"
                    display_suggestion = suggested or "(needs human choice)"
                    iid = str(row["intake_item_id"])
                    state["rows"][iid] = dict(row)
                    tree.insert("", "end", iid=iid, values=(
                        row["original_filename"], row["item_description"], current,
                        display_suggestion, row["classification_status"],
                        row["gl_approval_status"] or "NOT_PROPOSED"
                    ))
                hint.configure(text=f"{len(rows)} pending line(s) need category review. Category acceptance leaves GL allocation unchanged.")
                self.log(f"Pending category review loaded: {len(rows)} line(s).")
            except Exception as exc:
                self.log(f"Pending category review failed: {exc}")
                messagebox.showerror("Could not load pending lines", str(exc), parent=win)

        def on_select(_event=None):
            selected = tree.selection()
            if not selected:
                return
            row = state["rows"].get(selected[0])
            if not row:
                return
            names = [r["category_name"] for r in state["categories"]]
            suggestion = self._suggest_category(row["item_description"], names)
            if suggestion:
                category_box.set(suggestion)
                hint.configure(text=f"Suggested category: {suggestion}. Review the item description before accepting.")
            elif row["expense_category"] in names:
                category_box.set(row["expense_category"])
                hint.configure(text="No confident automatic suggestion. Existing category is shown; please verify.")
            else:
                category_box.set("")
                hint.configure(text="No reliable suggestion. Select the correct category manually.")

        def accept_category():
            selected = tree.selection()
            if not selected:
                messagebox.showwarning("Select a line", "Select an invoice line first.", parent=win)
                return
            iid = selected[0]
            row = state["rows"].get(iid)
            category_name = category_box.get().strip()
            actor = approver_box.get().strip()
            if not row or not category_name or not actor:
                messagebox.showerror("Required", "Select a category and enter the reviewer name.", parent=win)
                return
            category = next((c for c in state["categories"] if c["category_name"] == category_name), None)
            if not category:
                messagebox.showerror("Invalid category", "Choose an active category from the list.", parent=win)
                return
            if not messagebox.askyesno(
                "Accept category only",
                f"Save this classification?\n\n{row['item_description']}\n→ {category_name}\n\n"
                "No GL code will be assigned. GL approval and posting remain blocked until separately completed.",
                parent=win
            ):
                return
            try:
                with connect() as conn:
                    updated = conn.execute("""
                        UPDATE public.ap_upload_intake_items
                           SET expense_category_id=%s,
                               expense_category=%s,
                               category_confidence=100.00,
                               classification_status='USER_CLASSIFIED',
                               classification_source='USER_CONFIRMED',
                               matched_rule=%s
                         WHERE intake_item_id=%s
                           AND intake_id=%s
                        RETURNING intake_item_id
                    """, (
                        category["expense_category_id"], category_name,
                        f"Category accepted by {actor}; GL allocation intentionally left pending.",
                        row["intake_item_id"], row["intake_id"]
                    )).fetchone()
                    if not updated:
                        raise RuntimeError("The invoice line was not found or has changed. Refresh and retry.")
                    conn.execute("""
                        INSERT INTO public.ap_expense_classification_audit
                            (intake_id, invoice_item_id, item_description, expense_category_id,
                             category_label, confidence, classification_status,
                             classification_source, matched_rule)
                        VALUES (%s, NULL, %s, %s, %s, 100.00,
                                'USER_CLASSIFIED', 'USER_CONFIRMED', %s)
                    """, (
                        row["intake_id"], row["item_description"],
                        category["expense_category_id"], category_name,
                        f"Category accepted by {actor}; GL allocation intentionally left pending."
                    ))
                    conn.commit()
                self.log(f"Category accepted: {row['item_description']} -> {category_name}; GL remains unassigned.")
                messagebox.showinfo(
                    "Category saved",
                    "The expense category has been saved to the staged invoice line.\n"
                    "No GL code was assigned. Invoice approval/posting controls remain in place.",
                    parent=win
                )
                refresh()
            except Exception as exc:
                self.log(f"Category acceptance failed; transaction rolled back: {exc}")
                messagebox.showerror("Could not save category", str(exc), parent=win)

        tree.bind("<<TreeviewSelect>>", on_select)
        buttons = ttk.Frame(bottom)
        buttons.grid(row=3, column=0, columnspan=3, sticky="w", padx=5, pady=(8, 2))
        ttk.Button(buttons, text="Refresh Pending Lines", command=refresh).pack(side="left", padx=(0, 8))
        ttk.Button(buttons, text="Accept Category Only", command=accept_category).pack(side="left", padx=8)
        ttk.Button(buttons, text="Close", command=win.destroy).pack(side="left", padx=8)
        refresh()

    def load_repair_lists(self):
        try:
            with connect() as conn:
                required = ("ap_expense_category_master", "ap_expense_category_gl_map", "ap_gl_account_master")
                missing = [t for t in required if not table_exists(conn, t)]
                if missing:
                    raise RuntimeError("Required table(s) missing: " + ", ".join(missing))
                categories = conn.execute("""
                    SELECT DISTINCT c.category_name
                    FROM public.ap_expense_category_master c
                    WHERE c.is_active=TRUE
                    ORDER BY c.category_name
                """).fetchall()
                accounts = conn.execute("""
                    SELECT account_code, account_name
                    FROM public.ap_gl_account_master
                    WHERE is_active=TRUE
                      AND approval_status='APPROVED'
                      AND account_type='EXPENSE'
                      AND company_code=1
                    ORDER BY account_code
                """).fetchall()

            self._category_values = [r["category_name"] for r in categories]
            self._gl_values = [f"{r['account_code']} — {r['account_name']}" for r in accounts]
            self.category["values"] = self._category_values
            self.glcode["values"] = self._gl_values
            self.category.set("")
            self.glcode.set("")
            self.mapping_hint.configure(
                text=f"Ready: {len(categories)} active categories and {len(accounts)} approved active Company 1 Expense GL accounts. "
                     "You may type a category, GL code, or account name directly, or select from the list."
            )
            self.log(f"Repair lists loaded: {len(categories)} categories; {len(accounts)} eligible GL accounts.")
            if not accounts:
                messagebox.showwarning("No eligible GL accounts",
                    "No active, approved EXPENSE GL accounts for Company Code 1 were found. No repair can be applied.")
        except Exception as exc:
            self.log(f"Could not load repair lists: {exc}")
            messagebox.showerror("Could not load lists", str(exc))

    def _selected_gl_code(self):
        selected = self.glcode.get().strip()
        if not selected:
            return ""
        # Accept either a dropdown label ("6000-021 — Food Supplies") or a
        # manually typed account code ("6000-021"). Database validation follows.
        return selected.split(" — ", 1)[0].strip()

    def _resolve(self, conn, category_name, gl_code):
        category = conn.execute("""
            SELECT expense_category_id, category_name, is_active
            FROM public.ap_expense_category_master
            WHERE LOWER(category_name)=LOWER(%s)
            ORDER BY created_at DESC NULLS LAST
            LIMIT 1
        """, (category_name,)).fetchone()
        if not category:
            raise RuntimeError(f"Expense category not found: {category_name}")
        if not category["is_active"]:
            raise RuntimeError("Selected expense category is inactive.")
        gl = conn.execute("""
            SELECT account_code, account_name, account_type, is_active,
                   approval_status, company_code
            FROM public.ap_gl_account_master
            WHERE account_code=%s
        """, (gl_code,)).fetchone()
        if not gl:
            raise RuntimeError(f"GL account not found: {gl_code}")
        if not gl["is_active"] or gl["approval_status"] != "APPROVED":
            raise RuntimeError("GL account must already be active and APPROVED. This utility will not approve COA accounts.")
        if gl["account_type"] != "EXPENSE" or gl["company_code"] != 1:
            raise RuntimeError("GL account must be type EXPENSE and belong to Company Code 1.")
        return category, gl

    def preview_mapping(self):
        try:
            cat_name, code = self.category.get().strip(), self._selected_gl_code()
            if not cat_name or not code:
                raise RuntimeError("Enter both the exact category name and GL account code.")
            with connect() as conn:
                cat, gl = self._resolve(conn, cat_name, code)
                existing = conn.execute("""
                    SELECT category_gl_map_id, account_code, approval_status, is_active
                    FROM public.ap_expense_category_gl_map
                    WHERE expense_category_id=%s
                    ORDER BY category_gl_map_id
                """, (cat["expense_category_id"],)).fetchall()
            summary = (f"Category: {cat['category_name']}\n"
                       f"GL: {gl['account_code']} - {gl['account_name']}\n"
                       f"Current mappings: {len(existing)}\n\n"
                       "No database changes have been made.\n"
                       "Apply will set the selected mapping to APPROVED and active, "
                       "without changing the GL account.")
            self.log(f"Preview: {cat['category_name']} -> {gl['account_code']}; current mappings={len(existing)}.")
            messagebox.showinfo("Mapping preview", summary)
        except Exception as exc:
            self.log(f"Preview blocked: {exc}")
            messagebox.showerror("Preview blocked", str(exc))

    def apply_mapping(self):
        cat_name, code, approver = (self.category.get().strip(),
                                    self._selected_gl_code(),
                                    self.approver.get().strip())
        if not cat_name or not code or not approver:
            messagebox.showerror("Required", "Enter category, GL code, and administrator/approver name.")
            return
        try:
            with connect() as conn:
                cat, gl = self._resolve(conn, cat_name, code)
                current = conn.execute("""
                    SELECT category_gl_map_id, account_code
                    FROM public.ap_expense_category_gl_map
                    WHERE expense_category_id=%s
                    ORDER BY category_gl_map_id
                """, (cat["expense_category_id"],)).fetchall()
                prompt = (
                    f"Confirm mapping repair:\n\n{cat['category_name']}\n"
                    f"-> {gl['account_code']} - {gl['account_name']}\n\n"
                    f"Approver: {approver}\n\n"
                    "This changes only this category's mapping row(s). "
                    "No GL account, invoice, journal, sequence, or schema will be changed.\n\n"
                    "Continue?"
                )
                if not messagebox.askyesno("Confirm controlled repair", prompt):
                    self.log("Mapping repair cancelled by operator.")
                    return
                now = datetime.now(timezone.utc)
                if current:
                    # Update only rows for this category; preserve mapping identity.
                    conn.execute("""
                        UPDATE public.ap_expense_category_gl_map
                           SET account_code=%s, approval_status='APPROVED',
                               is_active=TRUE, approved_by=%s, approved_at=%s
                         WHERE expense_category_id=%s
                    """, (gl["account_code"], approver, now, cat["expense_category_id"]))
                else:
                    conn.execute("""
                        INSERT INTO public.ap_expense_category_gl_map
                            (expense_category_id, account_code, approval_status,
                             is_active, approved_by, approved_at)
                        VALUES (%s, %s, 'APPROVED', TRUE, %s, %s)
                    """, (cat["expense_category_id"], gl["account_code"], approver, now))
                conn.commit()
            self.log(f"Mapping repair applied: {cat['category_name']} -> {gl['account_code']} by {approver}.")
            messagebox.showinfo("Repair completed", "The selected category mapping was saved and approved.")
            self.diagnostics()
        except Exception as exc:
            self.log(f"Mapping repair failed; transaction rolled back: {exc}")
            messagebox.showerror("Repair failed", str(exc))

if __name__ == "__main__":
    app = Utility()
    app.mainloop()
