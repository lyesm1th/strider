import datetime as dt
import gzip
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
from core import connect, init, ingest, today, now
from edessb_details import BASE, oblast_url, sweep_request, sweep_status, sweep_tick
from worker import live_schedule

LV='Львівська'
VO='Волинська'
DAY=today()
def num(i):
    return 'ІУ0512612'+f'{i:05d}'
def detail_url(i):
    return BASE+f'document_detail/doc_id={i}/optype=100'
def listing(ids,next=False):
    rows=''.join(f'<a class="opendata__link" href="{detail_url(i)}"><h3 class="opendata__name">{num(i)}</h3></a>' for i in ids)
    return (rows or '<p>Нічого не знайдено</p>')+('<a aria-label="Next" filter-user="page=2#page_limit="></a>' if next else '')
def detail(i,region=LV):
    def field(a,b):return f'<div class="object-info-item"><div class="object-info_left">{a}</div><div class="object-info_right">{b}</div></div>'
    return (field('Реєстраційний номер в ЄДЕССБ',num(i))
            +field('Тип','Повідомлення про початок виконання будівельних робіт')+field('Назва об’єкта','Склад')
            +field('Дата реєстрації в ЄДЕССБ',dt.date.fromisoformat(DAY).strftime('%d.%m.%Y'))
            +'<h3 id="object_loc" class="object-title">Адреса</h3>'+field('Адреса',region+' обл., Тест, будинок 1'))

class SweepTest(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name);self.c=connect(self.root/'test.sqlite3');self.addCleanup(self.c.close)
        init(self.c)
    def seed(self,ids,region=LV,day=DAY):
        ingest(self.c,'edessb',[{'document_id':num(i),'object_id':'permit:'+num(i),'number':num(i),
                              'title':'Known','region':region,'issued':day} for i in ids])
    def execute(self,remote):
        requests=[]
        def reader(url):requests.append(url);return remote[url]
        for _ in range(40):
            if sweep_status(self.c)['job']['state'] in ('report','paused'):break
            old=len(requests);sweep_tick(self.c,reader)
            self.assertLessEqual(len(requests)-old,1)
        else:self.fail('scanner did not stop')
        return requests
    def test_stops_after_eight_unique_known_within_area_and_writes_live_report(self):
        self.seed(range(1,10))
        sweep_request(self.c,[LV,VO],DAY,DAY)
        requests=self.execute({oblast_url(LV,DAY):listing(range(1,6),True),
             oblast_url(LV,DAY,2):listing([5,6,7,8,90]),oblast_url(VO,DAY):listing([100]),
             detail_url(100):detail(100,VO)})
        self.assertNotIn(detail_url(90),requests)
        job=sweep_status(self.c)['job']
        self.assertEqual([(a['state'],a['known'],a['new']) for a in job['areas']],[('overlap',8,0),('exhausted',0,1)])
        with patch('worker.DB',self.root/'test.sqlite3'),patch('worker.reports_dir',return_value=self.root/'reports'):
            live_schedule(self.c,False)
        r=self.c.execute('SELECT count,filename FROM national_reports').fetchone()
        self.assertEqual(r['count'],1)
        with gzip.open(self.root/'reports'/r['filename'],'rt',encoding='utf-8') as f:
            head,row=map(json.loads,f)
        self.assertEqual(head['scope'],[LV,VO])
        self.assertEqual(head['feed'],'public-live')
        self.assertEqual(row['official_id'],'permit:'+num(100))
    def test_new_and_cross_region_reset_streak_so_later_new_is_imported(self):
        self.seed(range(1,14));self.seed([20],VO)
        sweep_request(self.c,[LV],DAY,DAY)
        req=self.execute({oblast_url(LV,DAY):listing([1,2,3,4,40,5,6,7,20,8,9,10,11,12,13,41]),
                          detail_url(40):detail(40),detail_url(41):detail(41)})
        self.assertIn(detail_url(41),req)
        a=sweep_status(self.c)['job']['areas'][0]
        self.assertEqual((a['state'],a['new'],a['other']),('exhausted',2,1))
    def test_full_mode_and_newest_date_buckets(self):
        self.seed(range(1,10))
        first=(dt.date.fromisoformat(DAY)-dt.timedelta(days=1)).isoformat()
        sweep_request(self.c,[LV],first,DAY,exhaustive=True)
        req=self.execute({oblast_url(LV,DAY):listing([*range(1,10),90]),detail_url(90):detail(90),
                          oblast_url(LV,first):listing([])})
        self.assertEqual(req,[oblast_url(LV,DAY),detail_url(90),oblast_url(LV,first)])
    def test_remote_denial_keeps_cursor_and_is_not_success(self):
        sweep_request(self.c,[VO],DAY,DAY)
        def unavailable(url):raise HTTPError(url,403,'Forbidden',{},None)
        sweep_tick(self.c,unavailable)
        p=sweep_status(self.c)
        self.assertEqual((p['job']['state'],p['job']['areas'][0]['page'],p['last_full']),('paused',1,None))
        self.assertIn('403',p['job']['error'])
        sweep_request(self.c,resume=True)
        self.assertEqual(sweep_status(self.c)['job']['state'],'queued')
    def test_default_live_window_is_exactly_thirty_dates_despite_old_archive(self):
        stamp=now()
        cur=self.c.execute("INSERT INTO registry_runs(regions,state,requested,updated,kind) VALUES('[]','done',?,?,'archive')",(stamp,stamp))
        self.c.execute("INSERT INTO national_reports VALUES(?,?,?,?,?,?,?)",
                       (cur.lastrowid,stamp,DAY[:7],'older.gz','',0,'{"from":"2025-01-01","to":"2025-11-01"}'))
        self.c.commit()
        j=sweep_request(self.c,[LV])['job']
        self.assertEqual(j['last'],DAY)
        self.assertEqual((dt.date.fromisoformat(j['last'])-dt.date.fromisoformat(j['first'])).days,29)

    def test_schedule_anchor_keeps_monthly_check_on_live_source(self):
        with patch('worker.DB',self.root/'test.sqlite3'),patch('edessb_details.sweep_tick',return_value=False):
            live_schedule(self.c,True)
            self.assertIsNone(sweep_status(self.c)['job'])
            previous=(dt.datetime.fromisoformat(now())-dt.timedelta(days=31)).isoformat()
            self.c.execute("UPDATE live_schedule_anchor SET started=?",(previous,));self.c.commit()
            live_schedule(self.c,True)
        self.assertTrue(sweep_status(self.c)['job']['full'])
        self.assertEqual(self.c.execute('SELECT count(*) FROM registry_runs').fetchone()[0],0)


    def test_summary_only_permit_is_deferred_and_not_created(self):
        from edessb_details import _card_probe
        def field(a,b):
            return f'<div class="object-info-item"><div class="object-info_left">{a}</div><div class="object-info_right">{b}</div></div>'
        html=''.join(field(a,b) for a,b in [('Тип документу','Дозвільний документ'),('Реєстраційний номер в ЄДЕССБ',num(1)),('Версія документу','№1'),('Статус реєстрації','Зареєстровано')])
        row, problem=_card_probe(lambda _:html,num(1),detail_url(1),DAY,LV)
        self.assertIsNone(row)
        self.assertEqual(problem[0],'public_summary')
        self.assertFalse(problem[2])
        sweep_request(self.c,[LV],DAY,DAY)
        remote={oblast_url(LV,DAY):listing([1]),detail_url(1):html}
        for _ in range(2):sweep_tick(self.c,remote.__getitem__)
        self.assertEqual(sweep_status(self.c)['job']['areas'][0]['deferred'],1)
        self.execute(remote)
        self.assertEqual(sweep_status(self.c)['job']['areas'][0]['unresolved'],1)
        self.assertEqual(self.c.execute('SELECT count(*) FROM objects').fetchone()[0],0)
