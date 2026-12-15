import json
import tempfile
import unittest
from pathlib import Path
from core import connect, ingest, init
from app import map_results, obj_detail, project_query
from edessb_details import extract, store_permit_result


TITLE='Нове будівництво птахофабрики на земельній ділянці 4623685400:01:000:0060'
NUM='ІУ123260514215'
PORTAL='https://e-construction.gov.ua/document_detail/doc_id=3896731936214746647/optype=100'
USER={'id':1,'role':'admin'}
CARD=f'''
<h2>{NUM}</h2>
<h3 id="applicants_info">Замовники</h3><table>
<tr><th>Назва</th><th>Контакти</th></tr><tr><td>ПП «ОЛІЯР»</td><td>+38 (032) 123-45-67</td></tr>
<tr><td>Невідомий заявник</td><td>+38 (032) 123-45-68</td></tr></table>
<h3 id="general_contractor">Генпідрядник</h3><table>
<tr><th>Номер договору</th><th>Дата підписання договору</th><th>Організація Генеральний підрядник</th><th>Головний виконроб</th></tr>
<tr><td>1</td><td>03.04.2026</td><td>ПП «ОЛІЯР»(32461721)</td><td>+38 (032) 123-45-69</td></tr></table>
<h3 id="subcontractors">Субпідрядник</h3><table>
<tr><th>Субпідрядник</th><th>Виконроб</th></tr>
<tr><td>ТОВ ІБК «АРЕАБУД»(23269791)</td><td>+38 (032) 123-45-70</td></tr>
<tr><td>ТОВ «БІГ КИЇВ»(40670306)</td><td></td></tr>
<tr><td>Не компанія (1234567890)</td><td></td></tr></table>
'''


class Projects(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.c=connect(Path(self.tmp.name)/'test.sqlite3')
        init(self.c)
        self.a=self.add(NUM)
        self.b=self.add('ІУ123260514216', lat=49.6491303806,issued='2026-06-01')
    def tearDown(self):
        self.c.close();self.tmp.cleanup()
    def add(self,n,**r):
        base=dict(object_id=n,document_id=n,number=n,title=TITLE,region='Львівська',
                  lat=49.64913,lon=23.918687,issued='2026-05-22',modified='2026-05-22',
                  participants=[dict(name='ПП «ОЛІЯР»',code='32461721',role='Замовник',entity_type='company')])
        ingest(self.c,'edessb',[base|r])
        return self.c.execute('SELECT id FROM objects WHERE official_id=?',(n,)).fetchone()[0]
    def visible(self,**p):
        base,args,sel,order=project_query(self.c,p,USER)
        return [r['id'] for r in self.c.execute(sel+base+' ORDER BY '+order,args)]
    def test_separate_by_parcel_name_owner_and_position(self):
        c=self.add('ІУ123260514217',title=TITLE+' (2 черга)')
        d=self.add('ІУ123260514218',lat=49.66913)
        e=self.add('ІУ123260514219',title=TITLE.replace('0060','0057'))
        f=self.add('ІУ123260514220',participants=[dict(name='Інший',code='23269791',role='Замовник')])
        g=self.add('ІУ123260514221',participants=[])
        self.assertEqual(set(self.visible()),{self.a,c,d,e,f,g})
        self.assertEqual(self.visible(q=['ІУ123260514216']),[self.a])
        self.assertEqual(self.visible(issued_from=['2026-06-01']),[self.a])
        self.assertEqual(len(obj_detail(self.c,self.a)['documents']),2)
        self.assertEqual(map_results(self.c,{'viewport':['49,23,50,25']},USER)['mapped'],6)
    def test_retains_existing_separate_work_and_photos(self):
        self.c.execute('UPDATE objects SET revision=1 WHERE id=?',(self.a,))
        self.c.execute('UPDATE objects SET project_pinned=1 WHERE id=?',(self.b,))
        self.assertEqual(set(self.visible()),{self.a,self.b})
        self.assertEqual(len(obj_detail(self.c,self.a)['documents']),1)
        self.assertEqual(len(obj_detail(self.c,self.b)['documents']),1)
    def test_added_month_follows_first_project_not_later_document(self):
        self.c.execute("UPDATE objects SET added_month='2026-11' WHERE id=?",(self.a,))
        self.c.execute("UPDATE objects SET added_month='2026-12' WHERE id=?",(self.b,))
        self.assertEqual(self.visible(added_month=['2026-11']),[self.a])
        self.assertEqual(self.visible(added_month=['2026-12']),[])
        self.c.execute("UPDATE objects SET revision=1 WHERE id=?",(self.b,))
        self.assertEqual(self.visible(added_month=['2026-11']),[self.b])
        self.assertEqual(self.visible(added_month=['2026-12']),[])
    def test_backfill_old_db(self):
        self.c.execute('UPDATE objects SET project_key=NULL')
        self.c.execute('PRAGMA user_version=6');self.c.commit()
        init(self.c);self.assertEqual(self.visible(),[self.a])
    def test_official_roles_and_verified_case_contacts(self):
        parties=[{'name':'ПП «ОЛІЯР»','code':'32461721','role':'Замовник'}]
        extracted=extract(NUM,CARD,parties)|{'url':PORTAL}
        expected={('32461721','Замовник'),('32461721','Генпідрядник'),('23269791','Субпідрядник'),('40670306','Субпідрядник')}
        self.assertEqual({(r['code'],r['role']) for r in extracted['companies']},expected)
        doc=self.c.execute('SELECT * FROM documents WHERE number=?',(NUM,)).fetchone()
        with self.c:self.assertEqual(store_permit_result(self.c,doc,extracted,parties,'2026-12-15'),1)
        self.assertEqual([r[0] for r in self.c.execute('SELECT value FROM contacts')],['+380321234567'])
        result=obj_detail(self.c,self.a)
        self.assertEqual({(r['code'],r['role']) for r in result['companies']},expected)
        subs={r['id'] for r in result['companies'] if r['role']=='Субпідрядник'}
        self.assertEqual({r['value'] for r in result['contacts'] if r['kind']=='phone' and r['company_id'] in subs},
                         {'+380322404655','+380671017677'})
        from app import map_contractor_flags
        rows=[{'id':self.a}];map_contractor_flags(self.c,rows)
        self.assertTrue(rows[0]['contractor_code'])
        self.assertTrue(rows[0]['contractor_phone'])
        self.assertEqual(rows[0]['document_cards'],2)
        self.assertNotIn('phones',json.loads(self.c.execute('SELECT payload FROM public_permit_cards').fetchone()[0]))
        with self.assertRaises(ValueError):extract('ІУ123260514216',CARD,parties)
