import json,unittest,io,zipfile
from edessb_details import inspect_evidence
UUID='eeb0ce522b8342d5975b2855e4cce588'
URL='https://prozorro.gov.ua/tender/'+UUID
def run(title='Реконструкція складських приміщень з укриттям',address='м. Львів, вул. Зелена, 9',**payload):
    obj={'id':UUID,'title':'Реконструкція складських приміщень з укриттям на вул. Зеленій, 9 у м. Львові',
         'documents':[{'title':'Технічна вимога: секційні ворота'}],
         'contracts':[{'description':'У складі робіт доклевелер'}]}
    if 'references' in payload:refs=payload.pop('references')
    else:refs=()
    obj.update(payload)
    return inspect_evidence(URL,title=title,address=address,references=refs,loader=lambda _:json.dumps({'data':obj}))

class ExternalEvidenceTest(unittest.TestCase):
    def test_address_title_and_sections(self):
        d=run()
        self.assertTrue(d['matched'])
        self.assertTrue(any(x['category']=='Секційні ворота' and 'вкладення' in x['section'] for x in d['mentions']))
        self.assertTrue(any(x['category']=='Перевантажувальні платформи' and x['section']=='Договір' for x in d['mentions']))
    def test_wrong_object_does_not_surface_mentions(self):
        self.assertFalse(run(address='Чернігів, вул. Зелена, 9')['matched'])
        self.assertFalse(run(address='Львів, вул. Зелена, 90')['matched'])
        self.assertFalse(run(title='Будівництво школи та дитсадка')['matched'])
        self.assertEqual(run(id='1'*32)['mentions'],[])
        self.assertFalse(run(address='вул. Умовна, 9',procuringEntity={'address':{'streetAddress':'Львів, вул. Умовна, 9'}})['matched'])
    def test_exact_permit_reference(self):
        d=run(title='',address='',description='Дозвіл ЛВ051260709234',references=['ЛВ051260709234'])
        self.assertTrue(d['matched'])
        self.assertIn('Точне',d['match_basis'])
    def test_matches_actual_docx_and_lists_only_signed_counterparty(self):
        z=io.BytesIO()
        with zipfile.ZipFile(z,'w') as f:
            f.writestr('word/document.xml','<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:p><w:r><w:t>Встановити секційні ворота</w:t></w:r></w:p></w:body></w:document>')
        item={'title':'Технічні вимоги.docx','documentType':'technicalSpecifications',
              'url':'https://public-docs.prozorro.gov.ua/get/'+'a'*32+'?Signature=example'}
        base={'id':UUID,'title':'Реконструкція складських приміщень з укриттям на вул. Зеленій, 9 у м. Львові','documents':[item],
              'awards':[{'id':'a','suppliers':[{'identifier':{'scheme':'UA-EDR','id':'12345678'},'name':'ТОВ Фірма'}]}]}
        opts=dict(title='Реконструкція складських приміщень з укриттям',address='м. Львів, вул. Зелена, 9',file_loader=lambda _:z.getvalue())
        draft=inspect_evidence(URL,**opts,loader=lambda _:json.dumps({'data':base}))
        self.assertEqual(draft['signed_contracts'],[])
        self.assertTrue(any(x['section'].startswith('Вміст:') and x['category']=='Секційні ворота' for x in draft['mentions']))
        base['contracts']=[{'status':'active','dateSigned':'2026-12-01','awardID':'a'}]
        signed=inspect_evidence(URL,**opts,loader=lambda _:json.dumps({'data':base}))
        self.assertEqual(signed['signed_contracts'][0]['code'],'12345678')
    def test_reject_arbitrary_resource(self):
        for url in ('http://prozorro.gov.ua/tender/'+UUID,'https://prozorro.gov.ua.evil.example/tender/'+UUID,
                    'https://prozorro.gov.ua@evil.example/tender/'+UUID,'https://prozorro.gov.ua/tender/'+UUID+'?x=1',
                    'https://prozorro.gov.ua/files/contract.pdf'):
            with self.assertRaises(ValueError):inspect_evidence(url,title='',address='',loader=lambda _:self.fail('unexpected fetch'))

if __name__=='__main__':unittest.main()
