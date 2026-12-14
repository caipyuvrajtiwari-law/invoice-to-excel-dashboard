# Invoice PDF → Excel Sales Dashboard

[![tests](https://github.com/caipyuvrajtiwari-law/invoice-to-excel-dashboard/actions/workflows/tests.yml/badge.svg)](https://github.com/caipyuvrajtiwari-law/invoice-to-excel-dashboard/actions)
![python](https://img.shields.io/badge/python-3.10%2B-blue)
![license](https://img.shields.io/badge/license-MIT-green)

A Python application that reads a folder of **PDF sales invoices** and produces a single, management-ready
**Excel workbook**: a dashboard with KPI cards, dropdown filters and three interactive charts, plus linked
invoice-wise and customer-wise sheets and automatic data-quality / anomaly checks.

> **AICA Level 2 project** · Author: `caipyuvrajtiwari-law` · Date: December 2026

**Windows users:** download `YTCOInvoiceDashboard.exe` from the [latest release](https://github.com/caipyuvrajtiwari-law/invoice-to-excel-dashboard/releases/latest). No Python needed. If Windows SmartScreen warns you, choose *More info*, then *Run anyway*.

![Dashboard](docs/dashboard.png)

*Generated from the six synthetic invoices in `sample_data/`. Open [`docs/Sample_Sales_Dashboard.xlsx`](docs/Sample_Sales_Dashboard.xlsx) to try the filters.*

---

## Problem statement
Sales teams receive invoices as PDFs. Re-typing them into Excel is slow and error-prone, and management cannot
see sales by customer, month or product without manual consolidation. This tool automates the extraction and
builds the reporting layer in one click.

## Features
| | |
|---|---|
| **Desktop app** | Folder picker, output picker, progress bar and log (Tkinter). Also runs from the command line. |
| **PDF extraction** | Header (invoice no., dates, customer, GSTIN, state), line items, tax, totals. Removes diagonal watermarks that corrupt text. |
| **Two invoice layouts** | Layout A: "Bill to / Subtotal / Total payable". Layout B: GST *Tax Invoice* with HSN and CGST/SGST/IGST columns and round-off. Detected automatically per PDF. |
| **Excel dashboard** | 6 KPI cards, **Customer** and **Month** dropdown filters, **3 charts only**: top customers, monthly trend, top products. Native Excel, no macros. |
| **Linked sheets** | `Invoice_Summary` ↔ `Line_Items` ↔ `Customer_Summary` with clickable links; invoice rows link to the source PDF. All totals are live formulas. |
| **Audit flags** | Line items ≠ subtotal · subtotal + tax (+ round-off) ≠ total · tax ≠ stated rate · duplicate invoice number · duplicate file · high-value outlier (Tukey IQR fence) · extraction warnings. |
| **Safety nets** | `Parse_Log` sheet lists every PDF; the app stops with a clear message if most PDFs cannot be read. `--diagnose` shows exactly what the parser sees. |

## How it works
```mermaid
flowchart LR
    A[PDF folder] --> B[invoice_parser.py<br/>pdfplumber + regex profiles]
    B --> C[analytics.py<br/>checks and flags]
    C --> D[excel_dashboard.py<br/>XlsxWriter]
    D --> E[(Excel workbook<br/>dashboard + linked sheets)]
    F[app.py<br/>GUI / CLI] --> B
```
Interactivity uses two data-validation dropdowns on the Dashboard. They feed `SUMIFS` formulas on a helper
sheet (`Chart_Data`), so the native Excel charts redraw instantly. Chart 1 responds to the Month filter,
Chart 2 to the Customer filter, Chart 3 and the KPI cards to both.

## Installation
Requires **Python 3.10+** (Tkinter ships with the python.org installers; on Ubuntu: `sudo apt install python3-tk`).

```bash
git clone https://github.com/caipyuvrajtiwari-law/invoice-to-excel-dashboard.git
cd invoice-to-excel-dashboard
python -m venv venv
venv\Scripts\activate          # macOS / Linux: source venv/bin/activate
pip install -r requirements.txt
```

## Usage
**GUI**
```bash
python main.py
```
1. Choose the folder containing the PDF invoices (optionally tick *Include sub-folders*).
2. Confirm the output `.xlsx` name.
3. Click **Generate Dashboard**. The workbook opens when finished; use the yellow dropdowns on the *Dashboard* sheet.

**Command line**
```bash
python main.py --folder sample_data --out output/Sales.xlsx
python main.py --folder D:\Invoices --recursive --open
```

**Troubleshooting a new invoice layout**
```bash
python main.py --diagnose "path\to\invoice.pdf" > diagnose.txt
```
Shows the extracted text, detected tables and the fields found, which is what is needed to add a new layout.

## Workbook contents
| Sheet | Purpose |
|---|---|
| `Dashboard` | KPIs, filters, 3 charts, review watch-list, navigation links |
| `Invoice_Summary` | One row per invoice (Excel Table): net sales, GST, total, line-item check, status, flags, PDF link |
| `Customer_Summary` | One row per customer: invoices, net sales, GST, total, average, share %, first/last invoice, flagged count |
| `Line_Items` | One row per invoice line, linked back to its invoice |
| `Audit_Flags` | Every automatic finding with detail text |
| `Parse_Log` | Status of each PDF (parsed / warnings / failed) |
| `Chart_Data` | Helper tables feeding dropdowns and charts |

*Net sales = invoice subtotal / taxable value as printed (excluding GST).*

## Evaluation on the sample set
`python scripts/evaluate_samples.py` compares the automatic flags with `sample_data/anomaly_labels.csv`
(the labels are used only by this script, never by the app):

| Metric | Result |
|---|---|
| Intentional anomalies detected (recall) | **3 / 3 (100 %)** |
| Precision | 3 / 4 (75 %) |

The single false positive is the *first* invoice numbered ABCD-1002: a repeated number is flagged on
**both** invoices because the tool cannot know which one is the original. Flags are review prompts, not verdicts.

## Project structure
```
invoice-to-excel-dashboard/
├── main.py                      # entry point (GUI or CLI)
├── invoice_dashboard/
│   ├── invoice_parser.py        # PDF -> structured invoice (layout profiles are configured here)
│   ├── analytics.py             # validation checks, outlier test, aggregations
│   ├── excel_dashboard.py       # workbook, formulas, charts, styling
│   └── app.py                   # Tkinter GUI, CLI, --diagnose
├── tests/                       # pytest suite + GST layout fixture
├── sample_data/                 # 6 synthetic invoices + ground-truth labels
├── scripts/evaluate_samples.py  # precision / recall on the sample set
├── docs/                        # screenshot + sample output workbook
└── .github/workflows/tests.yml  # CI
```

## Testing
```bash
pip install -r requirements-dev.txt
pytest -q
```
Covers extraction on both layouts (including multi-item, discount, IGST-only and split-number cases), the
anomaly checks, the workbook structure (exactly three charts) and the error paths.

## Adapting to other invoices
Labels, currency patterns, date formats and the watermark size are in the `CONFIGURATION` block at the top of
`invoice_parser.py`. Currency symbol, colours and Top-N are at the top of `excel_dashboard.py`.

## Limitations
* Reads **text-based** PDFs only. Scanned images need OCR first (for example OCRmyPDF).
* Parsing is rule-based: an unseen layout needs a new profile (use `--diagnose`).
* Descriptions wrapped over several lines may be captured as the first line only (GST layout).
* The outlier test needs at least 5 invoices; it flags candidates, not errors.

## Possible extensions
OCR fallback · machine-learning anomaly detection (e.g. Isolation Forest) once enough labelled history exists ·
per-client layout profiles in a config file · Power BI export.

## Data and disclaimer
All invoices in `sample_data/` and the GST-layout test fixture are **fictional**: names, GSTINs and amounts are
invented. Do not commit real client invoices to a public repository.

## License
MIT. See [LICENSE](LICENSE).
