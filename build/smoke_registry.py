"""Live official-snapshot regression, no records printed or exported."""
from pathlib import Path
from tempfile import TemporaryDirectory
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from core import connect,init
from edessb import archive,process
with TemporaryDirectory() as d:
    path,_,_=archive(Path(d)/'cache') if len(sys.argv)==1 else (Path(sys.argv[1]),None,None)
    c=connect(Path(d)/'db.sqlite3');init(c)
    region=('Волинська',)
    a=process(c,path,region,'2026-10-15')
    oid=c.execute("SELECT id FROM objects WHERE region=? AND category='Склад/логістика' LIMIT 1",region).fetchone()[0]
    c.execute("INSERT INTO notes(object_id,text) VALUES(?,?)",(oid,'KEEP'))
    c.execute("UPDATE objects SET status='В роботі' WHERE id=?",(oid,));c.commit()
    b=process(c,path,region,'2026-10-15')
    assert a['scanned']>10000 and a['objects']>0
    assert b['objects']==b['documents']==b['versions']==0
    assert c.execute('SELECT count(*) FROM companies WHERE length(code)=8').fetchone()[0]>0
    assert c.execute('SELECT count(*) FROM objects WHERE lat IS NOT NULL').fetchone()[0]>0
    assert c.execute('SELECT count(*) FROM objects WHERE region!=?',region).fetchone()[0]==0
    assert c.execute('SELECT status FROM objects WHERE id=?',(oid,)).fetchone()[0]=='В роботі'
    assert c.execute("SELECT count(*) FROM notes WHERE object_id=? AND text='KEEP'",(oid,)).fetchone()[0]==1
    print('LIVE_EDESSB_OK',a['scanned'],a['objects'],b['unchanged'],flush=True)
