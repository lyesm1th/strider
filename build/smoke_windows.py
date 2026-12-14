"""Install the real EXE twice and validate that only its bundled runtime is used."""
import argparse, json, os, subprocess, tempfile
from pathlib import Path

p=argparse.ArgumentParser();p.add_argument('setup',type=Path);a=p.parse_args()
with tempfile.TemporaryDirectory(prefix='strider-setup-') as td:
    root=Path(td)/'Strider with spaces'
    def install():
        subprocess.run([str(a.setup.resolve()),'/VERYSILENT','/SUPPRESSMSGBOXES','/NORESTART','/DIR='+str(root),'/TASKS='],check=True,timeout=240)
    install()
    files={p.name for p in root.iterdir() if p.is_file()}
    assert files=={'Strider.exe'},files
    for name in ('app','launcher','data','config','backups','logs','updates','runtime','state'):assert (root/name).is_dir(),name
    rt=root/'runtime';exe=rt/'python.exe';state=json.loads((root/'state'/'current.json').read_text());src=root/'app'/'versions'/state['release']
    assert not (src/'test_strider.py').exists()
    env=os.environ.copy();env.update(PYTHONHOME=str(rt),PYTHONNOUSERSITE='1',STRIDER_BUNDLED='1',STRIDER_ROOT=str(root),PATH=str(rt)+';'+str(Path(os.environ['SystemRoot'])/'System32')+';'+os.environ['SystemRoot']);env.pop('PYTHONPATH',None)
    script='''import os, sys, tkinter, sqlite3, boto3, urllib.request, json
from pathlib import Path
from launcher_engine import Runtime
from core import connect, init, ingest
from contextlib import closing
root=Path(os.environ['STRIDER_ROOT']); assert Path(sys.executable).parent==root/'runtime'
assert tkinter.Tcl().eval('info patchlevel'); r=Runtime(root)
with closing(connect(r.db)) as c:
 init(c);ingest(c,'test',[{'object_id':'o','document_id':'d','title':'Test warehouse'}]);c.commit()
try:
 r.start(); assert json.load(urllib.request.urlopen(r.url+'healthz',timeout=5))['status']=='ok'
finally:r.stop()
assert r.db.exists()
'''
    subprocess.run([str(exe),'-s','-B','-c',script],cwd=src,env=env,check=True,timeout=120)
    (root/'data'/'exports'/'keep.txt').write_text('KEEP')
    install()
    assert (root/'data'/'exports'/'keep.txt').read_text()=='KEEP'
    subprocess.run([str(exe),'-s','-B','-c',"from core import connect;from launcher_engine import Runtime;import os;from contextlib import closing; r=Runtime(os.environ['STRIDER_ROOT']);c=connect(r.db);assert c.execute('SELECT count(*) FROM objects').fetchone()[0]==1;c.close()"],cwd=src,env=env,check=True,timeout=60)
    print('WINDOWS_INSTALL_AND_REINSTALL_OK')
