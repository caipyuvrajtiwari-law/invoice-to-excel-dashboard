"""
app.py  -  Invoice PDFs  ->  Excel Sales Dashboard

GUI  :  python app.py
CLI  :  python app.py --folder "C:/Invoices" --out "C:/Reports/Sales.xlsx" [--recursive] [--open]
"""
from __future__ import annotations

import argparse
import os
import queue
import subprocess
import sys
import threading
from datetime import datetime
from pathlib import Path
from typing import Callable, Optional

from .excel_dashboard import build_workbook
from .invoice_parser import find_pdfs, parse_folder

APP_TITLE = "Invoice PDF → Excel Sales Dashboard"
NAVY, BLUE, PALE, GREY = "#1F3A5F", "#257DE0", "#EAF2FC", "#5B6B7B"


# --------------------------------------------------------------------------- #
# Core pipeline (shared by GUI and CLI)
# --------------------------------------------------------------------------- #
def default_output(folder: str) -> str:
    return str(Path(folder) / f"Sales_Dashboard_{datetime.now():%Y%m%d_%H%M}.xlsx")


def run_pipeline(folder: str, out_file: str, recursive: bool = False,
                 log: Callable[[str], None] = print,
                 progress: Optional[Callable[[int, int], None]] = None) -> dict:
    folder_p = Path(folder)
    if not folder_p.is_dir():
        raise FileNotFoundError(f"Folder not found: {folder}")
    pdfs = find_pdfs(folder_p, recursive)
    if not pdfs:
        raise FileNotFoundError("No PDF files found in the selected folder"
                                + ("" if recursive else " (tick 'Include sub-folders' to search deeper)."))
    log(f"Found {len(pdfs)} PDF file(s). Reading...")

    def on_progress(i: int, total: int, name: str) -> None:
        log(f"  [{i}/{total}] {name}")
        if progress:
            progress(i, total)

    invoices = parse_folder(folder_p, recursive, on_progress)
    for inv in invoices:
        for w in inv.warnings:
            log(f"  ! {inv.file_name}: {w}")

    unreadable = [i for i in invoices if i.failed or i.subtotal is None or i.total is None]
    if invoices and len(unreadable) / len(invoices) > 0.5:
        raise ValueError(
            f"{len(unreadable)} of {len(invoices)} PDFs could not be read (no totals found), so no workbook was created. "
            "The invoice layout is probably not recognised. Run:  python app.py --diagnose \"<one of the PDFs>\"  "
            "and share the output so the parser can be adapted.")

    log("Building Excel dashboard...")
    out = Path(out_file)
    out.parent.mkdir(parents=True, exist_ok=True)
    try:
        stats = build_workbook(invoices, out, str(folder_p))
    except PermissionError:
        raise PermissionError(f"Cannot write '{out.name}'. If it is open in Excel, close it and try again.")
    log(f"Done: {stats['invoices']} invoice(s), {stats['customers']} customer(s), "
        f"{stats['line_items']} line item(s); {stats['flagged']} invoice(s) flagged for review"
        + (f"; {stats['failed']} PDF(s) could not be read" if stats["failed"] else "") + ".")
    log(f"Saved: {out}")
    return {**stats, "path": str(out)}


def open_file(path: str) -> None:
    if sys.platform.startswith("win"):
        os.startfile(path)  # type: ignore[attr-defined]
    elif sys.platform == "darwin":
        subprocess.Popen(["open", path])
    else:
        subprocess.Popen(["xdg-open", path])


# --------------------------------------------------------------------------- #
# GUI
# --------------------------------------------------------------------------- #
def launch_gui() -> None:
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk

    try:  # crisp text on Windows high-DPI screens
        import ctypes
        ctypes.windll.shcore.SetProcessDpiAwareness(1)  # type: ignore[attr-defined]
    except Exception:
        pass

    root = tk.Tk()
    root.title(APP_TITLE)
    root.geometry("820x640")
    root.minsize(720, 560)
    root.configure(bg="#F4F7FB")

    style = ttk.Style(root)
    if "clam" in style.theme_names():
        style.theme_use("clam")
    style.configure("TFrame", background="#F4F7FB")
    style.configure("Card.TFrame", background="white", relief="flat")
    style.configure("TLabel", background="white", foreground=NAVY, font=("Segoe UI", 10))
    style.configure("Hint.TLabel", background="white", foreground=GREY, font=("Segoe UI", 9))
    style.configure("TCheckbutton", background="white", foreground=NAVY, font=("Segoe UI", 10))
    style.configure("TEntry", padding=6)
    style.configure("TButton", font=("Segoe UI", 10), padding=6)
    style.configure("Accent.TButton", font=("Segoe UI", 11, "bold"), foreground="white", background=BLUE, padding=10)
    style.map("Accent.TButton", background=[("active", "#1D6BC4"), ("disabled", "#9DBBE0")])
    style.configure("Horizontal.TProgressbar", troughcolor=PALE, background=BLUE, thickness=14)

    # header banner
    banner = tk.Frame(root, bg=NAVY, height=78)
    banner.pack(fill="x")
    tk.Label(banner, text="Sales Invoice  →  Excel Dashboard", bg=NAVY, fg="white",
             font=("Segoe UI", 18, "bold")).place(x=24, y=12)
    tk.Label(banner, text="Select a folder of PDF invoices and get a linked, management-ready workbook",
             bg=NAVY, fg="#BBD2F0", font=("Segoe UI", 10)).place(x=26, y=46)

    body = ttk.Frame(root)
    body.pack(fill="both", expand=True, padx=18, pady=14)

    card = ttk.Frame(body, style="Card.TFrame", padding=16)
    card.pack(fill="x")
    card.columnconfigure(0, weight=1)

    folder_var, out_var = tk.StringVar(), tk.StringVar()
    recursive_var, open_var = tk.BooleanVar(value=False), tk.BooleanVar(value=True)

    ttk.Label(card, text="1. Folder containing the invoice PDFs").grid(row=0, column=0, sticky="w")
    ttk.Entry(card, textvariable=folder_var).grid(row=1, column=0, sticky="ew", pady=(4, 0))
    btn_folder = ttk.Button(card, text="Browse…")
    btn_folder.grid(row=1, column=1, padx=(8, 0), pady=(4, 0))
    ttk.Checkbutton(card, text="Include sub-folders", variable=recursive_var).grid(row=2, column=0, sticky="w", pady=(6, 10))

    ttk.Label(card, text="2. Save the Excel dashboard as").grid(row=3, column=0, sticky="w")
    ttk.Entry(card, textvariable=out_var).grid(row=4, column=0, sticky="ew", pady=(4, 0))
    btn_out = ttk.Button(card, text="Save as…")
    btn_out.grid(row=4, column=1, padx=(8, 0), pady=(4, 0))
    ttk.Checkbutton(card, text="Open the Excel file when finished", variable=open_var).grid(row=5, column=0, sticky="w", pady=(6, 0))

    run_btn = ttk.Button(body, text="Generate Dashboard", style="Accent.TButton")
    run_btn.pack(fill="x", pady=(14, 8))
    bar = ttk.Progressbar(body, mode="determinate")
    bar.pack(fill="x")
    status = tk.StringVar(value="Ready.")
    tk.Label(body, textvariable=status, bg="#F4F7FB", fg=GREY, anchor="w", font=("Segoe UI", 9)).pack(fill="x", pady=(4, 6))

    log_box = tk.Text(body, height=12, bg="white", fg=NAVY, relief="flat", font=("Consolas", 9),
                      wrap="word", state="disabled", padx=8, pady=6)
    log_box.pack(fill="both", expand=True)
    log_box.tag_configure("warn", foreground="#B94747")
    log_box.tag_configure("ok", foreground="#1E7B34")

    q: "queue.Queue[tuple]" = queue.Queue()

    def append(msg: str) -> None:
        tag = "warn" if msg.lstrip().startswith("!") else ("ok" if msg.startswith(("Done", "Saved")) else "")
        log_box.configure(state="normal")
        log_box.insert("end", msg + "\n", tag)
        log_box.see("end")
        log_box.configure(state="disabled")

    def pick_folder() -> None:
        d = filedialog.askdirectory(title="Select the folder with invoice PDFs")
        if d:
            folder_var.set(d)
            if not out_var.get():
                out_var.set(default_output(d))

    def pick_out() -> None:
        f = filedialog.asksaveasfilename(title="Save Excel dashboard", defaultextension=".xlsx",
                                         filetypes=[("Excel workbook", "*.xlsx")],
                                         initialfile=Path(out_var.get() or "Sales_Dashboard.xlsx").name)
        if f:
            out_var.set(f)

    def poll() -> None:
        try:
            while True:
                kind, payload = q.get_nowait()
                if kind == "log":
                    append(payload)
                elif kind == "progress":
                    bar["maximum"], bar["value"] = payload[1], payload[0]
                    status.set(f"Reading invoices… {payload[0]} of {payload[1]}")
                elif kind == "done":
                    run_btn.state(["!disabled"])
                    status.set("Finished.")
                    bar["value"] = bar["maximum"]
                    if open_var.get():
                        try:
                            open_file(payload["path"])
                        except Exception as exc:
                            append(f"! Could not open the file automatically: {exc}")
                    messagebox.showinfo(APP_TITLE, f"Dashboard created:\n{payload['path']}")
                elif kind == "error":
                    run_btn.state(["!disabled"])
                    status.set("Failed.")
                    append(f"! {payload}")
                    messagebox.showerror(APP_TITLE, str(payload))
        except queue.Empty:
            pass
        root.after(100, poll)

    def start() -> None:
        folder = folder_var.get().strip()
        if not folder:
            messagebox.showwarning(APP_TITLE, "Please choose the folder that contains the PDF invoices.")
            return
        out = out_var.get().strip() or default_output(folder)
        out_var.set(out)
        run_btn.state(["disabled"])
        bar["value"] = 0
        status.set("Starting…")
        log_box.configure(state="normal")
        log_box.delete("1.0", "end")
        log_box.configure(state="disabled")

        def work() -> None:
            try:
                res = run_pipeline(folder, out, recursive_var.get(),
                                   log=lambda m: q.put(("log", m)),
                                   progress=lambda i, t: q.put(("progress", (i, t))))
                q.put(("done", res))
            except Exception as exc:  # show any failure to the user instead of dying silently
                q.put(("error", exc))

        threading.Thread(target=work, daemon=True).start()

    btn_folder.configure(command=pick_folder)
    btn_out.configure(command=pick_out)
    run_btn.configure(command=start)
    poll()
    root.mainloop()


def diagnose(pdf: str) -> None:
    """Show what the parser sees in one PDF (use this to adapt the tool to a new invoice layout)."""
    import pdfplumber
    from .invoice_parser import extract_lines, parse_pdf
    p = Path(pdf)
    lines, pages = extract_lines(p)
    print(f"=== {p.name}: {pages} page(s), {len(lines)} text line(s) ===")
    print("--- TEXT AS THE APP SEES IT ---")
    for i, ln in enumerate(lines, 1):
        print(f"{i:3}: {ln}")
    with pdfplumber.open(p) as doc:
        for n, page in enumerate(doc.pages, 1):
            for t, tbl in enumerate(page.extract_tables(), 1):
                print(f"--- TABLE {t} on page {n} ---")
                for row in tbl:
                    print(row)
    inv = parse_pdf(p)
    print("--- FIELDS FOUND ---")
    for k in ("invoice_no", "invoice_date", "due_date", "customer", "customer_gstin", "subtotal",
              "tax_label", "tax_rate", "tax_amount", "total"):
        print(f"{k:15}: {getattr(inv, k)!r}")
    print(f"line items     : {len(inv.items)}")
    for it in inv.items:
        print("   ", it)
    print("warnings       :", inv.warnings or "none")


# --------------------------------------------------------------------------- #
def main() -> None:
    ap = argparse.ArgumentParser(description=APP_TITLE)
    ap.add_argument("--folder", help="Folder with invoice PDFs (omit to open the GUI)")
    ap.add_argument("--out", help="Output .xlsx path (default: inside the PDF folder)")
    ap.add_argument("--recursive", action="store_true", help="Include sub-folders")
    ap.add_argument("--open", action="store_true", help="Open the workbook when finished")
    ap.add_argument("--diagnose", metavar="PDF", help="Print the text and fields the app extracts from one PDF")
    a = ap.parse_args()
    if a.diagnose:
        diagnose(a.diagnose)
        return
    if not a.folder:
        launch_gui()
        return
    try:
        res = run_pipeline(a.folder, a.out or default_output(a.folder), a.recursive)
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        sys.exit(1)
    if a.open:
        open_file(res["path"])


if __name__ == "__main__":
    main()
