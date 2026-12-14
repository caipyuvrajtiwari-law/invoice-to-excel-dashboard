"""
analytics.py
------------
Turns parsed invoices into the tables the Excel dashboard needs and runs
data-quality / anomaly checks. No Excel code lives here.
"""
from __future__ import annotations

import re
import statistics
from collections import Counter, OrderedDict
from dataclasses import dataclass, field
from typing import Dict, List

from .invoice_parser import Invoice, TOL

OUTLIER_MIN_INVOICES = 5      # need at least this many invoices to test for outliers
IQR_MULTIPLIER = 1.5          # standard Tukey fence


@dataclass
class Flag:
    kind: str
    detail: str


@dataclass
class InvoiceRow:
    """One invoice, enriched for reporting."""
    inv_id: int
    inv: Invoice
    customer: str
    flags: List[Flag] = field(default_factory=list)

    @property
    def status(self) -> str:
        return "Review" if self.flags else "OK"

    @property
    def flag_text(self) -> str:
        return "; ".join(f.kind for f in self.flags)


def customer_key(name: str) -> str:
    return re.sub(r"\s+", " ", name or "").strip().casefold()


def build_rows(invoices: List[Invoice]) -> List[InvoiceRow]:
    """Sort (date, file name), number them, canonicalise customer names, run checks."""
    ok = [i for i in invoices if not i.failed]
    ok.sort(key=lambda i: (i.invoice_date is None, i.invoice_date or 0, i.file_name))

    display: Dict[str, str] = {}
    rows: List[InvoiceRow] = []
    for n, inv in enumerate(ok, 1):
        name = (inv.customer or "Unknown customer").strip()
        display.setdefault(customer_key(name), re.sub(r"\s+", " ", name))
        rows.append(InvoiceRow(n, inv, display[customer_key(name)]))
    run_checks(rows)
    return rows


def run_checks(rows: List[InvoiceRow]) -> None:
    no_count = Counter(r.inv.invoice_no for r in rows if r.inv.invoice_no)
    hash_count = Counter(r.inv.file_hash for r in rows)

    totals = [r.inv.total for r in rows if r.inv.total is not None]
    fence = None
    if len(totals) >= OUTLIER_MIN_INVOICES:
        q1, _, q3 = statistics.quantiles(totals, n=4, method="inclusive")
        fence = q3 + IQR_MULTIPLIER * (q3 - q1)

    for r in rows:
        i = r.inv
        if i.items and i.subtotal is not None and abs(i.lines_sum - i.subtotal) > TOL:
            r.flags.append(Flag("Line items do not match subtotal",
                                f"Line items add to {i.lines_sum:,.2f} but stated subtotal is {i.subtotal:,.2f}"))
        if i.subtotal is not None and i.total is not None and abs(i.subtotal + i.tax_amount + i.round_off - i.total) > TOL:
            r.flags.append(Flag("Subtotal + tax does not match total",
                                f"{i.subtotal:,.2f} + {i.tax_amount:,.2f} + round-off {i.round_off:,.2f} = "
                                f"{i.subtotal + i.tax_amount + i.round_off:,.2f}, stated total {i.total:,.2f}"))
        if i.subtotal and i.tax_rate is not None and abs(i.tax_amount - i.subtotal * i.tax_rate / 100) > 1:
            r.flags.append(Flag("Tax amount does not match stated rate",
                                f"{i.tax_rate:g}% of {i.subtotal:,.2f} = {i.subtotal * i.tax_rate / 100:,.2f}, stated {i.tax_amount:,.2f}"))
        if i.invoice_no and no_count[i.invoice_no] > 1:
            r.flags.append(Flag("Duplicate invoice number",
                                f"{i.invoice_no} appears on {no_count[i.invoice_no]} invoices"))
        if hash_count[i.file_hash] > 1:
            r.flags.append(Flag("Identical file found twice", "Same PDF content exists under more than one file name"))
        if fence is not None and i.total is not None and i.total > fence:
            r.flags.append(Flag("High-value outlier",
                                f"Total {i.total:,.2f} is above the statistical fence of {fence:,.2f} (Q3 + 1.5 x IQR); "
                                "an outlier candidate, not proof of an error"))
        for w in i.warnings:
            r.flags.append(Flag("Extraction warning", w))


# ---------------------------------------------------------------------------
# Aggregations (used for cached values in the workbook and for the log summary)
# ---------------------------------------------------------------------------
def customers_ranked(rows: List[InvoiceRow]) -> List[str]:
    tot: "OrderedDict[str, float]" = OrderedDict()
    for r in rows:
        tot[r.customer] = tot.get(r.customer, 0.0) + (r.inv.subtotal or 0.0)
    return [k for k, _ in sorted(tot.items(), key=lambda kv: (-kv[1], kv[0]))]


def months_sorted(rows: List[InvoiceRow]) -> List[str]:
    seen = {r.inv.month_sort: r.inv.month_label for r in rows}
    return [seen[k] for k in sorted(seen)]


def products_ranked(rows: List[InvoiceRow]) -> List[str]:
    tot: Dict[str, float] = {}
    disp: Dict[str, str] = {}
    for r in rows:
        for it in r.inv.items:
            k = it.description.casefold().strip()
            disp.setdefault(k, it.description.strip())
            tot[k] = tot.get(k, 0.0) + it.amount
    return [disp[k] for k, _ in sorted(tot.items(), key=lambda kv: (-kv[1], kv[0]))]
