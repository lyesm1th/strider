import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError

from core import connect, ingest, init
from edessb_details import enqueue_regions, regional_tick as tick, regional_status as status

LV = 'Львівська'
VL = 'Волинська'
NUM = 'ЛВ012260101123'
URL = 'https://e-construction.gov.ua/permits_doc_detail/123'


class RegionalTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.c = connect(Path(self.tmp.name)/'test.sqlite3')
        init(self.c)
        for number,region,code in [(NUM,LV,'12345678'),('ВЛ012260101123',VL,'23456789')]:
            ingest(self.c,'edessb',[dict(document_id=number,object_id=number,number=number,region=region,
                title='Склад',participants=[dict(name='ТОВ Тест',code=code,role='Замовник',entity_type='company')])])
    def tearDown(self):
        self.c.close()
        self.tmp.cleanup()
    def test_scope_identity_and_dedup(self):
        self.assertEqual(enqueue_regions(self.c,[LV])['queued'],1)
        self.assertEqual(enqueue_regions(self.c,[LV,LV])['queued'],1)
        self.assertEqual(status(self.c,[VL])['queued'],0)
        with patch('edessb_details.fetch',return_value={'url':URL,'companies':[
            {'code':'12345678','role':'Замовник','phones':['+380441234567']},
            {'code':'23456789','role':'Замовник','phones':['+380441234568']},
            {'code':None,'role':'Замовник','phones':['+380441234569']}],
            'people':[{'phone':'+380441234570'}]}) as fetch:
            self.assertTrue(tick(self.c))
            fetch.assert_called_once()
            self.assertEqual(fetch.call_args.args[0],NUM)
        self.assertEqual(enqueue_regions(self.c,[LV])['done'],1)
        self.assertEqual([tuple(r) for r in self.c.execute('SELECT kind,value,url FROM contacts')],
            [('phone','+380441234567',URL)])
        self.assertEqual(enqueue_regions(self.c,[VL])['queued'],1)
        self.assertFalse(tick(self.c))
    def test_limit_does_not_bypass(self):
        enqueue_regions(self.c,[LV,VL])
        with patch('edessb_details.fetch',side_effect=HTTPError(URL,429,'slow',{},None)) as fetch:
            self.assertTrue(tick(self.c))
            self.assertFalse(tick(self.c))
            fetch.assert_called_once()
        s=status(self.c,[LV,VL])
        self.assertEqual(s['queued'],2)
        self.assertTrue(s['retry_at'])
        self.assertEqual(s['error'],'Портал обмежив запити')
    def test_empty_and_invalid(self):
        self.assertEqual(enqueue_regions(self.c,[])['queued'],0)
        with self.assertRaises(ValueError):enqueue_regions(self.c,['unknown'])
