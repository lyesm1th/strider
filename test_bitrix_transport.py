"""Offline fixtures for the real Bitrix JSON wire protocol. No live requests."""
import io
import json
import unittest
from urllib.error import HTTPError, URLError
from credentials import BitrixFailure, BitrixTransport

KEY='UF_CRM_STRIDER'
HOOK='https://fixture.bitrix24.eu/rest/1/not-a-real-token/'
JPEG=b'\xff\xd8fixture\xff\xd9'


class FakeBitrixOpener:
    """Injectable fake Bitrix for tests, with configurable duplicate and uncertainty cases."""
    def __init__(self):
        self.calls=[]
        self.leads={}
        self.comments={}
        self.dupes={}
        self.failure={}
    def open(self,req,timeout):
        endpoint=req.full_url.rsplit('/',1)[-1].removesuffix('.json')
        params=json.loads(req.data)
        self.calls.append((endpoint,params))
        fail=self.failure.pop(endpoint,None)
        if fail=='network':raise URLError('fake error may contain '+req.full_url)
        if fail=='redirect':raise HTTPError(req.full_url,302,'URL is private',{},io.BytesIO())
        if endpoint=='crm.lead.fields':
            result={KEY:{'type':'string','isReadOnly':False,'isMultiple':False}}
        elif endpoint=='crm.lead.get':
            result=self.leads.get(params['id'])
        elif endpoint=='crm.lead.list':
            result=[r for r in self.leads.values() if r[KEY]==params['filter']['='+KEY]]
        elif endpoint=='crm.duplicate.findbycomm':
            result=self.dupes.get(params['type'],{})
        elif endpoint=='crm.lead.add':
            result=len(self.leads)+1
            self.leads[result]={'ID':str(result),**params['fields']}
        elif endpoint=='crm.timeline.comment.add':
            result=len(self.comments)+11
            f=params['fields']
            self.comments[result]={'ID':str(result),'ENTITY_ID':str(f['ENTITY_ID']),'ENTITY_TYPE':f['ENTITY_TYPE'],'COMMENT':f['COMMENT']}
        elif endpoint=='crm.timeline.comment.list':
            result=[r for r in self.comments.values() if r['ENTITY_ID']==str(params['filter']['ENTITY_ID'])]
        else:raise AssertionError(endpoint)
        if fail=='accepted_timeout':raise URLError('simulated timeout after accepting '+req.full_url)
        return io.BytesIO(json.dumps({'result':result}).encode())


class BitrixTransportTest(unittest.TestCase):
    def setUp(self):
        self.fake=FakeBitrixOpener()
        self.api=BitrixTransport(HOOK,KEY,opener=self.fake)
    def test_preflight_and_exact_external_key(self):
        self.assertEqual(self.api.preflight()['visibility'],'configured_user_only')
        self.assertFalse(self.api.preflight()['write_verified'])
        self.assertTrue(all(name not in self.api._WRITE for name,_ in self.fake.calls))
        first=self.api.create({'TITLE':'Об’єкт'},'strider:123')
        second=self.api.create({'TITLE':'Об’єкт'},'strider:1234')
        self.assertEqual(self.api.find_key('strider:123'),[first])
        self.assertEqual(self.api.find_key('strider:1234'),[second])
        self.assertEqual(self.api.lead_summary(first),{'id':first,'title':'Об’єкт'})
    def test_candidates_union_and_capped_results(self):
        self.fake.dupes={'PHONE':{'LEAD':[1,2],'CONTACT':[2]},'EMAIL':{'LEAD':[2,3],'COMPANY':[4]}}
        self.assertEqual(self.api.candidates('+38 (044) 123-45-67','test@example.org'),{'LEAD':[1,2,3],'CONTACT':[2],'COMPANY':[4]})
        self.fake.dupes['PHONE']={'LEAD':list(range(1,21))}
        with self.assertRaises(BitrixFailure):self.api.candidates('+380441234567')
    def test_accepted_write_timeout_and_reconciliation(self):
        self.fake.failure['crm.lead.add']='accepted_timeout'
        with self.assertRaises(BitrixFailure) as failure:self.api.create({'TITLE':'Об’єкт'},'strider:123')
        self.assertTrue(failure.exception.uncertain)
        self.assertNotIn('not-a-real-token',str(failure.exception))
        lead,=self.api.find_key('strider:123')
        self.fake.failure['crm.timeline.comment.add']='accepted_timeout'
        with self.assertRaises(BitrixFailure) as failure:
            self.api.attach(lead,'Примітка',[('selected.jpg',JPEG)],'strider:receipt:1')
        self.assertTrue(failure.exception.uncertain)
        sent=self.fake.calls[-1][1]['fields']
        self.assertEqual(sent['FILES'],[['selected.jpg','/9hmaXh0dXJl/9k=']])
        self.assertEqual(self.api.lookup_receipt(lead,'strider:receipt:1'),[11])
        self.assertEqual(self.api.lookup_receipt(lead,'strider:receipt'),[])
    def test_invalid_urls_and_redirect(self):
        for url in [HOOK.replace('https:','http:'), HOOK.replace('fixture.bitrix24.eu','fixture.bitrix24.eu.third.example'),
                    HOOK.replace('fixture.bitrix24.eu','login@fixture.bitrix24.eu'), HOOK+'?x=y', 'https://localhost/rest/1/exampletoken/']:
            with self.assertRaises(ValueError):BitrixTransport(url,KEY)
        self.fake.failure['crm.lead.list']='redirect'
        with self.assertRaises(BitrixFailure) as failure:self.api.find_key('key')
        self.assertNotIn('not-a-real-token',str(failure.exception))
        self.assertEqual(len(self.fake.calls),1)
