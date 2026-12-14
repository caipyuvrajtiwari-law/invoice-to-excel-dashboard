import zipfile

import openpyxl
import pytest

from invoice_dashboard.app import run_pipeline


def test_workbook_structure(sample_dir, tmp_path):
    out = tmp_path / "dash.xlsx"
    stats = run_pipeline(str(sample_dir), str(out), log=lambda m: None)
    assert stats["invoices"] == 6 and stats["customers"] == 6 and stats["line_items"] == 9
    wb = openpyxl.load_workbook(out)
    assert wb.sheetnames == ["Dashboard", "Invoice_Summary", "Customer_Summary", "Line_Items",
                             "Audit_Flags", "Parse_Log", "Chart_Data"]
    with zipfile.ZipFile(out) as z:                       # exactly three charts
        assert len([n for n in z.namelist() if n.startswith("xl/charts/chart")]) == 3


def test_empty_folder_error(tmp_path):
    with pytest.raises(FileNotFoundError):
        run_pipeline(str(tmp_path), str(tmp_path / "o.xlsx"), log=lambda m: None)


def test_unreadable_pdfs_stop_with_message(tmp_path):
    (tmp_path / "a.pdf").write_text("not a pdf")
    with pytest.raises(ValueError, match="could not be read"):
        run_pipeline(str(tmp_path), str(tmp_path / "o.xlsx"), log=lambda m: None)
