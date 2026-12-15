import unittest
from core import connect,init,ingest,now,today
from app import contact_batch,contact_priority
from edessb_details import reviewed_site_contacts,site_contact_rows

class ContactPriorityAndBatch(unittest.TestCase):
    def setUp(self):
        self.c=connect(':memory:');init(self.c)
        seed={'title':'Склад','region':'Львівська'}
        for i in range(1,4):
            n=f'ЛВ05126070923{i}'
            ingest(self.c,'edessb',[seed|{'object_id':n,'document_id':n,'number':n,
               'participants':[{'name':f'ТОВ {i}','role':'Замовник','entity_type':'company','code':f'1111111{i}'}]}])
        self.user={'id':10,'role':'admin'}
    def tearDown(self):self.c.close()
    def test_scoped_baseline_only_new_contacts_excludes_owner(self):
        self.c.execute("INSERT INTO contacts(company_id,kind,value,url,checked,state) VALUES(1,'phone','+380322000001','https://example.com',?,'Підтверджено')",(now(),))
        self.c.commit()
        self.assertEqual(contact_batch(self.c,self.user,[1,3],start=True)['objects'],2)
        self.assertEqual(self.c.execute('SELECT count(*) FROM object_contact_requests').fetchone()[0],2)
        self.assertIsNone(self.c.execute("SELECT 1 FROM object_contact_requests WHERE number='ЛВ051260709232'").fetchone())
        with self.c:
            for kind,v in [('website','https://example.com/contacts'),('owner_phone','+380322000002')]:
                self.c.execute('INSERT INTO contacts(company_id,kind,value,url,checked,state) VALUES(1,?,?,?,?,?)',
                               (kind,v,'https://example.com/contacts',now(),'Підтверджено'))
        state=contact_batch(self.c,self.user,[1,3])
        self.assertEqual([x['kind'] for x in state['items'][0]['new_contacts']],['website'])
        self.assertEqual(state['items'][1]['new_contacts'],[])
        self.assertEqual(contact_batch(self.c,{'id':11,'role':'manager'},[1])['items'],[])
        self.assertEqual(contact_batch(self.c,self.user,[1],start=True)['items'][0]['new_contacts'][0]['kind'],'website')
        with self.assertRaises(ValueError):contact_batch(self.c,self.user,list(range(1,14)),True)
    def test_stage_controls_ranking_while_stale_unknown_is_labeled(self):
        candidates=[{'id':i,'name':str(i),'role':r} for i,r in enumerate(['Замовник','Генпідрядник','Проєктна організація','Субпідрядник'],1)]
        early=contact_priority({'stage':'Роботи не почались — підтверджено','stage_date':today()},candidates,[])
        self.assertEqual(early['items'][0]['role'],'Проєктна організація')
        active=contact_priority({'stage':'Будується','stage_date':today()},candidates,[])
        self.assertEqual(active['items'][0]['role'],'Генпідрядник')
        stale=contact_priority({'stage':'Будується','stage_date':'2020-01-01'},candidates,[])
        self.assertFalse(stale['stage_verified'])
        self.assertNotIn('Субпідрядник',[x['role'] for x in active['items']])

class Website(unittest.TestCase):
    def test_website_bounded_org_channels(self):
        html='''<script type="application/ld+json">{"@type":"Organization","contactPoint":{"@type":"ContactPoint","telephone":"+380 67 234 56 78","email":"office@example.com"},"employee":{"@type":"Person","telephone":"+380 67 234 56 79"}}</script>
        <a href="mailto:sales@outside.test">Other</a>
        <footer><a href="tel:+380322000002">Офіс</a><a href="tel:+380672345678">У footer теж</a><a href="tel:+380672345679">Приватний</a><a href="mailto:first.last@example.com">Людина</a></footer>'''
        vals={r[1] for r in site_contact_rows(html,'https://example.com')}
        self.assertEqual(vals,{'+380672345678','+380322000002','office@example.com'})
        self.assertEqual(reviewed_site_contacts('00000000',lambda u:self.fail('Не можна запитувати незвірені сайти')),[])
