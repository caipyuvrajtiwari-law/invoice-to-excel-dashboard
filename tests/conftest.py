import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


@pytest.fixture(scope="session")
def sample_dir():
    return ROOT / "sample_data"


@pytest.fixture(scope="session")
def gst_lines():
    """Extracted text of a GST 'Tax Invoice' (dummy data)."""
    return (ROOT / "tests" / "fixtures" / "gst_tax_invoice_layout.txt").read_text(encoding="utf-8").splitlines()
