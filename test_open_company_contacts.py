import io,csv,unittest
from core import connect,init,ingest
from app import obj_detail
from edessb_details import (BASE,CITY_SOURCE,ORG_ROOT,company_job_summary,parse_city_companies,parse_company_profile,
                            public_company_tick,registry_company_contacts)
CODE='32126676'
PROFILE=BASE+'organizations_detail/123456?org_type=14'
def profile(code=CODE,status='Юридична особа',address='office@example.com'):
    fields={'Код ЄДРПОУ':code,'Правовий статус':status,'Телефон':'+38 (032) 259-00-15',
            'Електронна пошта':address,'Веб-сайт':'https://example.com/contact'}
    html='<h3 id="description_info">Основна інформація</h3>'
    for key,value in fields.items():
        html+=f'<div class="object-info-item"><div class="object-info_left"><span>{key}</span></div><div class="object-info_right text-left"><span>{value}</span></div></div>'
    return html+'<h3>Працівники</h3><div class="object-info_left">Телефон</div><div class="object-info_right">+380000000999</div>'

class PublicCompanyTests(unittest.TestCase):
    def test_exact_legal_profile_scope(self):
        result=parse_company_profile(CODE,profile(),PROFILE)
        self.assertEqual({(k,v) for k,v,_,_ in result},
                         {('phone','+380322590015'),('email','office@example.com'),('website','https://example.com/contact')})
        self.assertFalse(any(k=='email' for k,*_ in parse_company_profile(CODE,profile(address='named.employee@example.com'),PROFILE)))
        with self.assertRaises(ValueError):parse_company_profile(CODE,profile(code='11111111'),PROFILE)
        with self.assertRaises(ValueError):parse_company_profile(CODE,profile(status='Фізична особа-підприємець'),PROFILE)
        with self.assertRaises(ValueError):registry_company_contacts('00000000')
    def test_matching_url_and_source(self):
        seen=[]
        def read(url):
            seen.append(url)
            if url==ORG_ROOT+CODE:
                return '<a class="opendata__link" href="'+PROFILE+'">Досьє</a><a class="opendata__link" href="https://another.test/organizations_detail/9?org_type=14">Чуже посилання</a>'
            return profile()
        self.assertEqual(len(registry_company_contacts(CODE,read)),3)
        self.assertEqual(seen,[ORG_ROOT+CODE,PROFILE])
    def test_city_excludes_personal_fields_and_retains_org_contacts(self):
        header=['id','homepage','contactPointName','contactPointEmail','contactPointTelephone','headName']
        out=io.StringIO();w=csv.writer(out);w.writerow(header)
        w.writerow([CODE,'https://city.example.com','Приймальня','agency@city.test','+38 (032) 259-00-15','Керівник'])
        w.writerow(['11111111','https://school.example.com','Працівник Ім’я','firstname.lastname@city.test','+38 (032) 234-56-12','Інший'])
        rows=parse_city_companies(out.getvalue())
        self.assertEqual({(k,v) for k,v,url,s in rows[CODE]},
            {('phone','+380322590015'),('email','agency@city.test'),('website','https://city.example.com')})
        self.assertTrue(all(x[2]==CITY_SOURCE for x in rows[CODE]))
        self.assertEqual([r[0] for r in rows['11111111']],['website'])
    def test_worker_persists_all_channels_with_their_source_and_no_copies(self):
        c=connect(':memory:');self.addCleanup(c.close);init(c)
        ingest(c,'edessb',[{'object_id':'a','document_id':'a','title':'Склад','participants':[
            {'name':'Львівське комунальне підприємство','role':'Замовник','code':CODE}]}])
        self.assertEqual(company_job_summary(c,[1],True)['companies_pending'],1)
        seen=[]
        def registry(code):
            seen.append(code);return parse_company_profile(code,profile(),PROFILE)
        self.assertTrue(public_company_tick(c,registry,lambda code:[('phone','+380322590015',CITY_SOURCE,'Довідник ЛМР')]))
        self.assertEqual(seen,[CODE])
        self.assertEqual(company_job_summary(c,[1],True),{'companies_pending':0,'companies_checked':1})
        self.assertEqual(len(obj_detail(c,1)['contacts']),3)
        self.assertEqual({x['kind'] for x in obj_detail(c,1)['contacts']},{'phone','email','website'})
        self.assertTrue(all(x['url']==PROFILE for x in obj_detail(c,1)['contacts']))
