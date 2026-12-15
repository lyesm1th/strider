import datetime as dt
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError,URLError

from core import connect,init,ingest,now
from edessb_details import oblast_url,sweep_failure,sweep_issue_action,sweep_issue_list,sweep_request,sweep_status,sweep_tick
from test_sweep import DAY,LV,VO,num,detail_url,listing,detail

class SweepRetryTest(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory();self.addCleanup(temp.cleanup)
        self.path=Path(temp.name)/'retry.sqlite3';self.c=connect(self.path);init(self.c)
        self.addCleanup(self.c.close)
        ingest(self.c,'edessb',[dict(document_id=num(n),object_id='permit:'+num(n),title='Known',region=LV,issued=DAY) for n in range(1,9)])
        self.c.execute("INSERT INTO users(id,name,role) VALUES(1,'admin','admin')");self.c.commit()
        self.anchor=dt.datetime.fromisoformat(now())+dt.timedelta(minutes=2)
        self.time=0
        p=patch('edessb_details.now',side_effect=lambda:(self.anchor+dt.timedelta(seconds=self.time)).isoformat())
        p.start();self.addCleanup(p.stop)
    def test_5_10_15_seconds_restart_tail_and_manual_assignment(self):
        c=self.c;sweep_request(c,[LV,VO],DAY,DAY)
        events=[];attempts={}
        def load(url):
            events.append((self.time,url))
            if url==oblast_url(LV,DAY):return listing([101,102,*range(1,9),99])
            if url==oblast_url(VO,DAY):return listing([])
            n=101 if url==detail_url(101) else 102
            attempts[n]=attempts.get(n,0)+1
            if n==101 or attempts[n]<5:
                raise URLError(TimeoutError('injected'))
            return detail(102)
        sweep_tick(c,load);sweep_tick(c,load)
        for t in (4,5,14,15,29,30):
            self.time=t
            old_count=len(events)
            # A new connection proves timers survive restart, not just one process loop.
            with self.subTest(seconds=t):
                with __import__('contextlib').closing(connect(self.path)) as alternate:
                    sweep_tick(alternate,load)
                self.assertEqual(len(events)-old_count,0 if t in (4,14,29) else 1)
        self.assertEqual([t for t,url in events if url==detail_url(101)],[0,5,15,30])
        row=sweep_issue_list(c)['items'][0]
        self.assertEqual((row['state'],row['attempts']),('deferred',4))
        for t in (31,36,46,61,62,63,64,65):
            self.time=t;sweep_tick(c,load)
        self.assertIn((62,detail_url(101)),events)
        self.assertIn((63,detail_url(102)),events)
        self.assertIn((64,oblast_url(VO,DAY)),events)
        self.assertNotIn(detail_url(99),[url for _,url in events])
        job=sweep_status(c)['job']
        self.assertEqual([(a['state'],a['unresolved'],a['new']) for a in job['areas']],[('overlap',1,1),('exhausted',0,0)])
        row=sweep_issue_list(c)['items'][0]
        self.assertEqual((row['state'],row['attempts'],row['error_kind']),('manual',5,'timeout'))
        result=sweep_issue_action(c,{'id':1,'role':'admin'},{'id':row['id'],'action':'assign','region':VO,
                                                            'title':'Звірений об’єкт','address':'Перевірена адреса'})
        self.assertEqual(result['item']['state'],'resolved')
        oid=result['item']['object_id']
        self.assertEqual(tuple(c.execute('SELECT region,lat,lon FROM objects WHERE id=?',(oid,)).fetchone()),(VO,None,None))
        self.assertFalse(sweep_issue_list(c)['items'])
    def test_repeated_short_cards_pause_and_resume_without_skipping_next_card(self):
        c=self.c;sweep_request(c,[LV],DAY,DAY)
        calls=[]
        def load(url):
            calls.append(url)
            if url==oblast_url(LV,DAY):return listing([111,112,113,114])
            if url==detail_url(114):return detail(114)
            return '<div>unexpected layout</div>'
        for _ in range(8):sweep_tick(c,load)
        j=sweep_status(c)['job']
        self.assertEqual((j['state'],j['areas'][0]['deferred']),('paused',3))
        self.assertIn('Три картки поспіль',j['error'])
        self.assertNotIn(detail_url(114),calls)
        sweep_request(c,resume=True)
        sweep_tick(c,load)
        self.assertIn(detail_url(114),calls)
        self.assertEqual(sweep_status(c)['job']['areas'][0]['new'],1)

    def test_valid_short_cards_do_not_pause_or_fake_map_positions(self):
        c=self.c;sweep_request(c,[LV],DAY,DAY)
        def short(n):
            return ''.join(f'<div class="object-info-item"><div class="object-info_left">{k}</div><div class="object-info_right">{v}</div></div>'
                           for k,v in [('Тип документу','Дозвільний документ'),('Реєстраційний номер в ЄДЕССБ',num(n)),('Версія документу','№1'),('Статус реєстрації','Зареєстровано')])
        remote={oblast_url(LV,DAY):listing([111,112,113,115,114]),detail_url(114):detail(114)}
        remote.update({detail_url(i):short(i) for i in (111,112,113)})
        remote[detail_url(115)]=detail(115).replace('Адреса</div>','Індекс</div>').replace(f'{LV} обл., Тест, будинок 1','12345')
        for _ in range(17):sweep_tick(c,remote.__getitem__)
        j=sweep_status(c)['job']
        self.assertEqual((j['state'],j['areas'][0]['new'],j['areas'][0]['unresolved']),('report',1,4))
        o=c.execute('SELECT lat,lon FROM objects WHERE official_id=?',('permit:'+num(114),)).fetchone()
        self.assertEqual(tuple(o),(None,None))
        self.assertEqual(c.execute('SELECT count(*) FROM objects').fetchone()[0],9)

    def test_legacy_short_pause_unblocks_without_losing_cursor_or_queue(self):
        from edessb_details import _PUBLIC_INCOMPLETE_PAUSES
        c=self.c;sweep_request(c,[LV],DAY,DAY)
        remote={oblast_url(LV,DAY):listing([111,114]),detail_url(111):'<div>broken</div>',detail_url(114):detail(114)}
        for _ in range(2):sweep_tick(c,remote.__getitem__)
        c.execute("UPDATE live_sweeps SET state='paused',error=?,hold_kind=NULL,retry_after=NULL",(_PUBLIC_INCOMPLETE_PAUSES[0],));c.commit()
        loading=[]
        def load(url):loading.append(url);return remote[url]
        sweep_tick(c,load)
        j=sweep_status(c)['job']
        self.assertEqual(loading,[detail_url(114)])
        self.assertEqual((j['state'],j['areas'][0]['new'],j['areas'][0]['deferred']),('running',1,1))

    def test_archive_reconciles_prior_issue_by_exact_official_id(self):
        from edessb_details import reconcile_archived_sweep_issues
        c=self.c;sweep_request(c,[LV],DAY,DAY)
        remote={oblast_url(LV,DAY):listing([111]),detail_url(111):'<div>broken</div>'}
        for _ in range(12):sweep_tick(c,remote.__getitem__)
        self.assertEqual(sweep_status(c)['job']['areas'][0]['unresolved'],1)
        ingest(c,'edessb',[dict(document_id=num(111),object_id='permit:'+num(111),title='Склад з архіву',region=LV,issued=DAY,lat=49.81,lon=24.03)])
        self.assertEqual(reconcile_archived_sweep_issues(c),1)
        self.assertEqual(reconcile_archived_sweep_issues(c),0)
        self.assertEqual(tuple(c.execute('SELECT state,object_id IS NOT NULL FROM live_sweep_issues').fetchone()),('resolved',1))
        a=sweep_status(c)['job']['areas'][0]
        self.assertEqual((a['unresolved'],a['other']),(0,1))

    def test_bad_markup_gets_one_tail_attempt_and_one_explicit_manual_retry(self):
        c=self.c;sweep_request(c,[LV],DAY,DAY)
        calls=[]
        def load(url):
            calls.append(url)
            if url==oblast_url(LV,DAY):return listing([112])
            return '<div>unexpected layout</div>' if calls.count(url)<3 else detail(112)
        for _ in range(4):sweep_tick(c,load)
        item=sweep_issue_list(c)['items'][0]
        self.assertEqual((item['state'],item['attempts'],item['error_kind']),('manual',2,'identity'))
        sweep_issue_action(c,{'id':1,'role':'admin'},{'id':item['id'],'action':'retry'})
        sweep_tick(c,load)
        self.assertEqual(calls.count(detail_url(112)),3)
        self.assertEqual(sweep_issue_list(c)['items'],[])
    def test_rate_limit_stops_portal_honors_retry_after_and_keeps_page(self):
        c=self.c;sweep_request(c,[LV],DAY,DAY)
        calls=[]
        def load(url):
            calls.append(url)
            raise HTTPError(url,429,'rate',{ 'Retry-After':'120'},None)
        sweep_tick(c,load)
        d=sweep_status(c)
        self.assertEqual((d['job']['state'],d['job']['areas'][0]['page'],d['portal_hold']['kind']),('paused',1,'rate_limit'))
        self.assertEqual(d['portal_hold']['until'],(self.anchor+dt.timedelta(seconds=120)).isoformat())
        self.time=60;sweep_tick(c,load)
        self.assertEqual(len(calls),1)
        with self.assertRaises(ValueError):
            try:sweep_request(c,resume=True)
            finally:c.rollback()
        self.time=120;sweep_tick(c,lambda url:listing([]))
        self.assertEqual(sweep_status(c)['job']['state'],'running')
    def test_listing_timeout_does_not_drop_entire_page_and_classifications(self):
        c=self.c;sweep_request(c,[LV],DAY,DAY)
        def load(url):raise TimeoutError()
        for t in (0,5,15,30):
            self.time=t;sweep_tick(c,load)
        j=sweep_status(c)['job']
        self.assertEqual((j['state'],j['areas'][0]['page']),('paused',1))
        cases=[(TimeoutError(),'timeout'),(URLError(TimeoutError()),'timeout'),(URLError(OSError()),'connection')]
        for code,kind in [(404,'not_found'),(403,'access_denied'),(503,'server'),(504,'timeout'),(429,'rate_limit')]:
            cases.append((HTTPError('',code,'error',{},None),kind))
        for error,kind in cases:
            self.assertEqual(sweep_failure(error,self.anchor.isoformat())[0],kind)
