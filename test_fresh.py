import datetime as dt
import tempfile
import unittest
from pathlib import Path
from urllib.error import HTTPError
from core import connect,ingest,init,today
from edessb import CATALOG
from edessb_details import BASE,fresh_request,fresh_status,fresh_tick,live_url,parse_live_list
from app import map_results,query

N='ІУ051261202305'
P='/document_detail/doc_id=12345/optype=100'
URL=BASE.rstrip('/')+P
DATE=today()
STATUS='Повернуто на доопрацювання'
LIST=f'<a class="opendata__link" href="{P}"><h3 class="opendata__name">{N}</h3></a>'
def field(k,v):
    return f'<div class="object-info-item"><div class="object-info_left"><span>{k}</span></div><div class="object-info_right"><span><b>{v}</b></span></div></div>'
DETAIL=('<h3 id="description_info" class="object-title">Основна інформація</h3>'
        +field('Реєстраційний номер в ЄДЕССБ',N)
        +field('Тип','Повідомлення про початок виконання будівельних робіт')
        +field('Статус документу',STATUS)
        +field('Назва об’єкта','Випробувальний склад')
        +field('Дата реєстрації в ЄДЕССБ',dt.date.fromisoformat(DATE).strftime('%d.%m.%Y'))
        +'<h3 id="object_loc" class="object-title">Адреса об’єкта</h3>'
        +field('Адреса','Львівська обл., Тестова вулиця')
        +field('Номер будинку','1'))

class FreshTest(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory();self.addCleanup(t.cleanup)
        self.c=connect(Path(t.name)/'unit.sqlite3');self.addCleanup(self.c.close)
        init(self.c)
    def test_realistic_public_list_and_detail_dedup_then_archive_enrichment(self):
        c=self.c
        calls=[]
        def read(url):
            calls.append(url);return DETAIL if url==URL else LIST
        fresh_request(c,'portal',DATE,DATE)
        for _ in range(3):self.assertTrue(fresh_tick(c,read))
        self.assertEqual(calls,[live_url(DATE,DATE),URL])
        s=fresh_status(c,'portal')
        self.assertEqual((s['state'],s['discovered']),('done',1))
        self.assertEqual(c.execute('SELECT state FROM documents').fetchone()[0],STATUS)
        self.assertEqual(tuple(c.execute('SELECT region,lat,stage FROM objects').fetchone()),('Львівська',None,'Невідомо'))
        fresh_request(c,'portal',DATE,DATE)
        for _ in range(2):fresh_tick(c,read)
        self.assertEqual(calls[-1],live_url(DATE,DATE))
        self.assertEqual(fresh_status(c,'portal')['discovered'],0)
        payload={'document_id':N,'object_id':'permit:'+N,'number':N,'title':'Офіційний склад','issued':DATE,'modified':DATE,'lat':50,'lon':24,'url':CATALOG}
        self.assertEqual(ingest(c,'edessb',[payload])['objects'],0)
        self.assertEqual(tuple(c.execute('SELECT title,lat FROM objects').fetchone()),('Офіційний склад',50.0))
        self.assertEqual(map_results(c,{'feed':['portal'],'viewport':['44,22,53,41']},{'id':1,'role':'admin'})['mapped'],1)
    def test_refuses_unknown_markup_and_external_detail_links(self):
        for payload in ('<html>Access denied</html>',LIST.replace(P,'https://example.com'+P)):
            with self.assertRaises(ValueError):parse_live_list(payload)
        self.assertEqual(parse_live_list('<p>0 записів</p>'),([],False))
    def test_repeat_page_and_block_leave_visible_failure(self):
        c=self.c
        fresh_request(c,'portal',DATE,DATE)
        fresh_tick(c,lambda _:LIST+'<a aria-label="Next" filter-user="page=2#page_limit="></a>')
        fresh_tick(c,lambda _:DETAIL)
        fresh_tick(c,lambda _:None)
        fresh_tick(c,lambda _:LIST)
        self.assertIn('ту саму сторінку',fresh_status(c,'portal')['error'])
        fresh_request(c,'portal',DATE,DATE,True)
        def bad(url):raise HTTPError(url,503,'Unavailable',{},None)
        fresh_tick(c,bad)
        s=fresh_status(c,'portal')
        self.assertEqual((s['page'],s['error']),(2,'Джерело відповіло HTTP 503'))
