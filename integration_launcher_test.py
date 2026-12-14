"""Real local Git and HTTP integration; isolated test database, simulated S3, never production."""
import json, socket, sqlite3, subprocess, tempfile, urllib.request
from pathlib import Path
from contextlib import closing
from core import connect, init, ingest
from launcher_engine import Runtime, GitSource, install, read_json, atomic_json
from publish_seed import publish, MARKER
from cloud_backup import snapshot, upload, download
from test_launcher import FakeS3

SOURCE=Path(__file__).resolve().parent

def git(*args, cwd=None):
    return subprocess.check_output(['git',*map(str,args)],cwd=cwd,stderr=subprocess.STDOUT,text=True).strip()

def main():
    with tempfile.TemporaryDirectory(prefix='strider-e2e-') as td:
        base=Path(td);home=base/'installed';remote=base/'remote.git';working=base/'working'
        git('init','--bare','--initial-branch=main',remote)
        git('clone',remote,working)
        (working/'STRIDER_BOOTSTRAP.md').write_text(MARKER,encoding='utf-8')
        git('add','STRIDER_BOOTSTRAP.md',cwd=working)
        git('-c','user.name=Test','-c','user.email=test@localhost','commit','-m','Bootstrap only',cwd=working)
        git('push','origin','HEAD:main',cwd=working)
        assert publish(SOURCE,str(remote),allow_local=True)=='published'
        git('pull','--ff-only',cwd=working)
        assert not (working/'STRIDER_BOOTSTRAP.md').exists()
        install(home,SOURCE)
        with socket.socket() as sock:
            sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
        cfg=read_json(home/'config'/'launcher.json');cfg['port']=port;atomic_json(home/'config'/'launcher.json',cfg)
        runtime=Runtime(home);source=GitSource(home,str(remote),allow_local=True)
        try:
            runtime.start()
            with closing(connect(runtime.db)) as c:
                init(c);c.execute("INSERT INTO users(id,name,password,role) VALUES(1,'test','hash','manager')");c.commit()
                ingest(c,'test',[{'document_id':'d','object_id':'o','title':'Synthetic warehouse','modified':'2026-01-01'}])
                c.execute("INSERT INTO notes(object_id,author,text,created) VALUES(1,1,'Preserve note','2026-01-01')")
                c.execute("UPDATE objects SET status='В роботі', owner=1, next_action='2027-01-05', manual_lat=49.8, manual_lon=24 WHERE id=1");c.commit()
            with urllib.request.urlopen(runtime.url+'healthz',timeout=3) as r:assert json.load(r)['status']=='ok'
            before=runtime.current
            commit=source.fetch();source.stage(commit)
            assert runtime.current==before
            runtime.apply(commit)
            assert runtime.current==commit
            assert Path(read_json(runtime.state_path)['pre_update_backup']).is_file()
            print('PASS: first code-only publication and staged update, server running')
            v=read_json(working/'version.json');v['version']='0.3.1';atomic_json(working/'version.json',v)
            git('add','version.json',cwd=working);git('-c','user.name=Test','-c','user.email=test@localhost','commit','-m','Test update',cwd=working);git('push','origin','HEAD:main',cwd=working)
            new=source.fetch();assert new!=commit;source.stage(new);runtime.apply(new)
            assert runtime.current==new
            with closing(connect(runtime.db)) as c:
                o=c.execute('SELECT * FROM objects').fetchone();assert (o['status'],o['owner'],o['next_action'],o['manual_lat'])==('В роботі',1,'2027-01-05',49.8)
                assert c.execute('SELECT text FROM notes').fetchone()[0]=='Preserve note'
            print('PASS: second release preserves object, note, responsible, date and manual coordinates')
            git('rm','app.py',cwd=working);git('-c','user.name=Test','-c','user.email=test@localhost','commit','-m','Deliberately broken test release',cwd=working);git('push','origin','HEAD:main',cwd=working)
            invalid=source.fetch()
            try:source.stage(invalid)
            except ValueError:pass
            else:raise AssertionError('Invalid release unexpectedly accepted')
            assert runtime.current==new
            with urllib.request.urlopen(runtime.url+'healthz',timeout=3) as r:assert json.load(r)['status']=='ok'
            print('PASS: invalid Git release rejected without stopping current server')
            original=snapshot(runtime.db,home/'backups'/'scheduled')
            cloud=FakeS3();cfg=read_json(home/'config'/'cloud.json')
            receipt=upload(original,cfg,s3=cloud)
            restored=home/'backups'/'restore-test'/'checked.sqlite3';download(cfg,receipt['key'],restored,s3=cloud)
            with closing(connect(runtime.db)) as c:c.execute("UPDATE notes SET text='Newer local note'");c.commit()
            prior=runtime.adopt_backup(restored)
            with closing(connect(runtime.db)) as c:assert c.execute('SELECT text FROM notes').fetchone()[0]=='Preserve note'
            with closing(sqlite3.connect(prior)) as c:assert c.execute('SELECT text FROM notes').fetchone()[0]=='Newer local note'
            print('PASS: verified restore adoption preserves a separate pre-restore copy of current data')
        finally:runtime.stop()

if __name__=='__main__':main()
