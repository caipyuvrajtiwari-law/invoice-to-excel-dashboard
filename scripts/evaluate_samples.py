"""Compare the app's automatic flags with the ground-truth labels in sample_data/anomaly_labels.csv.

Usage:  python scripts/evaluate_samples.py
The labels are used ONLY here, never by the app itself.
"""
import csv
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from invoice_dashboard.analytics import build_rows          # noqa: E402
from invoice_dashboard.invoice_parser import parse_folder    # noqa: E402

data = ROOT / "sample_data"
truth = {r["file_name"]: r["label"] == "anomaly" for r in csv.DictReader(open(data / "anomaly_labels.csv", encoding="utf-8"))}
rows = build_rows(parse_folder(data))
pred = {r.inv.file_name: bool(r.flags) for r in rows}

tp = sum(truth[f] and pred[f] for f in truth)
fp = sum(not truth[f] and pred[f] for f in truth)
fn = sum(truth[f] and not pred[f] for f in truth)
tn = sum(not truth[f] and not pred[f] for f in truth)
print(f"{'file':32} {'label':8} {'flagged':8} reasons")
for r in rows:
    f = r.inv.file_name
    print(f"{f:32} {'anomaly' if truth[f] else 'normal':8} {str(pred[f]):8} {r.flag_text}")
print(f"\nTP={tp} FP={fp} FN={fn} TN={tn}")
print(f"Recall    = {tp / (tp + fn):.0%}" if tp + fn else "Recall n/a")
print(f"Precision = {tp / (tp + fp):.0%}" if tp + fp else "Precision n/a")
print("Note: a repeated invoice number flags BOTH invoices that share it, so the first copy counts as a false positive.")
