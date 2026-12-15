import json,unittest
from unittest.mock import patch,MagicMock
from core import connect,init,ingest,now
from app import business_crm_search,contact_search_subject,municipal_contact_candidates,obj_detail
from edessb_details import object_contact_lookup,regional_tick,enqueue_regions,_after
from credentials import BitrixTransport,BitrixFailure

NUM='ЛВ051260709234'
URL='https://e-construction.gov.ua/permits_doc_detail/99'
ROLE='Генпідрядник за документом'
CODE='35774634'

class ObjectContactSearch(unittest.TestCase):
    def setUp(self):
        self.c=connect(':memory:')
        init(self.c)
        self.add('edessb',NUM,'Львівська, Львів, вул. Зелена, 9')
        self.add('edessb','ЛВ051260709235','Львівська, Львів, вул. Зелена, 10')
    def tearDown(self):self.c.close()
    def add(self,source,number,address,role=ROLE,url=URL):
        return ingest(self.c,source,[dict(document_id=number,object_id=number,number=number,
            title='Реконструкція складу',region='Львівська',address=address,url=url,
            participants=[{'name':'ТОВ Інтербуд','code':CODE,'role':role}])])
    def test_scoped_persistent_one_click_reuses_cache(self):
        self.assertEqual(object_contact_lookup(self.c,[1])['unsearched'],1)
        self.assertEqual(enqueue_regions(self.c,['Львівська'])['queued'],2)
        self.assertEqual(object_contact_lookup(self.c,[2],True)['pending'],1)
        self.assertEqual(object_contact_lookup(self.c,[2],True)['pending'],1)
        calls=[]
        def fetch(number,p):
            calls.append(number)
            return {'url':URL,'companies':[{'name':'ТОВ Інтербуд','role':'Генпідрядник','code':CODE,'phones':[],'proof':'exact_document_role'}]}
        with patch('edessb_details.fetch',side_effect=fetch):
            self.assertTrue(regional_tick(self.c,target_only=True))
            self.assertFalse(regional_tick(self.c,target_only=True))
        self.assertEqual(calls,['ЛВ051260709235'])
        self.assertEqual(object_contact_lookup(self.c,[2],True)['checked'],1)
        self.assertEqual(len(obj_detail(self.c,2)['companies']),1)
        self.assertEqual(obj_detail(self.c,2)['contacts'][0]['value'],'+380322377204')
    def test_promote_preserves_due_and_attempts(self):
        from edessb_details import contact_worker_status
        from worker import worker_config
        from tempfile import TemporaryDirectory
        from pathlib import Path
        enqueue_regions(self.c,['Львівська'])
        due=_after(now(),600)
        self.c.execute('UPDATE regional_lookups SET due=?,attempts=1 WHERE number=?',(due,NUM))
        self.c.commit()
        d=object_contact_lookup(self.c,[1],True)
        self.assertEqual((d['pending'],d['targeted'],d['retry_at'],d['worker_state']),(1,1,due,'unavailable'))
        self.assertEqual(self.c.execute('SELECT attempts FROM regional_lookups WHERE number=?',(NUM,)).fetchone()[0],1)
        contact_worker_status(self.c,_after(now(),-100),'registry')
        self.assertEqual(object_contact_lookup(self.c,[1])['worker_state'],'delayed')
        with patch('edessb_details.fetch') as fetch:
            self.assertFalse(regional_tick(self.c,target_only=True))
            fetch.assert_not_called()
        with TemporaryDirectory() as td:
            cfg=Path(td)/'invalid.json';cfg.write_text('{broken')
            self.assertEqual(worker_config(cfg),{'edessb_registry':{'enabled':False}})

    def test_local_sources_exact_object_not_nearby(self):
        self.add('municipal-muo','rr1','Львівська, Львів, вул. Зелена, 9','Замовник за МУО','https://city-adm.lviv.ua/info')
        self.add('municipal-muo','rr2','Львівська, Львів, вул. Зелена, 10','Замовник за МУО','https://city-adm.lviv.ua/info')
        self.add('ovd','rr3','Львівська, Львів, вул. Зелена, 9','Замовник','https://bad.example.org/info')
        o,m=contact_search_subject(self.c,1)
        self.assertEqual([r['number'] for r in municipal_contact_candidates(self.c,o,m)],['rr1'])
    def test_admin_only_object_exact_code_no_writes(self):
        fake=MagicMock();fake.company_by_edrpou.return_value={'state':'found','id':9,'assigned':5}
        with patch('app.crm_gateway',return_value=(fake,'live:test','https://demo.bitrix24.ua')):
            with self.assertRaises(PermissionError):business_crm_search(self.c,{'role':'manager'},1,CODE)
            with self.assertRaises(ValueError):business_crm_search(self.c,{'role':'admin'},1,'12345678')
            self.assertEqual(business_crm_search(self.c,{'role':'admin'},1,CODE)['url'],'https://demo.bitrix24.ua/crm/company/details/9/')
        fake.company_by_edrpou.assert_called_once_with(CODE)
        self.assertEqual(self.c.execute('SELECT count(*) FROM contacts').fetchone()[0],0)

class ExactBitrixLookup(unittest.TestCase):
    def test_transport_allowlist_and_mismatch(self):
        t=BitrixTransport('https://demo.bitrix24.ua/rest/1/abcdefgh/','UF_CRM_STRIDER')
        def req(method,params):
            self.assertNotIn(method,t._WRITE)
            if method=='crm.requisite.list':
                self.assertEqual(params['filter'],{'=ENTITY_TYPE_ID':4,'=RQ_EDRPOU':CODE})
                return {'result':[{'ENTITY_TYPE_ID':4,'ENTITY_ID':9,'RQ_EDRPOU':CODE}]}
            self.assertEqual((method,params),('crm.company.get',{'id':9}))
            return {'result':{'ID':'9','TITLE':'Інтербуд','ASSIGNED_BY_ID':'3',
                'PHONE':[{'VALUE_TYPE':'WORK','VALUE':'+380322377204'},{'VALUE_TYPE':'MOBILE','VALUE':'+380322377205'}]}}
        with patch.object(t,'_request',side_effect=req):
            self.assertEqual(t.company_by_edrpou(CODE)['phone'],['+380322377204'])
        with patch.object(t,'_request',return_value={'result':[{'ENTITY_TYPE_ID':4,'ENTITY_ID':9,'RQ_EDRPOU':'12345678'}]}):
            with self.assertRaises(BitrixFailure):t.company_by_edrpou(CODE)
        with patch.object(t,'_request',return_value={'result':[{'ENTITY_TYPE_ID':4,'ENTITY_ID':i,'RQ_EDRPOU':CODE} for i in (1,2)]}):
            self.assertEqual(t.company_by_edrpou(CODE),{'state':'ambiguous'})
