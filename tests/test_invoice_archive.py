"""Archive tests: deduplicate without portal requests or unsafe fallback writes."""
import asyncio
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase, TestCase
from unittest.mock import AsyncMock

from homeassistant.exceptions import HomeAssistantError

from custom_components.unipol_move import invoice_archive as arch
from test_due_dates import make_pdf

PDF = make_pdf('DATA SCAD. 2026-12-22')
INVOICE = {'numero':'123', 'id_documento':'doc', 'data':date(2026,12,1), 'scadenza':'2026-12-22'}

class TestArchive(TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name).resolve()
        self.root = self.base / 'archive'
        self.root.mkdir()
        (self.root / '.ha-invoice-archive').write_text('unipol_move')

    def test_create_once(self):
        root = arch.archive_root(str(self.root), [str(self.base)])
        path = arch.archive_path(root, 'P123', INVOICE)
        self.assertIsNone(arch.read_pdf(root,path))
        self.assertTrue(arch.save_pdf(root,path,PDF))
        changed = make_pdf('DATA SCAD. 2026-12-23')
        self.assertFalse(arch.save_pdf(root,path,changed))
        self.assertEqual(arch.read_pdf(root,path),PDF)

    def test_missing_mount_and_outside_directory(self):
        path = arch.archive_path(self.root,'P123',INVOICE)
        (self.root / '.ha-invoice-archive').unlink()
        with self.assertRaises((ValueError,OSError)):
            arch.save_pdf(self.root,path,PDF)
        self.assertFalse(path.exists())
        with self.assertRaises((ValueError,OSError)):
            arch.archive_root(str(self.root),[str(self.base)])
        with self.assertRaises((ValueError,OSError)):
            arch.archive_root(str(self.base),[str(self.base)])

    def test_bad_existing_file_is_not_overwritten(self):
        path=arch.archive_path(self.root,'P123',INVOICE)
        path.parent.mkdir(parents=True)
        path.write_bytes(b'partial')
        with self.assertRaises(ValueError):
            arch.read_pdf(self.root,path)
        with self.assertRaises(ValueError):
            arch.save_pdf(self.root,path,PDF)
        self.assertEqual(path.read_bytes(),b'partial')

    def test_symlink_rejected(self):
        (self.root/'P123').symlink_to(self.base,target_is_directory=True)
        with self.assertRaises(ValueError):
            arch.archive_path(self.root,'P123',INVOICE)

class TestArchiveService(IsolatedAsyncioTestCase):
    async def test_repeat_and_missing_mount(self):
        with TemporaryDirectory() as temp:
            base=Path(temp).resolve();root=base/'archive';root.mkdir()
            marker=root/'.ha-invoice-archive';marker.write_text('unipol_move')
            async def run(func,*args): return func(*args)
            hass=SimpleNamespace(config=SimpleNamespace(media_dirs={'local':str(base)}),async_add_executor_job=run)
            coord=SimpleNamespace(invoice_archive_lock=asyncio.Lock(),data=SimpleNamespace(official=[dict(INVOICE)]),api=SimpleNamespace(contract_id='P123'),async_get_invoice_document=AsyncMock(return_value=PDF),async_read_document_metadata=AsyncMock())
            first=await arch.async_archive_invoices(hass,coord,str(root),None)
            second=await arch.async_archive_invoices(hass,coord,str(root),None)
            self.assertEqual((first['saved'],second['present']),(1,1))
            coord.async_get_invoice_document.assert_awaited_once()
            coord.async_read_document_metadata.assert_awaited_once()
            marker.unlink()
            with self.assertRaises(HomeAssistantError):
                await arch.async_archive_invoices(hass,coord,str(root),None)
            coord.async_get_invoice_document.assert_awaited_once()

    async def test_report_archive_is_optional_and_idempotent(self):
        with TemporaryDirectory() as temp:
            base=Path(temp).resolve();root=base/'archive';root.mkdir()
            (root/'.ha-invoice-archive').write_text('unipol_move')
            async def run(func,*args): return func(*args)
            hass=SimpleNamespace(config=SimpleNamespace(media_dirs={'local':str(base)}),async_add_executor_job=run)
            toll={'numero':'123','transiti':0,'movimenti':2,'soste':2}
            no_toll=dict(INVOICE,numero='456',id_documento='doc2')
            raw=[{'test_movement':1},{'test_movement':2}]
            history=SimpleNamespace(official=[dict(INVOICE),no_toll],invoices=lambda:[toll,{'numero':'456','transiti':0},{'numero':'da_addebitare','transiti':1}],raw_for_invoice=lambda n:raw if n=='123' else [])
            coord=SimpleNamespace(invoice_archive_lock=asyncio.Lock(),data=history,api=SimpleNamespace(contract_id='P123'),async_get_invoice_document=AsyncMock(return_value=PDF),async_read_document_metadata=AsyncMock(),async_get_report_document=AsyncMock(return_value=PDF))
            first=await arch.async_archive_invoices(hass,coord,str(root),None)
            self.assertNotIn('reports',first)
            coord.async_get_report_document.assert_not_awaited()
            second=await arch.async_archive_invoices(hass,coord,str(root),None,True)
            self.assertEqual(second['reports'],{'saved':1,'present':0,'failed':0,'skipped':1})
            coord.async_get_report_document.assert_awaited_once_with(raw)
            report=arch.archive_path(root,'P123',INVOICE,report=True)
            self.assertEqual(report.relative_to(root).parts[:3],('Rendiconti','P123','2026'))
            self.assertEqual(report.read_bytes(),PDF)
            self.assertEqual(len(list(root.rglob('*.pdf'))),3)
            # Aging out of portal history must not cause another download or a deletion.
            history.invoices=lambda:[]
            history.raw_for_invoice=lambda n:[]
            third=await arch.async_archive_invoices(hass,coord,str(root),None,True)
            self.assertEqual(third['reports'],{'saved':0,'present':1,'failed':0,'skipped':1})
            coord.async_get_report_document.assert_awaited_once()
            self.assertEqual(report.read_bytes(),PDF)
            # A missing mount must fail before contacting the portal.
            (root/'.ha-invoice-archive').unlink()
            with self.assertRaises(HomeAssistantError):
                await arch.async_archive_invoices(hass,coord,str(root),None,True)
            coord.async_get_report_document.assert_awaited_once()
