import pytest

from invoice_dashboard.invoice_parser import Invoice, parse_folder, parse_invoice_lines


def _parse(lines):
    inv = Invoice("t.pdf", "t.pdf")
    return parse_invoice_lines(lines, inv)


def test_sample_invoices_all_parsed(sample_dir):
    invs = parse_folder(sample_dir)
    assert len(invs) == 6
    assert all(not i.failed and not i.warnings for i in invs)
    by_file = {i.file_name: i for i in invs}
    chair = by_file["invoice_02_ABCD-1002.pdf"]
    assert (chair.invoice_no, chair.customer) == ("ABCD-1002", "Greenfield Office Co.")
    assert (chair.subtotal, chair.tax_amount, chair.total) == (37200.0, 6696.0, 43896.0)
    assert [i.description for i in chair.items] == ["Ergonomic desk chair", "Desk lamp"]  # watermark letters removed


def test_gst_tax_invoice_layout(gst_lines):
    inv = _parse(gst_lines)
    assert inv.invoice_no == "ABCD/26-27/0011732"
    assert inv.customer == "XYZ Limited"
    assert inv.customer_state == "Uttar Pradesh"
    assert (inv.subtotal, inv.tax_amount, inv.round_off, inv.total) == (9780.0, 1760.4, -0.4, 11540.0)
    assert inv.tax_rate == 18.0 and inv.tax_label == "CGST 9% + SGST 9%"
    assert len(inv.items) == 1 and inv.items[0].amount == 9780.0
    assert inv.warnings == []


def test_gst_multi_item_with_discount(gst_lines):
    lines = list(gst_lines)
    i = next(k for k, l in enumerate(lines) if l.startswith("1 9967"))
    lines[i:i + 2] = [
        "1 9967 Rental Service Charges 10,000.00 500.00 9,500.00 9% 855.00 9% 855.00 0% - 11,210.00",
        "2 9968 Storage Fees 2,000.00 2,000.00 9% 180.00 9% 180.00 0% - 2,360.00",
        "Round Off 0.00",
    ]
    j = next(k for k, l in enumerate(lines) if l.startswith("Total 9,780"))
    lines[j] = "Total 12,000.00 500.00 11,500.00 1,035.00 1,035.00 - 13,570.00"
    inv = _parse(lines)
    assert [x.amount for x in inv.items] == [9500.0, 2000.0]
    assert (inv.subtotal, inv.tax_amount, inv.total) == (11500.0, 2070.0, 13570.0)


def test_gst_igst_only(gst_lines):
    lines = [l for l in gst_lines if not l.startswith("Round Off")]
    i = next(k for k, l in enumerate(lines) if l.startswith("1 9967"))
    lines[i] = "1 9967 Rental Service Charges 9,780.00 9,780.00 0% - 0% - 18% 1,760.40 11,540.40"
    j = next(k for k, l in enumerate(lines) if l.startswith("Total 9,780"))
    lines[j] = "Total 9,780.00 - 9,780.00 - - 1,760.40 11,540.40"
    inv = _parse(lines)
    assert (inv.subtotal, inv.tax_amount, inv.total) == (9780.0, 1760.4, 11540.4)
    assert inv.tax_label == "IGST 18%"


def test_split_number_is_repaired(gst_lines):
    lines = [l.replace("9,780.00", "9 ,780.00") for l in gst_lines]
    assert _parse(lines).subtotal == 9780.0
