import datetime as dt
import gzip
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from app import query, update, map_results
from core import connect, ingest, init, now
from worker import national_status, registry_tick

class NationalReportTest(unittest.TestCase):
    def test_national_baseline_incremental_priority_month_and_30_day_catchup(self):
        with tempfile.TemporaryDirectory() as t:
            root = Path(t)
            db = root / 'database' / 'isolated.sqlite3'
            c=connect(db)
            init(c)
            self.addCleanup(c.close)
            c.execute("INSERT INTO users(id,name,role) VALUES(1,'operator','admin')")
            c.commit()
            user={'id':1,'role':'admin'}
            first={'document_id':'R1','object_id':'O1','title':'Склад','address':'Львів','region':'Львівська','lat':49.8,'lon':24.0}
            second={'document_id':'R2','object_id':'O2','title':'Цех','region':'Волинська','lat':50.7,'lon':25.3}
            incoming=[first]
            version=[0]
            def fake_process(c,*args,**kwargs):
                return ingest(c,'edessb',incoming)|{'matched':len(incoming)}
            def fake_archive(*args):
                return db,str(version[0]),{'from':'2026-01-01','to':'2026-11-01'}
            with patch('worker.DB',db), patch('worker.reports_dir',return_value=root/'reports'), patch('edessb.archive',side_effect=fake_archive), patch('edessb.process',side_effect=fake_process) as run:
                registry_tick(c,True,history=False)
                state=national_status(c)
                self.assertEqual(state['days_left'],30)
                self.assertEqual(state['last']['count'],1)
                self.assertEqual(len(list((root/'reports').iterdir())),1)
                registry_tick(c,True,history=False)
                self.assertEqual(run.call_count,1)
                obj=update(c,1,user,{'revision':0,'action':'priority','priority':True})
                update(c,1,user,{'revision':obj['revision'],'action':'note','text':'Взяти заміри'})
                incoming.append(second)
                version[0]=1
                def manual():
                    c.execute("INSERT INTO registry_runs(regions,state,requested,updated) VALUES('[]','queued',?,?)",(now(),now()))
                    c.commit()
                    registry_tick(c,True,history=False)
                manual()
                reports=c.execute('SELECT * FROM national_reports ORDER BY run_id').fetchall()
                self.assertEqual({r['month'] for r in reports},{state['last']['month']})
                seen=[]
                for r in reports:
                    self.assertEqual(r['count'],1)
                    with gzip.open(root/'reports'/r['filename'],'rt',encoding='utf-8') as f:
                        header, record=map(json.loads,f)
                    self.assertEqual(header['scope'],'UA')
                    self.assertEqual(record['documents'][0]['object_id'],record['official_id'])
                    seen.append(record['official_id'])
                self.assertEqual(seen,['O1','O2'])
                self.assertEqual(c.execute('SELECT text FROM notes').fetchone()[0],'Взяти заміри')
                self.assertEqual(c.execute('SELECT priority FROM objects WHERE id=1').fetchone()[0],1)
                c.execute("UPDATE objects SET added_month='2025-12' WHERE id=1")
                c.commit()
                p={'added_month':['2025-12'],'queue':['priority'],'viewport':['44,22,53,41']}
                self.assertEqual(map_results(c,p,user)['mapped'],1)
                base,args,_,_=query(c,p,user)
                self.assertEqual(c.execute('SELECT o.official_id'+base,args).fetchone()[0],'O1')
                c.execute('UPDATE national_reports SET completed=?',
                         ((dt.datetime.fromisoformat(now())-dt.timedelta(days=31)).isoformat(),))
                c.commit()
                self.assertEqual(national_status(c)['days_left'],0)
                registry_tick(c,True,history=False)
                self.assertEqual(national_status(c)['last']['count'],0)
                self.assertEqual(run.call_count,2) # identical checksum skipped
                self.assertEqual(c.execute('SELECT count(*) FROM national_report_objects').fetchone()[0],2)


    def test_installed_empty_profile_gets_current_archive_even_when_live_portal_is_held(self):
        from edessb_details import sweep_request,sweep_schema,sweep_status
        from worker import registry_iteration
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            db=root/'test.sqlite3'
            c=connect(db)
            self.addCleanup(c.close)
            init(c)
            sweep_schema(c)
            sweep_request(c,['Львівська'])
            c.execute("UPDATE live_portal_hold SET kind='access',label='HTTP 403' WHERE id=1")
            c.commit()
            with patch.dict('os.environ',{'STRIDER_ROOT':str(root)}), patch('worker.DB',db), patch('worker.reports_dir',return_value=root/'reports'), patch('edessb.archive',return_value=(db,'archive-2026',{'from':'2026-01-01','to':'2026-11-01'})) as arc, patch('edessb.process',return_value={'matched':1}):
                registry_iteration(c,{})
                registry_iteration(c,{})
            arc.assert_called_once_with(root/'cache')
            job=c.execute("SELECT state,auto FROM registry_runs WHERE kind='archive'").fetchone()
            self.assertEqual(tuple(job),('done',2))
            self.assertEqual(sweep_status(c)['job']['state'],'queued')
            self.assertEqual(sweep_status(c)['portal_hold']['label'],'HTTP 403')
