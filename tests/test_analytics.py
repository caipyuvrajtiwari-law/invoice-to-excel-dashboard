from invoice_dashboard.analytics import build_rows
from invoice_dashboard.invoice_parser import Invoice, parse_folder, parse_invoice_lines


def test_sample_flags(sample_dir):
    rows = build_rows(parse_folder(sample_dir))
    flags = {(r.inv.file_name, f.kind) for r in rows for f in r.flags}
    assert ("invoice_03_ABCD-1003.pdf", "Line items do not match subtotal") in flags
    assert ("invoice_04_ABCD-1004.pdf", "High-value outlier") in flags
    assert ("invoice_06_ABCD-1002.pdf", "Duplicate invoice number") in flags
    clean = {"invoice_01_ABCD-1001.pdf", "invoice_05_ABCD-1005.pdf"}
    assert not any(r.flags for r in rows if r.inv.file_name in clean)


def test_round_off_is_not_flagged(gst_lines):
    inv = parse_invoice_lines(gst_lines, Invoice("g.pdf", "g.pdf", file_hash="x"))
    assert [f.kind for f in build_rows([inv])[0].flags] == []
