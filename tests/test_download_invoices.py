"""Archiviazione delle fatture originali, senza contattare UnipolMove."""
import tempfile
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock

from custom_components.unipol_move import invoice_archive
from custom_components.unipol_move.api import UnipolMoveApiError

PDF = b"%PDF-1.4\nexample\n%%EOF"


class FakeHass:
    def __init__(self, media):
        self.config = SimpleNamespace(media_dirs={"local": media}, path=lambda *p: media)

    async def async_add_executor_job(self, func, *args):
        return func(*args)


def coordinator(invoices, pdf=AsyncMock(return_value=PDF)):
    api = SimpleNamespace(contract_id="C1", get_invoice_pdf=pdf)
    return SimpleNamespace(api=api, data=SimpleNamespace(official=invoices))


INVOICES = [
    {"numero": "A1", "data": date(2026, 3, 1), "id_documento": "d1"},
    {"numero": "B/2", "data": date(2025, 12, 1), "id_documento": "d2"},
    {"numero": "C3", "data": date(2026, 4, 1), "id_documento": None},
]


class TestArchive(IsolatedAsyncioTestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.hass = FakeHass(self.tmp.name)
        self.root = Path(self.tmp.name) / "unipol_move" / "fatture" / "C1"

    def tearDown(self):
        self.tmp.cleanup()

    async def test_saves_missing_then_skips(self):
        counts = {"saved": 0, "present": 0, "failed": 0}
        coord = coordinator(INVOICES)
        self.assertTrue(await invoice_archive.async_archive_invoices(self.hass, coord, "", counts))
        self.assertEqual(counts, {"saved": 2, "present": 0, "failed": 0})
        self.assertEqual((self.root / "2026" / "UnipolMove_Fattura_A1.pdf").read_bytes(), PDF)
        self.assertTrue((self.root / "2025" / "UnipolMove_Fattura_B_2.pdf").is_file())
        counts = {"saved": 0, "present": 0, "failed": 0}
        await invoice_archive.async_archive_invoices(self.hass, coord, "", counts)
        self.assertEqual(counts, {"saved": 0, "present": 2, "failed": 0})
        self.assertEqual(coord.api.get_invoice_pdf.await_count, 2)

    async def test_single_number_and_unknown(self):
        counts = {"saved": 0, "present": 0, "failed": 0}
        coord = coordinator(INVOICES)
        self.assertTrue(await invoice_archive.async_archive_invoices(self.hass, coord, "A1", counts))
        self.assertEqual(counts["saved"], 1)
        self.assertFalse(await invoice_archive.async_archive_invoices(self.hass, coord, "C3", counts))
        self.assertFalse(await invoice_archive.async_archive_invoices(self.hass, coord, "ZZ", counts))

    async def test_portal_error_counts_failed_without_partial_file(self):
        counts = {"saved": 0, "present": 0, "failed": 0}
        coord = coordinator(INVOICES[:1], AsyncMock(side_effect=UnipolMoveApiError("HTTP 500")))
        await invoice_archive.async_archive_invoices(self.hass, coord, "", counts)
        self.assertEqual(counts, {"saved": 0, "present": 0, "failed": 1})
        self.assertFalse(any(self.root.rglob("*")) if self.root.exists() else False)
