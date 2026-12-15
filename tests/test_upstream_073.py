from datetime import date
from unittest import IsolatedAsyncioTestCase, TestCase
from unittest.mock import AsyncMock, MagicMock, patch
from custom_components.unipol_move import api
from custom_components.unipol_move.coordinator import UnipolMoveData
from custom_components.unipol_move.sensor import _inv_attrs

class TestUpstreamPagination(IsolatedAsyncioTestCase):
    async def test_v7_page_numbers_and_dedup(self):
        client = api.UnipolMoveApi(MagicMock(), 'test', 'test', 'TEST')
        client._logged_in = True
        a, b, c = ({'id': i} for i in range(3))
        client._get_movements_page = AsyncMock(side_effect=[{'listaMovimenti':[a,b]}, {'listaMovimenti':[b,c]}, {'listaMovimenti':[]}])
        with patch.object(api, 'PAGE_SIZE', 2):
            rows, _ = await client.fetch_movements()
        self.assertEqual(rows,[a,b,c])
        self.assertEqual([x.args[0] for x in client._get_movements_page.await_args_list],[1,2,3])

class TestUpstreamCategories(TestCase):
    def test_split_and_original_metadata(self):
        toll = api.normalize_movement({'tipologia':'PA','importo':4,'numeroFattura':'123','dataUscita':'2026-12-01','inizioTratta':'A','fineTratta':'B'})
        park = api.normalize_movement({'tipologia':'PARKINGS','importo':3,'numeroFattura':'123','dataUscita':'2026-12-01','nomeStruttura':'Garage'})
        self.assertEqual(park['categoria'],'parcheggio')
        self.assertEqual(park['tratta'],'Garage')
        data = UnipolMoveData(movements=[toll,park],today=date(2026,12,15),official=[{'numero':'123','totale':9,'competenza':'2026-12','data':date(2026,12,2),'id_documento':'doc','scadenza':'2026-12-22'}])
        invoice=data.invoices()[0]
        self.assertEqual((invoice['pedaggi'],invoice['parcheggi'],invoice['costi_fissi'],invoice['soste']),(4,3,2,1))
        attrs=_inv_attrs(invoice)
        self.assertTrue(attrs['pdf_disponibile'])
        self.assertEqual(attrs['scadenza'],'2026-12-22')
