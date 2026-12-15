import sqlite3
import tempfile
import unittest
from pathlib import Path
from app import map_results,query,MAP_COLS,MAP_ROWS
from core import connect,init,ingest

class ViewportTest(unittest.TestCase):
    def setUp(self):
        self.work=tempfile.TemporaryDirectory()
        self.addCleanup(self.work.cleanup)
        self.c=connect(Path(self.work.name)/'map.sqlite3')
        self.addCleanup(self.c.close)
        init(self.c)
        self.user={'id':1}
        # 10,005 points share a coordinate; 2 have the highest IDs and are outside the first 2,000.
        self.c.executemany("INSERT INTO objects(source,official_id,title,region,category,lat,lon) VALUES('edessb',?,?, 'Волинська','Склад/логістика',?,?)",
            ((str(i),f'Архівний об’єкт {i}',49.0,24.0) for i in range(1,10006)))
        self.c.executemany("INSERT INTO objects(source,official_id,title,region,category,lat,lon,manual_lat,manual_lon) VALUES('edessb',?,?,?,?,?,?,?,?)",[
            ('new','Найновіший об’єкт','Волинська','Склад/логістика',51.50,25.50,None,None),
            ('moved','Вручну уточнено','Волинська','Склад/логістика',49.0,24.0,51.52,25.52),
            ('boundary','На межі','Волинська','Склад/логістика',51.6,25.6,None,None),
            ('excluded','Інший регіон','Львівська','Житло',51.5,25.5,None,None),
            ('missing','Без точки','Волинська','Склад/логістика',None,None,None,None),
        ])
        self.c.commit()
    def ask(self,bounds,**kw):
        return map_results(self.c,{'viewport':[bounds],**{k:[str(v)] for k,v in kw.items()}},self.user)
    def test_large_extent_includes_last_point_and_exact_counts(self):
        r=self.ask('44,22,53,41',region='Волинська')
        self.assertEqual(r['mapped'],10008)
        self.assertEqual(sum(g['size'] for g in r['groups']),10008)
        self.assertLessEqual(len(r['groups']),MAP_COLS*MAP_ROWS)
    def test_zoom_recovers_missing_late_records_and_boundary(self):
        r=self.ask('51.49,25.49,51.6,25.6',region='Волинська')
        self.assertEqual(r['mapped'],3)
        self.assertEqual({g['title'] for g in r['groups']},{'Найновіший об’єкт','Вручну уточнено','На межі'})
    def test_same_coordinate_cluster_is_pageable_without_loss(self):
        r=self.ask('48.99,23.99,49.01,24.01')
        g=r['groups'][0]
        self.assertEqual(g['size'],10005)
        idx=f"{g['gx']},{g['gy']}"
        seen=[];cursor=0
        while cursor is not None:
            page=self.ask('48.99,23.99,49.01,24.01',cell=idx,after=cursor)
            seen+= [x['id'] for x in page['items']]
            cursor=page['next']
        self.assertEqual(seen,list(range(1,10006)))
    def test_shared_filters_and_optional_list_extent(self):
        f={'region':['Волинська'],'category':['Склад/логістика'],'bbox':['51.49,25.49,51.6,25.6']}
        base,a,_,_=query(self.c,f,self.user)
        self.assertEqual(self.c.execute('SELECT count(*)'+base,a).fetchone()[0],3)
        self.assertEqual(map_results(self.c,f|{'viewport':['44,22,53,41']},self.user)['mapped'],3)
        self.assertEqual(self.ask('51.49,25.49,51.6,25.6',no_coords=1)['mapped'],0)
    def test_secondary_records_use_ordinary_pins_only_with_coordinates(self):
        self.c.executemany("INSERT INTO objects(source,official_id,title,region,lat,lon) VALUES(?,?,?,?,?,?)",[
            ('municipal','mun1','Школа', 'Волинська',51.45,25.45),
            ('municipal','mun2','Склад без точки', 'Волинська',None,None),
        ])
        data=self.ask('51.44,25.44,51.46,25.46',region='Волинська')
        self.assertEqual(data['mapped'],1)
        point=data['groups'][0]
        self.assertEqual((point['title'],point['lat'],point['lon']),('Школа',51.45,25.45))
        self.assertNotIn('source',point)
        page=self.ask('51.44,25.44,51.46,25.46',region='Волинська',cell=f"{point['gx']},{point['gy']}")
        self.assertEqual([o['title'] for o in page['items']],['Школа'])
        self.assertNotIn('source',page['items'][0])
        base,args,_,_=query(self.c,{'no_coords':['1']},self.user)
        self.assertIn(('Склад без точки','municipal'),[tuple(r) for r in self.c.execute('SELECT o.title,o.source '+base,args)])
    def test_cluster_details_only_credit_the_current_contractor(self):
        ingest(self.c,'official',[
            {'document_id':'yes','object_id':'yes','title':'Цех','category':'Промисловість','lat':48,'lon':28,
             'modified':'2026-01-02','participants':[{'name':'Генпідряд','code':'10000001','role':'Генпідрядник за документом'}]},
            {'document_id':'no','object_id':'no','title':'Склад','category':'Комерція','lat':48,'lon':28,
             'modified':'2026-01-02','participants':[{'name':'Замовник','code':'10000002','role':'Замовник'}]},
            {'document_id':'early','object_id':'early','title':'Школа','lat':48,'lon':28,
             'modified':'2026-01-02','participants':[{'name':'Старий генпідряд','code':'10000001','role':'Генпідрядник'}]},
            {'document_id':'cached','object_id':'cached','title':'Ангар','category':'Склад/логістика','lat':48,'lon':28,
             'modified':'2026-01-02'},
        ])
        ingest(self.c,'official',[{'document_id':'early','object_id':'early','title':'Школа','lat':48,'lon':28,'modified':'2026-01-03'}])
        self.c.execute("INSERT INTO contacts(company_id,kind,value) SELECT id,'phone','+380000000001' FROM companies")
        self.c.execute("UPDATE objects SET manual_category='Житло' WHERE official_id='no'")
        self.c.execute("""INSERT INTO public_permit_cards(document_id,checked,payload)
                         SELECT id,'2026-12-15','{"companies":[{"role":"Генпідрядник","code":"10000007"}]}'
                         FROM documents WHERE official_id='cached'""")
        data=self.ask('47.9,27.9,48.1,28.1')
        g=data['groups'][0]
        self.assertNotIn('contractor_code',g)
        items=self.ask('47.9,27.9,48.1,28.1',cell=f"{g['gx']},{g['gy']}")['items']
        by={o['title']:(o['category'],o['contractor_phone'],o['contractor_code']) for o in items}
        self.assertEqual(by['Цех'],('Промисловість',True,True))
        self.assertEqual(by['Склад'],('Житло',False,False))
        self.assertEqual(by['Школа'][1:],(False,False))
        self.assertEqual(by['Ангар'],('Склад/логістика',False,True))
        self.assertNotIn('+380000000001',str(items))
    def test_reject_invalid_extents_and_cells(self):
        for x in ('nan,22,53,41','44,22,44,41','44,22,53,999','44,22,53','44,41,53,22'):
            with self.subTest(x=x),self.assertRaises(ValueError):self.ask(x)
        with self.assertRaises(ValueError):self.ask('44,22,53,41',cell='24,0')

if __name__=='__main__':unittest.main()
