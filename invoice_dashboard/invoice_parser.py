"""
invoice_parser.py
-----------------
Reads text-based sales-invoice PDFs and returns structured `Invoice` objects.

Design notes
* Uses pdfplumber (pure Python, no external binaries).
* Large / rotated characters (e.g. a diagonal "SYNTHETIC SAMPLE" watermark) are
  removed at character level before text extraction, otherwise their letters get
  interleaved with real text (e.g. "Desk lamp N 6 Rs. 1,200.00").
* All parsing is label-driven (regex), so small layout changes do not break it.
  If your real invoices use different labels, edit the patterns in the
  "CONFIGURATION" block only.
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import Callable, Iterable, List, Optional

import pdfplumber

# --------------------------------------------------------------------------- #
# CONFIGURATION  (tune here for your own invoice layout)
# --------------------------------------------------------------------------- #
WATERMARK_MIN_FONT_SIZE = 40          # characters this large are treated as watermark
AMOUNT = r"(?:Rs\.?|INR|₹)\s*([\d,]+(?:\.\d+)?)"
DATE_RE = re.compile(
    r"\b(\d{4}-\d{2}-\d{2}|\d{1,2}[-/ ](?:[A-Za-z]{3,9}|\d{1,2})[-/ ]\d{2,4})\b"
)
DATE_FORMATS = ("%d-%b-%Y", "%d-%B-%Y", "%d/%m/%Y", "%d-%m-%Y", "%Y-%m-%d",
                "%d %b %Y", "%d %B %Y", "%d/%b/%Y", "%d-%b-%y", "%d/%m/%y")
GSTIN_RE = re.compile(r"GSTIN\s*:?\s*([0-9A-Z]{15})")
ITEM_RE = re.compile(
    rf"^(?P<desc>.+?)\s+(?P<qty>\d+(?:\.\d+)?)\s+{AMOUNT}\s+{AMOUNT}$"
)
SUBTOTAL_RE = re.compile(rf"^Sub\s*-?\s*total\b.*?{AMOUNT}$", re.I)
TOTAL_RE = re.compile(
    rf"^(?:Total\s+payable|Grand\s+total|Total\s+amount|Total\s+due|Invoice\s+total|Total)\b.*?{AMOUNT}$",
    re.I,
)
TAX_RE = re.compile(rf"^(?P<label>.*?(?:GST|VAT|Tax).*?)\s+{AMOUNT}$", re.I)
RATE_RE = re.compile(r"(\d+(?:\.\d+)?)\s*%")
TOL = 0.01


# --------------------------------------------------------------------------- #
# DATA MODEL
# --------------------------------------------------------------------------- #
@dataclass
class LineItem:
    description: str
    qty: float
    unit_price: float
    amount: float


@dataclass
class Invoice:
    file_name: str
    file_path: str
    file_hash: str = ""
    pages: int = 0
    seller: str = ""
    seller_gstin: str = ""
    invoice_no: str = ""
    invoice_date: Optional[date] = None
    due_date: Optional[date] = None
    customer: str = ""
    customer_address: str = ""
    customer_city: str = ""
    customer_state: str = ""
    customer_gstin: str = ""
    items: List[LineItem] = field(default_factory=list)
    subtotal: Optional[float] = None
    tax_label: str = ""
    tax_rate: Optional[float] = None
    tax_amount: float = 0.0
    round_off: float = 0.0
    total: Optional[float] = None
    warnings: List[str] = field(default_factory=list)
    failed: bool = False

    # convenience -----------------------------------------------------------
    @property
    def lines_sum(self) -> float:
        return round(sum(i.amount for i in self.items), 2)

    @property
    def month_label(self) -> str:
        return self.invoice_date.strftime("%b-%Y") if self.invoice_date else "Unknown"

    @property
    def month_sort(self) -> str:
        return self.invoice_date.strftime("%Y-%m") if self.invoice_date else "9999-99"


# --------------------------------------------------------------------------- #
# HELPERS
# --------------------------------------------------------------------------- #
def _num(text: str) -> float:
    return float(text.replace(",", ""))


def parse_date(text: str) -> Optional[date]:
    text = text.strip()
    for fmt in DATE_FORMATS:
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return None


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _page_text(page) -> str:
    """Extract text with watermark / rotated characters removed."""
    def keep(obj):
        if obj.get("object_type") != "char":
            return True
        return obj.get("upright", True) and obj.get("size", 0) < WATERMARK_MIN_FONT_SIZE

    return page.filter(keep).extract_text() or ""


def extract_lines(pdf_path: Path) -> tuple[List[str], int]:
    with pdfplumber.open(pdf_path) as pdf:
        text = "\n".join(_page_text(p) for p in pdf.pages)
        n_pages = len(pdf.pages)
    lines = [re.sub(r"\s+", " ", ln).strip() for ln in text.splitlines()]
    return [ln for ln in lines if ln], n_pages


# --------------------------------------------------------------------------- #
# MAIN PARSER
# --------------------------------------------------------------------------- #
# ---- header helpers --------------------------------------------------------
DATE_PAT = r"\d{4}-\d{2}-\d{2}|\d{1,2}[-/ ](?:[A-Za-z]{3,9}|\d{1,2})[-/ ]\d{2,4}"
INV_NO_RE = re.compile(r"(?:invoice|bill)\s*(?:number|no\.?|#)\s*[:\-.]?\s*([A-Za-z0-9][\w\-/]*\d[\w\-/]*)", re.I)
LABELED_DATE_RE = re.compile(rf"(?:^|\s)(?:(?:invoice|bill)\s+)?(?<!due\s)date\s*[:\-]?\s*({DATE_PAT})", re.I)
DUE_DATE_RE = re.compile(rf"due\s*date\s*[:\-]?\s*({DATE_PAT})", re.I)
BARE_GSTIN_RE = re.compile(r"\b\d{2}[A-Z]{5}\d{4}[A-Z][A-Z\d]Z[A-Z\d]\b")
CUSTOMER_FALLBACKS = (
    re.compile(r"Bill(?:ed)?\s*To\s*:\s*(.+)$", re.I),
    re.compile(r"(?:Client|Customer|Buyer)\s*Name\s*:?\s*(.+)$", re.I),
)

# ---- GST "Tax Invoice" profile (HSN + CGST/SGST/IGST grid) ------------------
_N = r"(?:-?[\d,]+\.\d{2}|-|\d+(?:\.\d+)?%)"
GST_ITEM_RE = re.compile(rf"^(?P<sr>\d+)\s+(?:(?P<hsn>\d{{4,8}})\s+)?(?P<desc>.+?)\s+(?P<nums>{_N}(?:\s+{_N}){{7,}})$")
GST_TOTAL_RE = re.compile(r"^Total\s+((?:-?[\d,]+(?:\.\d+)?|-)(?:\s+(?:-?[\d,]+(?:\.\d+)?|-)){3,})$", re.I)
ROUND_OFF_RE = re.compile(r"^Round\s*-?\s*off\s+(-?[\d,]+\.\d+)", re.I)
TAX_HEADS_RE = re.compile(r"\b(CGST|SGST|UTGST|IGST)\b")


def _amt(tok: str) -> float:
    tok = tok.strip()
    return 0.0 if tok in ("-", "") else float(tok.replace(",", ""))


def _fix_numbers(line: str) -> str:
    """Repair amounts split by a stray space, e.g. '9 ,780.00' -> '9,780.00'."""
    return re.sub(r"(?<=\d)\s+(?=,\d{3})", "", line)


def _is_gst_tax_invoice(lines: List[str]) -> bool:
    txt = "\n".join(lines)
    return bool(re.search(r"HSN", txt) and re.search(r"Taxable\s+Value", txt, re.I))


def _parse_header(lines: List[str], inv: Invoice) -> None:
    if lines:
        inv.seller = lines[0]
    bill_idx = next((i for i, l in enumerate(lines) if re.match(r"^Bill(?:ed)?\s*to\b", l, re.I)), None)
    for l in lines[: bill_idx if bill_idx is not None else len(lines)]:
        m = GSTIN_RE.search(l) or BARE_GSTIN_RE.search(l)
        if m:
            inv.seller_gstin = m.group(1) if m.re is GSTIN_RE else m.group(0)
            break

    # invoice number: value on the same line as the label ("Bill Number X/26/001") ...
    for l in lines:
        m = INV_NO_RE.search(l)
        if m:
            inv.invoice_no = m.group(1)
            break
    # ... otherwise a label row followed by a value row ("Invoice number | Invoice date | Due date")
    if not inv.invoice_no:
        hdr_idx = next((i for i, l in enumerate(lines) if re.search(r"invoice\s*(?:number|no\.?|#)", l, re.I)
                        and not DATE_RE.search(l) and i + 1 < len(lines)), None)
        if hdr_idx is not None:
            vals = lines[hdr_idx + 1]
            dates = DATE_RE.findall(vals)
            rest = DATE_RE.sub(" ", vals).split()
            if rest:
                inv.invoice_no = rest[0]
            if dates:
                inv.invoice_date = parse_date(dates[0])
            if len(dates) > 1:
                inv.due_date = parse_date(dates[1])

    if inv.invoice_date is None:
        for l in lines:
            m = LABELED_DATE_RE.search(l)
            if m and parse_date(m.group(1)):
                inv.invoice_date = parse_date(m.group(1))
                break
    if inv.due_date is None:
        for l in lines:
            m = DUE_DATE_RE.search(l)
            if m:
                inv.due_date = parse_date(m.group(1))
                break
    if inv.invoice_date is None:
        for l in lines:
            m = DATE_RE.search(l)
            if m:
                inv.invoice_date = parse_date(m.group(1))
                break

    # customer: "Bill to" block ...
    if bill_idx is not None:
        same_line = re.sub(r"^Bill(?:ed)?\s*to\s*:?\s*", "", lines[bill_idx], flags=re.I).strip()
        block = ([same_line] if same_line else []) + lines[bill_idx + 1: bill_idx + 6]
        block = [b for b in block if b]
        if block:
            inv.customer = block[0]
        addr_parts = []
        for b in block[1:]:
            if GSTIN_RE.search(b):
                inv.customer_gstin = GSTIN_RE.search(b).group(1)
                break
            if re.match(r"^(Items|Description|Notes)\b", b, re.I):
                break
            addr_parts.append(b)
        inv.customer_address = ", ".join(addr_parts)
        parts = [p.strip() for p in inv.customer_address.split(",") if p.strip()]
        if len(parts) >= 2:
            inv.customer_city, inv.customer_state = parts[-2], parts[-1]
        elif parts:
            inv.customer_state = parts[-1]
    # ... or "Billed To: NAME" / "Client Name NAME" inside a line
    if not inv.customer:
        for rx in CUSTOMER_FALLBACKS:
            for l in lines:
                m = rx.search(l)
                if m and m.group(1).strip():
                    inv.customer = m.group(1).strip()
                    break
            if inv.customer:
                break


def _parse_generic_items_and_totals(lines: List[str], inv: Invoice) -> None:
    start = next((i for i, l in enumerate(lines)
                  if re.search(r"\bDescription\b", l, re.I) and re.search(r"\bQty|Quantity\b", l, re.I)), -1) + 1
    tax_amounts, tax_labels, tax_rates = [], [], []
    for l in lines[start:]:
        if inv.subtotal is None and (m := ITEM_RE.match(l)):
            inv.items.append(LineItem(m.group("desc").strip(), float(m.group("qty")),
                                      _num(m.group(3)), _num(m.group(4))))
        elif (m := SUBTOTAL_RE.match(l)):
            inv.subtotal = _num(m.group(1))
        elif (m := TOTAL_RE.match(l)):
            inv.total = _num(m.group(1))
        elif (m := TAX_RE.match(l)):
            tax_amounts.append(_num(m.group(2)))
            tax_labels.append(re.sub(r"^Illustrative\s+", "", m.group("label"), flags=re.I).strip())
            if (r := RATE_RE.search(m.group("label"))):
                tax_rates.append(float(r.group(1)))
    inv.tax_amount = round(sum(tax_amounts), 2)
    inv.tax_label = " + ".join(tax_labels)
    inv.tax_rate = round(sum(tax_rates), 2) if tax_rates else None


def _parse_gst_tax_invoice(lines: List[str], inv: Invoice) -> None:
    """Columns (right to left): Total-with-tax, IGST(rate,amt), SGST(rate,amt), CGST(rate,amt), Taxable value ...
    Counting from the right makes it immune to blank columns such as an empty 'Discount'."""
    heads = next((TAX_HEADS_RE.findall(l) for l in lines if len(set(TAX_HEADS_RE.findall(l))) >= 2), None) \
        or ["CGST", "SGST", "IGST"]
    # de-duplicate while keeping order, pad/trim to 3 columns
    heads = list(dict.fromkeys(heads))[:3]
    for l in lines:
        if (m := re.match(r"^State\s+(.+?)\s+State\s*Code", l, re.I)):
            inv.customer_state = m.group(1).strip()
        elif (m := re.search(r"\bGST\s*No\.?\s*(\S+)", l, re.I)) and BARE_GSTIN_RE.fullmatch(m.group(1)):
            inv.customer_gstin = m.group(1)
        elif (m := ROUND_OFF_RE.match(l)):
            inv.round_off = _amt(m.group(1))

    first_rates: Optional[List[float]] = None
    rate_sets = set()
    for l in lines:
        m = GST_ITEM_RE.match(l)
        if not m:
            continue
        nums = m.group("nums").split()
        taxable = _amt(nums[-8])
        pairs = nums[-7:-1]                       # rate, amount, rate, amount, rate, amount
        rates = [float(pairs[i].rstrip("%")) if pairs[i].endswith("%") else 0.0 for i in (0, 2, 4)]
        rate_sets.add(tuple(rates))
        first_rates = first_rates or rates
        inv.items.append(LineItem(m.group("desc").strip(), 1.0, taxable, taxable))

    for l in lines:
        m = GST_TOTAL_RE.match(l)
        if m and len(m.group(1).split()) >= 5:
            t = m.group(1).split()
            inv.subtotal = _amt(t[-5])
            inv.tax_amount = round(_amt(t[-4]) + _amt(t[-3]) + _amt(t[-2]), 2)
            inv.total = _amt(t[-1])
            amounts = dict(zip(heads, [_amt(t[-4]), _amt(t[-3]), _amt(t[-2])]))
            break
    else:
        amounts = {}
    if first_rates is not None:
        parts = [f"{h} {r:g}%" for h, r in zip(heads, first_rates) if amounts.get(h, 1) or r]
        inv.tax_label = " + ".join(parts)
        if len(rate_sets) == 1:                   # one common rate across all lines
            inv.tax_rate = round(sum(first_rates), 2)


def parse_invoice_lines(lines: List[str], inv: Invoice) -> Invoice:
    lines = [_fix_numbers(l) for l in lines]
    _parse_header(lines, inv)
    if _is_gst_tax_invoice(lines):
        _parse_gst_tax_invoice(lines, inv)
    else:
        _parse_generic_items_and_totals(lines, inv)

    for label, value in (("invoice number", inv.invoice_no), ("invoice date", inv.invoice_date),
                         ("customer", inv.customer), ("subtotal", inv.subtotal),
                         ("total", inv.total)):
        if value in ("", None):
            inv.warnings.append(f"Missing {label}")
    if not inv.items:
        inv.warnings.append("No line items found")
    return inv


def parse_pdf(path: Path) -> Invoice:
    inv = Invoice(file_name=path.name, file_path=str(path.resolve()))
    try:
        inv.file_hash = _sha256(path)
        lines, inv.pages = extract_lines(path)
        if not lines:
            inv.failed = True
            inv.warnings.append("No text layer found (scanned PDF? OCR needed)")
            return inv
        parse_invoice_lines(lines, inv)
    except Exception as exc:  # corrupted / encrypted file etc.
        inv.failed = True
        inv.warnings.append(f"Could not read PDF: {exc}")
    return inv


def find_pdfs(folder: Path, recursive: bool = False) -> List[Path]:
    it: Iterable[Path] = folder.rglob("*") if recursive else folder.glob("*")
    return sorted(p for p in it if p.is_file() and p.suffix.lower() == ".pdf")


def parse_folder(folder: str | Path, recursive: bool = False,
                 progress: Optional[Callable[[int, int, str], None]] = None) -> List[Invoice]:
    pdfs = find_pdfs(Path(folder), recursive)
    out: List[Invoice] = []
    for n, p in enumerate(pdfs, 1):
        out.append(parse_pdf(p))
        if progress:
            progress(n, len(pdfs), p.name)
    return out
