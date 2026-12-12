"""Explicit payment dates only; do not guess from the issue date."""
from datetime import date
from io import BytesIO
from unittest import TestCase

from pypdf import PdfWriter
from pypdf.generic import DictionaryObject, NameObject, DecodedStreamObject

from custom_components.unipol_move.invoice_documents import invoice_due_date


def make_pdf(text):
    writer = PdfWriter()
    page = writer.add_blank_page(width=595, height=842)
    font = DictionaryObject({NameObject('/Type'): NameObject('/Font'), NameObject('/Subtype'): NameObject('/Type1'), NameObject('/BaseFont'): NameObject('/Helvetica')})
    page[NameObject('/Resources')] = DictionaryObject({NameObject('/Font'): DictionaryObject({NameObject('/F1'): writer._add_object(font)})})
    stream = DecodedStreamObject()
    stream.set_data(('BT /F1 12 Tf 40 700 Td (' + text + ') Tj ET').encode('ascii'))
    page[NameObject('/Contents')] = writer._add_object(stream)
    buf = BytesIO()
    writer.write(buf)
    return buf.getvalue()


class TestDueDates(TestCase):
    def test_explicit_dates(self):
        for text in ['DATA SCAD. 2026-12-22', 'Data di scadenza: 22/12/2026', 'Scadenza pagamento 22.12.2026']:
            with self.subTest(text=text):
                self.assertEqual(invoice_due_date(make_pdf(text)), date(2026, 12, 22))

    def test_no_guessing(self):
        for text in ['Data fattura 2026-12-01', 'DATA SCAD. 2026-02-31', 'DATA SCAD. 2026-12-22 DATA SCAD. 2026-12-23', 'DATA SCAD.']:
            with self.subTest(text=text):
                self.assertIsNone(invoice_due_date(make_pdf(text)))
